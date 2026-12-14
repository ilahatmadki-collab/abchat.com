"""Translation, voice transcription, and speech synthesis services.

Priority order:
1. OpenAI / Gemini APIs when API keys are configured in environment variables.
2. Google Translate HTTP endpoints (no API key required) + ffmpeg/SpeechRecognition.
3. Offline phrase dictionary / pyttsx3 / WAV chime fallbacks when offline.
"""

from __future__ import annotations

import asyncio
import io
import math
import re
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import httpx

from app import config
from app.models import LANGUAGE_MAP, MESSAGE_LANGUAGES, SPEECH_LANGUAGE_CODES

NAME_TO_CODE: dict[str, str] = {item["name"]: item["code"] for item in MESSAGE_LANGUAGES}

_GT_LANG_CODES: dict[str, str] = {
    "en": "en",
    "hi": "hi",
    "mr": "mr",
    "gu": "gu",
    "bn": "bn",
    "ta": "ta",
    "te": "te",
    "kn": "kn",
    "ml": "ml",
    "pa": "pa",
    "ur": "ur",
    "ar": "ar",
    "es": "es",
    "fr": "fr",
    "de": "de",
    "pt": "pt",
    "zh": "zh-CN",
    "ja": "ja",
    "ko": "ko",
    "ru": "ru",
}

# Common greeting/chat phrases for instant offline translation fallback
_OFFLINE_PHRASES: dict[str, dict[str, str]] = {
    "hello": {
        "Hindi": "नमस्ते",
        "Spanish": "Hola",
        "French": "Bonjour",
        "German": "Hallo",
        "Russian": "Привет",
        "Arabic": "مرحبا",
        "Portuguese": "Olá",
        "Japanese": "こんにちは",
        "Korean": "안녕하세요",
        "Chinese": "你好",
    },
    "hi": {
        "Hindi": "नमस्ते",
        "Spanish": "Hola",
        "French": "Bonjour",
        "German": "Hallo",
        "Russian": "Привет",
    },
    "how are you?": {
        "Hindi": "आप कैसे हैं?",
        "Spanish": "¿Cómo estás?",
        "French": "Comment ça va ?",
        "German": "Wie geht es dir?",
        "Russian": "Как дела?",
    },
    "good morning": {
        "Hindi": "सुप्रभात",
        "Spanish": "Buenos días",
        "French": "Bonjour",
        "German": "Guten Morgen",
        "Russian": "Доброе утро",
    },
    "thank you": {
        "Hindi": "धन्यवाद",
        "Spanish": "Gracias",
        "French": "Merci",
        "German": "Danke",
        "Russian": "Спасибо",
    },
    "namaste": {
        "English": "Hello",
        "Spanish": "Hola",
        "French": "Bonjour",
        "Russian": "Привет",
    },
}


def _gt_code_from_name_or_code(language: str) -> str:
    code = NAME_TO_CODE.get(language, language)
    return _GT_LANG_CODES.get(code, code)


_TRANSLATION_CACHE: dict[tuple[str, str], str] = {}


def _ipv4_async_client(timeout: float = 10.0) -> httpx.AsyncClient:
    """Force IPv4 on Windows to avoid blackholed IPv6 timeouts; use default transport on Linux/cloud."""
    if sys.platform == "win32":
        return httpx.AsyncClient(
            transport=httpx.AsyncHTTPTransport(local_address="0.0.0.0"),
            timeout=timeout,
        )
    return httpx.AsyncClient(timeout=timeout)


def _guess_mymemory_source(text: str, target_code: str) -> str:
    """Pick a reasonable source language code for MyMemory fallback."""
    if any("\u0900" <= ch <= "\u097f" for ch in text):
        return "hi"
    if any("\u0400" <= ch <= "\u04ff" for ch in text):
        return "ru"
    if any("\u0600" <= ch <= "\u06ff" for ch in text):
        return "ar"
    return "hi" if target_code == "en" else "en"


async def _translate_clients5(text: str, target_code: str) -> str:
    async with _ipv4_async_client(timeout=8.0) as client:
        resp = await client.get(
            "https://clients5.google.com/translate_a/t",
            params={
                "client": "dict-chrome-ex",
                "sl": "auto",
                "tl": target_code,
                "q": text,
            },
            headers={"User-Agent": "Mozilla/5.0"},
        )
        resp.raise_for_status()
        payload = resp.json()
        if isinstance(payload, list) and payload:
            first = payload[0]
            if isinstance(first, list) and first and first[0]:
                return str(first[0])
            if isinstance(first, str) and first:
                return first
        raise RuntimeError("Empty clients5 translation response")


