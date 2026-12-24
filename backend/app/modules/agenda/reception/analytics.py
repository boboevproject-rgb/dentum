"""Clinic-local call reports. Aggregate in SQL, never load messages or participant data."""

from collections import Counter
from datetime import UTC, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import Date, case, cast, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from .models import ReceptionCallMetric, ReceptionThread
from .outbound_models import OutboundCall


async def log_turn(
    db: AsyncSession, thread: ReceptionThread, language: str, status: str, reason: str
) -> None:
    # Called only after signature, replay and turn checks, inside the same
    # transaction that persists the reply and possible booking.
    now = datetime.now(UTC)
    await db.execute(
        insert(ReceptionCallMetric)
        .values(
            thread_id=thread.id,
            clinic_id=thread.clinic_id,
            language=language,
            started_at=now,
            last_turn_at=now,
            turns=1,
            status=status,
            reason=reason,
        )
        .on_conflict_do_update(
            index_elements=[ReceptionCallMetric.thread_id],
            set_={
                "turns": ReceptionCallMetric.turns + 1,
                "last_turn_at": now,
                "status": status,
                "reason": reason,
            },
            where=ReceptionCallMetric.clinic_id == thread.clinic_id,
        )
    )


def _ratio(numerator: int, denominator: int) -> float:
    return round(100 * numerator / denominator, 1) if denominator else 0.0


async def report(
    db: AsyncSession, clinic_id: UUID, zone: ZoneInfo, days: int, *, now: datetime | None = None
) -> dict:
    now = now or datetime.now(UTC)
    today = now.astimezone(zone).date()
    first = today - timedelta(days=days - 1)
    start = datetime.combine(first, time.min, tzinfo=zone)
    daily = {
        first + timedelta(days=i): {
            "date": (first + timedelta(days=i)).isoformat(),
            "inbound": 0,
            "outbound": 0,
            "booked": 0,
            "confirmed": 0,
        }
        for i in range(days)
    }

    inbound = Counter()
    incoming_languages = Counter()
    reasons = Counter()
    metric = ReceptionCallMetric
    day = cast(func.timezone(zone.key, metric.started_at), Date)
    # Abandoned calls do not send another Gather. Do not present them as
    # ongoing indefinitely or infer a physical call duration from turn times.
    result = case(
        (
            (metric.status == "active") & (metric.last_turn_at < now - timedelta(minutes=10)),
            "closed",
        ),
        else_=metric.status,
    )
    rows = await db.execute(
        select(day, result, metric.language, metric.reason, func.count(), func.sum(metric.turns))
        .where(metric.clinic_id == clinic_id, metric.started_at >= start, metric.started_at <= now)
        .group_by(day, result, metric.language, metric.reason)
    )
    for date, status, language, reason, count, turns in rows:
        daily[date]["inbound"] += count
        if status == "booked":
            daily[date]["booked"] += count
        if status == "handoff":
            reasons[reason or "other"] += count
        incoming_languages[language] += count
        inbound["total"] += count
        inbound[status] += count
        inbound["turns"] += int(turns)

    outbound = Counter()
    outgoing_languages = Counter()
    call = OutboundCall
    day = cast(func.timezone(zone.key, call.created_at), Date)
    rows = await db.execute(
        select(
            day,
            call.state,
            call.outcome,
            call.language,
            func.count(),
            func.sum(call.duration_seconds),
            func.count(call.duration_seconds),
        )
        .where(
            call.clinic_id == clinic_id,
            call.created_at >= start,
            call.created_at <= now,
            call.state.notin_(("skipped", "queued")),
        )
        .group_by(day, call.state, call.outcome, call.language)
    )
    for date, state, outcome, language, count, seconds, durations in rows:
        daily[date]["outbound"] += count
        if outcome == "confirmed":
            daily[date]["confirmed"] += count
        if outcome == "pending":
            if state in {"busy", "no-answer", "completed"}:
                outcome = "no_response"
            elif state in {"failed", "canceled", "unknown"}:
                outcome = "failed"
        if state in {"in-progress", "completed"} or outcome in {
            "confirmed",
            "declined",
            "handoff",
            "opted_out",
        }:
            outbound["answered"] += count
            outbound["durations"] += durations
            outbound["seconds"] += int(seconds or 0)
        outgoing_languages[language] += count
        outbound["total"] += count
        outbound[outcome] += count

    return {
        "days": days,
        "timezone": zone.key,
        "daily": list(daily.values()),
        "inbound": {
            **{
                key: inbound[key]
                for key in ("total", "booked", "handoff", "active", "closed", "turns")
            },
            "avg_turns": round(inbound["turns"] / inbound["total"], 1) if inbound["total"] else 0,
            "booking_rate": _ratio(inbound["booked"], inbound["total"]),
            "by_language": dict(incoming_languages),
            "reasons": dict(reasons),
        },
        "outbound": {
            **{
                key: outbound[key]
                for key in (
                    "total",
                    "answered",
                    "confirmed",
                    "declined",
                    "handoff",
                    "opted_out",
                    "no_response",
                    "failed",
                    "pending",
                    "stale",
                )
            },
            "avg_duration_seconds": (
                round(outbound["seconds"] / outbound["durations"], 1)
                if outbound["durations"]
                else None
            ),
            "confirmation_rate": _ratio(outbound["confirmed"], outbound["total"]),
            "by_language": dict(outgoing_languages),
        },
    }
