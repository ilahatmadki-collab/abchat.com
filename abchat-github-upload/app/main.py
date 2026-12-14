"""FastAPI application entrypoint for abchat-python."""

from __future__ import annotations

import re
import socket
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response as FastAPIResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import auth, config, messaging_service
from app.database import db_session, init_db
from app.models import (
    MESSAGE_LANGUAGES,
    AiSuggestInput,
    CreateGroupInput,
    ForgotPasswordInput,
    NewMessageInput,
    PreferenceInput,
    ResetPasswordInput,
    SignInInput,
    SignUpInput,
    StarInput,
    StartDirectInput,
    UpdateProfileInput,
)
from app.realtime import realtime_manager

_SAFE_NAME_RE = re.compile(r"[^a-zA-Z0-9._-]")
_VALID_FILENAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="abchat", version="1.0.0", lifespan=lifespan)

BASE_DIR = Path(__file__).resolve().parent.parent
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def _format_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{round(num_bytes / 1024)} KB"
    return f"{num_bytes / (1024 * 1024):.1f} MB"


# ---------------------------------------------------------------------------
# HTML Page Routes
# ---------------------------------------------------------------------------


@app.get("/", response_class=HTMLResponse)
async def home_redirect(request: Request):
    user_id = auth.get_optional_user_id(request)
    return RedirectResponse(url="/chat" if user_id else "/auth", status_code=302)


@app.get("/auth", response_class=HTMLResponse)
async def auth_page(request: Request):
    user_id = auth.get_optional_user_id(request)
    if user_id:
        return RedirectResponse(url="/chat", status_code=302)
    return templates.TemplateResponse(request, "auth.html")


@app.get("/reset-password", response_class=HTMLResponse)
async def reset_password_page(request: Request, token: str = ""):
    return templates.TemplateResponse(request, "reset_password.html", {"token": token})


@app.get("/chat", response_class=HTMLResponse)
async def chat_page(request: Request):
    user_id = auth.get_optional_user_id(request)
    if not user_id:
        return RedirectResponse(url="/auth", status_code=302)
    return templates.TemplateResponse(
        request,
        "chat.html",
        {"languages": MESSAGE_LANGUAGES},
    )


@app.get("/favicon.ico")
async def favicon():
    icon_path = BASE_DIR / "static" / "favicon.ico"
    if icon_path.exists():
        return FileResponse(icon_path)
    raise HTTPException(status_code=404)


@app.get("/sw.js")
async def service_worker():
    js = (
        "self.addEventListener('install', () => self.skipWaiting());\n"
        "self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));\n"
        "self.addEventListener('fetch', () => {});\n"
    )
    return FastAPIResponse(content=js, media_type="application/javascript")


@app.get("/api/app-info")
async def api_app_info(request: Request):
    port = request.url.port or 8085
    lan_ip = None
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            lan_ip = s.getsockname()[0]
    except Exception:
        pass
    local_url = str(request.base_url).rstrip("/")
    mobile_url = f"http://{lan_ip}:{port}" if lan_ip else local_url
    return {"localUrl": local_url, "mobileUrl": mobile_url}


# ---------------------------------------------------------------------------
# Auth API Routes
# ---------------------------------------------------------------------------


@app.post("/api/auth/signup")
async def api_signup(payload: SignUpInput, response: Response):
    user_id = auth.register_user(
        payload.displayName,
        payload.email,
        payload.password,
        username=payload.username,
    )
    auth.set_session_cookie(response, user_id)
    await realtime_manager.broadcast_refresh()
    return {"ok": True, "userId": user_id}


@app.post("/api/auth/signin")
async def api_signin(payload: SignInInput, response: Response):
    user_id = auth.authenticate_user(payload.email, payload.password)
    auth.set_session_cookie(response, user_id)
    return {"ok": True, "userId": user_id}


@app.post("/api/auth/signout")
async def api_signout(response: Response):
    auth.clear_session_cookie(response)
    return {"ok": True}


@app.post("/api/auth/forgot-password")
async def api_forgot_password(payload: ForgotPasswordInput, request: Request):
    token = auth.create_password_reset_token(payload.email)
    reset_url = None
    if token:
        base = str(request.base_url).rstrip("/")
        reset_url = f"{base}/reset-password?token={token}"
    return {
        "ok": True,
        "message": "If an account exists for that email, a reset link is ready.",
        "resetUrl": reset_url,
    }


@app.post("/api/auth/reset-password")
async def api_reset_password(payload: ResetPasswordInput, response: Response):
    user_id = auth.reset_password_with_token(payload.token, payload.password)
    auth.set_session_cookie(response, user_id)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Messaging API Routes
# ---------------------------------------------------------------------------


@app.get("/api/languages")
async def api_languages():
    return {"languages": MESSAGE_LANGUAGES}


@app.get("/api/messaging")
async def api_get_messaging(user_id: str = Depends(auth.require_user_id)):
    return messaging_service.get_messaging_data(user_id)


