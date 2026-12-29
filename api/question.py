"""Разбор вопроса из чата: модель достаёт тему, страну, город подачи и дату поездки, на вопрос не отвечает.

Разговор сервер не хранит: поля уходят вместе с ответом, интерфейс присылает их со следующим вопросом.
"""

import calendar
import hashlib
import json
import re
from datetime import date
from typing import Literal

from openai import OpenAI
from pydantic import BaseModel, Field

from api import terms
from etl import llm
from etl.extract.run import MODEL

PROMPT = """Ты читаешь вопрос человека о шенгенской визе и выписываешь из него поля. На сам вопрос не отвечай.
Чего в вопросе нет, того не пиши: null лучше догадки.

topic - о чём вопрос:
- «срок» - сколько ждать визу или паспорт после подачи, когда подавать документы, успеет ли человек к поездке. Человек просто назвал страну, город или дату, даже одним словом: «Испания», «хочу в Грецию, подаюсь в Омске», - тоже «срок». «Сколько ждать» без слов о записи или слоте - тоже «срок».
- «слот» - сколько ждать запись на подачу, как поймать слот.
- «города» - где или откуда можно подать документы, в каких городах их принимают, какие города есть, какой список городов.
- «о чате» - что чат умеет, какие страны знает, откуда у него цифры.
- «привет» - только здоровается.
- «спасибо» - только благодарит или говорит, что всё понял.
- «пока» - только прощается.
- «другое» - всё остальное: документы, отказы, шансы получить визу, разговор не о визах.

country - страна, куда нужна виза, в именительном падеже: «во Францию» - «Франция». «Испанская виза» - «Испания». Назван только город или курорт за границей - пиши его страну: «в Рим» - «Италия». Спрашивают, какие есть данные «по Испании», - тоже пиши страну.
city - место, где человек подаёт документы, полное название в именительном падеже: «в Питере» - «Санкт-Петербург», «мск» - «Москва». Сказано только, где человек живёт, - бери это место. Обычно это город в России, но бывает и другая страна: «из Грузии» - «Грузия». Смотри на вопрос: куда человек едет - «в Лиссабон», «в Стокгольм» - это country, а где или откуда подаётся - «в Тбилиси», «из Тбилиси» - это city.
trip_day, trip_month - число и номер месяца, когда начинается поездка: «еду 10 марта» - 10 и 3. Назван только месяц - trip_day = null. Дата подачи документов - не поездка.
submit_day, submit_month - число и номер месяца, когда человек подаёт документы или уже подал: «подача 14 мая» - 14 и 5, «сдал 8 июня» - 8 и 6. Назван только месяц - submit_day = null. Неделю назад, вчера и другие слова без числа и месяца - null.

Пример вопроса:
Хочу в Барселону на майские, с 1 мая, живу в Казани. Когда подаваться?

Ответ:
{"topic": "срок", "country": "Испания", "city": "Казань", "trip_day": 1, "trip_month": 5, "submit_day": null, "submit_month": null}

Пример вопроса:
Сдаю документы на французскую визу в Самаре 3 сентября, вылет 20 октября. Успею?

Ответ:
{"topic": "срок", "country": "Франция", "city": "Самара", "trip_day": 20, "trip_month": 10, "submit_day": 3, "submit_month": 9}

Сообщение может продолжать разговор. Тогда перед ним стоит строка «Уже известно» с полями из прошлых сообщений.
По ней понимай, о чём речь, но выписывай только то, что сказано в новом сообщении: остальное null, даже если уже известно.
Человек уточняет или меняет страну, город или дату - topic бери из «Уже известно».
Спрашивает, какие есть города или что есть в списке - topic «города», что ты умеешь - topic «о чате».
Новое сообщение ничего не уточняет и о сроке не спрашивает - topic «другое».

Примеры продолжения:
Уже известно: {"topic": "срок", "country": "Франция", "city": "Самара"}
Новое сообщение: а в Уфе?
Ответ: {"topic": "срок", "country": null, "city": "Уфа", "trip_day": null, "trip_month": null, "submit_day": null, "submit_month": null}

Уже известно: {"topic": "срок", "country": "Франция", "city": "Самара"}
Новое сообщение: а из Узбекистана?
Ответ: {"topic": "срок", "country": null, "city": "Узбекистан", "trip_day": null, "trip_month": null, "submit_day": null, "submit_month": null}

Уже известно: {"topic": "срок", "country": "Франция", "city": "Самара"}
Новое сообщение: а если в Ташкенте?
Ответ: {"topic": "срок", "country": null, "city": "Ташкент", "trip_day": null, "trip_month": null, "submit_day": null, "submit_month": null}

Уже известно: {"topic": "срок", "country": "Франция", "city": "Самара"}
Новое сообщение: а в Венецию?
Ответ: {"topic": "срок", "country": "Италия", "city": null, "trip_day": null, "trip_month": null, "submit_day": null, "submit_month": null}

Уже известно: {"topic": "срок", "country": "Франция", "city": "Самара"}
Новое сообщение: по каким городам Испании есть данные?
Ответ: {"topic": "города", "country": "Испания", "city": null, "trip_day": null, "trip_month": null, "submit_day": null, "submit_month": null}"""


