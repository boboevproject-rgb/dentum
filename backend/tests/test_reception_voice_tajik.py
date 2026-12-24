"""Phone conversation and provider contracts. Tests never contact a real carrier."""

import base64
import hmac
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4
from xml.etree import ElementTree as ET

import httpx
import pytest
from sqlalchemy import select

from app.config import settings
from app.modules.agenda.reception import engine, voice
from app.modules.agenda.reception.models import ReceptionEvent, ReceptionThread

BASE = "/api/v1/agenda/reception"
SID = "AC" + "4" * 32
CALL = "CA" + "5" * 32
REC = "RE" + "6" * 32
CONFIG = {
    "enabled": True,
    "voice_enabled": True,
    "twilio_account_sid": SID,
    "twilio_auth_token": "test-key",
    "voice_number": "+12025550182",
    "handoff_number": "+12025550183",
    "voice_language": "tg-TJ",
    "voice_provider": "elevenlabs",
    "elevenlabs_api_key": "fake-eleven-secret",
    "elevenlabs_voice_id": "voice-id-test",
    "clinic_info": "Соати корӣ аз 8 то 17.\nСуроғаи мо кӯчаи Рӯдакӣ 12.",
}
CALLER = "+12025550184"
FORM = {
    "CallSid": CALL,
    "AccountSid": SID,
    "To": CONFIG["voice_number"],
    "From": CALLER,
    "Direction": "inbound",
}
CLIP = f"https://api.twilio.com/2010-04-01/Accounts/{SID}/Recordings/{REC}"


