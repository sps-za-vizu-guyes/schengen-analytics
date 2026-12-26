"""Сервер чата: один адрес, который принимает вопрос и отдаёт готовый ответ.

Запуск из корня репозитория: uvicorn api.main:app --reload
"""

import logging
import sqlite3
import time
from datetime import date
from pathlib import Path

import openai
from fastapi import Depends, FastAPI, HTTPException
from fastapi.requests import HTTPConnection
from openai import OpenAI
from pydantic import BaseModel, Field, ValidationError

from api import places, terms
from api.answer import Answer, make_answer, not_understood, understood_text
from api.question import Known, add_known, adds_nothing, get_memory, parse_question
from etl import llm
from etl.extract.run import DB

log = logging.getLogger("uvicorn.error")
VERSION = Path(__file__).resolve().parents[1] / "VERSION"  # номер коммита, файл пишет deploy/server.sh
PER_MINUTE = 10  # вопросов с одного адреса: у модели на всех 20 в минуту
app = FastAPI(title="Сколько займёт виза")
asked: dict[str, list[float]] = {}  # адрес -> когда спрашивал за последнюю минуту, живёт только в памяти


class Request(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    known: Known | None = None  # что чат понял раньше в этом разговоре


async def limit_rate(connection: HTTPConnection) -> None:
    """Не даёт одному адресу занять модель. Адрес посетителя uvicorn берёт из заголовка Caddy."""
    now = time.monotonic()
    for address, times in list(asked.items()):
        asked[address] = [t for t in times if now - t < 60]
        if not asked[address]:
            del asked[address]

    times = asked.setdefault(connection.client.host, [])
    if len(times) >= PER_MINUTE:
        raise HTTPException(429, "Слишком много вопросов, попробуйте через минуту")
    times.append(now)


def get_client() -> OpenAI:
    # В чате человек ждёт, поэтому не пять минут, как при прогоне, а полминуты.
    return llm.get_client().with_options(timeout=30)


def get_reports() -> list[dict]:
    """Читаем базу на каждый вопрос: после нового прогона сроки обновятся без перезапуска."""
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        return terms.load_reports(conn)
    finally:
        conn.close()


@app.post("/api/ask", response_model_exclude_none=True, dependencies=[Depends(limit_rate)])
def ask(request: Request, client: OpenAI = Depends(get_client), reports: list[dict] = Depends(get_reports)) -> Answer:
    try:
        said = parse_question(client, request.question, request.known)
        question = add_known(said, request.known)
    except (openai.OpenAIError, ValidationError) as e:
        log.error("Вопрос не разобран: %s", type(e).__name__)
        raise HTTPException(503, "Модель не ответила") from e

    log.info("Вопрос разобран: %s", question)
    today = date.today()
    if adds_nothing(said, request.known):  # повторить прошлый ответ нельзя: его примут за ответ на новый вопрос
        return not_understood(question, today)
    answer = make_answer(question, reports, today, request.known)
    understood = understood_text(question, today) if question.topic in ("срок", "слот") else None
    return answer.model_copy(update={"known": get_memory(question, request.known), "understood": understood})


@app.get("/api/health")
def health(client: OpenAI = Depends(get_client), reports: list[dict] = Depends(get_reports)) -> dict:
    """Готов ли чат отвечать: на месте ключ, отчёты и города. Модель не вызываем, запрос бесплатный."""
    if not reports:
        raise HTTPException(503, "В базе нет отчётов")
    if not all(places.get_cities(country) for country in places.CODES):
        raise HTTPException(503, "Нет списка городов")
    return {"version": VERSION.read_text().strip() if VERSION.exists() else None, "reports": len(reports)}
