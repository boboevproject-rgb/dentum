"""Voice configuration, clinic-local analytics and encrypted secret regression checks."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.auth.models import Clinic, ClinicMembership
from app.modules.agenda.models import Appointment
from app.modules.agenda.reception.analytics import report
from app.modules.agenda.reception.models import ReceptionCallMetric, ReceptionSettings
from app.modules.agenda.reception.outbound_models import OutboundCall

BASE = "/api/v1/agenda/reception"


async def test_voice_and_outbound_must_be_enabled_deliberately(
    client, auth_headers, test_clinic, db_session
):
    async def change(**values):
        return await client.put(BASE + "/settings", headers=auth_headers, json=values)

    config = (await client.get(BASE + "/settings", headers=auth_headers)).json()["data"]
    assert not any(config[key] for key in ("enabled", "voice_enabled", "outbound_enabled"))
    assert config["timezone"] == test_clinic.timezone
    assert config["voice_provider"] == "twilio"
    assert not config["configured"]["elevenlabs_api_key"]
    assert (await change(outbound_enabled="true")).status_code == 422
    assert (await change(outbound_daily_limit=201)).status_code == 422
    assert (await change(outbound_start_hour=7)).status_code == 422
    auth = {
        "enabled": True,
        "voice_enabled": True,
        "voice_language": "tg-TJ",
        "twilio_account_sid": "AC" + "2" * 32,
        "twilio_auth_token": "test-token",
        "voice_number": "+12025550183",
    }
    assert (await change(**auth)).status_code == 422
    assert (await change(**auth, voice_provider="elevenlabs")).status_code == 422
    secret = "secret-for-a-local-test"
    saved = await change(
        **auth,
        voice_provider="elevenlabs",
        elevenlabs_api_key=secret,
        elevenlabs_voice_id="testVoiceId123",
        outbound_enabled=True,
    )
    assert saved.status_code == 200, saved.text
    assert secret not in saved.text
    assert secret not in (await db_session.get(ReceptionSettings, test_clinic.id)).config
    assert saved.json()["data"]["configured"]["elevenlabs_api_key"] is True
    assert (await change(outbound_end_hour=9)).status_code == 422
    assert (await change(elevenlabs_api_key="")).status_code == 422
    revision = saved.json()["data"]["revision"]
    stopped = await change(voice_enabled=False, revision=revision)
    assert stopped.json()["data"]["outbound_enabled"] is False
    assert stopped.json()["data"]["revision"] != revision
    stale = await change(voice_enabled=True, outbound_enabled=True, revision=revision)
    assert stale.status_code == 409
    assert (await change(revision=None, outbound_enabled=True)).status_code == 409
    assert (await change(voice_enabled=True)).json()["data"]["outbound_enabled"] is False
    assert (await change(outbound_enabled=True)).json()["data"]["outbound_enabled"] is True
    assert (await change(enabled=False)).json()["data"]["outbound_enabled"] is False
    assert (await change(enabled=True)).json()["data"]["outbound_enabled"] is False


async def test_analytics_empty_range_and_permissions(client, auth_headers, test_clinic):
    assert (await client.get(BASE + "/analytics?days=10", headers=auth_headers)).status_code == 422
    assert (await client.get(BASE + "/analytics")).status_code in {401, 403}
    response = await client.get(BASE + "/analytics?days=90", headers=auth_headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert len(data["daily"]) == 90
    assert data["outbound"]["avg_duration_seconds"] is None
    assert data["inbound"]["booking_rate"] == data["outbound"]["confirmation_rate"] == 0
    assert data["inbound"]["total"] == data["outbound"]["total"] == 0


async def test_call_report_midnight_window_isolation_and_conversion(
    db_session, test_clinic, test_patient
):
    now = datetime(2026, 12, 15, 19, 15, tzinfo=UTC)
    other_id = uuid4()
    db_session.add(Clinic(id=other_id, name="Another clinic", tax_id="B12345679", address={}))
    await db_session.flush()
    for clinic, age, status in (
        (other_id, 0, "booked"),
        (test_clinic.id, 1, "booked"),
        (test_clinic.id, 20, "active"),
        (test_clinic.id, 6 * 1440 + 16, "handoff"),
    ):
        stamp = now - timedelta(minutes=age)
        db_session.add(
            ReceptionCallMetric(
                thread_id=uuid4(),
                clinic_id=clinic,
                language="tg-TJ",
                status=status,
                turns=3,
                started_at=stamp,
                last_turn_at=stamp,
            )
        )
    user_id = await db_session.scalar(
        select(ClinicMembership.user_id).where(ClinicMembership.clinic_id == test_clinic.id)
    )
    for index, (state, outcome, duration) in enumerate(
        (
            ("completed", "confirmed", 32),
            ("completed", "declined", 12),
            ("no-answer", "pending", 0),
            ("failed", "failed", None),
            ("skipped", "stale", None),
            ("queued", "pending", None),
        )
    ):
        start = now + timedelta(hours=index + 1)
        appointment = Appointment(
            clinic_id=test_clinic.id,
            patient_id=test_patient.id,
            professional_id=user_id,
            start_time=start,
            end_time=start + timedelta(minutes=30),
        )
        db_session.add(appointment)
        await db_session.flush()
        db_session.add(
            OutboundCall(
                clinic_id=test_clinic.id,
                patient_id=test_patient.id,
                appointment_id=appointment.id,
                scheduled_for=start,
                phone_key="not-a-phone",
                consent_revision=uuid4(),
                config_revision=uuid4(),
                language="ru-RU",
                state=state,
                outcome=outcome,
                duration_seconds=duration,
                created_at=now - timedelta(minutes=2),
            )
        )
    await db_session.flush()
    data = await report(db_session, test_clinic.id, ZoneInfo("Asia/Dushanbe"), 7, now=now)
    assert data["daily"][-1] == {
        "date": "2026-12-16",
        "inbound": 1,
        "booked": 1,
        "outbound": 4,
        "confirmed": 1,
    }
    assert data["daily"][-2]["inbound"] == 1
    inbound, outbound = data["inbound"], data["outbound"]
    assert inbound["by_language"] == {"tg-TJ": 2}
    assert inbound["closed"] == 1 and inbound["active"] == 0 and inbound["booking_rate"] == 50
    assert outbound["total"] == 4 and outbound["answered"] == 2
    assert outbound["confirmation_rate"] == 25
    assert outbound["no_response"] == outbound["declined"] == outbound["failed"] == 1
    assert outbound["avg_duration_seconds"] == 22
