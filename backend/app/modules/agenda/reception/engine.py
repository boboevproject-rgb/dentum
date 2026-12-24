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

_STOP = {
    "стоп",
    "хватит",
    "отписка",
    "отписаться",
    "не пишите",
    "stop",
    "unsubscribe",
    "бас",
    "қатъ кунед",
    "нанависед",
    "занг назанед",
}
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
    "як",
    "ҳа",
    "бале",
    "тасдиқ мекунам",
    "бале тасдиқ мекунам",
    "ҳа тасдиқ мекунам",
}
_NO = {
    "нет",
    "отмена",
    "отменить",
    "не надо",
    "не подтверждаю",
    "no",
    "cancel",
    "не",
    "нест",
    "намехоҳам",
    "рад мекунам",
    "тасдиқ намекунам",
    "бекор кунед",
}
_CHOICE = {
    "як": "1",
    "якум": "1",
    "аввал": "1",
    "ду": "2",
    "дуюм": "2",
    "се": "3",
    "сеюм": "3",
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
    r"фаврӣ|фавран|таъҷилӣ|ёрии таъҷил|нафас (?:гирифта наметавон|танг|намегир|кашидан душвор)|"
    r"беҳуш|хунрав|хун (?:меравад|намемонад|қатъ намешавад)|"
    r"срочно|неотлож|не могу дышать|трудно дышать|задыха|кровотеч|не останавлива|"
    r"сильн\w* отек|без сознания|emergency|urgent|bleeding|breath|unconscious"
)
_MEDICAL = re.compile(
    r"дард|варам|илтиҳоб|ҳарорат|таб дорам|захм|шикаст|хун|дору|ҳаб|чирк|ҳомила|беморӣ|"
    r"ташхис|табобат кунам|чӣ кор кунам|чӣ бинӯшам|аломат|"
    r"\b(болит|болят|боль|ноет|гной|воспал|отек|опух|температур|травм|сломал|кров|"
    r"забол|таблет|лекарств|препарат|антибиот|доз|рецепт|беремен|аллерг|симптом|"
    r"диагноз|как леч|что делать|можно ли (мне )?(выпить|лечить|принимать)|что принять|назначен|выпить|"
    r"ache|toothache|pain|hurt|bleed|swoll|swell|infect|medication|medicine|drug|dose|"
    r"antibiotic|symptom|allerg|pregnan|prescri|diagnos|what should|can i take)"
)
_OPERATOR = re.compile(
    r"корманд|маъмур|одам|пайваст кун|занг занед|қабулам|вақтамро|иваз кун|"
    r"бекор кардани қабул|бекор кардани навбат|навбатам|"
    r"\b(оператор|регистрат|администратор|человек|перезвон|соединит|перенес|перенос|"
    r"отмен\w* (?:мо\w* )?(?:запис|прием|визит)|я (уже )?записан|мою запись|когда (мой|у меня) прием|"
    r"human|staff|operator|receptionist|call me|reschedule|cancel my|my appointment|"
    r"cancel (?:(?:a|the|an) )?(?:appointment|visit|booking))"
)
_BOOK = re.compile(
    r"\b(записат|запишите|запиши|записаться|заброниру|запись на|book\b|make an appointment|"
    r"навбат (?:мехоҳам|гир|бигир)|номнавис|сабт (?:кун|шав)|ба қабул (?:оян|биё|рав|даро))"
)
_GREET = re.compile(
    r"(здравствуй(те)?|привет|доброе утро|добрый (день|вечер)|алло|начать|старт|возобновить|hello|hi|start|"
    r"салом|ассалому алайкум|субҳ ба хайр|оғоз|аз нав)"
)
_TAJIK = re.compile(r"[ҷқҳғӯӣ]|\b(салом|ман|навбат|нарх|суроға|куҷо|фардо|дандон|чанд|соат)\b")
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
        (2, ("послезавтра", "day after tomorrow", "пасфардо")),
        (1, ("завтра", "tomorrow", "фардо")),
        (0, ("сегодня", "today", "имрӯз")),
    ):
        if any(word in text for word in markers):
            return today + timedelta(days=days)
    for weekday, markers in enumerate(
        (
            ("понедельник", "monday", "душанбе"),
            ("вторник", "tuesday", "сешанбе"),
            ("сред", "wednesday", "чоршанбе"),
            ("четверг", "thursday", "панҷшанбе"),
            ("пятниц", "friday", "ҷумъа"),
            ("суббот", "saturday", "шанбе"),
            ("воскресень", "sunday", "якшанбе"),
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
    parts = re.sub(
        r"^(?:меня зовут|my name is|номи ман|ман)\s+", "", text.strip(" .!"), flags=re.I
    ).split()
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
        "ҳа",
        "бале",
        "тасдиқ",
        "не",
        "мехоҳам",
        "чӣ",
        "кай",
        "чанд",
        "нарх",
    }:
        return None
    if not all(2 <= len(part) <= 50 and _NAME.fullmatch(part) for part in parts):
        return None
    return " ".join(part.title() for part in parts)


def _label(slot: dict, lang: str, voice: bool) -> str:
    instant = datetime.fromisoformat(slot["start"]).astimezone(ZoneInfo(slot["zone"]))
    if lang == "en":
        return instant.strftime("%d %b at %H:%M")
    if lang == "tg":
        months = "январ феврал март апрел май июн июл август сентябр октябр ноябр декабр".split()
        return f"{instant.day} {months[instant.month - 1]}, соати {instant:%H:%M}"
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
    lang = state.get("lang")
    if not lang:
        if voice or (simulated and config.get("voice_language") == "tg-TJ"):
            lang = {"tg-TJ": "tg", "en-US": "en"}.get(config.get("voice_language"), "ru")
        elif _TAJIK.search(msg):
            lang = "tg"
        else:
            lang = "en" if re.fullmatch(r"[a-z][a-z '\-?]*", msg) else "ru"

    def say(ru: str, en: str, tg: str) -> str:
        return tg if lang == "tg" else en if lang == "en" else ru

    def reply(
        message: str, next_state: dict | None = None, status: str = "active", **extra
    ) -> dict:
        return {"text": message, "status": status, "state": next_state or {}, **extra}

    def handoff(reason: str) -> dict:
        messages = {
            "urgent": say(
                "При угрозе здоровью немедленно обратитесь в местную экстренную службу. Не ждите ответа клиники.",
                "In an emergency, contact local emergency services immediately. Do not wait for the clinic.",
                "Дар ҳолати фавқулода фавран ба хадамоти ёрии таъҷилӣ муроҷиат кунед. Ҷавоби клиникаро интизор нашавед.",
            ),
            "medical": say(
                "На медицинские вопросы отвечает врач.",
                "Medical questions need a clinician.",
                "Ба саволҳои тиббӣ духтур ҷавоб медиҳад.",
            ),
            "no_slots": say(
                "Не нашёл свободного времени.",
                "I could not find an open time.",
                "Вақти холӣ ёфт нашуд.",
            ),
            "booking_review": say(
                "Не удалось подтвердить запись автоматически.",
                "I could not confirm automatically.",
                "Навбат ба таври худкор тасдиқ нашуд.",
            ),
        }
        notice = say(
            "Передаю обращение сотруднику клиники.",
            "I'll pass your request to the clinic team.",
            "Дархости шуморо ба корманди клиника месупорам.",
        )
        if simulated:
            notice = say(
                "В рабочем режиме обращение получит сотрудник.",
                "In live mode the team would receive this request.",
                "Дар ҳолати корӣ дархостро корманди клиника мегирад.",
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
            say(
                "Выберите время по часам клиники.",
                "Choose a time in the clinic's local time.",
                "Вақтро аз рӯи соати маҳаллии клиника интихоб кунед.",
            )
        ]
        if expired:
            prompt.insert(
                0,
                say(
                    "Предыдущее предложение больше не действует.",
                    "The previous offer has expired.",
                    "Муҳлати пешниҳоди пешина гузашт.",
                ),
            )
        if simulated:
            prompt.insert(
                0,
                say(
                    "Демонстрация. Время для примера, запись не создаётся.",
                    "Demo times. No appointment will be created.",
                    "Ин вақтҳо барои намунаанд. Навбат сабт намешавад.",
                ),
            )
        prompt.extend(labels)
        prompt.append(
            say(
                "Назовите или нажмите номер. Ещё варианты — 9. Оператор — 0."
                if voice
                else "Ответьте номером. Ещё варианты — 9. Оператор — 0.",
                "Choose a number. More times, 9. Staff, 0.",
                "Рақами вақтро интихоб кунед. Барои вақтҳои дигар 9, барои корманд 0.",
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
            f"Машварат {slot} бо вақти клиника. Бемор — {name}.",
        )
        if voice and config.get("voice_provider") == "elevenlabs":
            # A second provider must not receive the patient's name in TTS.
            summary = say(
                f"Консультация, {slot} по времени клиники.",
                f"Consultation on {slot}, clinic time.",
                f"Машварат {slot} бо вақти клиника.",
            )
        question = say(
            "Для подтверждения скажите «Подтверждаю» или нажмите 1. Для отказа скажите «Нет».",
            "Say confirm or press 1 to book. Say no to decline.",
            "Барои тасдиқи навбат «Тасдиқ мекунам» гӯед ё тугмаи якро пахш кунед. Барои рад кардан «Не» гӯед.",
        )
        if not voice:
            question = say(
                "Для записи ответьте «Подтверждаю» или 1. Для отказа — «Нет».",
                "Reply confirm or 1 to book. Reply no to decline.",
                "Барои тасдиқи навбат «Тасдиқ мекунам» ё 1 нависед. Барои рад кардан «Не» нависед.",
            )
        return reply(f"{summary} {question}", {**data, "step": "confirm"})

    try:
        if is_opt_out(msg):
            return reply(
                say(
                    "Автоматические ответы отключены.",
                    "Automated replies stopped.",
                    "Ҷавобҳои худкор қатъ шуданд.",
                ),
                status="closed",
                reason="opt_out",
            )
        if reason := clinical_reason(msg):
            return handoff(reason)
        if msg in {"0", "ноль", "нуль", "zero", "сифр"} or _OPERATOR.search(msg):
            return handoff("operator")
        step = state.get("step")
        if msg in _NO:
            if not step:
                return handoff("operator")
            return reply(
                say(
                    "Новая запись не создана.",
                    "No new appointment was made.",
                    "Навбати нав сабт нашуд.",
                ),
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
                "Ман ёвари маҷозии клиника ҳастам. Барои гирифтани навбат рақами якро интихоб кунед. Барои суҳбат бо корманд рақами сифрро интихоб кунед. Пас аз садо савол диҳед."
                if voice
                else "Ман ёвари маҷозии клиника ҳастам. Барои навбат 1, барои суҳбат бо корманд 0 нависед. Метавонед дар бораи клиника савол диҳед.",
            )
            return reply((intro + " " + guide).strip(), {"lang": lang})

        if not step or _BOOK.search(msg):
            if msg in {"1", "як", "один", "one"} or _BOOK.search(msg):
                intent, fact = "book", ""
            else:
                intent, fact = await answer(config, msg)
            if intent == "faq":
                return reply(
                    fact
                    + " "
                    + say(
                        "Для записи — 1. Для связи с сотрудником — 0.",
                        "To book, 1. Staff, 0.",
                        "Барои навбат 1, барои суҳбат бо корманд 0.",
                    ),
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
            if msg in (
                "9",
                "еще",
                "другие",
                "more",
                "девять",
                "nine",
                "нуҳ",
                "нӯҳ",
                "дигар",
                "боз",
            ):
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
                        "Рақамро аз рӯйхат интихоб кунед ё барои суҳбат бо корманд 0-ро пахш кунед.",
                    )
                )
            data["selected"] = data.pop("choices")[int(choice) - 1]
            data["step"] = "name"
            return reply(
                say(
                    "Назовите имя и фамилию пациента.",
                    "Please provide the patient's first and last name.",
                    "Ном ва насаби беморро гӯед." if voice else "Ном ва насаби беморро нависед.",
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
                        "Ном ва насаб лозим аст. Барои суҳбат бо корманд 0-ро интихоб кунед.",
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
                    "Рақами телефонро бо аломати + ва рамзи кишвар нависед.",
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
                        "Рақам бояд бо + ва рамзи кишвар оғоз шавад.",
                    )
                )
            return confirm({**data, "phone": phone})

        if step == "confirm":
            if not is_confirmation(text):
                return retry(
                    say(
                        "Подтвердите запись словом «Подтверждаю» или нажмите 1. Для отказа — «Нет».",
                        "Please say confirm or choose 1 to book. Say no to decline.",
                        "Барои тасдиқ «Тасдиқ мекунам» ё 1, барои рад кардан «Не».",
                    )
                )
            if simulated:
                return reply(
                    say(
                        "Проверка завершена. Запись не создана.",
                        "Demo complete. No appointment was created.",
                        "Санҷиш ба анҷом расид. Навбат сабт нашуд.",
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
                    f"Шумо ба машварат барои {when} бо вақти клиника сабт шудед.",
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
