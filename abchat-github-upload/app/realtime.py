"""WebSocket connection manager for real-time messaging and WebRTC call signaling."""

from __future__ import annotations

import asyncio
from fastapi import WebSocket


class ConnectionManager:
    """Tracks connected browser tabs by user_id and broadcasts updates or call signals."""

    def __init__(self) -> None:
        self._connections: dict[WebSocket, str] = {}
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket, user_id: str) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[websocket] = user_id

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections.pop(websocket, None)

    async def broadcast_refresh(self) -> None:
        async with self._lock:
            targets = list(self._connections.keys())
        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json({"type": "refresh"})
            except Exception:
                stale.append(ws)
        if stale:
            async with self._lock:
                for ws in stale:
                    self._connections.pop(ws, None)

    async def send_to_users(self, user_ids: set[str], payload: dict) -> int:
        """Send a JSON event to all connected WebSockets belonging to user_ids. Returns delivered count."""
        async with self._lock:
            targets = [ws for ws, uid in self._connections.items() if uid in user_ids]
        delivered = 0
        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(payload)
                delivered += 1
            except Exception:
                stale.append(ws)
        if stale:
            async with self._lock:
                for ws in stale:
                    self._connections.pop(ws, None)
        return delivered


realtime_manager = ConnectionManager()
