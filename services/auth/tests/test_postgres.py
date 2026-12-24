"""Lab 8: shared sessions, unique e-mails, startup, database failure and migration."""
import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg
from fastapi.testclient import TestClient

import database
import migrate_sqlite_to_postgres as migration
from conftest import TEST_URL
from main import app

DEMO = {"email": "demo@msoa.shop", "password": "demo123"}


def _bearer(client):
    return {"Authorization": f"Bearer {client.post('/api/auth/login', json=DEMO).json()['token']}"}


def test_session_survives_a_restart_and_is_stored_hashed(client, db):
    headers = _bearer(client)
    token = headers["Authorization"].split()[1]
    stored = db.execute("SELECT token_hash FROM sessions").fetchone()[0]
    assert stored == hashlib.sha256(token.encode()).hexdigest()
    database.close_pool()  # nothing about the session is left in this process
    with TestClient(app) as restarted:
        assert restarted.get("/api/auth/me", headers=headers).status_code == 200


def test_expired_session_is_rejected_then_deleted(client, db):
    headers = _bearer(client)
    db.execute("UPDATE sessions SET expires_at = now() - interval '1 second'")
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    _bearer(client)
    assert db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 1


def test_concurrent_registrations_create_one_account(client, db):
    body = {"name": "A", "email": "same@test.local", "password": "p"}
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda _: client.post("/api/auth/register", json=body).status_code, range(8)))
    assert sorted(codes) == [201] + [409] * 7
    assert db.execute("SELECT count(*) FROM users WHERE email = 'same@test.local'").fetchone()[0] == 1


def test_startup_is_safe_with_several_replicas_and_keeps_users(client, db):
    client.post("/api/auth/register", json={"name": "K", "email": "k@test.local", "password": "p"})
    db.execute("DELETE FROM users WHERE id = 'user-1'")
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: database.initialize_database(), range(4)))
    assert [r[0] for r in db.execute("SELECT email FROM users")] == ["k@test.local"]


def test_parallel_first_start_creates_one_demo_account(client, db):
    db.execute("DROP TABLE sessions, users")
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: database.initialize_database(), range(4)))
    assert db.execute("SELECT count(*) FROM users").fetchone()[0] == 1


def test_database_down_returns_503(client, monkeypatch):
    def refuse():
        raise psycopg.OperationalError("connection refused")
    monkeypatch.setattr(database._pool, "connection", refuse)
    for response in (client.post("/api/auth/login", json=DEMO), client.get("/health")):
        assert response.status_code == 503
        assert response.json() == {"message": "Database unavailable."}
    assert client.get("/").status_code == 200


# ---- Q7: migration ----

def _sqlite(tmp_path, *users):
    path = tmp_path / "auth.db"
    conn = sqlite3.connect(path)
    conn.executescript((Path(database.DB_DIR) / "schema.sql").read_text(encoding="utf-8"))
    conn.executemany("INSERT INTO users VALUES (?,?,?,?,'CUSTOMER','2026-11-06T20:12:22.860269+00:00')", users)
    conn.commit()
    conn.close()
    return path


def test_migrated_user_can_log_in_and_migration_can_be_repeated(client, db, tmp_path):
    source = _sqlite(tmp_path, ("m-1", "Mina", "m@test.local", hashlib.sha256(b"OldPass1").hexdigest()))
    assert migration.migrate(source, TEST_URL) == 0
    assert client.post("/api/auth/login", json={"email": "m@test.local", "password": "OldPass1"}).status_code == 200
    upgraded = db.execute("SELECT password_hash FROM users WHERE id = 'm-1'").fetchone()[0]
    assert upgraded.startswith("$2b$")
    assert migration.migrate(source, TEST_URL) == 0  # second run keeps the new hash
    assert db.execute("SELECT password_hash FROM users WHERE id = 'm-1'").fetchone()[0] == upgraded


def test_migration_conflict_changes_nothing(client, db, tmp_path):
    source = _sqlite(tmp_path, ("m-1", "Ok", "ok@test.local", "x"), ("m-2", "Bad", "demo@msoa.shop", "x"))
    assert migration.migrate(source, TEST_URL) == 1
    assert db.execute("SELECT count(*) FROM users").fetchone()[0] == 1
