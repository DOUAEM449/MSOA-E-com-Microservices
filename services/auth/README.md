# Auth service

- Port: 8081
- Owner: Youssef
- Stack: Python (FastAPI)
- DB: PostgreSQL 17 (Lab 8), used only by this service. Tables: `users`, `sessions`, `oauth_clients`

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
| `AUTH_DB_PASSWORD` | `auth` | Password used by `compose.yaml` (local default) |

- `docker compose` commands run from the root of the repository, with a `.env` file (copy `.env.example`).
- Start `auth-db` before `scripts/start-services.ps1`.
- Tables and the demo account are created at startup when they are missing.
- Data is kept in the `auth-pgdata` volume. `docker compose down -v` deletes it.
- Import the data of the old `auth-data` volume (Lab 6):
  `docker compose run --rm -v <project>_auth-data:/old:ro auth python migrate_sqlite_to_postgres.py --sqlite /old/auth.db`
- Import an old SQLite file: `python migrate_sqlite_to_postgres.py --sqlite db/auth.db`
- `GET /health` answers `200` when the database answers, `503` otherwise.

## Tokens (Lab 9)
| Variable | Default | Use |
|---|---|---|
| `JWT_PRIVATE_KEY_FILE` | required | Signs the JWTs. Only Auth has it. |
| `JWT_PUBLIC_KEY_FILE` | required | Verifies the JWTs. Can be given to every service. |
| `AUTH_JWT_TTL_MINUTES` | `30` | Lifetime of a user JWT and of its session |

- `bash services/auth/make_secrets.sh` (once, from the root of the repository, in Git Bash) creates the keys and the mTLS certificates in `secrets/` (ignored by git).
- Another FastAPI service validates our tokens by copying [`jwt_guard.py`](jwt_guard.py) and setting `JWT_PUBLIC_KEY_FILE`.
- Register an external partner: `python create_oauth_client.py stock-partner "Stock partner" inventory:read`
- There is no default ADMIN account. Promote an existing user in the database:
  `UPDATE users SET role = 'ADMIN' WHERE email = '...';` (the user must log in again).

## Tests
They need PostgreSQL and use a separate database, `auth_test`.
```bash
docker compose up -d --wait auth-db
pip install -r requirements.txt pytest httpx
python -m pytest -q tests
```

## How to run
```bash
bash make_secrets.sh                          # once
docker compose up -d --wait auth-db
export JWT_PRIVATE_KEY_FILE=secrets/jwt/private.pem JWT_PUBLIC_KEY_FILE=secrets/jwt/public.pem
uvicorn main:app --port 8081 --reload
```

## Interactive API Docs (Swagger)
- http://localhost:8081/docs

L contrat REST: shof `frontend/README.md` et `docs/guide.html`.