@app.post("/api/messages")
async def api_send_message(
    payload: NewMessageInput,
    user_id: str = Depends(auth.require_user_id),
):
    result = await messaging_service.send_message(user_id, payload)
    await realtime_manager.broadcast_refresh()
    return result


@app.post("/api/messages/voice-translated")
async def api_send_translated_voice(
    conversationId: str = Form(...),
    targetLanguage: str = Form(...),
    sourceLanguage: str = Form(default="auto"),
    voiceSeconds: int = Form(...),
    replyToId: str | None = Form(default=None),
    transcript: str | None = Form(default=None),
    translatedText: str | None = Form(default=None),
    audio: UploadFile = File(...),
    user_id: str = Depends(auth.require_user_id),
):
    audio_bytes = await audio.read()
    result = await messaging_service.send_translated_voice_message(
        user_id=user_id,
        conversation_id=conversationId,
        target_language=targetLanguage,
        voice_seconds=voiceSeconds,
        audio_bytes=audio_bytes,
        audio_filename=audio.filename or "voice.webm",
        reply_to_id=replyToId or None,
        client_transcript=transcript or None,
        source_language=sourceLanguage or "auto",
        client_translated_text=translatedText or None,
    )
    await realtime_manager.broadcast_refresh()
    return result


@app.post("/api/ai/suggest-reply")
async def api_ai_suggest_reply(
    payload: AiSuggestInput,
    user_id: str = Depends(auth.require_user_id),
):
    suggestions = await messaging_service.suggest_human_replies(user_id, payload)
    return {"suggestions": suggestions}


@app.post("/api/attachments")
async def api_upload_attachment(
    conversationId: str = Form(...),
    file: UploadFile = File(...),
    user_id: str = Depends(auth.require_user_id),
):
    with db_session() as conn:
        messaging_service._assert_membership(conn, conversationId, user_id)

    raw = await file.read()
    if len(raw) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="Attachments must be smaller than 10 MB")
    if len(raw) == 0:
        raise HTTPException(status_code=400, detail="File is empty")

    original_name = file.filename or "attachment"
    safe_name = _SAFE_NAME_RE.sub("-", original_name).lstrip(".") or "attachment"
    stored_name = f"{uuid.uuid4()}-{safe_name}"

    target_dir = config.ATTACHMENTS_DIR / conversationId / user_id
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / stored_name).write_bytes(raw)

    rel_path = f"{conversationId}/{user_id}/{stored_name}"
    return {
        "fileUrl": rel_path,
        "fileName": original_name,
        "fileSize": _format_bytes(len(raw)),
    }


@app.get("/api/files/attachments/{conversation_id}/{owner_id}/{filename}")
async def api_get_attachment(
    conversation_id: str,
    owner_id: str,
    filename: str,
    user_id: str = Depends(auth.require_user_id),
):
    if not (_VALID_FILENAME_RE.match(filename) and _VALID_FILENAME_RE.match(owner_id)):
        raise HTTPException(status_code=400, detail="Invalid file path")
    with db_session() as conn:
        messaging_service._assert_membership(conn, conversation_id, user_id)

    file_path = (config.ATTACHMENTS_DIR / conversation_id / owner_id / filename).resolve()
    if not str(file_path).startswith(str(config.ATTACHMENTS_DIR.resolve())) or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Attachment not found")
    if filename.endswith(".webm") and ("-voice" in filename or "-original" in filename):
        return FileResponse(file_path, media_type="audio/webm")
    return FileResponse(file_path)


@app.post("/api/avatars")
async def api_upload_avatar(
    file: UploadFile = File(...),
    user_id: str = Depends(auth.require_user_id),
):
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Choose an image smaller than 2 MB")
    raw = await file.read()
    if len(raw) > config.MAX_AVATAR_BYTES:
        raise HTTPException(status_code=400, detail="Choose an image smaller than 2 MB")

    safe_name = _SAFE_NAME_RE.sub("-", file.filename or "avatar.png").lstrip(".") or "avatar.png"
    stored_name = f"{uuid.uuid4()}-{safe_name}"
    target_dir = config.AVATARS_DIR / user_id
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / stored_name).write_bytes(raw)

    avatar_path = f"{user_id}/{stored_name}"
    return {"avatarPath": avatar_path, "previewUrl": f"/api/files/avatars/{avatar_path}"}


@app.get("/api/files/avatars/{owner_id}/{filename}")
async def api_get_avatar(
    owner_id: str,
    filename: str,
    _user_id: str = Depends(auth.require_user_id),
):
    if not (_VALID_FILENAME_RE.match(filename) and _VALID_FILENAME_RE.match(owner_id)):
        raise HTTPException(status_code=400, detail="Invalid avatar path")
    file_path = (config.AVATARS_DIR / owner_id / filename).resolve()
    if not str(file_path).startswith(str(config.AVATARS_DIR.resolve())) or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Avatar not found")
    return FileResponse(file_path)


