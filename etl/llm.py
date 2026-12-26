"""Вызов модели через Neural Deep или OpenRouter, API обоих совместим с OpenAI. Каждый вызов пишется в журнал."""

import json
import time
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from openai import OpenAI
from pydantic import BaseModel

from etl import env

LOG = Path(__file__).resolve().parents[1] / "data/interim/llm_calls.jsonl"

PROVIDER_VAR = "LLM_PROVIDER"


class Provider(NamedTuple):
    base_url: str
    key_var: str
    pause: float = 0  # секунд между вызовами при прогоне
    models: dict = {}  # наше имя модели -> имя у провайдера, если они различаются
    extra_body: dict = {}  # параметры запроса сверх API OpenAI


PROVIDERS = {
    # Бесплатный тариф даёт 20 запросов в минуту.
    "neuraldeep": Provider("https://api.neuraldeep.tech/v1", "LLM_API_KEY", pause=60 / 18),
    "openrouter": Provider(
        "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY",
        models={"qwen4-35b-a3b-noreason": "qwen/qwen4-35b-a3b"},
        extra_body={
            "reasoning": {"effort": "none"},  # у этой модели рассуждения включены по умолчанию
            # Только те, кто не хранит тексты и умеет отвечать по схеме.
            "provider": {"data_collection": "deny", "require_parameters": True},
        },
    ),
}


def get_provider() -> tuple[str, Provider]:
    name = env.read(PROVIDER_VAR) or "neuraldeep"
    if name not in PROVIDERS:
        raise ValueError(f"{PROVIDER_VAR}={name}: такого провайдера нет, есть {', '.join(PROVIDERS)}")
    return name, PROVIDERS[name]


def wait(start: float) -> None:
    """Пауза между вызовами, чтобы не упереться в лимит. start — когда начался прошлый вызов."""
    time.sleep(max(0, get_provider()[1].pause - (time.perf_counter() - start)))


def get_client() -> OpenAI:
    _, provider = get_provider()
    api_key = env.read(provider.key_var)
    if not api_key:
        raise ValueError(f"{provider.key_var} не найден, добавьте его в .env (см. .env.example)")

    # Частые повторы после отказа по лимиту сервис может счесть злоупотреблением.
    return OpenAI(api_key=api_key, base_url=provider.base_url, timeout=300, max_retries=1)


def ask(client: OpenAI, model: str, prompt: str, message: str, schema: type[BaseModel],
        prompt_version: str, item_id: str, log: Path = LOG) -> BaseModel:
    """Возвращает ответ модели, разобранный по схеме. Ответ не по схеме — ошибка."""
    name, provider = get_provider()
    record = {"time": datetime.now().isoformat(timespec="seconds"), "provider": name, "model": model,
              "prompt_version": prompt_version, "item_id": item_id}
    start = time.perf_counter()

    try:
        response = client.chat.completions.create(
            model=provider.models.get(model, model),
            messages=[{"role": "system", "content": prompt}, {"role": "user", "content": message}],
            response_format={"type": "json_schema", "json_schema": {
                "name": schema.__name__, "schema": schema.model_json_schema(), "strict": True}},
            temperature=0,
            max_tokens=8000,
            extra_body=provider.extra_body,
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
