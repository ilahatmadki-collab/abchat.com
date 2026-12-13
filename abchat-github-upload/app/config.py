"""Application configuration and storage paths for abchat-python."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = Path(os.environ.get("ABCHAT_DATA_DIR", BASE_DIR / "data"))
DB_PATH = Path(os.environ.get("ABCHAT_DB_PATH", DATA_DIR / "abchat.db"))
ATTACHMENTS_DIR = DATA_DIR / "attachments"
AVATARS_DIR = DATA_DIR / "avatars"

SECRET_KEY = os.environ.get("ABCHAT_SECRET_KEY", "abchat-local-dev-secret-key-change-in-prod")
SESSION_COOKIE_NAME = "abchat_session"
SESSION_EXPIRE_HOURS = 24 * 7
COOKIE_SECURE = os.environ.get("ABCHAT_HTTPS", "").strip().lower() in ("1", "true", "yes")

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
ELEVENLABS_API_KEY = os.environ.get("ELEVENLABS_API_KEY", "").strip()

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_AVATAR_BYTES = 2 * 1024 * 1024   # 2 MB


def ensure_directories() -> None:
    """Create local data, attachment, and avatar directories if missing."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ATTACHMENTS_DIR.mkdir(parents=True, exist_ok=True)
    AVATARS_DIR.mkdir(parents=True, exist_ok=True)
