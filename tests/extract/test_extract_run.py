import json
import sqlite3
from types import SimpleNamespace

import openai
import pytest

from etl import db, llm
from etl.extract import dates, run
from etl.models import Message

TEXT = "Сдали 7.04 в Казани, вчера пришла смс"


def message(msg_id, text=TEXT, chat="spain_visa_chat", day="2026-05-20", candidate=True):
    return Message(
        source="telegram", chat=chat, msg_id=msg_id, date=f"{day}T10:00:00", author="a1", reply_to=None,
        is_forward=False, has_media=False, text=text, pii_removed={}, thread_id=msg_id, segment_id=msg_id,
        case_signals=[], is_case_candidate=candidate,
    )


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "wait", lambda start: None)
    connection = db.connect(tmp_path / "messages.sqlite")
    connection.row_factory = sqlite3.Row
    connection.executescript(run.CASES_SQL.read_text(encoding="utf-8"))
    return connection


def fill(conn, *messages):
    for chat in {m.chat for m in messages}:
        db.replace_chat(conn, "telegram", chat, [m for m in messages if m.chat == chat])


def client(*replies):
    """Поддельный сервис: отдаёт ответы по очереди, ошибку бросает."""
    waiting = iter(replies)

    def create(**kwargs):
        reply = next(waiting)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply))],
                               usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1))

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


REPORT = json.dumps({
    "is_report": True, "submit": {"text": "7.04", "quote": "Сдали 7.04"},
    "events": [{"type": "готов к выдаче", "text": "вчера", "quote": "вчера пришла смс"}],
    "city": "Казань", "other_country": None, "refused": False,
}, ensure_ascii=False)
NOT_REPORT = json.dumps({"is_report": False, "submit": None, "events": [], "city": None,
                         "other_country": None, "refused": False})


@pytest.fixture(autouse=True)
def log(tmp_path, monkeypatch):
    """Тесты не пишут в настоящий журнал вызовов."""
    path = tmp_path / "calls.jsonl"
    monkeypatch.setattr(llm.ask, "__defaults__", (path,))
    return path


def test_takes_recent_candidates_without_digests_and_repeats(conn):
    fill(conn, message(1, "старое", day="2026-02-01"), message(2, "отчёт"), message(3, "отчёт"),
         message(4, "Итоги дня: отчёт"), message(5, "болтовня", candidate=False),
         message(6, "другой чат", chat="shengen_chat"), message(7, "ещё", chat="france_visa_chat", day="2026-05-21"))

    assert [row["msg_id"] for row in run.load_messages(conn, days=60)] == [2, 7]


def test_saves_report_and_not_report(conn, log):
    fill(conn, message(1), message(2, "Когда лучше подаваться?"))
    run.run(conn, client(REPORT, NOT_REPORT), "m", run.load_messages(conn, 60))

    report, other = conn.execute("SELECT * FROM cases ORDER BY msg_id").fetchall()
    assert (report["country"], report["city"]) == ("Испания", "Казань")
    assert (report["submit"], report["ready"], report["event"]) == ("2026-04-07", "2026-05-19", "готов к выдаче")
    assert dates.Answer.model_validate_json(report["answer"]).submit.quote == "Сдали 7.04"
    assert (other["is_report"], other["submit"], other["country"]) == (0, None, None)
    assert len(log.read_text(encoding="utf-8").splitlines()) == 2


def test_continues_after_rate_limit(conn, capsys):
    fill(conn, message(1), message(2, TEXT + "!"))
    messages = run.load_messages(conn, 60)
    # Без __init__: ему нужен ответ сервера из библиотеки, которая зависит от версии openai.
    limit = openai.RateLimitError.__new__(openai.RateLimitError)

    run.run(conn, client(REPORT, limit), "m", messages)

    assert "Лимит запросов" in capsys.readouterr().out
    assert run.load_done(conn, "m") == {("spain_visa_chat", 1)}
    assert run.load_done(conn, "другая модель") == set()


def test_bad_answer_is_skipped_and_left_for_next_run(conn):
    fill(conn, message(1), message(2, TEXT + "!"))
    run.run(conn, client("{}", REPORT), "m", run.load_messages(conn, 60))

    assert run.load_done(conn, "m") == {("spain_visa_chat", 2)}