EARLIEST = 183  # раньше чем за полгода до поездки документы не принимают
COUNTRY_ROOTS = {"итал": "Италия", "франц": "Франция", "испан": "Испания"}
ASIDE = ("привет", "спасибо", "пока", "другое")


class Question(BaseModel):
    topic: Literal["срок", "слот", "города", "о чате", "привет", "спасибо", "пока", "другое"]
    country: str | None
    city: str | None
    trip_day: int | None = Field(ge=1, le=31)
    trip_month: int | None = Field(ge=1, le=12)
    submit_day: int | None = Field(ge=1, le=31)
    submit_month: int | None = Field(ge=1, le=12)


class Known(Question):
    """Приходит из браузера, поэтому длина строк ограничена."""
    country: str | None = Field(None, max_length=60)
    city: str | None = Field(None, max_length=60)
    trip_day: int | None = Field(None, ge=1, le=31)
    trip_month: int | None = Field(None, ge=1, le=12)
    submit_day: int | None = Field(None, ge=1, le=31)
    submit_month: int | None = Field(None, ge=1, le=12)


SCHEMA = json.dumps(Question.model_json_schema(), ensure_ascii=False, sort_keys=True)
PROMPT_VERSION = hashlib.sha1((PROMPT + SCHEMA).encode()).hexdigest()[:8]


def parse_question(client: OpenAI, text: str, known: Known | None = None) -> Question:
    # Без темы по умолчанию модель считает одно слово «Италия» посторонним вопросом
    about = (known or Known(topic="срок")).model_dump_json(exclude_none=True)
    message = f"Уже известно: {about}\nНовое сообщение: {text}"
    question = llm.ask(client, MODEL, PROMPT, message, Question, PROMPT_VERSION, "chat")
    if question.country is None:  # модель иногда пропускает «испанскую визу»
        question.country = find_country(text)
    return question


def find_country(text: str) -> str | None:
    found = [country for root, country in COUNTRY_ROOTS.items() if re.search(rf"\b{root}", text.lower())]
    return found[0] if len(found) == 1 else None


def adds_nothing(question: Question, known: Known | None) -> bool:
    if known is None or known.topic not in ("срок", "слот"):
        return False
    return question.model_dump(exclude_none=True) == {"topic": known.topic}


def add_known(question: Question, known: Known | None) -> Known:
    """Объединяет код, а не модель: она может потерять поле."""
    new = question.model_dump(exclude_none=True)
    if new.get("city") in terms.GROUPS:  # «а в Италию?»
        new["country"] = new.pop("city")
    if question.topic in ("привет", "спасибо", "пока") and len(new) > 1:  # «спасибо, а в Казани?»
        question = question.model_copy(update={"topic": known.topic if known else "срок"})
        new["topic"] = question.topic
    if known is None or question.topic in ASIDE:
        return Known(**new)
    if known.topic == question.topic == "города" and ("city" in new or "trip_month" in new):
        new["topic"] = "срок"  # «тогда в Казани»
    if question.trip_month:  # было «10 марта», стало «в апреле»
        new["trip_day"] = question.trip_day
    if question.submit_month:
        new["submit_day"] = question.submit_day
    return Known(**known.model_dump() | new)


def get_memory(question: Known, known: Known | None) -> Known | None:
    """None — у интерфейса остаются прежние поля."""
    if question.topic in ASIDE:
        return None
    if question.topic == "о чате":
        return question.model_copy(update={"topic": known.topic if known else "срок"})
    return question


def trip_date(question: Question, today: date) -> date | None:
    """Ближайшая такая дата впереди. Назван только месяц — берём его первый день, так безопаснее."""
    if question.trip_month is None:
        return None
    for year in (today.year, today.year + 1):
        try:
            found = date(year, question.trip_month, question.trip_day or 1)
        except ValueError:  # 30 февраля
            return None
        if found > today:
            return found
    return None


def submit_date(question: Question, trip: date) -> date | None:
    """Последняя такая дата перед поездкой. Назван только месяц — берём его последний день, так безопаснее."""
    if question.submit_month is None:
        return None
    for year in (trip.year, trip.year - 1):
        last_day = calendar.monthrange(year, question.submit_month)[1]
        found = date(year, question.submit_month, min(question.submit_day or last_day, last_day))
        if found < trip:
            return found if (trip - found).days <= EARLIEST else None
    return None
