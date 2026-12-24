"""Reception over actual HTTP handlers with simulated external providers."""

import base64
import hmac
import json
import time
from unittest.mock import AsyncMock
from uuid import uuid4
from xml.etree import ElementTree

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.core.auth.models import ClinicMembership
from app.modules.agenda.models import Appointment
from app.modules.agenda.reception import channels, engine, inbox, transcription
from app.modules.agenda.reception.models import ReceptionEvent, ReceptionSettings, ReceptionThread
from app.modules.patients.models import Patient

BASE = "/api/v1/agenda/reception"
KEY = "fake-secret-abc"
SID = "AC" + "0" * 32
WA_ID = "12345678901"
INBOUND = "+12025550181"
NUMBER = "+12025550182"
CONFIG = {
    "enabled": True,
    "whatsapp_enabled": True,
    "wa_phone_id": WA_ID,
    "wa_token": "test-bearer",
    "wa_app_secret": KEY,
    "wa_verify_token": "verify-test",
    "voice_enabled": True,
    "twilio_account_sid": SID,
    "voice_number": NUMBER,
    "handoff_number": "+12025550183",
    "twilio_auth_token": KEY,
}


async def test_setup_preview_and_privacy(client, auth_headers, test_clinic, db_session):
    headers = auth_headers
    fresh = await client.get(BASE + "/settings", headers=headers)
    assert fresh.status_code == 200 and not fresh.json()["data"]["enabled"]
    assert (
        await client.put(
            BASE + "/settings", headers=headers, json={"enabled": True, "voice_enabled": True}
        )
    ).status_code == 422
    saved = await client.put(BASE + "/settings", headers=headers, json=CONFIG)
    assert saved.status_code == 200, saved.text
    assert KEY not in saved.text and "test-bearer" not in saved.text
    assert saved.json()["data"]["configured"]["wa_token"]
    row = await db_session.get(ReceptionSettings, test_clinic.id)
    assert KEY not in row.config
    update = await client.put(BASE + "/settings", headers=headers, json={"greeting": "Welcome"})
    assert update.json()["data"]["configured"]["wa_token"]
    session = None
    for text in ("Записаться", "1", "Анна Иванова", INBOUND, "Подтверждаю"):
        response = await client.post(
            BASE + "/preview", headers=headers, json={"text": text, "session_id": session}
        )
        assert response.status_code == 200, response.text
        reply = response.json()["data"]
        session = reply["session_id"]
    assert reply["status"] == "closed", reply
    assert await db_session.scalar(select(func.count()).select_from(Appointment)) == 0
    assert await db_session.scalar(select(func.count()).select_from(Patient)) == 0
    await client.post(BASE + "/preview", headers=headers, json={"text": "оператор"})
    assert (await client.get(BASE + "/handoffs", headers=headers)).json()["data"] == []
    membership = await db_session.scalar(select(ClinicMembership))
    for role in ("receptionist", "assistant", "dentist"):
        membership.role = role
        await db_session.commit()
        for method, path, body in (
            ("GET", "settings", None),
            ("GET", "analytics", None),
            ("GET", "handoffs", None),
            ("PUT", "settings", CONFIG),
            ("POST", "preview", {"text": "Hello"}),
        ):
            res = await client.request(method, BASE + "/" + path, json=body, headers=headers)
            assert res.status_code == 403, (role, method, path)


def meta_request(mid, text, *, timestamp=None, audio_id=None):
    item = {
        "from": INBOUND[1:],
        "id": mid,
        "timestamp": str(int(time.time() if timestamp is None else timestamp)),
        "type": "text",
        "text": {"body": text},
    }
    if audio_id:
        item.pop("text")
        item.update(
            type="audio",
            audio={"id": audio_id, "mime_type": "audio/ogg; codecs=opus", "voice": True},
        )
    value = {"messages": [item], "metadata": {"phone_number_id": WA_ID}}
    change = {"field": "messages", "value": value}
    raw = json.dumps(
        {"object": "whatsapp_business_account", "entry": [{"changes": [change]}]}
    ).encode()
    return {
        "content": raw,
        "headers": {
            "X-Hub-Signature-256": "sha256=" + hmac.digest(KEY.encode(), raw, "sha256").hex()
        },
    }


