import json
from datetime import date
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from etl import llm
from etl.extract.dates import Answer, check_answer, choose_ready, parse_date

POSTED = date(2026, 5, 20)  # среда
TEXT = "Сдали 7.04 в Москве.\nВчера пришла смс, паспорт готов"


def make_answer(**fields):
    answer = {
        "is_report": True,
        "submit": {"text": "7.04", "quote": "Сдали 7.04 в Москве"},
        "events": [{"type": "готов к выдаче", "text": "вчера", "quote": "вчера пришла смс"}],
        "city": "Москва", "other_country": None, "refused": False,
    }
    return Answer.model_validate(answer | fields)


@pytest.mark.parametrize("text, expected", [
    ("16.03", date(2026, 3, 16)),
    ("20.12", date(2025, 12, 20)),       # без года: последняя прошедшая
    ("20.05", POSTED),
    ("05.02.26", date(2026, 2, 5)),
    ("05.02.2025", date(2025, 2, 5)),
    ("29 апреля", date(2026, 4, 29)),
    ("3 мая", date(2026, 5, 3)),
    ("1 марта", date(2026, 3, 1)),
    ("сегодня", POSTED),
    ("вчера", date(2026, 5, 19)),
    ("позавчера", date(2026, 5, 18)),
    ("3 дня назад", date(2026, 5, 17)),
    ("в пятницу", date(2026, 5, 15)),
    ("21.05.2026", None),                # позже сообщения
    ("31.02", None),
    ("на днях", None),
])
def test_parse_date(text, expected):
    assert parse_date(text, POSTED) == expected


def test_parse_date_counts_days_from_submission():
    assert parse_date("на 13-й день", POSTED, date(2026, 5, 1)) == date(2026, 5, 14)
    assert parse_date("на 13-й день", POSTED) is None


def test_check_answer_takes_confirmed_dates():
    case = check_answer(make_answer(), TEXT, POSTED, "Испания")

    assert (case.submit, case.ready, case.event) == (date(2026, 4, 7), date(2026, 5, 19), "готов к выдаче")
    assert case.country == "Испания"
    assert not case.rejected


@pytest.mark.parametrize("text, quote, reason", [
    ("10.05", "10.05 вклеили", "цитаты нет"),
    ("10.05", "Вчера пришла смс", "даты нет в сообщении"),
    ("паспорт", "паспорт готов", "не удалось разобрать"),
    ("7.04", "паспорт готов", "не позже подачи"),
])
def test_check_answer_rejects_wrong_dates(text, quote, reason):
    answer = make_answer(events=[{"type": "готов к выдаче", "text": text, "quote": quote}])
    case = check_answer(answer, TEXT, POSTED, "Испания")

    assert case.ready is None and case.event is None
    assert reason in case.rejected[0]
    assert case.submit == date(2026, 4, 7)


def test_check_answer_takes_date_outside_quote():
    text = "Сдали 7.04 в Москве. 18.05 с утра ок на ees, вечером статус на bls"
    events = [{"type": "статус визового центра", "text": "18.05", "quote": "вечером статус на bls"}]

    assert check_answer(make_answer(events=events), text, POSTED, "Испания").ready == date(2026, 5, 18)


def test_check_answer_skips_event_without_day():
    text = "Сдали 7.04 в Москве, виза от 12.05. Паспорт готов, курьер привёз 15.05"
    events = [
        {"type": "готов к выдаче", "text": None, "quote": "Паспорт готов"},
        {"type": "вклеена или решение", "text": "12.05", "quote": "виза от 12.05"},
        {"type": "доставлен домой", "text": "15.05", "quote": "курьер привёз 15.05"},
    ]
    case = check_answer(make_answer(events=events), text, POSTED, "Испания")

    assert (case.ready, case.event) == (date(2026, 5, 12), "вклеена или решение")
    assert case.delivered == date(2026, 5, 15)
    assert not case.rejected


@pytest.mark.parametrize("named, expected", [
    ("Казань", "Казань"),
    ("Ростов", "Ростов-на-Дону"),
    ("Альмерия", None),
    (None, None),
])
def test_check_answer_city_from_list(named, expected):
    case = check_answer(make_answer(city=named), TEXT, POSTED, "Испания")

    assert case.city == expected
    assert any("город" in reason for reason in case.rejected) == (named == "Альмерия")


def test_check_answer_takes_day_of_previous_event():
    text = "Сдали 7.04 в Москве. 18.05 утром вклеили, вечером сменился статус. Паспорт забрала"
    events = [
        {"type": "вклеена или решение", "text": "18.05", "quote": "18.05 утром вклеили"},
        {"type": "статус визового центра", "text": None, "quote": "вечером сменился статус"},
    ]
    case = check_answer(make_answer(events=events), text, POSTED, "Испания")
    assert (case.ready, case.event) == (date(2026, 5, 18), "статус визового центра")

    # Времени суток нет, значит и день неизвестен.
    events[1] = {"type": "забрал сам", "text": None, "quote": "Паспорт забрала"}
    case = check_answer(make_answer(events=events), text, POSTED, "Испания")
    assert case.event == "вклеена или решение"


@pytest.mark.parametrize("events, expected", [
    # Отправка курьером важнее корзинки, хотя она позже.
    ([(10, "корзинка или EES"), (12, "отправлен курьером")], (12, "отправлен курьером")),
    # Решение было раньше, но забрать можно с дня смены статуса.
    ([(10, "вклеена или решение"), (14, "статус визового центра")], (14, "статус визового центра")),
    # Готов раньше, чем забрали.
    ([(12, "готов к выдаче"), (15, "забрал сам")], (12, "готов к выдаче")),
    # Из готовности берём первый день, из вклейки и корзинки последний.
    ([(13, "готов к выдаче"), (12, "статус визового центра")], (12, "статус визового центра")),
    ([(10, "корзинка или EES"), (11, "вклеена или решение")], (11, "вклеена или решение")),
    ([(10, "отказ"), (14, "готов к выдаче")], (10, "отказ")),
    # Доставка домой и передача в консульство готовностью не считаются.
    ([(9, "другое"), (15, "доставлен домой")], None),
    ([], None),
])
def test_choose_ready(events, expected):
    events = [(date(2026, 5, day), event_type) for day, event_type in events]
    expected = (date(2026, 5, expected[0]), expected[1]) if expected else (None, None)

    assert choose_ready(events) == expected


def test_not_a_report_has_no_dates():
    case = check_answer(make_answer(is_report=False), TEXT, POSTED, "Испания")

    assert case.submit is None and case.ready is None


def fake_client(content):
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
    )
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kwargs: response)))


def test_ask_logs_every_call(tmp_path):
    log = tmp_path / "calls.jsonl"

    good = make_answer().model_dump_json()
    assert llm.ask(fake_client(good), "m", "промпт", "текст", Answer, "v1", "tune-001", log) == make_answer()
    with pytest.raises(ValidationError):
        llm.ask(fake_client("{}"), "m", "промпт", "текст", Answer, "v1", "tune-002", log)

    first, second = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert (first["model"], first["prompt_version"], first["tokens_in"], first["tokens_out"]) == ("m", "v1", 10, 5)
    assert "error" not in first and "ValidationError" in second["error"]
