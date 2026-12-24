"""Lab 8, Q7: copy the Auth users from the SQLite file to PostgreSQL.

    python migrate_sqlite_to_postgres.py --sqlite db/auth.db

- The SQLite file is opened read-only.
- Everything is one transaction: it is all copied and checked, or nothing changes.
- It can be run again: users that are already there are kept as they are.
- Password hashes are copied, so users keep their password. Old SHA-256 hashes
  become bcrypt at the next login, as before.
E-mails are masked in the output.
"""
import argparse
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

import database

COLUMNS = ("id", "name", "email", "password_hash", "role", "created_at")


def mask(email: str) -> str:
    return f"{email[:2]}***"


def read_sqlite(path: Path) -> list:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        rows = conn.execute(f"SELECT {', '.join(COLUMNS)} FROM users ORDER BY created_at, id").fetchall()
    finally:
        conn.close()
    users = [dict(zip(COLUMNS, row)) for row in rows]
    for user in users:
        created = datetime.fromisoformat(user["created_at"].replace("Z", "+00:00"))
        user["created_at"] = created if created.tzinfo else created.replace(tzinfo=timezone.utc)
    return users


def migrate(sqlite_path: Path, url: str) -> int:
    source = read_sqlite(sqlite_path)
    print(f"SQLite     : {len(source)} user(s)")
    copied = kept = 0
    with psycopg.connect(url, row_factory=dict_row, connect_timeout=5) as conn:
        conn.execute((database.DB_DIR / "schema.postgres.sql").read_text(encoding="utf-8"))
        for user in source:
            inserted = conn.execute(
                "INSERT INTO users (id, name, email, password_hash, role, created_at) "
                "VALUES (%(id)s, %(name)s, %(email)s, %(password_hash)s, %(role)s, %(created_at)s) "
                "ON CONFLICT DO NOTHING", user).rowcount
            target = conn.execute(
                f"SELECT {', '.join(COLUMNS)} FROM users WHERE id = %s", (user["id"],)).fetchone()
            if inserted and target == user:
                copied += 1
                state = "copied, identical"
            elif target and target["email"] == user["email"]:
                kept += 1
                state = "already there, kept"
            else:
                conn.rollback()
                print(f"  {mask(user['email'])}: CONFLICT with another account. Nothing was changed.")
                return 1
            print(f"  {mask(user['email']):<24} {state}")
        total = conn.execute("SELECT count(*) AS n FROM users").fetchone()["n"]
    print(f"PostgreSQL : {total} user(s) ({copied} copied, {kept} already there)")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sqlite", type=Path, default=database.DB_DIR / "auth.db")
    args = parser.parse_args()
    if not args.sqlite.is_file():
        sys.exit(f"SQLite file not found: {args.sqlite}")
    sys.exit(migrate(args.sqlite, database.database_url()))
