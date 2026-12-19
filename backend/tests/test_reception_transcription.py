"""Only synthetic voice notes are passed to an in-memory HTTP transport."""

import asyncio

import httpx
import pytest

from app.modules.agenda.reception.transcription import TranscriptionError, transcribe

CONFIG = {
    "enabled": True,
    "transcribe_enabled": True,
    "llm_enabled": False,
    "openai_api_key": "test-only",
    "clinic_info": "private-clinic-context",
    "openai_model": "unrelated-chat-model",
}
OGG = b"OggS" + bytes(24) + b"OpusHead" + bytes(32)
M4A = b"\x00\x00\x00\x1cftypM4A " + bytes(20) + b"mp42"


@pytest.fixture
def provider(monkeypatch):
    calls = []
    answers = []
    client = httpx.AsyncClient

    async def send(request):
        calls.append(request)
        answer = answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def mock_client(**options):
        assert options["follow_redirects"] is False
        assert 0 < options["timeout"] <= 18
        return client(transport=httpx.MockTransport(send), **options)

    monkeypatch.setattr(httpx, "AsyncClient", mock_client)
    return calls, answers


@pytest.mark.parametrize(
    ("audio", "mime", "filename"),
    [(OGG, "audio/ogg; codecs=opus", "voice.ogg"), (M4A, "audio/mp4", "voice.m4a")],
)
async def test_voice_note_uses_russian_without_chat_or_patient_metadata(
    provider, audio, mime, filename
):
    calls, answers = provider
    answers.append(
        httpx.Response(
            200, json={"text": "  Запишите меня\nна приём. ", "languages": [{"code": "ru"}]}
        )
    )
    assert await transcribe(CONFIG, audio, mime) == "Запишите меня на приём."
    [request] = calls
    assert request.method == "POST"
    assert str(request.url) == "https://api.openai.com/v1/audio/transcriptions"
    assert request.headers["authorization"] == "Bearer test-only"
    body = request.content
    assert b'name="model"\r\n\r\ngpt-transcribe\r\n' in body
    assert b'name="languages[]"\r\n\r\nru\r\n' in body
    assert f'name="file"; filename="{filename}"'.encode() in body and audio in body
    assert b"private-clinic-context" not in body and b"unrelated-chat-model" not in body
    assert b"test-only" not in body


async def test_private_or_invalid_notes_never_leave_dentum(provider):
    calls, _ = provider
    for override in ({"transcribe_enabled": False}, {"enabled": False}, {"openai_api_key": " "}):
        with pytest.raises(TranscriptionError):
            await transcribe({**CONFIG, **override}, OGG, "audio/ogg")
    for data, mime in [
        (OGG, "video/mp4"),
        (OGG, "audio/mp4"),
        (b"document", "audio/ogg"),
        (b"", "audio/ogg"),
        (OGG + bytes(8 * 1024 * 1024), "audio/ogg"),
    ]:
        with pytest.raises(TranscriptionError):
            await transcribe(CONFIG, data, mime)
    assert not calls


async def test_uncertain_or_failed_transcriptions_have_one_safe_failure(provider, caplog):
    calls, answers = provider
    for answer in (
        httpx.Response(307, headers={"location": "https://example.invalid/"}),
        httpx.Response(429, text="private-provider-error"),
        httpx.ReadTimeout("private-provider-error"),
        TimeoutError("private-provider-error"),
        httpx.Response(200, content=b"private-provider-error"),
        httpx.Response(200, json={"text": None}),
        httpx.Response(200, json={"text": " "}),
        httpx.Response(200, json={"text": "Да", "languages": []}),
        httpx.Response(200, json={"text": "я" * 1001}),
    ):
        calls.clear()
        answers.append(answer)
        with pytest.raises(TranscriptionError) as exc:
            await transcribe(CONFIG, OGG, "audio/ogg")
        assert not str(exc.value)
        assert len(calls) == 1
    assert "private-provider-error" not in caplog.text
    assert "test-only" not in caplog.text


async def test_task_cancellation_remains_cancellable(provider):
    _, answers = provider
    answers.append(asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):
        await transcribe(CONFIG, OGG, "audio/ogg")
