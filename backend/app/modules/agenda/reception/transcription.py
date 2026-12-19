"""Opt-in, in-memory transcription of short patient voice notes."""

import asyncio

import httpx

from . import channels

_MAX_BYTES = 8 * 1024 * 1024
_FILES = {
    "audio/ogg": "voice.ogg",
    "audio/mp4": "voice.m4a",
    "audio/mpeg": "voice.mp3",
    "audio/wav": "voice.wav",
    "audio/webm": "voice.webm",
}


class TranscriptionError(Exception):
    """The original message needs a staff member. Never include provider or patient data."""


async def transcribe(config: dict, data: bytes, mime: str) -> str:
    """Transcribe only verified audio. The caller handles confirmation and staff routing."""
    key = config.get("openai_api_key")
    if (
        config.get("transcribe_enabled") is not True
        or config.get("enabled") is False
        or not isinstance(key, str)
        or not key.strip()
        or not isinstance(data, bytes)
        or not 0 < len(data) <= _MAX_BYTES
        or not isinstance(mime, str)
    ):
        raise TranscriptionError
    mime = mime.partition(";")[0].strip().lower()
    if mime not in _FILES or channels.detect_audio_mime(data) != mime:
        raise TranscriptionError

    # No original filename, contact identifier, history or clinic profile in the upload.
    # Never retry an ambiguous failure or follow a redirect with the patient's audio.
    try:
        async with (
            asyncio.timeout(18),
            httpx.AsyncClient(timeout=15, follow_redirects=False, trust_env=False) as client,
        ):
            response = await client.post(
                "https://api.openai.com/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {key.strip()}"},
                files={"file": (_FILES[mime], data, mime)},
                data={"model": "gpt-transcribe", "languages[]": "ru", "response_format": "json"},
            )
            response.raise_for_status()
            result = response.json()
    except (httpx.HTTPError, TimeoutError, ValueError, RecursionError):
        raise TranscriptionError from None

    # An empty language list indicates unreliable detection. Don't truncate a
    # long message as a final qualification or refusal may change its meaning.
    if not isinstance(result, dict) or result.get("languages") == []:
        raise TranscriptionError
    text = result.get("text")
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 1000:
        raise TranscriptionError
    return " ".join(text.split())
