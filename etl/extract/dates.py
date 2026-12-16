"""Даты подачи и готовности из одного сообщения чата.

Модель выписывает события с датами так, как они стоят в тексте, и прикладывает цитаты.
Код считает год и «вчера», проверяет цитаты и выбирает дату готовности. Решения 21, 29, 30 и 32–38 в docs/product/plan.md.
"""

import hashlib
import json
import re
from datetime import date, timedelta
from typing import Literal

from openai import OpenAI
from pydantic import BaseModel

from etl import llm
from etl.slots import cities

PROMPT_NAME = "v5"  # меняем вместе с промптом, под этим именем он стоит в лидерборде

PROMPT = """Ты читаешь одно сообщение из чата о шенгенских визах и выписываешь из него дату подачи и события после неё.
Отвечай только по тексту. Чего в сообщении нет, того не пиши: null лучше догадки.

Отчёт или нет (is_report):
- true, если человек рассказывает о подаче на шенгенскую визу, своей или семьи, с которой подавался, и документы уже сданы. «Подался, ещё жду» - тоже отчёт.
- Если человек назвал дату своей подачи, это отчёт, даже если он при этом о чём-то спрашивает.
- false, если это только вопрос, совет, план, чужая история или национальная виза. Тогда events - пустой список, refused = false, остальные поля null.
- Если подач несколько, бери последнюю, по которой есть результат. Результата нет ни у одной - последнюю.

Как записывать дату:
- text - дата ровно так, как она стоит в сообщении: «16.03», «29 мая», «сегодня», «в пятницу», «3 дня назад». Год не добавляй, ничего не пересчитывай.
- quote - короткий кусок сообщения, скопированный дословно. В нём есть эта дата и видно, к чему она относится.
- Примерный период («на днях», «неделю назад», «в начале мая») - не дата, пиши null.
- Даты поездки, коридор и срок визы не бери: «20/30», «виза с 05.10», «запрашивали 01.04-19.05».

submit - день, когда документы сдали в визовый центр. День передачи в консульство не подходит.

events - что было с паспортом и визой после подачи, по порядку. Каждое событие - отдельная запись: type, text и quote. Выписывай все события и не решай, какое главное.
- Только то, что уже случилось. Планы и обещания - не события: «доставку назначили на 20.05», «обещали привезти в пятницу».
- День назван один раз на несколько событий («18.05 утром вклеили, вечером сменился статус») - ставь его каждому из них.
- День события не назван - text = null. Дату подачи или другого события туда не подставляй.
- Статус держится несколько дней («с 10.05 и до сих пор») - бери первый день.
- Событий нет - пустой список.

type - что это за событие:
- «готов к выдаче» - пришло СМС, «готов к выдаче», «ready for collection», паспорт приехал в визовый центр, на склад или в пункт выдачи, его можно забирать.
- «отправлен курьером» - паспорт или документы отправили человеку, передали в доставку.
- «статус визового центра» - сменился статус на сайте визового центра (BLS, VMS, Almaviva, VFS), а на какой, не сказано.
- «забрал сам» - человек сам получил паспорт: «забрала», «получил».
- «вклеена или решение» - визу вклеили или проставили, названа дата на самой визе или дата решения: «решение от 12.05».
- «корзинка или EES» - «корзинка», «рассмотрено», ОК на сайте EES («еес»).
- «доставлен домой» - курьер привёз паспорт человеку.
- «отказ» - по этой подаче отказали.
- «другое» - всё остальное: документы передали в консульство, «processing at mission», «NOT OK» на EES, дозапрос.

city - город визового центра, куда сдавали документы. Не город, где человек живёт, и не город, куда привезли паспорт: «подавались в Казани, паспорт привезли в Уфу» - «Казань». Пиши полное название: «мск» - «Москва», «спб» - «Санкт-Петербург», «НН» - «Нижний Новгород». Не назван - null.
other_country - страна подачи, только если она отличается от страны чата, иначе null.
refused - true, если в визе отказали.

Пример сообщения:
Чат по стране: Испания
Дата сообщения: 2026-05-20, среда

Сдавали доки 7.04 в мск, 9.04 уехали в консульство. 18.05 вклеили, вчера пришла смс что можно забирать. Дали 15 дней с 01.06

Ответ:
{"is_report": true, "submit": {"text": "7.04", "quote": "Сдавали доки 7.04 в мск"}, "events": [{"type": "другое", "text": "9.04", "quote": "9.04 уехали в консульство"}, {"type": "вклеена или решение", "text": "18.05", "quote": "18.05 вклеили"}, {"type": "готов к выдаче", "text": "вчера", "quote": "вчера пришла смс что можно забирать"}], "city": "Москва", "other_country": null, "refused": false}"""

