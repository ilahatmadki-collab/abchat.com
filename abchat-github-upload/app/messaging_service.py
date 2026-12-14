"""Core messaging service operations converted from src/lib/messaging.functions.ts."""

from __future__ import annotations

import uuid
from pathlib import Path
from fastapi import HTTPException

from app import ai_reply, config
from app.database import db_session
from app.models import (
    SPEECH_LANGUAGE_CODES,
    AiSuggestInput,
    Conversation,
    ConversationMember,
    CreateGroupInput,
    Message,
    MessagingData,
    NewMessageInput,
    PreferenceInput,
    Profile,
    ReplyPreview,
    UpdateProfileInput,
    is_profile_avatar_path,
    prepare_message_content,
    prepare_voice_translation,
    utc_now_iso,
)
from app.translation import (
    get_language_name,
    synthesize_speech,
    transcribe_audio_bytes,
    translate_text,
)


def _avatar_api_url(avatar_path: str | None) -> str | None:
    if not avatar_path:
        return None
    if avatar_path.startswith("http") or avatar_path.startswith("/"):
        return avatar_path
    return f"/api/files/avatars/{avatar_path}"


def _attachment_api_url(file_path: str | None) -> str | None:
    if not file_path:
        return None
    if file_path.startswith("http") or file_path.startswith("/"):
        return file_path
    return f"/api/files/attachments/{file_path}"


def _to_profile(row) -> Profile:
    return Profile(
        id=row["id"],
        username=row["username"] if "username" in row.keys() and row["username"] else "",
        displayName=row["display_name"],
        avatarUrl=_avatar_api_url(row["avatar_url"]),
        about=row["about"],
    )


