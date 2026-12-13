"""Authentication, password hashing, and JWT session cookie helpers."""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
import jwt
from fastapi import Cookie, HTTPException, Request, Response

from app import config
from app.database import WELCOME_LOUNGE_ID, db_session, generate_unique_username
from app.models import utc_now_iso


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_session_token(user_id: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=config.SESSION_EXPIRE_HOURS)).timestamp()),
    }
    return jwt.encode(payload, config.SECRET_KEY, algorithm="HS256")


def decode_session_token(token: Optional[str]) -> Optional[str]:
    if not token:
        return None
    try:
        payload = jwt.decode(token, config.SECRET_KEY, algorithms=["HS256"])
        sub = payload.get("sub")
        return str(sub) if sub else None
    except jwt.PyJWTError:
        return None


def set_session_cookie(response: Response, user_id: str) -> None:
    token = create_session_token(user_id)
    response.set_cookie(
        key=config.SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=config.COOKIE_SECURE,
        samesite="lax",
        max_age=config.SESSION_EXPIRE_HOURS * 3600,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=config.SESSION_COOKIE_NAME, path="/")


def get_optional_user_id(request: Request) -> Optional[str]:
    token = request.cookies.get(config.SESSION_COOKIE_NAME)
    user_id = decode_session_token(token)
    if not user_id:
        return None
    with db_session() as conn:
        row = conn.execute("SELECT id FROM profiles WHERE id = ?", (user_id,)).fetchone()
        return str(row["id"]) if row else None


def require_user_id(
    request: Request,
    abchat_session: Optional[str] = Cookie(default=None),
) -> str:
    token = abchat_session or request.cookies.get(config.SESSION_COOKIE_NAME)
    user_id = decode_session_token(token)
    if not user_id:
        raise HTTPException(status_code=401, detail="Sign in required")
    with db_session() as conn:
        row = conn.execute("SELECT id FROM profiles WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=401, detail="Sign in required")
    return user_id


def register_user(
    display_name: str,
    email: str,
    password: str,
    username: Optional[str] = None,
) -> str:
    """Create a new user, profile, and add them to the Welcome Lounge."""
    now = utc_now_iso()
    user_id = str(uuid.uuid4())
    pw_hash = hash_password(password)
    with db_session() as conn:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            raise HTTPException(status_code=400, detail="An account with this email already exists")

        if username:
            taken = conn.execute("SELECT 1 FROM profiles WHERE username = ?", (username,)).fetchone()
            if taken:
                raise HTTPException(status_code=400, detail="That username is already taken")
            final_username = username
        else:
            final_username = generate_unique_username(conn, email.split("@", 1)[0] or display_name)

        conn.execute(
            "INSERT INTO users (id, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
            (user_id, email, pw_hash, now),
        )
        conn.execute(
            "INSERT INTO profiles (id, username, display_name, avatar_url, about, created_at) VALUES (?, ?, ?, NULL, ?, ?)",
            (user_id, final_username, display_name, "Hey there! I am using abchat", now),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO conversation_members (id, conversation_id, user_id, joined_at, last_read_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (str(uuid.uuid4()), WELCOME_LOUNGE_ID, user_id, now, now),
        )
    return user_id


def authenticate_user(email: str, password: str) -> str:
    """Validate email and password and return user_id."""
    with db_session() as conn:
        row = conn.execute(
            "SELECT id, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()
        if not row or not verify_password(password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid email or password")
        return str(row["id"])


def create_password_reset_token(email: str) -> Optional[str]:
    """Generate a one-time password reset token for the user if the email exists."""
    normalized = email.strip().lower()
    with db_session() as conn:
        row = conn.execute("SELECT id FROM users WHERE email = ?", (normalized,)).fetchone()
        if not row:
            return None
        token = secrets.token_urlsafe(32)
        expires_at = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        conn.execute(
            "INSERT INTO password_resets (token, user_id, expires_at, used) VALUES (?, ?, ?, 0)",
            (token, row["id"], expires_at),
        )
        return token


def reset_password_with_token(token: str, new_password: str) -> str:
    """Validate reset token, update password, and return the user_id."""
    now = datetime.now(timezone.utc).isoformat()
    pw_hash = hash_password(new_password)
    with db_session() as conn:
        row = conn.execute(
            "SELECT user_id, expires_at, used FROM password_resets WHERE token = ?",
            (token,),
        ).fetchone()
        if not row or row["used"] or row["expires_at"] < now:
            raise HTTPException(status_code=400, detail="Reset link is invalid or expired")
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (pw_hash, row["user_id"]))
        conn.execute("UPDATE password_resets SET used = 1 WHERE token = ?", (token,))
        return str(row["user_id"])
