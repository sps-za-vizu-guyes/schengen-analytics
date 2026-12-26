from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from etl import env, llm

MODEL = "qwen4-35b-a3b-noreason"


class Reply(BaseModel):
    ok: bool


@pytest.fixture
def settings(tmp_path, monkeypatch):
    """Настройки только из теста: настоящий .env не читаем."""
    monkeypatch.setattr(env.read, "__defaults__", (tmp_path / ".env",))
    for name in ("LLM_PROVIDER", "LLM_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def send(log):
    """Возвращает параметры, с которыми ушёл запрос."""
    sent = {}

    def create(**kwargs):
        sent.update(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'))],
                               usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1))

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    llm.ask(client, MODEL, "промпт", "текст", Reply, "v1", "1", log)
    return sent


def test_neuraldeep_by_default(settings, tmp_path):
    settings.setenv("LLM_API_KEY", "k")

    assert str(llm.get_client().base_url).startswith("https://api.neuraldeep.tech/")
    sent = send(tmp_path / "log.jsonl")
    assert (sent["model"], sent["extra_body"]) == (MODEL, {})


def test_openrouter(settings, tmp_path):
    settings.setenv("LLM_PROVIDER", "openrouter")
    settings.setenv("OPENROUTER_API_KEY", "k")

    assert str(llm.get_client().base_url).startswith("https://openrouter.ai/")
    sent = send(tmp_path / "log.jsonl")
    assert sent["model"] == "qwen/qwen4-35b-a3b"
    assert sent["extra_body"]["reasoning"] == {"effort": "none"}
    assert sent["extra_body"]["provider"]["data_collection"] == "deny"
    # В журнале и в таблице cases имя модели общее, провайдер записан отдельно.
    log = (tmp_path / "log.jsonl").read_text(encoding="utf-8")
    assert '"provider": "openrouter"' in log and f'"model": "{MODEL}"' in log


def test_wrong_settings(settings):
    settings.setenv("LLM_PROVIDER", "openrouter")
    with pytest.raises(ValueError, match="OPENROUTER_API_KEY"):
        llm.get_client()

    settings.setenv("LLM_PROVIDER", "опенроутер")
    with pytest.raises(ValueError, match="такого провайдера нет"):
        llm.get_client()
