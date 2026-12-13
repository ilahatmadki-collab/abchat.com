"""Human-like AI reply generator that reads incoming messages and crafts thoughtful responses."""

from __future__ import annotations

import asyncio
import re
from typing import Sequence

from app import config
from app.models import LANGUAGE_MAP
from app.translation import translate_text


def _contains_non_ascii_script(text: str) -> bool:
    return any(ord(ch) > 127 and ch.isalpha() for ch in text)


def _detect_human_context(english_text: str, sender_name: str) -> list[dict[str, str]]:
    """Reason like a human reader about intent, emotion, and details to craft 3 natural replies."""
    raw = english_text.strip()
    low = raw.lower()
    first_name = sender_name.split()[0] if sender_name else "friend"

    # Extract personal details if shared (name, city/country, role)
    city_match = re.search(r"\b(?:live in|from|in)\s+([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?)", raw)
    role_match = re.search(r"\b(?:i am|i'm)\s+(?:a|an)\s+([a-zA-Z\s]{3,28})", low)

    suggestions: list[dict[str, str]] = []

    if re.search(r"\b(hi|hello|hey|namaste|good morning|good afternoon|good evening)\b", low):
        suggestions = [
            {
                "label": "Warm",
                "thought": f"Greeting {first_name} back warmly and opening conversation",
                "reply": f"Hey {first_name}! Good to hear from you 😊 How is your day going?",
            },
            {
                "label": "Casual",
                "thought": "Friendly short check-in",
                "reply": "Hey! All good here, what's up?",
            },
            {
                "label": "Thoughtful",
                "thought": "Welcoming and attentive",
                "reply": f"Hi {first_name}! Hope everything is going well on your side. Anything interesting happening today?",
            },
        ]
    elif re.search(r"\b(how are you|how r u|how's it going|how are things|kaise ho|kya haal)\b", low):
        suggestions = [
            {
                "label": "Warm",
                "thought": "Answering positively and asking back",
                "reply": f"I'm doing really well, thanks for asking {first_name}! How about you?",
            },
            {
                "label": "Casual",
                "thought": "Natural everyday reply",
                "reply": "Pretty good! Just catching up on things here. How's your day?",
            },
            {
                "label": "Friendly",
                "thought": "Engaging human follow-up",
                "reply": "Doing great! Been a productive day so far. What are you up to?",
            },
        ]
    elif city_match or role_match or "my name is" in low:
        place = city_match.group(1).strip(".,!?") if city_match else None
        role = role_match.group(1).strip(".,!?") if role_match else None
        if place and role:
            detail_reply = f"Nice to meet you, {first_name}! Being a {role} in {place} sounds awesome. How do you like it there?"
        elif place:
            detail_reply = f"Oh nice, {place}! I've heard great things about it. How's everything going there?"
        elif role:
            detail_reply = f"That's really cool that you're a {role}! How long have you been doing that?"
        else:
            detail_reply = f"Nice to know more about you, {first_name}! Tell me more about what you're up to."
        suggestions = [
            {
                "label": "Interested",
                "thought": "Acknowledging the personal details they just shared",
                "reply": detail_reply,
            },
            {
                "label": "Warm",
                "thought": "Friendly human reaction",
                "reply": f"Thanks for sharing that, {first_name}! Really glad to connect with you here 😊",
            },
            {
                "label": "Curious",
                "thought": "Continuing the conversation naturally",
                "reply": "That's great to hear! What made you get started with that?",
            },
        ]
    elif re.search(r"\b(thank|thanks|thx|shukriya|dhanyavad)\b", low):
        suggestions = [
            {
                "label": "Warm",
                "thought": "Accepting thanks naturally",
                "reply": f"You're very welcome, {first_name}! Happy to help anytime 😊",
            },
            {
                "label": "Casual",
                "thought": "Quick friendly response",
                "reply": "No problem at all! Anytime 🙌",
            },
            {
                "label": "Helpful",
                "thought": "Keeping the door open",
                "reply": "Glad it helped! Let me know if you need anything else.",
            },
        ]
    elif re.search(r"\b(sad|tired|stress|worried|problem|issue|error|not working|help|upset|hard)\b", low):
        suggestions = [
            {
                "label": "Empathetic",
                "thought": "Showing care and offering support like a close friend",
                "reply": f"Oh no, sorry you're dealing with that {first_name}. Want to tell me what happened? Maybe we can figure it out together.",
            },
            {
                "label": "Supportive",
                "thought": "Calm reassurance",
                "reply": "Take a breather — things will sort out. I'm here if you want to talk it through.",
            },
            {
                "label": "Practical",
                "thought": "Offering concrete help",
                "reply": "Let me know the details and I'll see how I can help!",
            },
        ]
    elif re.search(r"\b(meet|call|tomorrow|today|tonight|time|when|where|schedule|plan)\b", low) or "?" in raw:
        short_topic = raw[:60].rstrip("?")
        suggestions = [
            {
                "label": "Thoughtful",
                "thought": f"Responding directly to their question about '{short_topic}'",
                "reply": f"Good question, {first_name}! Let me think — what time or option works best on your end?",
            },
            {
                "label": "Direct",
                "thought": "Clear and cooperative human answer",
                "reply": "Sounds good to me! Just let me know when you're free and we'll coordinate.",
            },
            {
                "label": "Friendly",
                "thought": "Conversational follow-up",
                "reply": "Sure, I'm flexible! Tell me what you have in mind.",
            },
        ]
    else:
        snippet = raw[:70].rstrip(".!?")
        suggestions = [
            {
                "label": "Natural",
                "thought": f"Responding thoughtfully to: '{snippet}'",
                "reply": f"Makes total sense, {first_name}! Thanks for letting me know — how's everything going with that?",
            },
            {
                "label": "Warm",
                "thought": "Engaging warmly like a human chat",
                "reply": "Got it! That sounds really interesting — tell me a bit more 😊",
            },
            {
                "label": "Quick",
                "thought": "Short acknowledging reply",
                "reply": "Gotcha, sounds good! 👍",
            },
        ]

    return suggestions


