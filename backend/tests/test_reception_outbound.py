"""Real DB + HTTP handlers; all calls to paid providers are replaced locally."""

import base64
import hmac
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4
from xml.etree import ElementTree

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import func, select

from app.config import settings
from app.core.auth.models import ClinicMembership
from app.modules.agenda.models import Appointment, AppointmentStatusEvent
from app.modules.agenda.reception import outbound
from app.modules.agenda.reception import outbound_queue as queue
from app.modules.agenda.reception.outbound_models import OutboundCall
from app.modules.patients.models import Patient

BASE = "/api/v1/agenda/reception"
KEY = "test-secret"
SID = "AC" + "0" * 32
CALL = "CA" + "1" * 32
NUMBER = "+12025550181"
CLINIC = "+12025550182"
STAFF = "+12025550183"
CONFIG = {
    "enabled": True,
    "outbound_enabled": True,
    "voice_enabled": True,
    "twilio_account_sid": SID,
    "voice_number": CLINIC,
    "handoff_number": STAFF,
    "twilio_auth_token": KEY,
}


@pytest_asyncio.fixture
async def visit(client, auth_headers, test_clinic, db_session, monkeypatch):
    monkeypatch.setattr(settings, "PUBLIC_URL", "https://example.test")
    monkeypatch.setattr(queue, "place", AsyncMock(return_value=CALL))
    now = datetime.now(UTC)
    # Always noon in the test clinic, regardless of the CI runner's timezone.
    test_clinic.timezone = f"Etc/GMT{now.hour - 12:+d}"
    doctor = await db_session.scalar(
        select(ClinicMembership.user_id).filter_by(clinic_id=test_clinic.id)
    )
    patient = Patient(clinic_id=test_clinic.id, first_name="Alex", last_name="Test", phone=NUMBER)
    db_session.add(patient)
    await db_session.flush()
    slot = Appointment(
        clinic_id=test_clinic.id,
        patient_id=patient.id,
        professional_id=doctor,
        start_time=now + timedelta(hours=3),
        end_time=now + timedelta(hours=4),
    )
    db_session.add(slot)
    await db_session.commit()
    return slot


async def get_permission(client, headers, visit, value=True):
    path = f"{BASE}/outbound/consents/{visit.patient_id}"
    current = await client.get(path, headers=headers)
    assert current.status_code == 200, current.text
    assert NUMBER not in current.text
    result = await client.put(
        path,
        headers=headers,
        json={"enabled": value, "phone_token": current.json()["data"]["phone_token"]},
    )
    assert result.status_code == 200, result.text
    return result.json()["data"]


async def configure(client, headers, **options):
    result = await client.put(BASE + "/settings", headers=headers, json={**CONFIG, **options})
    assert result.status_code == 200, result.text
    assert KEY not in result.text


async def start(client, headers, visit, db):
    await configure(client, headers)
    await get_permission(client, headers, visit)
    ids = await queue.claim(db, visit.clinic_id, datetime.now(UTC))
    assert len(ids) == 1
    await db.commit()
    await queue.send(db, ids[0], datetime.now(UTC))
    await db.commit()
    return f"{BASE}/hooks/{visit.clinic_id}/outbound/{ids[0]}"


async def hook(client, path, **kwargs):
    data = {
        "AccountSid": SID,
        "CallSid": CALL,
        "From": CLINIC,
        "To": NUMBER,
        "Direction": "outbound-api",
        **kwargs,
    }
    message = settings.PUBLIC_URL + path + "".join(k + data[k] for k in sorted(data))
    signature = base64.b64encode(hmac.digest(KEY.encode(), message.encode(), "sha1")).decode()
    return await client.post(path, data=data, headers={"X-Twilio-Signature": signature})


def action(response):
    assert response.status_code == 200, response.text
    return urlsplit(ElementTree.fromstring(response.text).find("Gather").attrib["action"]).path


