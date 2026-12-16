"""Разбор вопроса из чата: модель достаёт тему, страну, город подачи и дату поездки, на вопрос не отвечает."""

import hashlib
import json
from datetime import date
from typing import Literal

from openai import OpenAI
from pydantic import BaseModel, Field

from etl import llm
from etl.extract.run import MODEL

PROMPT = """Ты читаешь вопрос человека о шенгенской визе и выписываешь из него поля. На сам вопрос не отвечай.
Чего в вопросе нет, того не пиши: null лучше догадки.

topic - о чём вопрос:
- «срок» - сколько ждать визу или паспорт после подачи, когда подавать документы, успеет ли человек к поездке. Названы только страна и город - тоже «срок».
- «слот» - сколько ждать запись на подачу, как поймать слот.
- «другое» - всё остальное: документы, отказы, шансы получить визу, разговор не о визах.

country - страна, куда нужна виза, в именительном падеже: «во Францию» - «Франция». Назван только город или курорт за границей - пиши его страну: «в Рим» - «Италия».
city - город в России, где человек подаёт документы, полное название: «в Питере» - «Санкт-Петербург», «мск» - «Москва». Сказано только, где человек живёт, - бери этот город.
trip_day, trip_month - число и номер месяца, когда начинается поездка: «еду 10 марта» - 10 и 3. Назван только месяц - trip_day = null. Дата подачи документов - не поездка.

Пример вопроса:
Хочу в Барселону на майские, с 1 мая, живу в Казани. Когда подаваться?

Ответ:
{"topic": "срок", "country": "Испания", "city": "Казань", "trip_day": 1, "trip_month": 5}"""


class Question(BaseModel):
    topic: Literal["срок", "слот", "другое"]
    country: str | None
    city: str | None
    trip_day: int | None = Field(ge=1, le=31)
    trip_month: int | None = Field(ge=1, le=12)


SCHEMA = json.dumps(Question.model_json_schema(), ensure_ascii=False, sort_keys=True)
PROMPT_VERSION = hashlib.sha1((PROMPT + SCHEMA).encode()).hexdigest()[:8]


def parse_question(client: OpenAI, text: str) -> Question:
    return llm.ask(client, MODEL, PROMPT, text, Question, PROMPT_VERSION, "chat")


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
