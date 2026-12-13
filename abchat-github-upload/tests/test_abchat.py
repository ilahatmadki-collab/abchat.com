"""Integration and unit tests for abchat-python."""

from __future__ import annotations

import asyncio
import io
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.database import WELCOME_LOUNGE_ID, init_db
from app.main import app
from app.models import is_profile_avatar_path, prepare_message_content, prepare_voice_translation


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    db_path = data_dir / "test_abchat.db"
    monkeypatch.setattr(config, "DATA_DIR", data_dir)
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "ATTACHMENTS_DIR", data_dir / "attachments")
    monkeypatch.setattr(config, "AVATARS_DIR", data_dir / "avatars")
    init_db(db_path)
    with TestClient(app) as tc:
        yield tc


def _make_wav_bytes() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 1600)
    return buf.getvalue()


def test_language_helpers():
    async def mock_translate(text: str, lang: str) -> str:
        return f"{text}->{lang}"

    async def _run():
        assert await prepare_message_content("hello", "original", mock_translate) == "hello"
        assert await prepare_message_content("hello", "hi", mock_translate) == "hello->Hindi"
        assert await prepare_voice_translation("namaste", "ru", mock_translate) == "namaste->Russian"

        with pytest.raises(ValueError):
            await prepare_voice_translation("   ", "en", mock_translate)

    asyncio.run(_run())


def test_avatar_path_validation():
    assert is_profile_avatar_path("user-1", "user-1/avatar.png")
    assert not is_profile_avatar_path("user-1", "user-2/avatar.png")
    assert not is_profile_avatar_path("user-1", "../secret.png")
    assert not is_profile_avatar_path("user-1", None)


def test_auth_messaging_and_translation_flow(client: TestClient):
    # Unauthenticated redirect
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/auth"

    # Sign up user A
    r = client.post(
        "/api/auth/signup",
        json={"displayName": "Aarav", "email": "aarav@example.com", "password": "password123"},
    )
    assert r.status_code == 200
    user_a_id = r.json()["userId"]

    # Should be in Welcome Lounge automatically
    data = client.get("/api/messaging").json()
    assert data["currentUser"]["displayName"] == "Aarav"
    assert any(c["id"] == WELCOME_LOUNGE_ID for c in data["conversations"])

    # Send translated text message ("hello" -> Hindi "नमस्ते")
    r = client.post(
        "/api/messages",
        json={
            "conversationId": WELCOME_LOUNGE_ID,
            "content": "hello",
            "targetLanguage": "hi",
            "kind": "text",
        },
    )
    assert r.status_code == 200
    msg_id = r.json()["id"]

    data = client.get("/api/messaging").json()
    lounge = next(c for c in data["conversations"] if c["id"] == WELCOME_LOUNGE_ID)
    sent_msg = next(m for m in lounge["messages"] if m["id"] == msg_id)
    assert sent_msg["content"] == "नमस्ते"

    # Star and delete message
    assert client.post(f"/api/messages/{msg_id}/star", json={"starred": False}).status_code == 200
    assert client.delete(f"/api/messages/{msg_id}").status_code == 200
    data = client.get("/api/messaging").json()
    lounge = next(c for c in data["conversations"] if c["id"] == WELCOME_LOUNGE_ID)
    deleted_msg = next(m for m in lounge["messages"] if m["id"] == msg_id)
    assert deleted_msg["deletedAt"] is not None

    # Upload attachment and send file message
    upload = client.post(
        "/api/attachments",
        data={"conversationId": WELCOME_LOUNGE_ID},
        files={"file": ("notes.txt", b"hello python", "text/plain")},
    )
    assert upload.status_code == 200
    file_info = upload.json()
    assert client.post(
        "/api/messages",
        json={
            "conversationId": WELCOME_LOUNGE_ID,
            "content": "",
            "kind": "file",
            "fileUrl": file_info["fileUrl"],
            "fileName": file_info["fileName"],
            "fileSize": file_info["fileSize"],
        },
    ).status_code == 200

    # Send translated voice note
    voice_res = client.post(
        "/api/messages/voice-translated",
        data={
            "conversationId": WELCOME_LOUNGE_ID,
            "targetLanguage": "es",
            "voiceSeconds": "3",
        },
        files={"audio": ("voice.wav", _make_wav_bytes(), "audio/wav")},
    )
    assert voice_res.status_code == 200

    # Update profile + avatar
    av_res = client.post(
        "/api/avatars",
        files={"file": ("me.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
    )
    assert av_res.status_code == 200
    av_path = av_res.json()["avatarPath"]
    assert client.post(
        "/api/profile",
        json={"displayName": "Aarav K", "about": "In Python!", "avatarUrl": av_path},
    ).status_code == 200

    # Reject someone else's avatar path
    bad_prof = client.post(
        "/api/profile",
        json={"displayName": "Aarav K", "about": "In Python!", "avatarUrl": "other-id/me.png"},
    )
    assert bad_prof.status_code == 400

    # Direct chat and group chat creation + preferences
    demo_target = next(m["id"] for m in data["communityMembers"] if m["id"] != user_a_id)
    direct_res = client.post("/api/conversations/direct", json={"targetUserId": demo_target})
    assert direct_res.status_code == 200
    direct_id = direct_res.json()["conversationId"]

    assert client.post(
        f"/api/conversations/{direct_id}/preference",
        json={"field": "pinned", "value": True},
    ).status_code == 200

    group_res = client.post(
        "/api/conversations/group",
        json={"name": "Python Devs", "memberIds": [demo_target]},
    )
    assert group_res.status_code == 200
    group_id = group_res.json()["conversationId"]
    assert group_id != direct_id

    # Sign out & sign back in + password reset
    client.post("/api/auth/signout")
    assert client.get("/api/messaging").status_code == 401

    forgot = client.post("/api/auth/forgot-password", json={"email": "aarav@example.com"}).json()
    token = forgot["resetUrl"].split("token=")[1]
    assert client.post(
        "/api/auth/reset-password",
        json={"token": token, "password": "newpassword123"},
    ).status_code == 200

    client.post("/api/auth/signout")
    assert client.post(
        "/api/auth/signin",
        json={"email": "aarav@example.com", "password": "newpassword123"},
    ).status_code == 200