def test_localized_prompts_only_share_time_after_acceptance():
    local = datetime(2026, 12, 15, 10, 45, tzinfo=UTC)
    for lang, when in (
        ("tg-TJ", "15 декабр, соати 10:45"),
        ("ru-RU", "15 декабря в 10:45"),
        ("en-US", "15 Dec at 10:45"),
    ):
        assert when in outbound._message(lang, "confirm", local)
        assert "10:45" not in outbound._message(lang, "start", local)


async def test_default_disabled_consent_and_guards(client, auth_headers, visit, db_session):
    path = f"{BASE}/outbound"
    initial = (await client.get(path + "/preview", headers=auth_headers)).json()["data"]
    assert initial["total"] == 1 and initial["reasons"] == {"no_consent": 1}
    assert not initial["calling_now"]
    await get_permission(client, auth_headers, visit)
    assert not await queue.claim(db_session, visit.clinic_id, datetime.now(UTC))
    await configure(client, auth_headers, outbound_enabled=False)
    assert not await queue.claim(db_session, visit.clinic_id, datetime.now(UTC))
    await configure(client, auth_headers)
    consent_url = path + f"/consents/{visit.patient_id}"
    old = (await client.get(consent_url, headers=auth_headers)).json()["data"]
    patient = await db_session.get(Patient, visit.patient_id)
    patient.phone = "+12025550199"
    await db_session.commit()
    assert (
        await client.put(
            consent_url,
            headers=auth_headers,
            json={"enabled": True, "phone_token": old["phone_token"]},
        )
    ).status_code == 409
    assert not await queue.claim(db_session, visit.clinic_id, datetime.now(UTC))
    await get_permission(client, auth_headers, visit)
    patient.do_not_contact = True
    await db_session.commit()
    assert not await queue.claim(db_session, visit.clinic_id, datetime.now(UTC))
    assert (await client.get(consent_url, headers=auth_headers)).json()["data"][
        "reason"
    ] == "do_not_contact"
    patient.do_not_contact = False
    db_session.add(
        Patient(
            clinic_id=visit.clinic_id,
            first_name="Family",
            last_name="Test",
            phone="+1 202 555 0199",
        )
    )
    await db_session.commit()
    assert not await queue.claim(db_session, visit.clinic_id, datetime.now(UTC))
    assert (await client.get(consent_url, headers=auth_headers)).json()["data"][
        "reason"
    ] == "shared_phone"
    queue.place.assert_not_called()


async def test_signed_two_step_confirmation_replay_status_and_cross_clinic(
    client, auth_headers, visit, db_session
):
    path = await start(client, auth_headers, visit, db_session)
    queue.place.assert_awaited_once()
    assert (await client.post(path + "/start")).status_code == 403
    assert (
        await hook(client, path.replace(str(visit.clinic_id), str(uuid4())) + "/start")
    ).status_code == 403
    assert (await hook(client, path + "/start", To=STAFF)).status_code == 403
    assert (await hook(client, path + "/start", CallSid="CA" + "a" * 32)).status_code == 403
    first = await hook(client, path + "/start", Digits="1")
    assert "Alex" not in first.text and "Test" not in first.text
    assert "Ваша запись" not in first.text
    second = await hook(client, action(first), Digits="1")
    assert "Ваша запись" in second.text
    assert (await hook(client, action(first), Digits="1")).text == second.text
    await db_session.refresh(visit)
    assert visit.status == "scheduled"
    second = await hook(client, action(second), SpeechResult="Подтверждаю.", Confidence="0.2")
    assert "Ваша запись" in second.text
    await db_session.refresh(visit)
    assert visit.status == "scheduled"
    third = await hook(client, action(second), SpeechResult="Подтверждаю.", Confidence="0.95")
    assert "подтвердили" in third.text
    assert (await hook(client, action(second), Digits="1")).text == third.text
    assert (
        await hook(client, path + "/status", CallStatus="completed", CallDuration="22")
    ).status_code == 204
    assert (await hook(client, path + "/status", CallStatus="ringing")).status_code == 204
    await db_session.refresh(visit)
    assert visit.status == "confirmed"
    assert await db_session.scalar(select(func.count()).select_from(AppointmentStatusEvent)) == 1
    row = await db_session.scalar(select(OutboundCall).execution_options(populate_existing=True))
    assert (row.state, row.outcome, row.duration_seconds) == ("completed", "confirmed", 22)
    assert not await queue.claim(db_session, visit.clinic_id, datetime.now(UTC))


