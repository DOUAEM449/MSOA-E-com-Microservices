# Auth service

- Port: 8081
- Owner: Youssef
- Stack: Python (FastAPI)
- DB: PostgreSQL 17 (Lab 8), used only by this service. Tables: `users`, `sessions`

## API contract
- Full contract (endpoints, headers, request/response schemas, errors): [API_CONTRACT.md](API_CONTRACT.md)
- OpenAPI spec: [openapi.json](openapi.json) (live at `/openapi.json`, Swagger UI at `/docs`)
- Postman collection: [postman/auth.postman_collection.json](postman/auth.postman_collection.json)
- All errors use `{"message": "..."}`.

## Password storage
- Passwords are hashed with **bcrypt** (random salt per user, cost 12). They are never stored in clear text.
- Old accounts that still have an unsalted SHA-256 hash can still log in. Their hash is replaced by a bcrypt hash on their next successful login.
- Passwords longer than 72 bytes (bcrypt limit) are rejected with `400`.
- Demo account (from `db/seed.sql`): `demo@msoa.shop` / `demo123`.

## Database
| Variable | Default | Use |
|---|---|---|
| `AUTH_DATABASE_URL` | `postgresql://auth:auth@127.0.0.1:5437/auth` | Database of the service |
| `AUTH_SESSION_TTL_HOURS` | `24` | Lifetime of a session |
| `AUTH_DB_PASSWORD` | `auth` | Password used by `compose.yaml` (local default) |

- `docker compose` commands run from the root of the repository, with a `.env` file (copy `.env.example`).
- Start `auth-db` before `scripts/start-services.ps1`.
- Tables and the demo account are created at startup when they are missing.
- Data is kept in the `auth-pgdata` volume. `docker compose down -v` deletes it.
- Import the data of the old `auth-data` volume (Lab 6):
  `docker compose run --rm -v <project>_auth-data:/old:ro auth python migrate_sqlite_to_postgres.py --sqlite /old/auth.db`
- Import an old SQLite file: `python migrate_sqlite_to_postgres.py --sqlite db/auth.db`
- `GET /health` answers `200` when the database answers, `503` otherwise.

## Tests
They need PostgreSQL and use a separate database, `auth_test`.
```bash
docker compose up -d --wait auth-db
pip install -r requirements.txt pytest httpx
python -m pytest -q tests
```

## How to run
```bash
docker compose up -d --wait auth-db
python main.py
```
or
```bash
uvicorn main:app --port 8081 --reload
```

## Interactive API Docs (Swagger)
- http://localhost:8081/docs

L contrat REST: shof `frontend/README.md` et `docs/guide.html`.
