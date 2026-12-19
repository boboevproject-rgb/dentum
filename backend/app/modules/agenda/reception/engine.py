"""Clinic-scoped intake for WhatsApp, Instagram and phone calls.

The language model can select published information or start scheduling. Every
booking step after that is deterministic. Only the final, explicit confirmation
may write to the database. Conversation state belongs to the server.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.models import Clinic

from .engine_intent import answer
from .engine_slots import NeedsStaffError, offers, reserve, timezone

_STOP = {"стоп", "хватит", "отписка", "отписаться", "не пишите", "stop", "unsubscribe"}
_YES = {
    "1",
    "один",
    "да",
    "подтверждаю",
    "да подтверждаю",
    "подтвердить",
    "yes",
    "confirm",
    "one",
    "i confirm",
}
_NO = {"нет", "отмена", "отменить", "не надо", "не подтверждаю", "no", "cancel"}
_CHOICE = {
    "один": "1",
    "первый": "1",
    "первое": "1",
    "one": "1",
    "first": "1",
    "два": "2",
    "второй": "2",
    "второе": "2",
    "two": "2",
    "second": "2",
    "три": "3",
    "третий": "3",
    "третье": "3",
    "three": "3",
    "third": "3",
}
_URGENT = re.compile(
    r"срочно|неотлож|не могу дышать|трудно дышать|задыха|кровотеч|не останавлива|"
    r"сильн\w* отек|без сознания|emergency|urgent|bleeding|breath|unconscious"
)
_MEDICAL = re.compile(
    r"\b(болит|болят|боль|ноет|гной|воспал|отек|опух|температур|травм|сломал|кров|"
    r"забол|таблет|лекарств|препарат|антибиот|доз|рецепт|беремен|аллерг|симптом|"
    r"диагноз|как леч|что делать|можно ли (мне )?(выпить|лечить|принимать)|что принять|назначен|выпить|"
    r"ache|toothache|pain|hurt|bleed|swoll|swell|infect|medication|medicine|drug|dose|"
    r"antibiotic|symptom|allerg|pregnan|prescri|diagnos|what should|can i take)"
)
_OPERATOR = re.compile(
    r"\b(оператор|регистрат|администратор|человек|перезвон|соединит|перенес|перенос|"
    r"отмен\w* (?:мо\w* )?(?:запис|прием|визит)|я (уже )?записан|мою запись|когда (мой|у меня) прием|"
    r"human|staff|operator|receptionist|call me|reschedule|cancel my|my appointment|"
    r"cancel (?:(?:a|the|an) )?(?:appointment|visit|booking))"
)
_BOOK = re.compile(
    r"\b(записат|запишите|запиши|записаться|заброниру|запись на|book\b|make an appointment)"
)
_GREET = re.compile(
    r"(здравствуй(те)?|привет|доброе утро|добрый (день|вечер)|алло|начать|старт|возобновить|hello|hi|start)"
)
_NAME = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*")
_PHONE = re.compile(r"\+[1-9][0-9]{6,14}")


def is_confirmation(text: str) -> bool:
    return "?" not in text and " ".join(text.split()).casefold().strip(" .!,?") in _YES


def clinical_reason(text: str) -> str:
    msg = " ".join(text.split()).casefold().replace("ё", "е")
    if _URGENT.search(msg):
        return "urgent"
    return "medical" if _MEDICAL.search(msg) else ""


def is_opt_out(text: str) -> bool:
    return " ".join(text.split()).casefold().strip(" .!,?") in _STOP


def _when(text: str, today: date) -> date | None:
    for days, markers in (
        (2, ("послезавтра", "day after tomorrow")),
        (1, ("завтра", "tomorrow")),
        (0, ("сегодня", "today")),
    ):
        if any(word in text for word in markers):
            return today + timedelta(days=days)
    for weekday, markers in enumerate(
        (
            ("понедельник", "monday"),
            ("вторник", "tuesday"),
            ("сред", "wednesday"),
            ("четверг", "thursday"),
            ("пятниц", "friday"),
            ("суббот", "saturday"),
            ("воскресень", "sunday"),
        )
    ):
        if any(re.search(r"\b" + word, text) for word in markers):
            return today + timedelta(days=(weekday - today.weekday()) % 7)
    if match := re.search(r"\b\d{4}-\d\d-\d\d\b", text):
        return date.fromisoformat(match[0])
    if match := re.search(r"\b(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?\b", text):
        return date(int(match[3] or today.year), int(match[2]), int(match[1]))
    return None


def _name(text: str) -> str | None:
    parts = re.sub(r"^(?:меня зовут|my name is)\s+", "", text.strip(" .!"), flags=re.I).split()
    if not 2 <= len(parts) <= 4 or len(text) > 100:
        return None
    if parts[0].casefold() in {
        "нет",
        "да",
        "когда",
        "сколько",
        "хочу",
        "мне",
        "можно",
        "what",
        "how",
        "yes",
        "no",
    }:
        return None
    if not all(2 <= len(part) <= 50 and _NAME.fullmatch(part) for part in parts):
        return None
    return " ".join(part.title() for part in parts)


def _label(slot: dict, lang: str, voice: bool) -> str:
    instant = datetime.fromisoformat(slot["start"]).astimezone(ZoneInfo(slot["zone"]))
    if lang == "en":
        return instant.strftime("%d %b at %H:%M")
    if voice:
        months = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
        return f"{instant.day} {months[instant.month - 1]} в {instant:%H:%M}"
    return instant.strftime("%d.%m в %H:%M")


async def respond(
    db: AsyncSession,
    *,
    clinic: Clinic,
    config: dict,
    channel: str,
    sender: str,
    text: str,
    state: dict,
    simulate: bool = False,
) -> dict:
    simulated = simulate or channel == "preview"
    voice = channel == "voice"
    now = datetime.now(UTC)
    text = " ".join(text.split())
    msg = text.casefold().replace("ё", "е").strip(" .!,?")
    lang = state.get("lang") or (
        "en"
        if (
            config.get("voice_language") == "en-US"
            if voice
            else re.fullmatch(r"[a-z][a-z '\-?]*", msg)
        )
        else "ru"
    )

    def say(ru: str, en: str) -> str:
        return en if lang == "en" else ru

    def reply(
        message: str, next_state: dict | None = None, status: str = "active", **extra
    ) -> dict:
        return {"text": message, "status": status, "state": next_state or {}, **extra}

    def handoff(reason: str) -> dict:
        messages = {
            "urgent": say(
                "При угрозе здоровью немедленно обратитесь в местную экстренную службу. Не ждите ответа клиники.",
                "In an emergency, contact local emergency services immediately. Do not wait for the clinic.",
            ),
            "medical": say(
                "На медицинские вопросы отвечает врач.", "Medical questions need a clinician."
            ),
            "no_slots": say("Не нашёл свободного времени.", "I could not find an open time."),
            "booking_review": say(
                "Не удалось подтвердить запись автоматически.", "I could not confirm automatically."
            ),
        }
        notice = say(
            "Передаю обращение сотруднику клиники.", "I'll pass your request to the clinic team."
        )
        if simulated:
            notice = say(
                "В рабочем режиме обращение получит сотрудник.",
                "In live mode the team would receive this request.",
            )
        return reply(
            (messages.get(reason, "") + " " + notice).strip(), status="handoff", reason=reason
        )

    def retry(message: str) -> dict:
        count = state.get("retries", 0) + 1
        if count > 2:
            return handoff("unsupported")
        return reply(message, {**state, "retries": count})

    async def choose(
        day: date | None = None, after: datetime | None = None, expired: bool = False
    ) -> dict:
        try:
            choices = await offers(db, clinic, config, now, day=day, after=after)
        except NeedsStaffError:
            if not simulated:
                raise
            choices = []
        if not choices and simulated:
            # Clearly marked examples. The preview channel can never call reserve().
            start = datetime.combine(
                day or now.astimezone(timezone(clinic)).date() + timedelta(days=1),
                datetime.min.time(),
                tzinfo=timezone(clinic),
            ) + timedelta(hours=10)
            if after:
                start = after + timedelta(hours=1)
            choices = [
                {"start": (start + timedelta(hours=i)).isoformat(), "zone": clinic.timezone}
                for i in range(3)
            ]
        if not choices:
            return handoff("no_slots")
        labels = [f"{i}. {_label(slot, lang, voice)}" for i, slot in enumerate(choices, 1)]
        prompt = [
            say("Выберите время по часам клиники.", "Choose a time in the clinic's local time.")
        ]
        if expired:
            prompt.insert(
                0,
                say(
                    "Предыдущее предложение больше не действует.", "The previous offer has expired."
                ),
            )
        if simulated:
            prompt.insert(
                0,
                say(
                    "Демонстрация. Время для примера, запись не создаётся.",
                    "Demo times. No appointment will be created.",
                ),
            )
        prompt.extend(labels)
        prompt.append(
            say(
                "Назовите или нажмите номер. Ещё варианты — 9. Оператор — 0."
                if voice
                else "Ответьте номером. Ещё варианты — 9. Оператор — 0.",
                "Choose a number. More times, 9. Staff, 0.",
            )
        )
        return reply(
            "\n".join(prompt),
            {
                "step": "choose",
                "lang": lang,
                "choices": choices,
                "simulated": simulated,
                "expires": (now + timedelta(minutes=15)).timestamp(),
                "day": day.isoformat() if day else None,
            },
        )

    def confirm(data: dict) -> dict:
        slot = _label(data["selected"], lang, voice)
        name = data["name"]
        summary = say(
            f"Консультация, {slot} по времени клиники. Пациент — {name}.",
            f"Consultation on {slot}, clinic time. Patient: {name}.",
        )
        question = say(
            "Для подтверждения скажите «Подтверждаю» или нажмите 1. Для отказа скажите «Нет».",
            "Say confirm or press 1 to book. Say no to decline.",
        )
        if not voice:
            question = say(
                "Для записи ответьте «Подтверждаю» или 1. Для отказа — «Нет».",
                "Reply confirm or 1 to book. Reply no to decline.",
            )
        return reply(f"{summary} {question}", {**data, "step": "confirm"})

    try:
        if is_opt_out(msg):
            return reply(
                say("Автоматические ответы отключены.", "Automated replies stopped."),
                status="closed",
                reason="opt_out",
            )
        if reason := clinical_reason(msg):
            return handoff(reason)
        if msg in {"0", "ноль", "нуль", "zero"} or _OPERATOR.search(msg):
            return handoff("operator")
        step = state.get("step")
        if msg in _NO:
            if not step:
                return handoff("operator")
            return reply(
                say("Новая запись не создана.", "No new appointment was made."),
                status="closed",
                reason="cancelled",
            )
        if not step and (not msg or _GREET.fullmatch(msg)):
            intro = (config.get("greeting") or "").strip()
            guide = say(
                "Я виртуальный администратор. Для записи нажмите 1 или скажите «Записаться». Для связи с сотрудником нажмите 0."
                if voice
                else "Я виртуальный администратор. Для записи ответьте 1. Для связи с сотрудником — 0. Можно задать вопрос о клинике.",
                "I'm a virtual receptionist. Choose 1 to book or 0 for staff, or ask about the clinic.",
            )
            return reply((intro + " " + guide).strip(), {"lang": lang})

        if not step or _BOOK.search(msg):
            if msg == "1" or _BOOK.search(msg):
                intent, fact = "book", ""
            else:
                intent, fact = await answer(config, msg)
            if intent == "faq":
                return reply(
                    fact
                    + " "
                    + say("Для записи — 1. Для связи с сотрудником — 0.", "To book, 1. Staff, 0."),
                    {"lang": lang},
                )
            if intent != "book":
                return handoff("unsupported")
            return await choose(_when(msg, now.astimezone(timezone(clinic)).date()))

        if state["simulated"] != simulated:
            return handoff("booking_review")
        if state["expires"] <= now.timestamp():
            return await choose(expired=True)
        data = {k: v for k, v in state.items() if k != "retries"}
        if step == "choose":
            choices = state["choices"]
            if msg in ("9", "еще", "другие", "more", "девять", "nine"):
                day = date.fromisoformat(state["day"]) if state.get("day") else None
                return await choose(day, after=datetime.fromisoformat(choices[-1]["start"]))
            choice = _CHOICE.get(msg, msg)
            if choice not in {"1", "2", "3"} or int(choice) > len(choices):
                if requested := _when(msg, now.astimezone(timezone(clinic)).date()):
                    return await choose(requested)
                return retry(
                    say(
                        "Выберите номер из списка или 0 для оператора.",
                        "Choose a listed number or 0 for staff.",
                    )
                )
            data["selected"] = data.pop("choices")[int(choice) - 1]
            data["step"] = "name"
            return reply(
                say(
                    "Назовите имя и фамилию пациента.",
                    "Please provide the patient's first and last name.",
                ),
                data,
            )

        if step == "name":
            name = _name(text)
            if not name:
                return retry(
                    say(
                        "Нужны имя и фамилия. Для оператора — 0.",
                        "Please give both names, or choose 0 for staff.",
                    )
                )
            data["name"] = name
            if channel in ("whatsapp", "voice") and _PHONE.fullmatch(sender):
                return confirm({**data, "phone": sender})
            if voice:
                return handoff("identity_review")
            data["step"] = "phone"
            return reply(
                say(
                    "Укажите телефон с кодом страны, начиная с +.",
                    "Enter your phone starting with + and country code.",
                ),
                data,
            )

        if step == "phone":
            phone = re.sub(r"[\s()\-]", "", text)
            if not _PHONE.fullmatch(phone):
                return retry(
                    say(
                        "Нужен номер с кодом страны, начиная с +.",
                        "Please include + and country code.",
                    )
                )
            return confirm({**data, "phone": phone})

        if step == "confirm":
            if not is_confirmation(text):
                return retry(
                    say(
                        "Подтвердите запись словом «Подтверждаю» или нажмите 1. Для отказа — «Нет».",
                        "Please say confirm or choose 1 to book. Say no to decline.",
                    )
                )
            if simulated:
                return reply(
                    say(
                        "Проверка завершена. Запись не создана.",
                        "Demo complete. No appointment was created.",
                    ),
                    status="closed",
                    reason="simulation",
                )
            appointment_id = await reserve(db, clinic, config, data)
            if not appointment_id:
                return await choose(expired=True)
            when = _label(state["selected"], lang, voice)
            return reply(
                say(
                    f"Вы записаны на консультацию {when} по времени клиники.",
                    f"Your consultation is booked for {when}, clinic time.",
                ),
                status="booked",
                appointment_id=appointment_id,
            )
    except NeedsStaffError as exc:
        return handoff(str(exc))
    except (KeyError, ValueError, IndexError, TypeError):
        # Unrecognized, stale or incomplete state never authorizes a write.
        return handoff("booking_review")
    return handoff("unsupported")
