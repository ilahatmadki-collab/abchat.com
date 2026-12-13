"""Phusion Passenger WSGI entrypoint for cPanel (Setup Python App)."""

from __future__ import annotations

import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from a2wsgi import ASGIMiddleware

from app.database import init_db
from app.main import app

# WSGI does not execute FastAPI ASGI lifespan hooks, so initialize SQLite here.
init_db()
application = ASGIMiddleware(app)