MESSAGE = """Чат по стране: {country}
Дата сообщения: {posted}, {weekday}

{text}"""

WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
# Начала слов, чтобы узнать их в любом падеже.
WEEKDAY_STEMS = ["понедельник", "вторник", "сред", "четверг", "пятниц", "суббот", "воскресен"]
TIMES_OF_DAY = ["утром", "с утра", "днем", "днём", "в обед", "вечером", "ночью"]
MONTH_STEMS = ["янв", "фев", "мар", "апр", "ма", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]

EventType = Literal[
    "готов к выдаче", "отправлен курьером", "статус визового центра",
    "забрал сам",
    "вклеена или решение", "корзинка или EES",
    "доставлен домой", "отказ", "другое",
]


class NamedDate(BaseModel):
    text: str
    quote: str


class Event(BaseModel):
    type: EventType
    text: str | None
    quote: str


# Ответ модели: даты ещё словами, как в сообщении.
class Answer(BaseModel):
    is_report: bool
    submit: NamedDate | None
    events: list[Event]
    city: str | None
    other_country: str | None
    refused: bool


# Версия меняется и от промпта, и от схемы: от обоих зависит ответ.
SCHEMA = json.dumps(Answer.model_json_schema(), ensure_ascii=False, sort_keys=True)
PROMPT_VERSION = hashlib.sha1((PROMPT + SCHEMA).encode()).hexdigest()[:8]


class Case(BaseModel):
    """Проверенный отчёт. В rejected лежит то, что код не принял, и причина."""
    is_report: bool
    submit: date | None = None
    ready: date | None = None
    event: EventType | None = None
    delivered: date | None = None
    city: str | None = None
    country: str | None = None
    refused: bool = False
    rejected: list[str] = []


def last_past_date(day: int, month: int, year: str | None, posted: date) -> date | None:
    """Дата не позже сообщения. Если год не написан, берём последнюю подходящую."""
    years = [posted.year, posted.year - 1]
    if year:
        years = [int(year) if len(year) == 4 else 2000 + int(year)]

    for y in years:
        try:
            found = date(y, month, day)
        except ValueError:
            continue
        if found <= posted:
            return found

    return None


def parse_date(text: str, posted: date, submit: date | None = None) -> date | None:
    """Переводит запись из сообщения в дату. Не получилось — None."""
    text = text.lower()

    numbers = re.search(r"(\d{1,2})[./](\d{1,2})(?:[./](\d{4}|\d{2}))?", text)
    if numbers:
        return last_past_date(int(numbers[1]), int(numbers[2]), numbers[3], posted)

    words = re.search(r"(\d{1,2})\s*([а-я]+)(?:\s+(\d{4}))?", text)
    if words:
        for month, stem in enumerate(MONTH_STEMS, start=1):
            if words[2].startswith(stem):
                return last_past_date(int(words[1]), month, words[3], posted)

    days_ago = re.search(r"(\d+)\s*(?:день|дня|дней)\s+назад", text)
    if days_ago:
        return posted - timedelta(days=int(days_ago[1]))

    day_number = re.search(r"на\s+(\d+)\D*день", text)
    if day_number and submit:
        return submit + timedelta(days=int(day_number[1]))

    if "позавчера" in text:
        return posted - timedelta(days=2)
    if "вчера" in text:
        return posted - timedelta(days=1)
    if "сегодня" in text:
        return posted

    for number, stem in enumerate(WEEKDAY_STEMS):
        if stem in text:
            return posted - timedelta(days=(posted.weekday() - number) % 7)

    return None