def _offline(monkeypatch, handler):
    original = httpx.AsyncClient

    def offline(**kwargs):
        assert not kwargs["follow_redirects"] and not kwargs["trust_env"]
        return original(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", offline)


async def _signed(client, url, **values):
    fields = {**FORM, **values}
    canonical = url + "".join(key + fields[key] for key in sorted(fields))
    sig = base64.b64encode(hmac.digest(b"test-key", canonical.encode(), "sha1")).decode()
    return await client.post(
        url.removeprefix(settings.PUBLIC_URL), data=fields, headers={"X-Twilio-Signature": sig}
    )


async def _setup(client, headers, clinic, monkeypatch):
    monkeypatch.setattr(settings, "PUBLIC_URL", "https://example.test")
    response = await client.put(BASE + "/settings", headers=headers, json=CONFIG)
    assert response.status_code == 200, response.text
    assert CONFIG["elevenlabs_api_key"] not in response.text
    return settings.PUBLIC_URL + BASE + f"/hooks/{clinic.id}/voice"


async def test_signed_tajik_call_consent_media_replay_and_expiry(
    client, auth_headers, test_clinic, db_session, monkeypatch
):
    url = await _setup(client, auth_headers, test_clinic, monkeypatch)
    speak = AsyncMock(return_value=b"ID3-test")
    monkeypatch.setattr(voice, "_speak", speak)
    first = await _signed(client, url)
    assert first.status_code == 200, first.text
    doc = ET.fromstring(first.text)
    gather = doc.find("Gather")
    assert gather.attrib["input"] == "dtmf"
    assert doc.find("Record") is None and doc.find("Say") is None
    assert speak.await_args.args[1] == voice.CONSENT_TG
    play = gather.find("Play").text.removeprefix(settings.PUBLIC_URL)
    assert "ID3" not in first.text and CALLER not in first.text
    for _ in range(2):
        res = await client.get(play)
        assert res.status_code == 200 and res.content == b"ID3-test"
        assert "no-store" in res.headers["cache-control"]
    assert (await client.get(play.replace(str(test_clinic.id), str(uuid4())))).status_code == 404
    assert (await _signed(client, url)).text == first.text
    assert speak.await_count == 1
    consent = gather.attrib["action"]
    second = await _signed(client, consent, Digits="1")
    assert second.status_code == 200, second.text
    doc = ET.fromstring(second.text)
    assert doc.find("Play") is not None
    recording = doc.find("Record")
    assert recording.attrib["maxLength"] == "12"
    assert "Ман ёвари маҷозии" in speak.await_args.args[1]
    cleanup = recording.attrib["recordingStatusCallback"]
    assert (await client.post(cleanup.removeprefix(settings.PUBLIC_URL))).status_code == 403
    assert (
        await _signed(
            client, cleanup, RecordingSid=REC, RecordingStatus="completed", CallSid="CA" + "7" * 32
        )
    ).status_code == 403
    assert (
        await _signed(client, cleanup, RecordingSid=REC, RecordingStatus="completed")
    ).status_code == 204
    transcribe = AsyncMock(return_value="Суроғаи шумо куҷост?")
    clip = AsyncMock(return_value=b"mock-clip")
    monkeypatch.setattr(voice, "_transcribe", transcribe)
    monkeypatch.setattr(voice, "get_clip", clip)
    action = recording.attrib["action"]
    third = await _signed(client, action, RecordingSid=REC, RecordingUrl=CLIP)
    assert third.status_code == 200, third.text
    assert "Рӯдакӣ" in speak.await_args.args[1]
    assert (await _signed(client, action, RecordingSid=REC, RecordingUrl=CLIP)).text == third.text
    transcribe.assert_awaited_once()
    clip.assert_awaited_once()
    events = (
        await db_session.scalars(
            select(ReceptionEvent).where(ReceptionEvent.channel == "voice_media")
        )
    ).all()
    assert len(events) == 3
    for row in events:
        assert "ID3" not in row.payload
        row.created_at = datetime.now(UTC) - timedelta(minutes=5)
    await db_session.commit()
    assert (await client.get(play)).status_code == 404


@pytest.mark.parametrize("failure", ["refusal", "failure", "recognition"])
async def test_tajik_unavailable_or_declined_routes_to_staff(
    client, auth_headers, test_clinic, db_session, monkeypatch, failure
):
    url = await _setup(client, auth_headers, test_clinic, monkeypatch)
    speak = AsyncMock(
        return_value=b"ID3-mock", side_effect=TimeoutError if failure == "failure" else None
    )
    monkeypatch.setattr(voice, "_speak", speak)
    clip = AsyncMock(side_effect=TimeoutError)
    monkeypatch.setattr(voice, "get_clip", clip)
    response = await _signed(client, url)
    if failure != "failure":
        next_url = ET.fromstring(response.text).find("Gather").attrib["action"]
        response = await _signed(client, next_url, Digits="0" if failure == "refusal" else "1")
        if failure == "recognition":
            action = ET.fromstring(response.text).find("Record").attrib["action"]
            response = await _signed(client, action, RecordingSid=REC)
    assert response.status_code == 200
    doc = ET.fromstring(response.text)
    assert doc.find("Record") is None and doc.find("Say") is None
    assert doc.find("Dial/Number").text == CONFIG["handoff_number"]
    assert clip.await_count == int(failure == "recognition")
    thread = await db_session.scalar(
        select(ReceptionThread).where(ReceptionThread.channel == "voice")
    )
    assert thread.status == "handoff"


async def test_tajik_provider_contract_does_not_leak_identity(monkeypatch):
    seen = []

    def api(req):
        seen.append((req.method, req.url.path))
        if req.url.host == "api.twilio.com":
            assert "xi-api-key" not in req.headers and "authorization" in req.headers
            if req.method == "DELETE":
                return httpx.Response(204)
            if req.url.path.endswith(".json"):
                return httpx.Response(
                    200,
                    json={
                        "call_sid": CALL,
                        "sid": REC,
                        "account_sid": SID,
                        "duration": "2",
                        "status": "completed",
                        "source": "RecordVerb",
                    },
                )
            return httpx.Response(200, content=b"RIFFxxxxWAVE-mock")
        assert (
            req.url.host == "api.elevenlabs.io"
            and req.headers["xi-api-key"] == CONFIG["elevenlabs_api_key"]
        )
        assert CALLER.encode() not in req.content and "authorization" not in req.headers
        if req.url.path.endswith("speech-to-text"):
            assert b"tgk" in req.content and b"scribe_v2" in req.content
            return httpx.Response(200, json={"language_code": "tgk", "text": "Салом"})
        assert json.loads(req.content) == {
            "text": "Салом",
            "model_id": "eleven_v3",
            "language_code": "tg",
        }
        return httpx.Response(200, content=b"ID3-mock", headers={"Content-Type": "audio/mpeg"})

    _offline(monkeypatch, api)
    assert await voice.input_for(CONFIG, {**FORM, "RecordingUrl": CLIP}) == ("0", "")
    assert not seen
    assert await voice.input_for(CONFIG, {**FORM, "RecordingUrl": CLIP}, consented=True) == (
        "",
        "Салом",
    )
    assert seen[2] == ("DELETE", f"/2010-04-01/Accounts/{SID}/Recordings/{REC}.json")
    assert await voice._speak(CONFIG, "Салом") == b"ID3-mock"


@pytest.mark.parametrize("field", ["sid", "call_sid", "account_sid", "source"])
async def test_wrong_resource_is_never_downloaded_or_deleted(monkeypatch, field):
    seen = []

    def api(req):
        seen.append(req.url.path)
        metadata = {
            "call_sid": CALL,
            "sid": REC,
            "account_sid": SID,
            "duration": "2",
            "status": "completed",
            "source": "RecordVerb",
        }
        metadata[field] = "other"
        return httpx.Response(200, json=metadata)

    _offline(monkeypatch, api)
    assert await voice.input_for(
        CONFIG,
        {**FORM, "RecordingUrl": "https://invalid.example/clip", "RecordingSid": REC},
        consented=True,
    ) == ("0", "")
    assert not seen
    assert await voice.input_for(
        CONFIG, {**FORM, "RecordingUrl": CLIP, "RecordingSid": REC}, consented=True
    ) == ("0", "")
    assert seen == [f"/2010-04-01/Accounts/{SID}/Recordings/{REC}.json"]


async def test_tajik_preview_booking_and_safety(monkeypatch):
    async def ask(text, state=None, channel="preview"):
        return await engine.respond(
            None,
            clinic=SimpleNamespace(id=uuid4(), timezone="Asia/Dushanbe"),
            config=CONFIG,
            sender=CALLER,
            channel=channel,
            text=text,
            state=state or {},
        )

    assert "Рӯдакӣ" in (await ask("Суроғаи шумо куҷост?"))["text"]
    assert (await ask("Дандонам дард мекунад"))["reason"] == "medical"
    assert (await ask("Хунравӣ дорам"))["reason"] == "urgent"
    assert (await ask("Ба корманд пайваст кунед"))["reason"] == "operator"
    assert (await ask("Занг назанед"))["reason"] == "opt_out"
    reserve = AsyncMock(return_value="a")
    monkeypatch.setattr(engine, "reserve", reserve)
    options = await ask("Мехоҳам барои фардо навбат гирам")
    assert "барои намуна" in options["text"]
    name = await ask("дуюм", options["state"])
    phone = await ask("Фарид Саидов", name["state"])
    summary = await ask(CALLER, phone["state"])
    assert summary["state"]["step"] == "confirm"
    assert (await ask("Тасдиқ мекунам?", summary["state"]))["status"] == "active"
    assert (await ask("Не", summary["state"]))["reason"] == "cancelled"
    assert (await ask("Тасдиқ мекунам", summary["state"]))["reason"] == "simulation"
    reserve.assert_not_awaited()
    stage = {**name["state"], "simulated": False}
    live = await ask("Номи ман Фарид Саидов", stage, "voice")
    assert "Фарид" not in live["text"] and live["state"]["name"] == "Фарид Саидов"
    assert (await ask("Бале", live["state"], "voice"))["status"] == "booked"
    reserve.assert_awaited_once()


@pytest.mark.parametrize("language", ["ru-RU", "en-US"])
async def test_russian_and_english_use_native_fallback_when_synthesis_times_out(
    monkeypatch, language
):
    monkeypatch.setattr(voice, "_speak", AsyncMock(side_effect=TimeoutError))
    result = await voice.render(
        None,
        uuid4(),
        {**CONFIG, "voice_language": language},
        "https://example.test/turn",
        "hello",
        "active",
    )
    assert not result.failed
    result_xml = ET.fromstring(result)
    assert result_xml.find("Gather/Say").attrib["language"] == language
    assert result_xml.find("Gather").attrib["input"] == "speech dtmf"
    assert result_xml.find("Record") is None