async def _translate_google_gtx(text: str, target_code: str) -> str:
    async with _ipv4_async_client(timeout=8.0) as client:
        resp = await client.get(
            "https://translate.googleapis.com/translate_a/single",
            params={
                "client": "gtx",
                "sl": "auto",
                "tl": target_code,
                "dt": "t",
                "q": text,
            },
            headers={"User-Agent": "Mozilla/5.0"},
        )
        resp.raise_for_status()
        payload = resp.json()
        segments = payload[0] if isinstance(payload, list) and payload else []
        joined = "".join(str(seg[0]) for seg in segments if isinstance(seg, list) and seg and seg[0])
        if not joined:
            raise RuntimeError("Empty gtx translation response")
        return joined


async def _translate_mymemory(text: str, target_code: str) -> str:
    src_code = _guess_mymemory_source(text, target_code)
    mm_target = "zh-CN" if target_code == "zh-CN" else target_code
    if src_code == mm_target:
        return text
    async with _ipv4_async_client(timeout=8.0) as client:
        resp = await client.get(
            "https://api.mymemory.translated.net/get",
            params={
                "q": text[:500],
                "langpair": f"{src_code}|{mm_target}",
                "de": "abchat.community@gmail.com",
            },
            headers={"User-Agent": "Mozilla/5.0"},
        )
        resp.raise_for_status()
        data = resp.json()
        translated = str(data.get("responseData", {}).get("translatedText", "")).strip()
        if not translated or "MYMEMORY WARNING" in translated.upper():
            raise RuntimeError("Empty or rate-limited MyMemory response")
        return translated


async def _translate_google_http(text: str, target_code: str) -> str:
    """Try multiple free HTTP translation providers with fallback."""
    errors: list[str] = []
    for provider_name, fn in (
        ("clients5", _translate_clients5),
        ("gtx", _translate_google_gtx),
        ("mymemory", _translate_mymemory),
    ):
        try:
            res = (await fn(text, target_code)).strip()
            if res:
                return res
        except Exception as exc:
            errors.append(f"{provider_name}: {exc}")
    raise RuntimeError("; ".join(errors))


async def translate_text(text: str, language_name: str) -> str:
    """Translate chat text into language_name."""
    if config.OPENAI_API_KEY:
        try:
            from openai import AsyncOpenAI

            client = AsyncOpenAI(api_key=config.OPENAI_API_KEY)
            resp = await client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {
                        "role": "system",
                        "content": (
                            f"Translate the user's chat message into {language_name}. "
                            "Detect the source language automatically, including romanized languages. "
                            "Preserve meaning, tone, names, emoji, URLs and line breaks. "
                            f"If already in {language_name}, keep it unchanged. "
                            "Output only the translated message."
                        ),
                    },
                    {"role": "user", "content": text},
                ],
                temperature=0.2,
            )
            output = (resp.choices[0].message.content or "").strip()
            if output:
                return output
        except Exception:
            pass

    if config.GEMINI_API_KEY:
        try:
            from google import genai

            def _call_gemini() -> str:
                client = genai.Client(api_key=config.GEMINI_API_KEY)
                prompt = (
                    f"Translate the following chat message into {language_name}. "
                    "Output only the translated message:\n\n"
                    f"{text}"
                )
                response = client.models.generate_content(
                    model="gemini-2.0-flash",
                    contents=prompt,
                )
                return (response.text or "").strip()

            output = await asyncio.to_thread(_call_gemini)
            if output:
                return output
        except Exception:
            pass

    target_code = _gt_code_from_name_or_code(language_name)
    cache_key = (text.strip(), target_code)
    if cache_key in _TRANSLATION_CACHE:
        return _TRANSLATION_CACHE[cache_key]

    try:
        translated = (await _translate_google_http(text, target_code)).strip()
        if translated:
            if len(_TRANSLATION_CACHE) < 1000:
                _TRANSLATION_CACHE[cache_key] = translated
            return translated
    except Exception as exc:
        print("HTTP translation failed:", repr(exc))

    normalized = text.strip().lower()
    if normalized in _OFFLINE_PHRASES and language_name in _OFFLINE_PHRASES[normalized]:
        return _OFFLINE_PHRASES[normalized][language_name]

    raise RuntimeError("Translation service could not be reached")