async def test_inbox_dedupe_suppression_and_handoff(
    client, auth_headers, test_clinic, db_session, monkeypatch
):
    reply = AsyncMock()
    monkeypatch.setattr(channels, "send_reply", reply)
    route = f"{BASE}/hooks/{test_clinic.id}/whatsapp"
    saved = await client.put(BASE + "/settings", headers=auth_headers, json=CONFIG)
    assert saved.status_code == 200, saved.text
    verify = await client.get(
        route,
        params={"hub.mode": "subscribe", "hub.challenge": "42", "hub.verify_token": "verify-test"},
    )
    assert verify.text == "42"
    assert (await client.post(route, content=b"{}")).status_code == 403
    assert (
        await client.post(f"{BASE}/hooks/{uuid4()}/whatsapp", **meta_request("x", "1"))
    ).status_code == 403
    msg = meta_request("same", "оператор")
    for _ in range(2):
        assert (await client.post(route, **msg)).status_code == 200
    reply.assert_awaited_once()
    assert reply.await_args.args[2] == INBOUND
    await client.post(route, **meta_request("urgent", "Сильное кровотечение"))
    await client.post(route, **meta_request("detail", "Жду звонка"))
    tasks = (await client.get(BASE + "/handoffs", headers=auth_headers)).json()["data"]
    assert len(tasks) == 1 and tasks[0]["reason"] == "urgent"
    assert tasks[0]["text"] == "оператор\nСильное кровотечение\nЖду звонка"
    assert "Жду звонка" not in (await db_session.scalar(select(ReceptionThread))).payload
    await client.post(route, **meta_request("second", "стоп"))
    assert reply.await_count == 1
    tasks = (await client.get(BASE + "/handoffs", headers=auth_headers)).json()["data"]
    assert len(tasks) == 1 and tasks[0]["sender"] == INBOUND
    assert INBOUND not in (await db_session.scalar(select(ReceptionThread))).payload
    assert (
        await client.post(BASE + f"/handoffs/{tasks[0]['id']}/resolve", headers=auth_headers)
    ).status_code == 200
    await db_session.commit()
    await client.post(route, **meta_request("3", "Здравствуйте"))
    await client.post(route, **meta_request("4", "здравствуйте"))
    assert reply.await_count == 1
    await client.post(route, **meta_request("5", "старт"))
    assert reply.await_count == 2
    await inbox.maintain()
    assert reply.await_count == 2
    assert await db_session.scalar(select(func.count()).select_from(ReceptionEvent)) == 7


async def test_meta_confirmation_must_follow_sent_summary(
    client, auth_headers, test_clinic, db_session, monkeypatch
):
    reply = AsyncMock()
    reserve = AsyncMock(return_value=str(uuid4()))
    slot = {"start": "2031-01-01T09:00:00+00:00", "zone": "UTC"}
    monkeypatch.setattr(channels, "send_reply", reply)
    monkeypatch.setattr(engine, "offers", AsyncMock(return_value=[slot]))
    monkeypatch.setattr(engine, "reserve", reserve)
    route = f"{BASE}/hooks/{test_clinic.id}/whatsapp"
    await client.put(BASE + "/settings", headers=auth_headers, json=CONFIG)
    for mid, text in enumerate(("Записаться", "1", "Анна Иванова")):
        assert (await client.post(route, **meta_request(str(mid), text))).status_code == 200
    assert "Анна Иванова" in reply.await_args.args[3]
    # Separate message ID, sent before the patient could see the summary.
    stale = meta_request("late", "1", timestamp=time.time() - 10)
    assert (await client.post(route, **stale)).status_code == 200
    reserve.assert_not_awaited()
    assert "Подтвердите запись" in reply.await_args.args[3]
    fresh = meta_request("new", "Подтверждаю", timestamp=time.time() + 2)
    for _ in range(2):
        assert (await client.post(route, **fresh)).status_code == 200
    reserve.assert_awaited_once()
    assert "Вы записаны" in reply.await_args.args[3]


@pytest.mark.parametrize("score", ["0.2", "", "nan", "1.2", "invalid"])
async def test_ambiguous_voice_confirmation_is_never_used_for_a_visit(score):
    from app.modules.agenda.reception.voice import input_for

    cfg = {"voice_language": "ru-RU"}
    assert await input_for(cfg, {"SpeechResult": "Подтверждаю.", "Confidence": score}) == ("", "")
    assert await input_for(cfg, {"SpeechResult": "Да", "Confidence": "0.90"}) == ("", "Да")
    assert await input_for(cfg, {"Digits": "1"}) == ("1", "")
    assert await input_for(cfg, {"Digits": "1", "SpeechResult": "нет"}) == ("0", "")