def search_users_by_username(current_user_id: str, query: str) -> list[Profile]:
    """Search community profiles by @username or display name only when a query is entered."""
    cleaned = query.strip().lower().lstrip("@")
    if not cleaned:
        return []
    like_q = f"%{cleaned}%"
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT * FROM profiles
            WHERE id != ?
              AND (lower(coalesce(username, '')) LIKE ? OR lower(display_name) LIKE ?)
            ORDER BY
              CASE
                WHEN lower(coalesce(username, '')) = ? THEN 0
                WHEN lower(coalesce(username, '')) LIKE ? THEN 1
                ELSE 2
              END,
              display_name COLLATE NOCASE
            LIMIT 25
            """,
            (current_user_id, like_q, like_q, cleaned, f"{cleaned}%"),
        ).fetchall()
    return [_to_profile(r) for r in rows]


def get_messaging_data(user_id: str) -> MessagingData:
    """Fetch current user's profile, community members, and authorized conversations."""
    with db_session() as conn:
        profile_row = conn.execute("SELECT * FROM profiles WHERE id = ?", (user_id,)).fetchone()
        if not profile_row:
            raise HTTPException(status_code=404, detail="Profile not found")

        memberships = conn.execute(
            "SELECT * FROM conversation_members WHERE user_id = ?",
            (user_id,),
        ).fetchall()
        community_rows = conn.execute(
            "SELECT * FROM profiles ORDER BY display_name COLLATE NOCASE LIMIT 200",
        ).fetchall()

        profiles = [_to_profile(row) for row in community_rows]
        profile_map = {p.id: p for p in profiles}
        current_user = profile_map.get(user_id) or _to_profile(profile_row)

        conversation_ids = [row["conversation_id"] for row in memberships]
        if not conversation_ids:
            return MessagingData(
                currentUser=current_user,
                conversations=[],
                communityMembers=[],
            )

        placeholders = ",".join("?" for _ in conversation_ids)
        conv_rows = conn.execute(
            f"SELECT * FROM conversations WHERE id IN ({placeholders})",
            conversation_ids,
        ).fetchall()
        all_member_rows = conn.execute(
            f"SELECT * FROM conversation_members WHERE conversation_id IN ({placeholders})",
            conversation_ids,
        ).fetchall()
        msg_rows = conn.execute(
            f"SELECT * FROM messages WHERE conversation_id IN ({placeholders}) ORDER BY created_at ASC LIMIT 1000",
            conversation_ids,
        ).fetchall()
        star_rows = conn.execute(
            "SELECT message_id FROM starred_messages WHERE user_id = ?",
            (user_id,),
        ).fetchall()

    starred_ids = {row["message_id"] for row in star_rows}
    msg_row_map = {row["id"]: row for row in msg_rows}
    messages_by_conv: dict[str, list[Message]] = {}

    for row in msg_rows:
        sender = profile_map.get(row["sender_id"]) if row["sender_id"] else None
        replied = msg_row_map.get(row["reply_to_id"]) if row["reply_to_id"] else None
        replied_sender = (
            profile_map.get(replied["sender_id"]) if replied and replied["sender_id"] else None
        )
        reply_preview = (
            ReplyPreview(
                id=replied["id"],
                senderName=replied_sender.displayName if replied_sender else "Former member",
                content=replied["content"] or replied["file_name"] or "Voice message",
            )
            if replied
            else None
        )
        msg = Message(
            id=row["id"],
            conversationId=row["conversation_id"],
            senderId=row["sender_id"],
            senderName="System" if row["kind"] == "system" else (sender.displayName if sender else "Former member"),
            senderAvatarUrl=sender.avatarUrl if sender else None,
            content=row["content"],
            kind=row["kind"],
            createdAt=row["created_at"],
            replyToId=row["reply_to_id"],
            replyPreview=reply_preview,
            fileUrl=_attachment_api_url(row["file_url"]),
            originalFileUrl=_attachment_api_url(row["original_file_url"]) if "original_file_url" in row.keys() else None,
            fileName=row["file_name"],
            fileSize=row["file_size"],
            voiceSeconds=row["voice_seconds"],
            deletedAt=row["deleted_at"],
            starred=row["id"] in starred_ids,
        )
        messages_by_conv.setdefault(row["conversation_id"], []).append(msg)

    own_membership_map = {row["conversation_id"]: row for row in memberships}
    members_by_conv: dict[str, list[ConversationMember]] = {}
    for row in all_member_rows:
        prof = profile_map.get(row["user_id"]) or Profile(
            id=row["user_id"],
            displayName="Former member",
            avatarUrl=None,
            about="",
        )
        members_by_conv.setdefault(row["conversation_id"], []).append(
            ConversationMember(profile=prof, joinedAt=row["joined_at"]),
        )

    conversations: list[Conversation] = []
    for conv in conv_rows:
        own = own_membership_map.get(conv["id"])
        conversations.append(
            Conversation(
                id=conv["id"],
                name=conv["name"],
                isGroup=bool(conv["is_group"]),
                avatarUrl=_avatar_api_url(conv["avatar_url"]),
                createdBy=conv["created_by"],
                updatedAt=conv["updated_at"],
                members=members_by_conv.get(conv["id"], []),
                messages=messages_by_conv.get(conv["id"], []),
                pinned=bool(own["pinned"]) if own else False,
                favorite=bool(own["favorite"]) if own else False,
                archived=bool(own["archived"]) if own else False,
                muted=bool(own["muted"]) if own else False,
                aiAutoReply=bool(own["ai_auto_reply"]) if own and "ai_auto_reply" in own.keys() else False,
                lastReadAt=own["last_read_at"] if own else utc_now_iso(),
            )
        )

    known_member_ids = {row["user_id"] for row in all_member_rows}
    known_profiles = [p for p in profiles if p.id in known_member_ids]

    return MessagingData(
        currentUser=current_user,
        conversations=conversations,
        communityMembers=known_profiles,
    )


def _assert_membership(conn, conversation_id: str, user_id: str) -> None:
    row = conn.execute(
        "SELECT 1 FROM conversation_members WHERE conversation_id = ? AND user_id = ?",
        (conversation_id, user_id),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=403, detail="This conversation is not available")