async def _llm_human_replies(
    recent_messages: Sequence[dict[str, str]],
    incoming_text: str,
    sender_name: str,
    responder_name: str,
    language_name: str | None,
) -> list[dict[str, str]] | None:
    """Use OpenAI or Gemini if API key is configured for deep human-style reasoning."""
    history_lines = "\n".join(f"{m['sender']}: {m['content']}" for m in recent_messages[-8:])
    lang_instruction = (
        f"Write the replies in {language_name}."
        if language_name and language_name != "Original"
        else "Reply in the same language as the incoming message."
    )
    prompt = (
        f"You are helping {responder_name} reply in a real WhatsApp chat.\n"
        f"Recent conversation:\n{history_lines}\n\n"
        f"Latest message from {sender_name}: {incoming_text}\n\n"
        "Think like a real, empathetic, attentive human being reading this message. "
        "Give 3 distinct natural human replies (Warm, Direct, Thoughtful). "
        f"{lang_instruction} "
        "Keep each reply concise (1-2 sentences, natural tone, no robotic AI phrases). "
        "Format strictly as 3 lines:\n"
        "Warm | <short thought> | <reply>\n"
        "Direct | <short thought> | <reply>\n"
        "Thoughtful | <short thought> | <reply>"
    )

    raw_output = ""
    if config.OPENAI_API_KEY:
        try:
            from openai import AsyncOpenAI

            client = AsyncOpenAI(api_key=config.OPENAI_API_KEY)
            resp = await client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.7,
            )
            raw_output = (resp.choices[0].message.content or "").strip()
        except Exception:
            raw_output = ""
    elif config.GEMINI_API_KEY:
        try:
            from google import genai

            def _call() -> str:
                client = genai.Client(api_key=config.GEMINI_API_KEY)
                return (client.models.generate_content(model="gemini-2.0-flash", contents=prompt).text or "").strip()

            raw_output = await asyncio.to_thread(_call)
        except Exception:
            raw_output = ""

    if not raw_output:
        return None

    parsed: list[dict[str, str]] = []
    for line in raw_output.splitlines():
        parts = [p.strip() for p in line.split("|")]
        if len(parts) >= 3 and parts[2]:
            parsed.append({"label": parts[0] or "Reply", "thought": parts[1], "reply": parts[2]})
    return parsed[:3] if parsed else None


async def generate_reply_suggestions(
    recent_messages: Sequence[dict[str, str]],
    incoming_text: str,
    sender_name: str,
    responder_name: str,
    target_language: str = "original",
) -> list[dict[str, str]]:
    """Read an incoming message and produce 3 human-thinking-based reply suggestions."""
    cleaned = incoming_text.strip()
    if not cleaned:
        return [
            {
                "label": "Friendly",
                "thought": "Responding to a media/voice attachment",
                "reply": f"Thanks for sharing that, {sender_name.split()[0] if sender_name else 'friend'}!",
            }
        ]

    language_name = LANGUAGE_MAP.get(target_language) if target_language != "original" else None
    llm_res = await _llm_human_replies(
        recent_messages, cleaned, sender_name, responder_name, language_name
    )
    if llm_res:
        return llm_res

    # Understand non-English messages by translating to English first
    english_understanding = cleaned
    if _contains_non_ascii_script(cleaned):
        try:
            english_understanding = await translate_text(cleaned, "English")
        except Exception:
            english_understanding = cleaned

    suggestions = _detect_human_context(english_understanding, sender_name)

    # Translate crafted replies into requested target language (if set)
    if language_name and target_language != "en":
        for item in suggestions:
            try:
                item["reply"] = await translate_text(item["reply"], language_name)
            except Exception:
                pass
    return suggestions


async def generate_human_reply(
    recent_messages: Sequence[dict[str, str]],
    incoming_text: str,
    sender_name: str,
    responder_name: str,
    target_language: str = "original",
) -> dict[str, str]:
    """Generate a single natural human-like reply to an incoming message."""
    suggestions = await generate_reply_suggestions(
        recent_messages=recent_messages,
        incoming_text=incoming_text,
        sender_name=sender_name,
        responder_name=responder_name,
        target_language=target_language,
    )
    return suggestions[0]
