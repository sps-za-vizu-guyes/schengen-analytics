import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from api import main
from api.answer import NO_COUNTRY, OTHER_TOPIC, SLOT, days_text, make_answer, range_text
from api.question import Question, trip_date
from etl import llm

TODAY = date(2026, 12, 16)
READY = date(2026, 12, 10)


def question(**fields):
    empty = {"topic": "срок", "country": None, "city": None, "trip_day": None, "trip_month": None}
    return Question.model_validate(empty | fields)


def reports(country, city, group, *days):
    return [{"country": country, "city": city, "group": group, "posted": READY,
             "submit": READY - timedelta(days=n), "ready": READY} for n in days]


ITALY = (reports("Италия", "Москва", "кроме Санкт-Петербурга", *[60] * 10)
         + reports("Италия", "Казань", "кроме Санкт-Петербурга", 40, 80)
         + reports("Италия", "Санкт-Петербург", "Санкт-Петербург", *[12] * 6))


def test_term_for_city_inside_group():
    answer = make_answer(question(country="Италия", city="Казань"), ITALY, TODAY)

    assert answer.headline == "60 дней"
    assert "все города, кроме Петербурга, из города Казань отчётов 2" in answer.text
    assert "слот" in answer.text
    assert (answer.data_date, answer.evidence.report_count) == ("10.12.2026", 12)
    assert [r.city for r in answer.evidence.reports] == ["Казань", "Казань", "Москва", "Москва", "Москва"]


def test_few_reports_are_marked():
    answer = make_answer(question(country="Италия", city="Санкт-Петербург"), ITALY, TODAY)
    assert answer.headline == "12 дней"
    assert "Отчётов мало" in answer.text


def test_trip_gives_last_day_to_submit():
    answer = make_answer(question(country="Италия", city="Москва", trip_day=10, trip_month=3), ITALY, TODAY)
    assert (answer.label, answer.headline) == ("Подать документы", "до 9 января")


def test_trip_too_soon():
    answer = make_answer(question(country="Италия", city="Москва", trip_day=1, trip_month=2), ITALY, TODAY)
    assert answer.headline == "Можно не успеть"
    assert "до 3 декабря" in answer.text


@pytest.mark.parametrize("city", [None, "Тула"])
def test_asks_for_city_when_term_depends_on_it(city):
    answer = make_answer(question(country="Италия", city=city), ITALY, TODAY)
    assert answer.headline is None
    assert "Санкт-Петербург — 12 дней, остальные города — 60 дней" in answer.text


@pytest.mark.parametrize("fields, expected", [
    ({"topic": "другое", "country": "Италия"}, OTHER_TOPIC),
    ({"topic": "слот", "country": "Испания"}, SLOT),
    ({}, NO_COUNTRY),
])
def test_questions_without_term(fields, expected):
    assert make_answer(question(**fields), ITALY, TODAY) == expected


def test_no_data():
    assert make_answer(question(country="Греция"), ITALY, TODAY).headline == "Нет данных"
    assert make_answer(question(country="Испания"), ITALY, TODAY).headline == "Мало данных"


@pytest.mark.parametrize("day, month, expected", [
    (10, 3, date(2027, 3, 10)),
    (20, 12, date(2026, 12, 20)),
    (None, 3, date(2027, 3, 1)),
    (None, None, None),
    (30, 2, None),
])
def test_trip_date(day, month, expected):
    assert trip_date(question(trip_day=day, trip_month=month), TODAY) == expected


def test_plural():
    assert [days_text(n) for n in (1, 2, 11, 12, 21, 64)] == ["1 день", "2 дня", "11 дней", "12 дней", "21 день", "64 дня"]
    assert (range_text(26, 91), range_text(8, 19)) == ("от 26 до 91 дня", "от 8 до 19 дней")


@pytest.fixture
def ask(tmp_path, monkeypatch):
    """Отправляет вопрос настоящему серверу с поддельной моделью."""
    monkeypatch.setattr(llm.ask, "__defaults__", (tmp_path / "calls.jsonl",))

    def send(reply, text="Италия, Москва"):
        create = lambda **kwargs: SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=reply))],
            usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1))
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        main.app.dependency_overrides = {main.get_client: lambda: client, main.get_reports: lambda: ITALY}
        return TestClient(main.app).post("/api/ask", json={"question": text})

    yield send
    main.app.dependency_overrides = {}


def test_server_returns_shape_expected_by_chat(ask):
    body = ask(question(country="Италия", city="Москва").model_dump_json()).json()

    assert set(body) == {"label", "headline", "text", "dataDate", "evidence"}
    assert body["evidence"]["reportCount"] == 12
    assert set(body["evidence"]["reports"][0]) == {"city", "submitted", "ready", "days"}


def test_server_omits_empty_fields(ask):
    assert set(ask(question(topic="другое").model_dump_json()).json()) == {"text"}


def test_server_errors(ask):
    assert ask(json.dumps({"topic": "погода"})).status_code == 503
    assert ask("{}", text="").status_code == 422