async def send_message(user_id: str, data: NewMessageInput) -> dict[str, str | bool]:
    conv_id = str(data.conversationId)
    if data.kind == "text" and not data.content:
        raise HTTPException(status_code=400, detail="Write a message first")
    if data.kind == "file" and (not data.fileUrl or not data.fileName):
        raise HTTPException(status_code=400, detail="Choose a file to attach")
    if data.kind == "voice" and not data.voiceSeconds:
        raise HTTPException(status_code=400, detail="Record a voice note first")

    with db_session() as conn:
        _assert_membership(conn, conv_id, user_id)

    content = data.content
    if data.kind == "text" and data.targetLanguage != "original":
        try:
            content = await prepare_message_content(data.content, data.targetLanguage, translate_text)
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail="Translation is unavailable right now. Your message was not sent; try again or choose Original.",
            ) from exc

    now = utc_now_iso()
    msg_id = str(uuid.uuid4())
    reply_id = str(data.replyToId) if data.replyToId else None

    with db_session() as conn:
        _assert_membership(conn, conv_id, user_id)
        conn.execute(
            """
            INSERT INTO messages (
                id, conversation_id, sender_id, reply_to_id, content, kind,
                file_url, file_name, file_size, voice_seconds, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                msg_id,
                conv_id,
                user_id,
                reply_id,
                content,
                data.kind,
                data.fileUrl,
                data.fileName,
                data.fileSize,
                data.voiceSeconds,
                now,
            ),
        )
        conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conv_id))
    return {"ok": True, "id": msg_id}


async def send_translated_voice_message(
    user_id: str,
    conversation_id: str,
    target_language: str,
    voice_seconds: int,
    audio_bytes: bytes,
    audio_filename: str,
    reply_to_id: str | None = None,
    client_transcript: str | None = None,
    source_language: str = "auto",
    client_translated_text: str | None = None,
) -> dict[str, str | bool]:
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="We couldn't hear any speech. Please record again.")
    if len(audio_bytes) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="Voice notes must be smaller than 10 MB")
    if target_language == "original":
        raise HTTPException(status_code=400, detail="Choose a target language for voice translation")

    with db_session() as conn:
        _assert_membership(conn, conversation_id, user_id)

    if source_language != "auto" and source_language in SPEECH_LANGUAGE_CODES:
        preferred = (SPEECH_LANGUAGE_CODES[source_language], "en-IN", "en-US", "hi-IN")
    elif target_language == "en":
        preferred = ("hi-IN", "en-IN", "en-US")
    else:
        preferred = ("en-IN", "en-US", "hi-IN")

    transcript = ""
    if not client_translated_text or not client_translated_text.strip():
        transcript = (await transcribe_audio_bytes(audio_bytes, audio_filename, preferred)).strip()
        if not transcript and client_transcript:
            transcript = client_transcript.strip()
        if not transcript:
            raise HTTPException(status_code=400, detail="We couldn't hear any speech. Please record again.")

    if client_translated_text and client_translated_text.strip():
        translated = client_translated_text.strip()
    else:
        try:
            translated = await prepare_voice_translation(transcript, target_language, translate_text)  # type: ignore[arg-type]
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail="Voice translation is unavailable right now. Your voice note was not sent.",
            ) from exc

    # Save both the user's real recorded voice and the translated spoken audio.
    orig_ext = Path(audio_filename).suffix.lstrip(".").lower() or "webm"
    if orig_ext not in {"webm", "ogg", "wav", "mp3", "m4a", "mp4"}:
        orig_ext = "webm"

    spoken_bytes, tts_ext = await synthesize_speech(
        translated,
        target_language,
        reference_audio_bytes=audio_bytes,
        reference_filename=audio_filename,
    )
    if not spoken_bytes or len(spoken_bytes) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=500,
            detail="The translated voice note could not be created. Please try a shorter recording.",
        )

    rel_dir = config.ATTACHMENTS_DIR / conversation_id / user_id
    rel_dir.mkdir(parents=True, exist_ok=True)
    base_id = uuid.uuid4()
    orig_filename = f"{base_id}-original.{orig_ext}"
    tts_filename = f"{base_id}-voice-{target_language}.{tts_ext}"
    (rel_dir / orig_filename).write_bytes(audio_bytes)
    (rel_dir / tts_filename).write_bytes(spoken_bytes)
    orig_storage_path = f"{conversation_id}/{user_id}/{orig_filename}"
    tts_storage_path = f"{conversation_id}/{user_id}/{tts_filename}"

    now = utc_now_iso()
    msg_id = str(uuid.uuid4())
    size_kb = max(1, round(len(spoken_bytes) / 1024))

    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO messages (
                id, conversation_id, sender_id, reply_to_id, content, kind,
                file_url, original_file_url, file_name, file_size, voice_seconds, created_at
            ) VALUES (?, ?, ?, ?, ?, 'voice', ?, ?, ?, ?, ?, ?)
            """,
            (
                msg_id,
                conversation_id,
                user_id,
                reply_to_id,
                translated,
                tts_storage_path,
                orig_storage_path,
                f"Translated voice note ({get_language_name(target_language)})",
                f"{size_kb} KB",
                max(1, min(3600, voice_seconds)),
                now,
            ),
        )
        conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))
    return {"ok": True, "id": msg_id}


