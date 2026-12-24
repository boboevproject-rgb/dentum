"""Durable Meta inbox, per-sender serialization and encrypted short-lived state."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.models import Clinic
from app.database import async_session_maker

from . import channels, engine, transcription
from .models import ReceptionCallMetric, ReceptionEvent, ReceptionThread
from .recordings import purge_recordings
from .settings import opaque, pack, read, unpack

logger = logging.getLogger(__name__)
STAFF = "Передаю обращение сотруднику клиники."
RESUME = {"старт", "начать", "start", "возобновить", "оғоз", "аз нав"}


async def thread_for(
    db: AsyncSession, clinic_id: UUID, channel: str, identity: str, *, lock: bool = True
) -> ReceptionThread:
    peer = opaque(clinic_id, channel, identity)
    await db.execute(
        insert(ReceptionThread)
        .values(id=uuid4(), clinic_id=clinic_id, channel=channel, peer=peer)
        .on_conflict_do_nothing(constraint="uq_reception_peer")
    )
    query = select(ReceptionThread).where(
        ReceptionThread.clinic_id == clinic_id,
        ReceptionThread.channel == channel,
        ReceptionThread.peer == peer,
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return (await db.scalars(query)).one()


async def queue(
    db: AsyncSession, clinic_id: UUID, config: dict, incoming: list[channels.Incoming]
) -> None:
    # Consistent lock order also covers batched deliveries spanning multiple senders.
    for item in sorted(incoming, key=lambda e: (e.sender, e.timestamp)):
        thread = await thread_for(db, clinic_id, item.channel, item.sender, lock=False)
        await db.execute(
            insert(ReceptionEvent)
            .values(
                id=uuid4(),
                clinic_id=clinic_id,
                channel=item.channel,
                thread_id=thread.id,
                event_key=opaque(clinic_id, item.channel, item.event_id),
                status="pending",
                created_at=datetime.now(UTC),
                payload=pack(
                    {
                        "sender": item.sender,
                        "text": item.text,
                        "audio_ref": item.audio_ref,
                        "audio_mime": item.audio_mime,
                        "unsupported": item.unsupported,
                        "timestamp": item.timestamp,
                        "revision": config["revision"],
                    }
                ),
            )
            .on_conflict_do_nothing(constraint="uq_reception_event")
        )


def remember(
    thread: ReceptionThread, config: dict, answer: dict, sender: str, text: str, **extra
) -> None:
    thread.updated_at = datetime.now(UTC)
    thread.status = answer["status"]
    thread.reason = answer.get("reason", "")
    snapshot = {"revision": config.get("revision"), "state": answer.get("state", {}), **extra}
    if thread.status == "handoff":
        snapshot.update(sender=sender, text=text[:1000])
    thread.payload = pack(snapshot) if thread.status in ("active", "handoff") else ""


def handoff(reason: str) -> dict:
    return {"text": STAFF, "state": {}, "status": "handoff", "reason": reason}


def _follow_up(thread: ReceptionThread, text: str) -> None:
    """Keep new patient details visible while a staff member owns the conversation."""
    if engine.is_opt_out(text):
        # Closing the ticket must not restart automatic replies.
        thread.reason = "opt_out"
        return
    if not text or thread.reason == "opt_out":
        return
    details = unpack(thread.payload)
    history = (details.get("text", "") + "\n" + text).strip()
    if len(history) > 4000:
        history = history[:1000] + "\n…\n" + history[-2997:]
    details["text"] = history
    thread.payload = pack(details)
    thread.updated_at = datetime.now(UTC)
    if thread.reason != "urgent" and (reason := engine.clinical_reason(text)):
        thread.reason = reason


async def answer_for(
    db: AsyncSession,
    thread: ReceptionThread,
    config: dict,
    sender: str,
    text: str,
    *,
    simulate: bool = False,
) -> dict:
    current = unpack(thread.payload)
    state = current.get("state", {}) if current.get("revision") == config.get("revision") else {}
    if thread.updated_at < datetime.now(UTC) - timedelta(minutes=30):
        state = {}
    clinic = await db.get(Clinic, thread.clinic_id)
    try:
        async with db.begin_nested():
            return await engine.respond(
                db,
                clinic=clinic,
                config=config,
                channel=thread.channel,
                sender=sender,
                text=text,
                state=state,
                simulate=simulate,
            )
    except Exception as exc:
        logger.warning("Reception turn needs staff (%s)", type(exc).__name__)
        return handoff("error")


@dataclass(frozen=True, repr=False)
class VoiceNote:
    event_id: UUID
    config: dict
    channel: str
    reference: str
    mime: str


# Keep the database pool free while downloading/transcribing voice notes.
# An in-flight note holds its place in the sender's queue, not a DB lock.
_audio_slots = asyncio.Semaphore(2)


async def _recognize(note: VoiceNote) -> None:
    transcript = ""
    try:
        async with asyncio.timeout(55), _audio_slots:
            audio, mime = await channels.fetch_audio(
                note.config, note.channel, note.reference, note.mime
            )
            async with async_session_maker() as db:
                event = await db.get(ReceptionEvent, note.event_id)
                if not event or event.status != "transcribing":
                    return
                current = await read(db, event.clinic_id)
            if current.get("revision") == note.config["revision"]:
                transcript = (await transcription.transcribe(note.config, audio, mime)).strip()
    except Exception as exc:
        # Even the URL in a provider exception can contain a signed download token.
        logger.warning("Voice note needs staff (%s)", type(exc).__name__)
    async with async_session_maker.begin() as db:
        event = await db.get(
            ReceptionEvent, note.event_id, with_for_update=True, populate_existing=True
        )
        if not event or event.status != "transcribing":
            return
        data = unpack(event.payload)
        data.pop("audio_ref", None)
        data.pop("audio_mime", None)
        data["voice_note"] = True
        if 0 < len(transcript) <= 1000:
            data["text"] = transcript
        else:
            data["audio_error"] = "transcription_failed"
        event.payload, event.status = pack(data), "pending"


async def _next(
    db: AsyncSession, thread_id: UUID, expected_event: UUID | None = None
) -> tuple[UUID, dict, str, str, int] | VoiceNote | None:
    thread = await db.scalar(
        select(ReceptionThread)
        .where(ReceptionThread.id == thread_id)
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    )
    if not thread:
        return None
    event = await db.scalar(
        select(ReceptionEvent)
        .where(
            ReceptionEvent.thread_id == thread.id,
            ReceptionEvent.clinic_id == thread.clinic_id,
            ReceptionEvent.status.in_(["pending", "sending", "transcribing"]),
        )
        .order_by(ReceptionEvent.created_at, ReceptionEvent.id)
        .limit(1)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not event or (expected_event and event.id != expected_event):
        return None
    cfg = await read(db, event.clinic_id)
    data = unpack(event.payload)
    sender, text = data["sender"], data["text"]
    if event.status == "sending":
        # If the process died during POST we cannot know whether Meta received it.
        # Escalate to staff rather than sending a second confirmation.
        if event.created_at < datetime.now(UTC) - timedelta(minutes=5):
            remember(thread, cfg, handoff("delivery_failed"), sender, text)
            event.status, event.payload = "failed", ""
        return None
    if (
        not cfg.get("enabled")
        or not cfg.get(event.channel + "_enabled")
        or data["revision"] != cfg.get("revision")
    ):
        event.status, event.payload = "discarded", ""
        return None
    if data["timestamp"] < datetime.now(UTC).timestamp() - 86400:
        remember(thread, cfg, handoff("delivery_failed"), sender, text)
        event.status, event.payload = "expired", ""
        return None
    if event.status == "transcribing":
        if data.get("started_at", 0) > datetime.now(UTC).timestamp() - 180:
            return None
        # An interrupted transcription must not get charged twice.
        data["audio_error"] = "transcription_failed"
    if thread.status == "handoff":
        _follow_up(thread, text or ("[Голосовое сообщение]" if data.get("audio_ref") else ""))
    if thread.status == "handoff" or (
        thread.reason == "opt_out" and text.strip().lower() not in RESUME
    ):
        event.status, event.payload = "muted", ""
        return None
    if thread.reason == "opt_out":
        text = {"start": "hello", "оғоз": "салом", "аз нав": "салом"}.get(
            text.strip().lower(), "привет"
        )
    if data.get("audio_error"):
        answer = handoff(data["audio_error"])
    elif data.get("audio_ref"):
        if not (cfg.get("transcribe_enabled") and cfg.get("openai_api_key")):
            answer = handoff("audio_disabled")
        else:
            data["started_at"] = datetime.now(UTC).timestamp()
            event.status, event.payload = "transcribing", pack(data)
            return VoiceNote(
                event.id, cfg, event.channel, data["audio_ref"], data.get("audio_mime", "")
            )
    elif data["unsupported"]:
        answer = handoff("unsupported")
    else:
        # A delayed slot number or a batch of messages arriving before the
        # summary was sent is not a response to the confirmation prompt.
        # Pass an empty answer to repeat the question without booking.
        previous = unpack(thread.payload)
        confirming = previous.get("state", {}).get("step") == "confirm" and engine.is_confirmation(
            text
        )
        if confirming and data.get("voice_note"):
            # Only a typed reply can authorize a booking in a messaging channel.
            answer = {
                "status": "active",
                "state": previous["state"],
                "text": {
                    "tg": "Барои тасдиқ «Тасдиқ мекунам» нависед. Барои рад кардан «Не» нависед.",
                    "en": "Please type confirm to book, or no to decline.",
                }.get(
                    previous["state"].get("lang"),
                    "Пожалуйста, отправьте «Подтверждаю» текстом. Для отказа напишите «Нет».",
                ),
            }
        else:
            sent_at = previous.get("prompt_sent_at")
            if confirming and (
                not sent_at or min(data["timestamp"], event.created_at.timestamp()) <= sent_at
            ):
                text = ""
            answer = await answer_for(db, thread, cfg, sender, text)
    remember(thread, cfg, answer, sender, text)
    event.status = "sending"
    return event.id, cfg, sender, answer["text"], data["timestamp"]


async def _process(thread_id: UUID) -> None:
    # A confirmation may only leave the clinic after the appointment commit succeeds.
    async with async_session_maker.begin() as db:
        work = await _next(db, thread_id)
    if isinstance(work, VoiceNote):
        await _recognize(work)
        async with async_session_maker.begin() as db:
            work = await _next(db, thread_id, work.event_id)
    if not work or isinstance(work, VoiceNote):
        return
    event_id, cfg, sender, reply, ts = work
    async with async_session_maker.begin() as db:
        thread = await db.get(
            ReceptionThread, thread_id, with_for_update=True, populate_existing=True
        )
        event = await db.get(ReceptionEvent, event_id, with_for_update=True, populate_existing=True)
        if not event or event.status != "sending":
            return
        latest = await read(db, event.clinic_id)
        try:
            if latest.get("revision") != cfg["revision"] or not latest.get("enabled"):
                raise channels.ChannelError("configuration_changed")
            await channels.send_reply(cfg, event.channel, sender, reply, timestamp=ts)
            event.status = "done"
            if thread and thread.status == "active":
                snapshot = unpack(thread.payload)
                if snapshot.get("state", {}).get("step") == "confirm":
                    snapshot["prompt_sent_at"] = datetime.now(UTC).timestamp()
                    thread.payload = pack(snapshot)
        except Exception as exc:
            logger.warning("Reception delivery needs staff (%s)", type(exc).__name__)
            event.status = "failed"
            if thread and thread.reason != "opt_out":
                remember(
                    thread, cfg, handoff("delivery_failed"), sender, unpack(event.payload)["text"]
                )
        event.payload = ""


async def drain() -> None:
    """The periodic scheduler also drains messages after restarts."""
    async with async_session_maker() as db:
        ids = (
            await db.scalars(
                select(ReceptionEvent.thread_id)
                .where(ReceptionEvent.status == "pending")
                .order_by(ReceptionEvent.created_at)
                .limit(30)
            )
        ).all()
    for thread_id in ids:
        try:
            await _process(thread_id)
        except Exception as exc:
            logger.warning("Reception inbox postponed (%s)", type(exc).__name__)


async def maintain() -> None:
    now = datetime.now(UTC)
    async with async_session_maker() as db:
        stuck = (
            await db.scalars(
                select(ReceptionEvent.thread_id)
                .where(
                    ReceptionEvent.status.in_(("sending", "transcribing")),
                    ReceptionEvent.created_at < now - timedelta(minutes=5),
                )
                .limit(30)
            )
        ).all()
    for thread_id in stuck:
        await _process(thread_id)
    await drain()
    async with async_session_maker.begin() as db:
        await db.execute(
            delete(ReceptionCallMetric).where(
                ReceptionCallMetric.started_at < now - timedelta(days=92)
            )
        )
        await db.execute(
            delete(ReceptionEvent).where(
                ReceptionEvent.channel == "voice_media",
                ReceptionEvent.created_at < now - timedelta(minutes=3),
            )
        )
        await db.execute(
            delete(ReceptionEvent).where(
                ReceptionEvent.created_at < now - timedelta(days=2),
                ReceptionEvent.status.notin_(("pending", "sending", "transcribing")),
            )
        )
        await db.execute(
            update(ReceptionThread)
            .where(
                ReceptionThread.reason == "opt_out",
                ReceptionThread.status == "handoff",
                ReceptionThread.updated_at < now - timedelta(days=14),
            )
            .values(status="closed", payload="")
        )
        await db.execute(
            delete(ReceptionThread).where(
                ReceptionThread.reason != "opt_out",
                ~ReceptionThread.id.in_(select(ReceptionEvent.thread_id)),
                (
                    (ReceptionThread.status != "handoff")
                    & (ReceptionThread.updated_at < now - timedelta(hours=2))
                )
                | (ReceptionThread.updated_at < now - timedelta(days=14)),
            )
        )
    await purge_recordings()