@pytest.mark.parametrize(
    ("key", "outcome"), [("2", "declined"), ("9", "opted_out"), ("0", "handoff")]
)
async def test_explicit_refusal_or_staff_never_cancels(
    client, auth_headers, visit, db_session, key, outcome
):
    path = await start(client, auth_headers, visit, db_session)
    first = await hook(client, path + "/start")
    second = await hook(client, action(first), Digits="1")
    final = await hook(client, action(second), Digits=key)
    assert final.status_code == 200
    assert (STAFF in final.text) == (key == "0")
    await db_session.refresh(visit)
    assert visit.status == "scheduled"
    assert await db_session.scalar(select(OutboundCall.outcome)) == outcome
    if key == "9":
        consent = await client.get(
            f"{BASE}/outbound/consents/{visit.patient_id}", headers=auth_headers
        )
        assert consent.json()["data"]["reason"] == "opted_out"
    else:
        tasks = (await client.get(BASE + "/handoffs", headers=auth_headers)).json()["data"]
        assert len(tasks) == 1 and tasks[0]["sender"] == NUMBER


@pytest.mark.parametrize("change", ["reschedule", "disable", "renew"])
async def test_opt_out_after_change_only_revokes_original_permission(
    client, auth_headers, visit, db_session, change
):
    path = await start(client, auth_headers, visit, db_session)
    first = await hook(client, path + "/start")
    if change == "reschedule":
        visit.start_time += timedelta(minutes=15)
        visit.end_time += timedelta(minutes=15)
        await db_session.commit()
    elif change == "disable":
        await configure(client, auth_headers, enabled=False)
    else:
        await get_permission(client, auth_headers, visit, False)
        await get_permission(client, auth_headers, visit)
    result = await hook(client, action(first), Digits="9")
    assert "Hangup" in result.text
    consent = await client.get(f"{BASE}/outbound/consents/{visit.patient_id}", headers=auth_headers)
    assert consent.json()["data"]["enabled"] is (change == "renew")
    assert await db_session.scalar(select(OutboundCall.outcome)) == (
        "stale" if change == "renew" else "opted_out"
    )


async def test_rescheduled_while_ringing_stops_confirmation(
    client, auth_headers, visit, db_session
):
    path = await start(client, auth_headers, visit, db_session)
    first = await hook(client, path + "/start")
    second = await hook(client, action(first), Digits="1")
    visit.start_time += timedelta(minutes=15)
    visit.end_time += timedelta(minutes=15)
    await db_session.commit()
    result = await hook(client, action(second), Digits="1")
    assert "Hangup" in result.text and "подтвердили" not in result.text
    await db_session.refresh(visit)
    assert visit.status == "scheduled"
    assert await db_session.scalar(select(OutboundCall.outcome)) == "stale"


async def test_one_call_even_if_provider_times_out_and_status_arrives_late(
    client, auth_headers, visit, db_session
):
    queue.place.side_effect = TimeoutError()
    path = await start(client, auth_headers, visit, db_session)
    assert await db_session.scalar(select(OutboundCall.state)) == "unknown"
    assert not await queue.claim(db_session, visit.clinic_id, datetime.now(UTC))
    assert (await hook(client, path + "/status", CallStatus="no-answer")).status_code == 204
    assert await db_session.scalar(select(OutboundCall.state)) == "no-answer"
    assert await db_session.scalar(select(OutboundCall.outcome)) == "no_response"
    queue.place.assert_awaited_once()