async def test_voice_signature_replay_and_transfer(
    client, auth_headers, test_clinic, db_session, monkeypatch
):
    monkeypatch.setattr(settings, "PUBLIC_URL", "https://example.test")
    await client.put(BASE + "/settings", headers=auth_headers, json=CONFIG)
    data = {
        "AccountSid": SID,
        "CallSid": "CA" + "1" * 32,
        "To": NUMBER,
        "From": INBOUND,
        "Direction": "inbound",
    }
    route = f"{BASE}/hooks/{test_clinic.id}/voice"

    async def call(path, **kw):
        body = {**data, **kw}
        canonical = settings.PUBLIC_URL + path + "".join(k + body[k] for k in sorted(body))
        sig = base64.b64encode(hmac.digest(KEY.encode(), canonical.encode(), "sha1")).decode()
        return await client.post(path, data=body, headers={"X-Twilio-Signature": sig})

    assert (await client.post(route, data=data)).status_code == 403
    first = await call(route)
    assert first.status_code == 200, first.text
    action = ElementTree.fromstring(first.text).find("Gather").attrib["action"]
    assert action.startswith(settings.PUBLIC_URL + route + "/")
    assert (await call(route)).text == first.text
    assert (await call(route + "/" + "0" * 32, Digits="0")).status_code == 409
    answer = await call(action.removeprefix(settings.PUBLIC_URL), Digits="0")
    assert ElementTree.fromstring(answer.text).find("Dial/Number").text == CONFIG["handoff_number"]
    assert (await call(action.removeprefix(settings.PUBLIC_URL), Digits="0")).text == answer.text
    assert await db_session.scalar(select(func.count()).select_from(ReceptionEvent)) == 2
    # Replays, previews and subsequent staff resolution must not inflate or
    # erase the original call's outcome.
    await client.post(BASE + "/preview", headers=auth_headers, json={"text": "оператор"})
    handoffs = (await client.get(BASE + "/handoffs", headers=auth_headers)).json()["data"]
    await client.post(BASE + "/handoffs/" + handoffs[0]["id"] + "/resolve", headers=auth_headers)
    stats = await client.get(BASE + "/analytics?days=7", headers=auth_headers)
    assert stats.status_code == 200, stats.text
    inbound = stats.json()["data"]["inbound"]
    assert inbound["total"] == inbound["handoff"] == 1
    assert inbound["turns"] == 2 and inbound["reasons"] == {"operator": 1}
    assert INBOUND not in stats.text and KEY not in stats.text and data["CallSid"] not in stats.text


@pytest.mark.parametrize("channel", ["instagram", "whatsapp"])
async def test_disabled_master_never_sends(
    client, auth_headers, test_clinic, db_session, monkeypatch, channel
):
    reply = AsyncMock()
    monkeypatch.setattr(channels, "send_reply", reply)
    await client.put(
        BASE + "/settings",
        headers=auth_headers,
        json={
            **CONFIG,
            "enabled": False,
            "instagram_enabled": True,
            "ig_app_secret": KEY,
            "ig_token": "fake",
            "ig_verify_token": "verify-test",
            "ig_account_id": "123456789",
        },
    )
    route = f"{BASE}/hooks/{test_clinic.id}/{channel}"
    verify = await client.get(
        route,
        params={"hub.mode": "subscribe", "hub.challenge": "123", "hub.verify_token": "verify-test"},
    )
    assert verify.text == "123"
    incoming = meta_request("x", "Привет")
    if channel == "instagram":
        ig = {
            "sender": {"id": "999111"},
            "recipient": {"id": "123456789"},
            "timestamp": int(time.time() * 1000),
            "message": {"mid": "ig-test", "text": "Привет"},
        }
        raw = json.dumps(
            {"object": "instagram", "entry": [{"id": "123456789", "messaging": [ig]}]}
        ).encode()
        incoming = {
            "content": raw,
            "headers": {
                "X-Hub-Signature-256": "sha256=" + hmac.digest(KEY.encode(), raw, "sha256").hex()
            },
        }
    assert (await client.post(route, **incoming)).status_code == 200
    reply.assert_not_awaited()
    assert await db_session.scalar(select(func.count()).select_from(ReceptionEvent)) == 0
    enabled = await client.put(BASE + "/settings", headers=auth_headers, json={"enabled": True})
    assert enabled.status_code == 200
    assert (await client.post(route, **incoming)).status_code == 200
    reply.assert_awaited_once()
    assert reply.await_args.args[1] == channel


async def test_audio_config_requires_key_and_off_does_not_download(
    client, auth_headers, test_clinic, monkeypatch
):
    fetch = AsyncMock()
    monkeypatch.setattr(channels, "fetch_audio", fetch)
    monkeypatch.setattr(channels, "send_reply", AsyncMock())
    settings_url = BASE + "/settings"
    changes = {**CONFIG, "transcribe_enabled": True}
    rejected = await client.put(settings_url, headers=auth_headers, json=changes)
    assert rejected.status_code == 422
    saved = await client.put(settings_url, headers=auth_headers, json=CONFIG)
    assert saved.json()["data"]["transcribe_enabled"] is False
    route = f"{BASE}/hooks/{test_clinic.id}/whatsapp"
    assert (await client.post(route, **meta_request("m1", "", audio_id="777"))).status_code == 200
    fetch.assert_not_awaited()
    cases = (await client.get(BASE + "/handoffs", headers=auth_headers)).json()["data"]
    assert len(cases) == 1 and cases[0]["reason"] == "audio_disabled"