def _convert_to_wav_sync(audio_bytes: bytes, suffix: str) -> bytes:
    """Convert browser audio (.webm/.ogg/.mp4) to 16kHz mono PCM WAV via imageio-ffmpeg."""
    import imageio_ffmpeg

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    with tempfile.TemporaryDirectory() as tmpdir:
        in_path = Path(tmpdir) / f"input{suffix}"
        out_path = Path(tmpdir) / "output.wav"
        in_path.write_bytes(audio_bytes)
        proc = subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-i",
                str(in_path),
                "-ar",
                "16000",
                "-ac",
                "1",
                "-f",
                "wav",
                str(out_path),
            ],
            capture_output=True,
            timeout=20,
            check=False,
        )
        if proc.returncode != 0 or not out_path.is_file():
            print("ffmpeg conversion failed:", proc.stderr.decode("utf-8", errors="ignore")[:300])
            return b""
        return out_path.read_bytes()


async def transcribe_audio_bytes(
    audio_bytes: bytes,
    filename: str = "voice.webm",
    preferred_languages: tuple[str, ...] = ("en-US", "en-IN", "hi-IN"),
) -> str:
    """Transcribe recorded audio bytes using OpenAI Whisper or ffmpeg + Google SpeechRecognition."""
    if config.OPENAI_API_KEY:
        try:
            from openai import AsyncOpenAI

            client = AsyncOpenAI(api_key=config.OPENAI_API_KEY)
            bio = io.BytesIO(audio_bytes)
            bio.name = filename
            resp = await client.audio.transcriptions.create(
                model="whisper-1",
                file=bio,
            )
            text = (getattr(resp, "text", "") or "").strip()
            if text:
                return text
        except Exception as exc:
            print("OpenAI transcription failed:", repr(exc))

    wav_bytes = audio_bytes
    if audio_bytes[:4] != b"RIFF":
        ext = Path(filename).suffix or ".webm"
        try:
            converted = await asyncio.to_thread(_convert_to_wav_sync, audio_bytes, ext)
            if converted:
                wav_bytes = converted
        except Exception as exc:
            print("Audio conversion exception:", repr(exc))
            wav_bytes = b""

    if wav_bytes[:4] == b"RIFF":
        try:
            import speech_recognition as sr
            from speech_recognition.recognizers import google as sr_google

            def _build_audio() -> sr.AudioData:
                recognizer = sr.Recognizer()
                with sr.AudioFile(io.BytesIO(wav_bytes)) as source:
                    return recognizer.record(source)

            audio = await asyncio.to_thread(_build_audio)
            async with _ipv4_async_client(timeout=12.0) as client:
                for lang in preferred_languages:
                    try:
                        req_builder = sr_google.create_request_builder(
                            endpoint=sr_google.ENDPOINT,
                            key=None,
                            language=lang,
                            filter_level=0,
                        )
                        req = await asyncio.to_thread(req_builder.build, audio)
                        resp = await client.post(
                            req.get_full_url(),
                            content=req.data,
                            headers=dict(req.header_items()),
                        )
                        if resp.status_code != 200:
                            continue
                        parsed = (
                            sr_google.OutputParser(show_all=False, with_confidence=False)
                            .parse(resp.text)
                            .strip()
                        )
                        if parsed:
                            return parsed
                    except sr.UnknownValueError:
                        continue
        except Exception as exc:
            print("SpeechRecognition failed:", repr(exc))

    return ""


def _chunk_tts_text(text: str, limit: int = 180) -> list[str]:
    """Split text into <=180 char chunks for Google TTS."""
    words = re.split(r"(\s+)", text.strip())
    chunks: list[str] = []
    current = ""
    for part in words:
        if len(current) + len(part) <= limit:
            current += part
        else:
            if current.strip():
                chunks.append(current.strip())
            if len(part) > limit:
                for i in range(0, len(part), limit):
                    sub = part[i : i + limit].strip()
                    if sub:
                        chunks.append(sub)
                current = ""
            else:
                current = part
    if current.strip():
        chunks.append(current.strip())
    return chunks or [text[:limit]]