async def test_daily_limit_quiet_hours_and_cancel_after_claim(
    client, auth_headers, visit, db_session
):
    await configure(client, auth_headers, outbound_daily_limit=1)
    await get_permission(client, auth_headers, visit)
    another = Patient(
        clinic_id=visit.clinic_id, first_name="Other", last_name="Example", phone="+12025550187"
    )
    db_session.add(another)
    await db_session.flush()
    later = Appointment(
        clinic_id=visit.clinic_id,
        patient_id=another.id,
        professional_id=visit.professional_id,
        start_time=visit.start_time + timedelta(hours=1),
        end_time=visit.end_time + timedelta(hours=1),
    )
    db_session.add(later)
    await db_session.commit()
    await get_permission(client, auth_headers, later)
    now = datetime.now(UTC)
    assert await queue.claim(db_session, visit.clinic_id, now - timedelta(hours=6)) == []
    ids = await queue.claim(db_session, visit.clinic_id, now)
    await db_session.commit()
    assert len(ids) == 1
    assert not await queue.claim(db_session, visit.clinic_id, now)
    report = (await client.get(BASE + "/outbound/preview", headers=auth_headers)).json()["data"]
    assert report["remaining_today"] == 0 and report["eligible"] == 1
    assert not report["calling_now"]
    assert "Alex" not in str(report) and NUMBER not in str(report)
    await get_permission(client, auth_headers, visit, False)
    await queue.send(db_session, ids[0], now)
    await db_session.commit()
    assert await db_session.scalar(select(OutboundCall.state)) == "skipped"
    queue.place.assert_not_called()


async def test_real_form_encoding_without_external_network(monkeypatch):
    monkeypatch.setattr(settings, "PUBLIC_URL", "https://example.test")
    call = OutboundCall(id=uuid4(), clinic_id=uuid4())

    async def verify(request):
        assert request.url == f"https://api.twilio.com/2010-04-01/Accounts/{SID}/Calls.json"
        assert request.method == "POST"
        assert request.headers["Authorization"].startswith("Basic ")
        form = parse_qs(request.content.decode())
        assert form["StatusCallbackEvent"] == ["initiated", "ringing", "answered", "completed"]
        assert form["To"] == [NUMBER] and form["From"] == [CLINIC]
        endpoint = f"https://example.test{BASE}/hooks/{call.clinic_id}/outbound/{call.id}"
        assert form["Url"] == [endpoint + "/start"]
        assert form["StatusCallback"] == [endpoint + "/status"]
        assert "Record" not in form
        return httpx.Response(201, json={"sid": CALL})

    client_cls = httpx.AsyncClient
    monkeypatch.setattr(
        queue.httpx,
        "AsyncClient",
        lambda **kw: client_cls(transport=httpx.MockTransport(verify), **kw),
    )
    assert await queue.place(call, CONFIG, NUMBER) == CALL


async def test_admin_only_and_settings_revoke(client, auth_headers, visit, db_session):
    await configure(client, auth_headers)
    await get_permission(client, auth_headers, visit)
    ids = await queue.claim(db_session, visit.clinic_id, datetime.now(UTC))
    await db_session.commit()
    assert len(ids) == 1
    await configure(client, auth_headers, enabled=False)
    await queue.send(db_session, ids[0], datetime.now(UTC))
    await db_session.commit()
    queue.place.assert_not_called()
    membership = await db_session.scalar(
        select(ClinicMembership).filter_by(clinic_id=visit.clinic_id)
    )
    membership.role = "receptionist"
    await db_session.commit()
    for path in ("/preview", f"/consents/{visit.patient_id}"):
        assert (
            await client.get(BASE + "/outbound" + path, headers=auth_headers)
        ).status_code == 403