async def test_audio_booking_requires_typed_confirmation(
    client, auth_headers, test_clinic, db_session, monkeypatch
):
    reply, fetch = AsyncMock(), AsyncMock(return_value=(b"audio", "audio/ogg"))
    recognize = AsyncMock(side_effect=["Хочу записаться.", "Подтверждаю!"])
    reserve = AsyncMock(return_value=str(uuid4()))
    slot = {"start": "2031-01-01T09:00:00+00:00", "zone": "UTC"}
    monkeypatch.setattr(channels, "fetch_audio", fetch)
    monkeypatch.setattr(transcription, "transcribe", recognize)
    monkeypatch.setattr(channels, "send_reply", reply)
    monkeypatch.setattr(engine, "offers", AsyncMock(return_value=[slot]))
    monkeypatch.setattr(engine, "reserve", reserve)
    cfg = {**CONFIG, "transcribe_enabled": True, "openai_api_key": "test-not-real"}
    saved = await client.put(BASE + "/settings", headers=auth_headers, json=cfg)
    assert saved.status_code == 200 and "test-not-real" not in saved.text
    route = f"{BASE}/hooks/{test_clinic.id}/whatsapp"
    initial = meta_request("m1", "", audio_id="777")
    for _ in range(2):
        assert (await client.post(route, **initial)).status_code == 200
    assert "Выберите" in reply.await_args.args[3]
    assert fetch.await_args.args[1:] == ("whatsapp", "777", "audio/ogg")
    assert recognize.await_count == 1
    for mid, text in (("m2", "1"), ("m3", "Анна Иванова")):
        assert (await client.post(route, **meta_request(mid, text))).status_code == 200
    assert "Анна Иванова" in reply.await_args.args[3]
    msg = meta_request("m4", "", audio_id="778", timestamp=time.time() + 2)
    assert (await client.post(route, **msg)).status_code == 200
    reserve.assert_not_awaited()
    assert "текстом" in reply.await_args.args[3]
    assert recognize.await_count == 2
    confirmation = meta_request("m5", "Подтверждаю", timestamp=time.time() + 2)
    assert (await client.post(route, **confirmation)).status_code == 200
    reserve.assert_awaited_once()
    assert "Вы записаны" in reply.await_args.args[3]
    assert not any(await db_session.scalars(select(ReceptionEvent.payload)))


@pytest.mark.parametrize("failed", [True, False])
async def test_instagram_audio_handoff(client, auth_headers, test_clinic, monkeypatch, failed):
    fetch = AsyncMock(return_value=(b"audio", "audio/mp4"))
    recognize = AsyncMock(return_value="У меня болит зуб.")
    if failed:
        recognize.side_effect = transcription.TranscriptionError()
    monkeypatch.setattr(channels, "fetch_audio", fetch)
    monkeypatch.setattr(transcription, "transcribe", recognize)
    monkeypatch.setattr(channels, "send_reply", AsyncMock())
    cfg = {
        **CONFIG,
        "instagram_enabled": True,
        "ig_app_secret": KEY,
        "ig_token": "fake",
        "ig_verify_token": "test",
        "ig_account_id": "123456789",
        "transcribe_enabled": True,
        "openai_api_key": "test-not-real",
    }
    saved = await client.put(BASE + "/settings", headers=auth_headers, json=cfg)
    assert saved.status_code == 200
    url = "https://lookaside.fbsbx.com/ig_messaging_cdn/?asset_id=555&signature=fake"
    ig = {
        "sender": {"id": "999111"},
        "recipient": {"id": "123456789"},
        "timestamp": int(time.time() * 1000),
        "message": {"mid": "ig-audio", "attachments": [{"type": "audio", "payload": {"url": url}}]},
    }
    raw = json.dumps(
        {"object": "instagram", "entry": [{"id": "123456789", "messaging": [ig]}]}
    ).encode()
    headers = {"X-Hub-Signature-256": "sha256=" + hmac.digest(KEY.encode(), raw, "sha256").hex()}
    route = f"{BASE}/hooks/{test_clinic.id}/instagram"
    assert (await client.post(route, content=raw, headers=headers)).status_code == 200
    recognize.assert_awaited_once()
    cases = (await client.get(BASE + "/handoffs", headers=auth_headers)).json()["data"]
    assert len(cases) == 1 and url not in str(cases)
    assert cases[0]["reason"] == ("transcription_failed" if failed else "medical")
    assert cases[0]["text"] == ("" if failed else "У меня болит зуб.")
