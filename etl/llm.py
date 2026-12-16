"""Вызов модели через Neural Deep, API совместим с OpenAI. Каждый вызов пишется в журнал."""

import json
import time
from datetime import datetime
from pathlib import Path

from openai import OpenAI
from pydantic import BaseModel

from etl import env

BASE_URL = "https://api.neuraldeep.tech/v1"
KEY_VAR = "LLM_API_KEY"
LOG = Path(__file__).resolve().parents[1] / "data/interim/llm_calls.jsonl"

PAUSE = 60 / 18  # секунд между вызовами: бесплатный тариф даёт 20 запросов в минуту


def get_client() -> OpenAI:
    api_key = env.read(KEY_VAR)
    if not api_key:
        raise ValueError(f"{KEY_VAR} не найден, добавьте его в .env (см. .env.example)")

    # Частые повторы после отказа по лимиту сервис может счесть злоупотреблением.
    return OpenAI(api_key=api_key, base_url=BASE_URL, timeout=300, max_retries=1)


def ask(client: OpenAI, model: str, prompt: str, message: str, schema: type[BaseModel],
        prompt_version: str, item_id: str, log: Path = LOG) -> BaseModel:
    """Возвращает ответ модели, разобранный по схеме. Ответ не по схеме — ошибка."""
    record = {"time": datetime.now().isoformat(timespec="seconds"), "model": model,
              "prompt_version": prompt_version, "item_id": item_id}
    start = time.perf_counter()

    try:
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": prompt}, {"role": "user", "content": message}],
            response_format={"type": "json_schema", "json_schema": {
                "name": schema.__name__, "schema": schema.model_json_schema(), "strict": True}},
            temperature=0,
            max_tokens=8000,
        )
        record["answer"] = response.choices[0].message.content
        record["tokens_in"] = response.usage.prompt_tokens
        record["tokens_out"] = response.usage.completion_tokens

        return schema.model_validate_json(record["answer"])
    except Exception as e:
        record["error"] = f"{type(e).__name__}: {e}"
        raise
    finally:
        record["latency"] = round(time.perf_counter() - start, 2)
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
