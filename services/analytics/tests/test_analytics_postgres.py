"""Needs the PostgreSQL container: docker compose up -d analytics-db

Each test gets its own empty schema, dropped at the end.
"""

import json
import os
import sqlite3
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import analytics_service  # noqa: E402
import consumer  # noqa: E402
import database  # noqa: E402
import migrate_sqlite_to_postgres  # noqa: E402

SERVER_URL = os.getenv(
    "TEST_DATABASE_URL", "postgresql://analytics:analytics@127.0.0.1:5435/analytics"
)


@pytest.fixture
def db(monkeypatch):
    schema = f"test_{uuid4().hex}"
    with psycopg.connect(SERVER_URL, autocommit=True, connect_timeout=5) as admin:
        admin.execute(f"CREATE SCHEMA {schema}")
        monkeypatch.setattr(
            database, "DATABASE_URL", f"{SERVER_URL}?options=-csearch_path%3D{schema}"
        )
        database.init_db()
        yield
        database.close_db()
        admin.execute(f"DROP SCHEMA {schema} CASCADE")


def event(event_id, order_id="o1", event_type="OrderCreated"):
    return {
        "eventId": event_id, "eventType": event_type, "source": "orders",
        "occurredAt": "2026-12-23T10:00:00.000Z", "orderId": order_id,
        "data": {"total": 12.5},
    }


class Message:
    def __init__(self, value):
        self._value = value

    def value(self):
        return json.dumps(self._value).encode()


def test_event_is_counted_once(db):
    assert database.save_event(event("e1")) is True
    assert database.save_event(event("e1")) is False
    assert database.save_event(event("e2", order_id="", event_type="StockChanged")) is True
    assert analytics_service.get_summary() == {
        "totalEvents": 2,
        "totalOrdersTracked": 1,  # a stock event has no order
        "eventsByType": {"OrderCreated": 1, "StockChanged": 1},
        "eventsBySource": {"orders": 2},
    }


def test_events_keep_their_json_format(db):
    database.save_event(event("e1"))
    database.save_event(event("e2", event_type="PaymentCompleted"))
    [found] = analytics_service.get_events(event_type="OrderCreated")
    assert len(found.pop("receivedAt")) == len("2026-12-23 10:00:00")
    assert found == event("e1")
    assert len(analytics_service.get_events(limit=1, offset=1)) == 1


def test_invalid_event_is_skipped_but_database_failure_is_retried(db, monkeypatch):
    assert consumer._process(Message({"eventId": "e1"})) is True
    assert consumer._process(Message(event("bad\u0000id"))) is True

    def down(_event):
        raise psycopg.OperationalError("database down")

    monkeypatch.setattr(consumer, "save_event", down)
    assert consumer._process(Message(event("e2"))) is False


def test_migration_can_run_twice(db, tmp_path):
    path = tmp_path / "analytics.db"
    source = sqlite3.connect(path)
    source.execute(
        "CREATE TABLE events (event_id, event_type, source, occurred_at, order_id,"
        " event_data, raw_event, received_at)"
    )
    source.execute(
        "INSERT INTO events VALUES ('e1', 'OrderCreated', 'orders', 't', 'o1',"
        " '{\"total\": 5}', '{}', '2026-11-27 17:46:00')"
    )
    source.commit()
    source.close()
    for _ in range(2):
        migrate_sqlite_to_postgres.migrate(path)
    database.init_db()
    [found] = analytics_service.get_events()
    assert (found["data"], found["receivedAt"]) == ({"total": 5}, "2026-11-27 17:46:00")


def test_http_activity_is_saved_once(db):
    activity = {
        "activityId": "a1", "method": "GET", "path": "/products", "statusCode": 200,
        "durationMs": 1.5, "occurredAt": "2026-12-24T10:00:00Z", "browser": "Edge",
    }
    assert database.save_activity(activity) is True
    assert database.save_activity(activity) is False
    assert database.get_activities() == [activity]
    with pytest.raises(ValueError):
        database.save_activity({"activityId": "a2"})
