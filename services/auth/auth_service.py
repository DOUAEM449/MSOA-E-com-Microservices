import hashlib
import hmac
import os
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import HTTPException
from psycopg.errors import UniqueViolation

from database import transaction
from schemas import RegisterRequest, LoginRequest, UserResponse

SESSION_TTL = timedelta(hours=float(os.getenv("AUTH_SESSION_TTL_HOURS", "24")))

BCRYPT_ROUNDS = 12


def hash_password(password: str) -> str:
    """Hash a password with bcrypt (random salt + adaptive cost)."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(BCRYPT_ROUNDS)).decode("utf-8")


def _is_legacy_sha256(stored_hash: str) -> bool:
    return len(stored_hash) == 64 and all(c in "0123456789abcdef" for c in stored_hash)


def verify_password(password: str, stored_hash: str) -> bool:
    """Check a password against a bcrypt hash, or a legacy unsalted SHA-256 hash."""
    if stored_hash.startswith("$2"):
        try:
            return bcrypt.checkpw(password.encode("utf-8"), stored_hash.encode("utf-8"))
        except ValueError:
            return False
    if _is_legacy_sha256(stored_hash):
        legacy = hashlib.sha256(password.encode("utf-8")).hexdigest()
        return hmac.compare_digest(legacy, stored_hash)
    return False


def _hash_token(token: str) -> str:
    """Only a hash of the token is stored: reading the table does not give a usable token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _is_valid_email(email: str) -> bool:
    local, sep, domain = email.partition("@")
    return bool(sep and local and "." in domain and " " not in email)


def register_user(req: RegisterRequest) -> UserResponse:
    if not req.name.strip() or not req.email.strip() or not req.password:
        raise HTTPException(status_code=400, detail="All fields are required.")
    if not _is_valid_email(req.email.strip()):
        raise HTTPException(status_code=400, detail="Invalid email format.")

    if len(req.password.encode("utf-8")) > 72:
        raise HTTPException(status_code=400, detail="Password must be at most 72 bytes.")

    user = UserResponse(
        id=str(uuid.uuid4()),
        name=req.name.strip(),
        email=req.email.lower().strip(),
        role="CUSTOMER",
    )
    pw_hash = hash_password(req.password)
    try:
        with transaction() as conn:
            conn.execute(
                "INSERT INTO users (id, name, email, password_hash, role, created_at) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (user.id, user.name, user.email, pw_hash, user.role, datetime.now(timezone.utc)),
            )
    except UniqueViolation:
        # The UNIQUE constraint decides, so two replicas can never both accept the same e-mail.
        raise HTTPException(status_code=409, detail="Email already registered.")
    return user


def authenticate_user(req: LoginRequest):
    if not req.email.strip() or not req.password:
        raise HTTPException(status_code=400, detail="Email and password are required.")

    with transaction() as conn:
        user = conn.execute(
            "SELECT id, name, email, role, password_hash FROM users WHERE email = %s",
            (req.email.lower().strip(),),
        ).fetchone()

    # bcrypt is slow on purpose: it runs without holding a database connection.
    if not user or not verify_password(req.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    old_hash = user.pop("password_hash")
    new_hash = hash_password(req.password) if _is_legacy_sha256(old_hash) else None

    token = f"token-{uuid.uuid4()}"
    with transaction() as conn:
        if new_hash:
            conn.execute(
                "UPDATE users SET password_hash = %s WHERE id = %s AND password_hash = %s",
                (new_hash, user["id"], old_hash),
            )
        conn.execute("DELETE FROM sessions WHERE expires_at <= now()")
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (%s, %s, %s)",
            (_hash_token(token), user["id"], datetime.now(timezone.utc) + SESSION_TTL),
        )
    return user, token


def _read_token(raw_authorization: str = None, token_param: str = None):
    if raw_authorization:
        value = raw_authorization.strip().strip('"').strip("'")
        return value.split(" ", 1)[1].strip() if value.startswith("Bearer ") else value
    if token_param:
        return token_param.strip().strip('"').strip("'")
    return None


def get_user_by_token(raw_authorization: str = None, token_param: str = None) -> dict:
    token = _read_token(raw_authorization, token_param)
    if not token:
        raise HTTPException(status_code=401, detail="Missing or invalid token.")

    with transaction() as conn:
        user = conn.execute(
            "SELECT u.id, u.name, u.email, u.role FROM sessions s JOIN users u ON u.id = s.user_id "
            "WHERE s.token_hash = %s AND s.expires_at > now()",
            (_hash_token(token),),
        ).fetchone()
    if not user:
        raise HTTPException(status_code=401, detail="Session expired or invalid token.")
    return user


def logout_user(raw_authorization: str = None, token_param: str = None):
    token = _read_token(raw_authorization, token_param)
    if token:
        with transaction() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = %s", (_hash_token(token),))
    return {"success": True}
