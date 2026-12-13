"""Pydantic schemas, language catalog, and pure messaging helpers for abchat."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Awaitable, Callable, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

MessageKind = Literal["text", "file", "voice", "system"]
ConversationFilter = Literal["all", "unread", "favorites", "groups"]
PreferenceField = Literal["pinned", "favorite", "archived", "muted"]

MessageLanguage = Literal[
    "original",
    "en",
    "hi",
    "mr",
    "gu",
    "bn",
    "ta",
    "te",
    "kn",
    "ml",
    "pa",
    "ur",
    "ar",
    "es",
    "fr",
    "de",
    "pt",
    "zh",
    "ja",
    "ko",
    "ru",
]

MESSAGE_LANGUAGES: list[dict[str, str]] = [
    {"code": "original", "name": "Original"},
    {"code": "en", "name": "English"},
    {"code": "hi", "name": "Hindi"},
    {"code": "mr", "name": "Marathi"},
    {"code": "gu", "name": "Gujarati"},
    {"code": "bn", "name": "Bengali"},
    {"code": "ta", "name": "Tamil"},
    {"code": "te", "name": "Telugu"},
    {"code": "kn", "name": "Kannada"},
    {"code": "ml", "name": "Malayalam"},
    {"code": "pa", "name": "Punjabi"},
    {"code": "ur", "name": "Urdu"},
    {"code": "ar", "name": "Arabic"},
    {"code": "es", "name": "Spanish"},
    {"code": "fr", "name": "French"},
    {"code": "de", "name": "German"},
    {"code": "pt", "name": "Portuguese"},
    {"code": "zh", "name": "Chinese"},
    {"code": "ja", "name": "Japanese"},
    {"code": "ko", "name": "Korean"},
    {"code": "ru", "name": "Russian"},
]

SPEECH_LANGUAGE_CODES: dict[str, str] = {
    "en": "en-US",
    "hi": "hi-IN",
    "mr": "mr-IN",
    "gu": "gu-IN",
    "bn": "bn-IN",
    "ta": "ta-IN",
    "te": "te-IN",
    "kn": "kn-IN",
    "ml": "ml-IN",
    "pa": "pa-IN",
    "ur": "ur-IN",
    "ar": "ar-XA",
    "es": "es-ES",
    "fr": "fr-FR",
    "de": "de-DE",
    "pt": "pt-BR",
    "zh": "zh-CN",
    "ja": "ja-JP",
    "ko": "ko-KR",
    "ru": "ru-RU",
}

LANGUAGE_MAP: dict[str, str] = {item["code"]: item["name"] for item in MESSAGE_LANGUAGES}


class Profile(BaseModel):
    id: str
    username: str = ""
    displayName: str
    avatarUrl: Optional[str] = None
    about: str = "Hey there! I am using abchat"


class ReplyPreview(BaseModel):
    id: str
    senderName: str
    content: str


class Message(BaseModel):
    id: str
    conversationId: str
    senderId: Optional[str] = None
    senderName: str
    senderAvatarUrl: Optional[str] = None
    content: str
    kind: MessageKind
    createdAt: str
    replyToId: Optional[str] = None
    replyPreview: Optional[ReplyPreview] = None
    fileUrl: Optional[str] = None
    originalFileUrl: Optional[str] = None
    fileName: Optional[str] = None
    fileSize: Optional[str] = None
    voiceSeconds: Optional[int] = None
    deletedAt: Optional[str] = None
    starred: bool = False


class ConversationMember(BaseModel):
    profile: Profile
    joinedAt: str


class Conversation(BaseModel):
    id: str
    name: Optional[str] = None
    isGroup: bool
    avatarUrl: Optional[str] = None
    createdBy: Optional[str] = None
    updatedAt: str
    members: list[ConversationMember]
    messages: list[Message]
    pinned: bool = False
    favorite: bool = False
    archived: bool = False
    muted: bool = False
    aiAutoReply: bool = False
    lastReadAt: str


class MessagingData(BaseModel):
    currentUser: Profile
    conversations: list[Conversation]
    communityMembers: list[Profile]


_USERNAME_RE = re.compile(r"^[a-z0-9._]{3,30}$")


def normalize_username_input(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip().lower().lstrip("@")
    if not cleaned:
        return None
    if not _USERNAME_RE.match(cleaned):
        raise ValueError("Username must be 3-30 characters using letters, numbers, '.' or '_'")
    return cleaned


class SignUpInput(BaseModel):
    displayName: str = Field(min_length=1, max_length=50)
    username: Optional[str] = Field(default=None, max_length=31)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("username")
    @classmethod
    def check_username(cls, v: Optional[str]) -> Optional[str]:
        return normalize_username_input(v)

    @field_validator("displayName")
    @classmethod
    def strip_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Enter your display name")
        return cleaned

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@", 1)[-1]:
            raise ValueError("Enter a valid email address")
        return cleaned


class SignInInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return v.strip().lower()


class ForgotPasswordInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class ResetPasswordInput(BaseModel):
    token: str = Field(min_length=10)
    password: str = Field(min_length=8, max_length=128)


class NewMessageInput(BaseModel):
    conversationId: UUID
    content: str = Field(default="", max_length=4000)
    targetLanguage: MessageLanguage = "original"
    kind: Literal["text", "file", "voice"] = "text"
    replyToId: Optional[UUID] = None
    fileUrl: Optional[str] = Field(default=None, max_length=1000)
    fileName: Optional[str] = Field(default=None, max_length=255)
    fileSize: Optional[str] = Field(default=None, max_length=30)
    voiceSeconds: Optional[int] = Field(default=None, ge=1, le=3600)

    @field_validator("content")
    @classmethod
    def trim_content(cls, v: str) -> str:
        return v.strip()


class StartDirectInput(BaseModel):
    targetUserId: Optional[UUID] = None
    username: Optional[str] = Field(default=None, max_length=31)


class CreateGroupInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    memberIds: list[UUID] = Field(default_factory=list, max_length=50)

    @field_validator("name")
    @classmethod
    def strip_group_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Group name is required")
        return cleaned


class PreferenceInput(BaseModel):
    field: PreferenceField
    value: bool


class StarInput(BaseModel):
    starred: bool


class AiSuggestInput(BaseModel):
    conversationId: UUID
    messageId: Optional[UUID] = None
    targetLanguage: MessageLanguage = "original"


class AiAutoReplyInput(BaseModel):
    enabled: bool


class UpdateProfileInput(BaseModel):
    displayName: str = Field(min_length=1, max_length=50)
    username: Optional[str] = Field(default=None, max_length=31)
    about: str = Field(default="", max_length=140)
    avatarUrl: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("username")
    @classmethod
    def check_username(cls, v: Optional[str]) -> Optional[str]:
        return normalize_username_input(v)

    @field_validator("displayName")
    @classmethod
    def strip_display_name(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Enter your display name")
        return cleaned

    @field_validator("about")
    @classmethod
    def strip_about(cls, v: str) -> str:
        return v.strip()


async def prepare_message_content(
    content: str,
    language: MessageLanguage,
    translate: Callable[[str, str], Awaitable[str]],
) -> str:
    """Translate text when a target language other than 'original' is chosen."""
    if language == "original":
        return content
    language_name = LANGUAGE_MAP.get(language)
    if not language_name:
        raise ValueError("Choose a supported message language")
    translated = (await translate(content, language_name)).strip()
    if not translated or len(translated) > 4000:
        raise ValueError("Translation could not be completed. Your original message has been kept.")
    return translated


async def prepare_voice_translation(
    transcript: str,
    language: MessageLanguage,
    translate: Callable[[str, str], Awaitable[str]],
) -> str:
    """Validate transcript and translate it into the target language."""
    if language == "original":
        raise ValueError("Choose a target language for voice translation")
    spoken_text = transcript.strip()
    if not spoken_text:
        raise ValueError("We couldn't hear any speech. Please record again.")
    return await prepare_message_content(spoken_text, language, translate)


_SAFE_AVATAR_FILENAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")


def is_profile_avatar_path(profile_id: str, avatar_path: Optional[str]) -> bool:
    """Validate that an avatar storage path belongs to the given profile ID."""
    if not avatar_path:
        return False
    parts = avatar_path.split("/")
    if len(parts) != 2 or parts[0] != profile_id:
        return False
    return bool(_SAFE_AVATAR_FILENAME_RE.match(parts[1]))


def conversation_name(conversation: Conversation, current_user_id: str) -> str:
    """Return display name for a group or direct conversation."""
    if conversation.isGroup:
        return conversation.name or "Group chat"
    for member in conversation.members:
        if member.profile.id != current_user_id:
            return member.profile.displayName
    return "Your notes"


def latest_message(conversation: Conversation) -> Optional[Message]:
    return conversation.messages[-1] if conversation.messages else None


def _parse_iso(value: str) -> float:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def is_unread(conversation: Conversation, current_user_id: str) -> bool:
    last = latest_message(conversation)
    if not last or last.senderId == current_user_id or last.kind == "system":
        return False
    return _parse_iso(last.createdAt) > _parse_iso(conversation.lastReadAt)


def filter_conversations(
    conversations: list[Conversation],
    conv_filter: ConversationFilter,
    query: str,
    current_user_id: str,
    show_archived: bool = False,
) -> list[Conversation]:
    normalized_query = query.strip().lower()
    result: list[Conversation] = []
    for conv in conversations:
        if conv.archived != show_archived:
            continue
        if conv_filter == "unread" and not is_unread(conv, current_user_id):
            continue
        if conv_filter == "favorites" and not conv.favorite:
            continue
        if conv_filter == "groups" and not conv.isGroup:
            continue
        if normalized_query:
            name_match = normalized_query in conversation_name(conv, current_user_id).lower()
            last = latest_message(conv)
            content_match = bool(last and normalized_query in last.content.lower())
            if not (name_match or content_match):
                continue
        result.append(conv)

    result.sort(
        key=lambda conv: (0 if conv.pinned else 1, -_parse_iso(conv.updatedAt)),
    )
    return result


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
