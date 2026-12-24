
import json
import os
import sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(BASE_DIR, "db")
DB_PATH = os.path.join(DB_DIR, "analytics.db")


def get_db():
    os.makedirs(DB_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        # Lab 4: Kafka events table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                event_id TEXT PRIMARY KEY,
                event_type TEXT NOT NULL,
                source TEXT NOT NULL,
                occurred_at TEXT NOT NULL,
                order_id TEXT NOT NULL,
                event_data TEXT NOT NULL,
                raw_event TEXT NOT NULL,
                received_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_events_order_id
            ON events(order_id)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_events_type
            ON events(event_type)
        """)

        # Lab 5: HTTP activities table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS activities (
                activity_id TEXT PRIMARY KEY,
                method TEXT NOT NULL,
                path TEXT NOT NULL,
                status_code INTEGER NOT NULL,
                duration_ms REAL NOT NULL,
                client_ip TEXT,
                user_agent TEXT,
                occurred_at TEXT NOT NULL,
                raw_activity TEXT NOT NULL,
                received_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_activities_occurred_at
            ON activities(occurred_at)
        """)

        conn.commit()


# Lab 4: Preserve Kafka event processing
def save_event(event):
    required = [
        "eventId", "eventType", "source",
        "occurredAt", "orderId", "data"
    ]

    if not isinstance(event, dict):
        raise ValueError("Event must be a JSON object")

    if not all(key in event for key in required):
        raise ValueError("Invalid event envelope")

    if not isinstance(event["data"], dict):
        raise ValueError("Event data must be an object")

    with get_db() as conn:
        cursor = conn.execute("""
            INSERT OR IGNORE INTO events (
                event_id, event_type, source,
                occurred_at, order_id, event_data, raw_event
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            event["eventId"],
            event["eventType"],
            event["source"],
            event["occurredAt"],
            event["orderId"],
            json.dumps(event["data"]),
            json.dumps(event)
        ))
        conn.commit()
        return cursor.rowcount == 1


# Lab 5: Save HTTP activity
def save_activity(activity):
    required = [
        "activityId",
        "method",
        "path",
        "statusCode",
        "durationMs",
        "occurredAt",
    ]

    if not isinstance(activity, dict):
        raise ValueError("Activity must be a JSON object")

    if not all(key in activity for key in required):
        raise ValueError("Invalid activity envelope")

    with get_db() as conn:
        cursor = conn.execute("""
            INSERT OR IGNORE INTO activities (
                activity_id, method, path, status_code,
                duration_ms, client_ip, user_agent,
                occurred_at, raw_activity
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            activity["activityId"],
            activity["method"],
            activity["path"],
            activity["statusCode"],
            activity["durationMs"],
            activity.get("clientIp"),
            activity.get("userAgent"),
            activity["occurredAt"],
            json.dumps(activity),
        ))

        conn.commit()
        return cursor.rowcount == 1


# Lab 5: Retrieve HTTP activities
def get_activities(limit=100, offset=0):
    with get_db() as conn:
        rows = conn.execute("""
            SELECT raw_activity
            FROM activities
            ORDER BY received_at DESC, activity_id DESC
            LIMIT ? OFFSET ?
        """, (limit, offset)).fetchall()

    return [json.loads(row["raw_activity"]) for row in rows]