def start_direct_conversation(
    user_id: str,
    target_user_id: str | None = None,
    username: str | None = None,
) -> str:
    with db_session() as conn:
        if not target_user_id and username:
            cleaned = username.strip().lower().lstrip("@")
            row = conn.execute(
                "SELECT id FROM profiles WHERE lower(coalesce(username, '')) = ?",
                (cleaned,),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail=f"No user found with username @{cleaned}")
            target_user_id = str(row["id"])

        if not target_user_id:
            raise HTTPException(status_code=400, detail="Choose a member or enter a username")
        if target_user_id == user_id:
            raise HTTPException(status_code=400, detail="You cannot start a chat with yourself")

        target = conn.execute("SELECT 1 FROM profiles WHERE id = ?", (target_user_id,)).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="Member not found")

        now = utc_now_iso()
        pair_key = f"{min(user_id, target_user_id)}:{max(user_id, target_user_id)}"

        existing = conn.execute(
            "SELECT id FROM conversations WHERE direct_key = ?",
            (pair_key,),
        ).fetchone()
        if existing:
            conv_id = str(existing["id"])
        else:
            conv_id = str(uuid.uuid4())
            conn.execute(
                """
                INSERT INTO conversations (id, is_group, created_by, direct_key, created_at, updated_at)
                VALUES (?, 0, ?, ?, ?, ?)
                """,
                (conv_id, user_id, pair_key, now, now),
            )

        for uid in (user_id, target_user_id):
            conn.execute(
                """
                INSERT OR IGNORE INTO conversation_members (id, conversation_id, user_id, joined_at, last_read_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (str(uuid.uuid4()), conv_id, uid, now, now),
            )
    return conv_id


def create_group_conversation(user_id: str, data: CreateGroupInput) -> str:
    now = utc_now_iso()
    conv_id = str(uuid.uuid4())
    member_ids = [str(m) for m in data.memberIds if str(m) != user_id]

    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO conversations (id, name, is_group, created_by, created_at, updated_at)
            VALUES (?, ?, 1, ?, ?, ?)
            """,
            (conv_id, data.name, user_id, now, now),
        )
        conn.execute(
            """
            INSERT INTO conversation_members (id, conversation_id, user_id, joined_at, last_read_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (str(uuid.uuid4()), conv_id, user_id, now, now),
        )
        for member_id in member_ids:
            exists = conn.execute("SELECT 1 FROM profiles WHERE id = ?", (member_id,)).fetchone()
            if exists:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO conversation_members (id, conversation_id, user_id, joined_at, last_read_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (str(uuid.uuid4()), conv_id, member_id, now, now),
                )
    return conv_id


def update_conversation_preference(user_id: str, conversation_id: str, data: PreferenceInput) -> None:
    col = data.field  # Safe: validated Literal["pinned", "favorite", "archived", "muted"]
    with db_session() as conn:
        _assert_membership(conn, conversation_id, user_id)
        conn.execute(
            f"UPDATE conversation_members SET {col} = ? WHERE conversation_id = ? AND user_id = ?",
            (1 if data.value else 0, conversation_id, user_id),
        )


def mark_conversation_read(user_id: str, conversation_id: str) -> None:
    now = utc_now_iso()
    with db_session() as conn:
        _assert_membership(conn, conversation_id, user_id)
        conn.execute(
            "UPDATE conversation_members SET last_read_at = ? WHERE conversation_id = ? AND user_id = ?",
            (now, conversation_id, user_id),
        )


def toggle_message_star(user_id: str, message_id: str, currently_starred: bool) -> None:
    with db_session() as conn:
        msg = conn.execute("SELECT conversation_id FROM messages WHERE id = ?", (message_id,)).fetchone()
        if not msg:
            raise HTTPException(status_code=404, detail="Message not found")
        _assert_membership(conn, msg["conversation_id"], user_id)
        if currently_starred:
            conn.execute(
                "DELETE FROM starred_messages WHERE message_id = ? AND user_id = ?",
                (message_id, user_id),
            )
        else:
            conn.execute(
                "INSERT OR IGNORE INTO starred_messages (user_id, message_id, created_at) VALUES (?, ?, ?)",
                (user_id, message_id, utc_now_iso()),
            )


def delete_message(user_id: str, message_id: str) -> None:
    now = utc_now_iso()
    with db_session() as conn:
        msg = conn.execute("SELECT sender_id FROM messages WHERE id = ?", (message_id,)).fetchone()
        if not msg:
            raise HTTPException(status_code=404, detail="Message not found")
        if msg["sender_id"] != user_id:
            raise HTTPException(status_code=403, detail="You can only delete your own messages")
        conn.execute(
            "UPDATE messages SET deleted_at = ?, content = '', file_url = NULL, original_file_url = NULL WHERE id = ? AND sender_id = ?",
            (now, message_id, user_id),
        )


def delete_conversation(user_id: str, conversation_id: str) -> None:
    """Remove a contact chat or group from the user's conversation list (and clean up if empty)."""
    with db_session() as conn:
        _assert_membership(conn, conversation_id, user_id)
        conn.execute(
            "DELETE FROM starred_messages WHERE user_id = ? AND message_id IN (SELECT id FROM messages WHERE conversation_id = ?)",
            (user_id, conversation_id),
        )
        conn.execute(
            "DELETE FROM conversation_members WHERE conversation_id = ? AND user_id = ?",
            (conversation_id, user_id),
        )
        remaining = conn.execute(
            "SELECT COUNT(*) AS cnt FROM conversation_members WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()
        if remaining and remaining["cnt"] == 0:
            conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))