async def _google_tts_mp3(text: str, language_code: str) -> bytes:
    tl = _GT_LANG_CODES.get(language_code, language_code)
    chunks = _chunk_tts_text(text)
    audio_parts = bytearray()
    async with _ipv4_async_client(timeout=8.0) as client:
        for chunk in chunks:
            resp = await client.get(
                "https://translate.google.com/translate_tts",
                params={
                    "ie": "UTF-8",
                    "q": chunk,
                    "tl": tl,
                    "client": "tw-ob",
                },
            )
            resp.raise_for_status()
            audio_parts.extend(resp.content)
    return bytes(audio_parts)


def _synthesize_tone_wav(duration_seconds: float = 1.2) -> bytes:
    """Generate a soft clean chime WAV in memory as a guaranteed offline audio fallback."""
    sample_rate = 16000
    num_samples = int(sample_rate * max(0.6, min(duration_seconds, 3.0)))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(num_samples):
            t = i / sample_rate
            freq = 523.25 if t < 0.4 else 659.25
            envelope = math.sin(math.pi * min(1.0, t / max(duration_seconds, 0.6)))
            sample = int(8000 * envelope * math.sin(2 * math.pi * freq * t))
            frames.extend(struct.pack("<h", sample))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


async def _clone_and_speak_elevenlabs(
    text: str,
    reference_audio_bytes: bytes,
    reference_filename: str = "voice.webm",
) -> bytes:
    """Clone the speaker's real voice via ElevenLabs and speak the translated text."""
    headers = {"xi-api-key": config.ELEVENLABS_API_KEY}
    async with httpx.AsyncClient(timeout=25.0) as client:
        add_resp = await client.post(
            "https://api.elevenlabs.io/v1/voices/add",
            headers=headers,
            data={"name": f"abchat-temp-{abs(hash(text)) % 100000}"},
            files={"files": (reference_filename, reference_audio_bytes, "audio/webm")},
        )
        add_resp.raise_for_status()
        voice_id = add_resp.json()["voice_id"]
        try:
            tts_resp = await client.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
                headers={**headers, "Accept": "audio/mpeg"},
                json={
                    "text": text,
                    "model_id": "eleven_multilingual_v2",
                },
            )
            tts_resp.raise_for_status()
            return tts_resp.content
        finally:
            try:
                await client.delete(f"https://api.elevenlabs.io/v1/voices/{voice_id}", headers=headers)
            except Exception:
                pass


async def synthesize_speech(
    text: str,
    language_code: str,
    reference_audio_bytes: bytes | None = None,
    reference_filename: str = "voice.webm",
) -> tuple[bytes, str]:
    """Synthesize spoken audio for translated voice notes. Returns (audio_bytes, extension)."""
    if config.ELEVENLABS_API_KEY and reference_audio_bytes:
        try:
            cloned_mp3 = await _clone_and_speak_elevenlabs(
                text,
                reference_audio_bytes,
                reference_filename,
            )
            if cloned_mp3:
                return cloned_mp3, "mp3"
        except Exception as exc:
            print("ElevenLabs voice cloning failed:", repr(exc))

    try:
        mp3_bytes = await _google_tts_mp3(text, language_code)
        if mp3_bytes:
            return mp3_bytes, "mp3"
    except Exception:
        pass

    # Local offline pyttsx3 TTS fallback
    def _pyttsx3_wav() -> bytes:
        import pyttsx3

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            engine = pyttsx3.init()
            lang_hint = SPEECH_LANGUAGE_CODES.get(language_code, "en-US").split("-")[0]
            for v in engine.getProperty("voices") or []:
                if lang_hint in str(getattr(v, "id", "")).lower():
                    engine.setProperty("voice", v.id)
                    break
            engine.save_to_file(text, str(tmp_path))
            engine.runAndWait()
            data = tmp_path.read_bytes()
            return data if len(data) > 44 else b""
        finally:
            tmp_path.unlink(missing_ok=True)

    try:
        wav_bytes = await asyncio.wait_for(asyncio.to_thread(_pyttsx3_wav), timeout=4.0)
        if wav_bytes:
            return wav_bytes, "wav"
    except Exception:
        pass

    return _synthesize_tone_wav(), "wav"


def get_language_name(code: str) -> str:
    return LANGUAGE_MAP.get(code, code)