@app.get("/api/users/search")
async def api_search_users(
    q: str = "",
    user_id: str = Depends(auth.require_user_id),
):
    return {"users": messaging_service.search_users_by_username(user_id, q)}


@app.post("/api/conversations/direct")
async def api_start_direct(
    payload: StartDirectInput,
    user_id: str = Depends(auth.require_user_id),
):
    conv_id = messaging_service.start_direct_conversation(
        user_id,
        target_user_id=str(payload.targetUserId) if payload.targetUserId else None,
        username=payload.username,
    )
    await realtime_manager.broadcast_refresh()
    return {"conversationId": conv_id}


@app.post("/api/conversations/group")
async def api_create_group(
    payload: CreateGroupInput,
    user_id: str = Depends(auth.require_user_id),
):
    conv_id = messaging_service.create_group_conversation(user_id, payload)
    await realtime_manager.broadcast_refresh()
    return {"conversationId": conv_id}


@app.post("/api/conversations/{conversation_id}/preference")
async def api_update_preference(
    conversation_id: str,
    payload: PreferenceInput,
    user_id: str = Depends(auth.require_user_id),
):
    messaging_service.update_conversation_preference(user_id, conversation_id, payload)
    return {"ok": True}


@app.post("/api/conversations/{conversation_id}/read")
async def api_mark_read(
    conversation_id: str,
    user_id: str = Depends(auth.require_user_id),
):
    messaging_service.mark_conversation_read(user_id, conversation_id)
    return {"ok": True}


@app.delete("/api/conversations/{conversation_id}")
async def api_delete_conversation(
    conversation_id: str,
    user_id: str = Depends(auth.require_user_id),
):
    messaging_service.delete_conversation(user_id, conversation_id)
    return {"ok": True}


@app.post("/api/messages/{message_id}/star")
async def api_toggle_star(
    message_id: str,
    payload: StarInput,
    user_id: str = Depends(auth.require_user_id),
):
    messaging_service.toggle_message_star(user_id, message_id, payload.starred)
    return {"ok": True}


@app.delete("/api/messages/{message_id}")
async def api_delete_message(
    message_id: str,
    user_id: str = Depends(auth.require_user_id),
):
    messaging_service.delete_message(user_id, message_id)
    await realtime_manager.broadcast_refresh()
    return {"ok": True}


@app.post("/api/profile")
async def api_update_profile(
    payload: UpdateProfileInput,
    user_id: str = Depends(auth.require_user_id),
):
    messaging_service.update_profile(user_id, payload)
    await realtime_manager.broadcast_refresh()
    return {"ok": True}


# ---------------------------------------------------------------------------
# WebSocket Realtime Route
# ---------------------------------------------------------------------------


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    token = websocket.cookies.get(config.SESSION_COOKIE_NAME)
    user_id = auth.decode_session_token(token)
    if not user_id:
        await websocket.close(code=1008)
        return
    await realtime_manager.connect(websocket, user_id)
    try:
        while True:
            data = await websocket.receive_json()
            if not isinstance(data, dict):
                continue
            msg_type = str(data.get("type", ""))
            if msg_type not in {"call-offer", "call-answer", "call-ice", "call-reject", "call-end"}:
                continue
            conversation_id = str(data.get("conversationId", ""))
            if not conversation_id:
                continue

            with db_session() as conn:
                is_member = conn.execute(
                    "SELECT 1 FROM conversation_members WHERE conversation_id = ? AND user_id = ?",
                    (conversation_id, user_id),
                ).fetchone()
                if not is_member:
                    continue
                sender_row = conn.execute(
                    "SELECT display_name, avatar_url FROM profiles WHERE id = ?",
                    (user_id,),
                ).fetchone()
                other_rows = conn.execute(
                    "SELECT user_id FROM conversation_members WHERE conversation_id = ? AND user_id != ?",
                    (conversation_id, user_id),
                ).fetchall()

            recipient_ids = {str(r["user_id"]) for r in other_rows}
            avatar_path = sender_row["avatar_url"] if sender_row else None
            relay_payload = {
                **data,
                "fromUserId": user_id,
                "fromName": str(sender_row["display_name"]) if sender_row else "Member",
                "fromAvatarUrl": (
                    avatar_path
                    if not avatar_path or avatar_path.startswith("http") or avatar_path.startswith("/")
                    else f"/api/files/avatars/{avatar_path}"
                ),
            }
            delivered = await realtime_manager.send_to_users(recipient_ids, relay_payload)
            if msg_type == "call-offer":
                await websocket.send_json(
                    {
                        "type": "call-status",
                        "conversationId": conversation_id,
                        "onlineCount": delivered,
                    }
                )
    except WebSocketDisconnect:
        await realtime_manager.disconnect(websocket)
    except Exception:
        await realtime_manager.disconnect(websocket)