def update_profile(user_id: str, data: UpdateProfileInput) -> None:
    if data.avatarUrl is not None and not is_profile_avatar_path(user_id, data.avatarUrl):
        raise HTTPException(status_code=400, detail="Choose a photo from your own profile uploads")
    with db_session() as conn:
        if data.username:
            taken = conn.execute(
                "SELECT 1 FROM profiles WHERE username = ? AND id != ?",
                (data.username, user_id),
            ).fetchone()
            if taken:
                raise HTTPException(status_code=400, detail="That username is already taken")

        fields = ["display_name = ?", "about = ?"]
        params: list[str] = [data.displayName, data.about]
        if data.username:
            fields.append("username = ?")
            params.append(data.username)
        if data.avatarUrl is not None:
            fields.append("avatar_url = ?")
            params.append(data.avatarUrl)
        params.append(user_id)
        conn.execute(f"UPDATE profiles SET {', '.join(fields)} WHERE id = ?", params)


def _load_recent_context(conn, conversation_id: str, limit: int = 10) -> list[dict[str, str]]:
    rows = conn.execute(
        """
        SELECT m.id, m.sender_id, m.content, m.kind, p.display_name
        FROM messages m
        LEFT JOIN profiles p ON p.id = m.sender_id
        WHERE m.conversation_id = ? AND m.deleted_at IS NULL AND m.kind != 'system'
        ORDER BY m.created_at DESC
        LIMIT ?
        """,
        (conversation_id, limit),
    ).fetchall()
    return [
        {
            "id": str(r["id"]),
            "senderId": str(r["sender_id"]) if r["sender_id"] else "",
            "sender": str(r["display_name"] or "Member"),
            "content": str(r["content"] or ""),
        }
        for r in reversed(rows)
    ]


async def suggest_human_replies(user_id: str, data: AiSuggestInput) -> list[dict[str, str]]:
    """Read an incoming message in conversationId and draft 3 human-style replies."""
    conv_id = str(data.conversationId)
    with db_session() as conn:
        _assert_membership(conn, conv_id, user_id)
        me = conn.execute("SELECT display_name FROM profiles WHERE id = ?", (user_id,)).fetchone()
        responder_name = str(me["display_name"]) if me else "Me"
        recent = _load_recent_context(conn, conv_id, limit=12)

        target_msg = None
        if data.messageId:
            msg_row = conn.execute(
                """
                SELECT m.id, m.sender_id, m.content, p.display_name
                FROM messages m
                LEFT JOIN profiles p ON p.id = m.sender_id
                WHERE m.id = ? AND m.conversation_id = ? AND m.deleted_at IS NULL
                """,
                (str(data.messageId), conv_id),
            ).fetchone()
            if msg_row:
                target_msg = {
                    "id": str(msg_row["id"]),
                    "senderId": str(msg_row["sender_id"] or ""),
                    "sender": str(msg_row["display_name"] or "Member"),
                    "content": str(msg_row["content"] or ""),
                }

        if not target_msg:
            incoming = [m for m in recent if m["senderId"] and m["senderId"] != user_id and m["content"]]
            target_msg = incoming[-1] if incoming else (recent[-1] if recent else None)

    if not target_msg:
        return [
            {
                "label": "Friendly",
                "thought": "Starting a friendly conversation",
                "reply": "Hey! How's your day going? 😊",
            }
        ]

    return await ai_reply.generate_reply_suggestions(
        recent_messages=recent,
        incoming_text=target_msg["content"],
        sender_name=target_msg["sender"],
        responder_name=responder_name,
        target_language=data.targetLanguage,
    )
