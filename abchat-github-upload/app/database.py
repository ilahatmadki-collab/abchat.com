"""SQLite database initialization, schema, and seed data for abchat-python."""

from __future__ import annotations

import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

import bcrypt

from app import config

WELCOME_LOUNGE_ID = "10000000-0000-4000-8000-000000000001"
WELCOME_MSG_ID = "20000000-0000-4000-8000-000000000001"

DEMO_EMAILS = ("demo@abchat.local", "priya@abchat.local", "alex@abchat.local")

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS profiles (
    id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    username TEXT UNIQUE,
    display_name TEXT NOT NULL CHECK (length(display_name) BETWEEN 1 AND 50),
    avatar_url TEXT,
    about TEXT NOT NULL DEFAULT 'Hey there! I am using abchat' CHECK (length(about) <= 140),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    name TEXT CHECK (name IS NULL OR length(name) BETWEEN 1 AND 80),
    is_group INTEGER NOT NULL DEFAULT 0,
    avatar_url TEXT,
    direct_key TEXT UNIQUE,
    created_by TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conversation_members (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    joined_at TEXT NOT NULL,
    last_read_at TEXT NOT NULL,
    pinned INTEGER NOT NULL DEFAULT 0,
    favorite INTEGER NOT NULL DEFAULT 0,
    archived INTEGER NOT NULL DEFAULT 0,
    muted INTEGER NOT NULL DEFAULT 0,
    ai_auto_reply INTEGER NOT NULL DEFAULT 0,
    UNIQUE (conversation_id, user_id)
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    sender_id TEXT REFERENCES profiles(id) ON DELETE SET NULL,
    reply_to_id TEXT REFERENCES messages(id) ON DELETE SET NULL,
    content TEXT NOT NULL DEFAULT '' CHECK (length(content) <= 4000),
    kind TEXT NOT NULL DEFAULT 'text' CHECK (kind IN ('text', 'file', 'voice', 'system')),
    file_url TEXT,
    original_file_url TEXT,
    file_name TEXT,
    file_size TEXT,
    voice_seconds INTEGER CHECK (voice_seconds IS NULL OR voice_seconds BETWEEN 1 AND 3600),
    created_at TEXT NOT NULL,
    deleted_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_messages_conversation_created
    ON messages (conversation_id, created_at);

CREATE TABLE IF NOT EXISTS starred_messages (
    user_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    message_id TEXT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, message_id)
);

CREATE TABLE IF NOT EXISTS password_resets (
    token TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL,
    used INTEGER NOT NULL DEFAULT 0
);
"""


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with row access by column name and foreign keys enabled."""
    target = db_path or config.DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_session(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Context manager yielding a transactional SQLite connection."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _sanitize_username(seed: str) -> str:
    cleaned = re.sub(r"[^a-z0-9._]", "", seed.strip().lower().lstrip("@"))
    if len(cleaned) < 3:
        cleaned = f"{cleaned or 'user'}123"
    return cleaned[:24]


def generate_unique_username(conn: sqlite3.Connection, seed: str, exclude_user_id: str | None = None) -> str:
    base = _sanitize_username(seed)
    candidate = base
    suffix = 1
    while True:
        if exclude_user_id:
            row = conn.execute(
                "SELECT 1 FROM profiles WHERE username = ? AND id != ?",
                (candidate, exclude_user_id),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT 1 FROM profiles WHERE username = ?",
                (candidate,),
            ).fetchone()
        if not row:
            return candidate
        suffix += 1
        candidate = f"{base[:20]}{suffix}"


def init_db(db_path: Path | None = None) -> None:
    """Create database tables and seed initial community room and demo members."""
    config.ensure_directories()
    with db_session(db_path) as conn:
        conn.executescript(SCHEMA_SQL)

        prof_cols = {row["name"] for row in conn.execute("PRAGMA table_info(profiles)").fetchall()}
        if "username" not in prof_cols:
            conn.execute("ALTER TABLE profiles ADD COLUMN username TEXT")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_profiles_username ON profiles(username)")

        cols = {row["name"] for row in conn.execute("PRAGMA table_info(messages)").fetchall()}
        if "original_file_url" not in cols:
            conn.execute("ALTER TABLE messages ADD COLUMN original_file_url TEXT")

        cm_cols = {row["name"] for row in conn.execute("PRAGMA table_info(conversation_members)").fetchall()}
        if "ai_auto_reply" not in cm_cols:
            conn.execute("ALTER TABLE conversation_members ADD COLUMN ai_auto_reply INTEGER NOT NULL DEFAULT 0")

        now = datetime.now(timezone.utc)
        t0 = (now - timedelta(minutes=25)).isoformat()

        conn.execute(
            """
            INSERT OR IGNORE INTO conversations (id, name, is_group, created_by, direct_key, created_at, updated_at)
            VALUES (?, 'Welcome Lounge', 1, NULL, NULL, ?, ?)
            """,
            (WELCOME_LOUNGE_ID, t0, t0),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO messages (id, conversation_id, sender_id, content, kind, created_at)
            VALUES (?, ?, NULL, 'Welcome to the community! Introduce yourself and say hello to everyone here.', 'system', ?)
            """,
            (WELCOME_MSG_ID, WELCOME_LOUNGE_ID, t0),
        )

        # Remove any legacy demo contacts and their direct chats/messages
        demo_rows = conn.execute(
            "SELECT id FROM users WHERE email IN (?, ?, ?)",
            DEMO_EMAILS,
        ).fetchall()
        demo_ids = [str(r["id"]) for r in demo_rows]
        if demo_ids:
            ph = ",".join("?" for _ in demo_ids)
            conn.execute(f"DELETE FROM messages WHERE sender_id IN ({ph})", demo_ids)
            conn.execute(
                f"""
                DELETE FROM conversations
                WHERE is_group = 0
                  AND id IN (SELECT conversation_id FROM conversation_members WHERE user_id IN ({ph}))
                """,
                demo_ids,
            )
            conn.execute(f"DELETE FROM users WHERE id IN ({ph})", demo_ids)

        # Backfill usernames for any existing profiles without one.
        missing_usernames = conn.execute(
            """
            SELECT p.id, p.display_name, u.email
            FROM profiles p
            LEFT JOIN users u ON u.id = p.id
            WHERE p.username IS NULL OR trim(p.username) = ''
            """
        ).fetchall()
        for row in missing_usernames:
            seed = (row["email"].split("@", 1)[0] if row["email"] else row["display_name"]) or "user"
            uname = generate_unique_username(conn, seed, exclude_user_id=row["id"])
            conn.execute("UPDATE profiles SET username = ? WHERE id = ?", (uname, row["id"]))
