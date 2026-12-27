-- Lab 8: PostgreSQL schema of the Auth service (replaces the SQLite file).

CREATE TABLE IF NOT EXISTS users (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,          -- the database itself refuses duplicates
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'CUSTOMER',
    created_at    TIMESTAMPTZ NOT NULL
);

-- Sessions used to live in the memory of one process, so a token created by one
-- replica was rejected (401) by the others (Lab 7). They are now shared.
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,                 -- SHA-256 of the token, never the token
    user_id    TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_expires_at_idx ON sessions (expires_at);

-- Lab 9: external systems allowed to request an OAuth 2.0 access token.
CREATE TABLE IF NOT EXISTS oauth_clients (
    client_id   TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    secret_hash TEXT NOT NULL,                   -- SHA-256 of the secret, never the secret
    scopes      TEXT[] NOT NULL,                 -- the most this client can ever ask for
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