def normalize(text: str) -> str:
    return " ".join(text.lower().split())


def check_date(named: NamedDate | Event, message: str, posted: date,
               submit: date | None = None) -> tuple[date | None, str]:
    """Возвращает дату или причину, по которой её не приняли."""
    found = parse_date(named.text, posted, submit)

    if normalize(named.quote) not in normalize(message):
        return None, f"цитаты нет в сообщении: {named.quote}"
    # Не в цитате, а во всём сообщении: цитата может начаться уже после даты.
    if normalize(named.text) not in normalize(message):
        return None, f"даты нет в сообщении: {named.text}"
    if found is None:
        return None, f"не удалось разобрать дату: {named.text}"
    if found > posted:
        return None, f"дата позже сообщения: {named.text}"
    if submit and found <= submit:
        return None, f"дата не позже подачи: {named.text}"

    return found, ""


def choose_ready(events: list[tuple[date, EventType]]) -> tuple[date | None, EventType | None]:
    """Первый день, когда паспорт можно забрать. Группы идут по важности, берём первую непустую."""
    groups = [
        (["отказ"], min),
        (["готов к выдаче", "отправлен курьером", "статус визового центра"], min),
        (["забрал сам"], min),
        (["вклеена или решение", "корзинка или EES"], max),
    ]

    for types, pick in groups:
        found = [event for event in events if event[1] in types]
        if found:
            return pick(found, key=lambda event: event[0])

    return None, None


def check_answer(answer: Answer, text: str, posted: date, country: str) -> Case:
    """Считает даты, отбрасывает те, которых нет в сообщении, и выбирает дату готовности."""
    if not answer.is_report:
        return Case(is_report=False)

    case = Case(is_report=True, country=answer.other_country or country, refused=answer.refused)

    if answer.city:
        case.city = cities.normalize(answer.city)
        if case.city is None:
            case.rejected.append(f"город: нет в списке городов подачи: {answer.city}")

    if answer.submit:
        case.submit, problem = check_date(answer.submit, text, posted)
        if problem:
            case.rejected.append(f"подача: {problem}")

    events = []
    previous_day = None
    for event in answer.events:
        if event.text is None:
            # «18.05 вклеили, вечером сменился статус»: день назван один раз, у предыдущего события.
            same_day = any(word in event.quote.lower() for word in TIMES_OF_DAY)
            if previous_day and same_day and normalize(event.quote) in normalize(text):
                events.append((previous_day, event.type))
            continue

        found, problem = check_date(event, text, posted, case.submit)
        if problem:
            case.rejected.append(f"{event.type}: {problem}")
        else:
            events.append((found, event.type))
        previous_day = found

    case.ready, case.event = choose_ready(events)

    delivered = [found for found, event_type in events if event_type == "доставлен домой"]
    if delivered:
        case.delivered = min(delivered)

    return case


def ask_model(client: OpenAI, model: str, text: str, posted: date, country: str, item_id: str) -> Answer:
    message = MESSAGE.format(country=country, posted=posted, weekday=WEEKDAYS[posted.weekday()], text=text)
    return llm.ask(client, model, PROMPT, message, Answer, PROMPT_VERSION, item_id)


def extract(client: OpenAI, model: str, text: str, posted: date, country: str, item_id: str) -> Case:
    answer = ask_model(client, model, text, posted, country, item_id)
    return check_answer(answer, text, posted, country)
