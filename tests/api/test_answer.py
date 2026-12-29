import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from api import main, places
from api.answer import (
    FIXED,
    days_text,
    make_answer,
    range_text,
    reports_text,
    understood_text,
)
from api.question import (
    Known,
    Question,
    add_known,
    find_country,
    get_memory,
    submit_date,
    trip_date,
)
from etl import llm
from etl.slots import cities

TODAY = date(2026, 12, 16)
READY = date(2026, 12, 10)


def question(**fields):
    empty = {"topic": "срок", "country": None, "city": None, "trip_day": None, "trip_month": None,
             "submit_day": None, "submit_month": None}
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
    assert "О подаче в Казани у меня только 2 отчёта, поэтому считаю вместе с другими городами, кроме Петербурга." in answer.text
    assert "слот" in answer.text and "Когда поездка?" in answer.text
    assert answer.suggestions == ["А в Петербурге?", "Еду в марте", "А во Францию?", "А в Испанию?"]
    assert (answer.data_date, answer.evidence.report_count) == ("10.12.2026", 12)
    assert [r.city for r in answer.evidence.reports] == ["Казань", "Казань", "Москва", "Москва", "Москва"]


@pytest.mark.parametrize("city, warned", [("Казань", False), ("Воронеж", True)])
def test_warns_when_city_does_not_accept_documents(city, warned):
    answer = make_answer(question(country="Италия", city=city), ITALY, TODAY)
    assert answer.headline == "60 дней"
    assert (f"в моём списке города {city} нет" in answer.text) == warned


def test_few_reports_are_marked():
    answer = make_answer(question(country="Италия", city="Санкт-Петербург"), ITALY, TODAY)
    assert answer.headline == "12 дней"
    assert "Отчётов пока мало" in answer.text


def test_trip_gives_last_day_to_submit():
    answer = make_answer(question(country="Италия", city="Москва", trip_day=10, trip_month=3), ITALY, TODAY)
    assert (answer.label, answer.headline) == ("Подать документы", "до 9 января")


def test_trip_too_soon():
    answer = make_answer(question(country="Италия", city="Москва", trip_day=1, trip_month=2), ITALY, TODAY)
    assert answer.headline == "Можно не успеть"
    assert "до 3 декабря" in answer.text
    assert "Быстрее сейчас в Санкт-Петербурге, обычно 12 дней" in answer.text


@pytest.mark.parametrize("known, asked", [(None, True), ({"country": "Италия"}, True), ({"country": "Италия", "city": "Москва"}, False)])
def test_asks_about_trip_once(known, asked):
    known = known and Known(topic="срок", **known)
    answer = make_answer(question(country="Италия", city="Казань"), ITALY, TODAY, known)
    assert ("Когда поездка?" in answer.text) == asked


@pytest.mark.parametrize("city", [None, "Тула"])
def test_asks_for_city_when_term_depends_on_it(city):
    answer = make_answer(question(country="Италия", city=city), ITALY, TODAY)
    assert answer.headline is None
    assert "Санкт-Петербург — 12 дней, остальные города — 60 дней" in answer.text
    assert ("По месту подачи «Тула» отчётов у меня нет" in answer.text) == (city == "Тула")


@pytest.mark.parametrize("country", ["Италия", "Испания"])
def test_no_term_for_place_abroad(country):
    spain = reports("Испания", "Москва", "все города", *[24] * 10)
    answer = make_answer(question(country=country, city="Грузия"), ITALY + spain, TODAY)
    assert (answer.headline, answer.evidence) == (None, None)
    assert "По месту подачи «Грузия» отчётов у меня нет" in answer.text
    assert "В России документы принимают в городах: Москва" in answer.text


@pytest.mark.parametrize("topic", FIXED)
def test_fixed_answers(topic):
    assert make_answer(question(topic=topic, country="Италия"), ITALY, TODAY) == FIXED[topic]


@pytest.mark.parametrize("city, asked", [(None, "Куда едете и где подаёте документы?"), ("Казань", "Куда едете?")])
def test_asks_only_what_is_missing(city, asked):
    answer = make_answer(question(city=city), ITALY, TODAY)
    assert answer.text.startswith(f"{asked} Я знаю")
    assert answer.suggestions == ["Италия", "Франция", "Испания"]


def test_lists_cities_of_known_country():
    answer = make_answer(question(topic="города", country="Италия", city="Курган"), ITALY, TODAY)
    assert answer.headline == "Италия"
    assert answer.text.startswith("Москва, Санкт-Петербург, Архангельск, ")
    assert "по городам: Москва (10), Санкт-Петербург (6), Казань (2)." in answer.text


@pytest.mark.parametrize("country", [None, "Греция"])
def test_lists_cities_without_country(country):
    answer = make_answer(question(topic="города", country=country), ITALY, TODAY)
    assert all(f"{name}: Москва, Санкт-Петербург" in answer.text for name in ("Италия", "Франция", "Испания"))
    assert ("По стране Греция данных у меня нет" in answer.text) == (country == "Греция")


def test_places_join_both_sources():
    italy = places.get_cities("Италия")
    assert {"Архангельск", "Казань"} <= set(italy)  # первый только в базе требований, вторая только в слот-трекерах
    assert all(cities.normalize(city) == city for name in places.CODES for city in places.get_cities(name))
    assert (cities.where("Самара"), cities.where("Владивосток"), cities.where("Ростов-на-Дону")) == (
        "в Самаре", "во Владивостоке", "в Ростове-на-Дону")


@pytest.mark.parametrize("known, expected", [
    (None, {"topic": "срок", "country": "Франция"}),
    ({"topic": "слот", "country": "Италия"}, {"topic": "слот", "country": "Франция"}),
])
def test_question_about_chat_keeps_topic(known, expected):
    known = known and Known(**known)
    found = add_known(question(topic="о чате", country="Франция"), known)
    assert get_memory(found, known) == Known(**expected)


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


@pytest.mark.parametrize("known, new, expected", [
    ({"country": "Италия", "city": "Казань"}, {"city": "Санкт-Петербург"}, {"country": "Италия", "city": "Санкт-Петербург"}),
    ({"country": "Италия", "city": "Казань"}, {"country": "Франция"}, {"country": "Франция", "city": "Казань"}),
    ({"country": "Италия", "trip_day": 10, "trip_month": 3}, {"city": "Москва"},
     {"country": "Италия", "city": "Москва", "trip_day": 10, "trip_month": 3}),
    ({"trip_day": 10, "trip_month": 3}, {"trip_month": 4}, {"trip_month": 4}),
    ({"trip_day": 10, "trip_month": 3}, {"trip_day": 15}, {"trip_day": 15, "trip_month": 3}),
    ({"topic": "слот", "country": "Испания"}, {"topic": "срок"}, {"topic": "срок", "country": "Испания"}),
    ({"country": "Италия"}, {"topic": "другое"}, {"topic": "другое"}),
    ({"country": "Италия"}, {"topic": "спасибо"}, {"topic": "спасибо"}),
    ({"country": "Италия"}, {"topic": "спасибо", "city": "Казань"}, {"country": "Италия", "city": "Казань"}),
    ({"country": "Испания", "city": "Сербия"}, {"city": "Италия"}, {"country": "Италия", "city": "Сербия"}),
    ({"topic": "города", "country": "Италия"}, {"topic": "города", "country": "Испания"}, {"topic": "города", "country": "Испания"}),
    ({"topic": "города", "country": "Италия"}, {"topic": "города", "city": "Казань"}, {"country": "Италия", "city": "Казань"}),
    ({"topic": "города", "country": "Испания"}, {"topic": "города", "city": "Италия"}, {"topic": "города", "country": "Италия"}),
])
def test_new_fields_replace_known(known, new, expected):
    known = Known(**{"topic": "срок"} | known)
    assert add_known(question(**new), known) == Known(**{"topic": "срок"} | expected)


@pytest.mark.parametrize("submit, headline, said", [
    ((20, 12), "Должны успеть", "паспорт будет готов к 18 февраля"),
    ((5, 1), "Рискованно", "дольше, чем 65 дней"),
    ((1, 2), "Скорее всего, не успеете", "Быстрее сейчас"),
])
def test_fit_when_both_dates_are_known(submit, headline, said):
    italy = reports("Италия", "Москва", "кроме Санкт-Петербурга", *[60] * 8, 65, 65, 65) + ITALY[-6:]
    asked = question(country="Италия", city="Москва", trip_day=10, trip_month=3, submit_day=submit[0], submit_month=submit[1])

    answer = make_answer(asked, italy, TODAY)

    assert answer.headline == headline
    assert said in answer.text


@pytest.mark.parametrize("day, month, expected", [
    (20, 1, date(2027, 1, 20)), (8, 12, date(2026, 12, 8)), (None, 1, date(2027, 1, 31)),
    (None, 3, None), (20, 4, None), (None, None, None)])
def test_submit_date_is_before_trip(day, month, expected):
    assert submit_date(question(submit_day=day, submit_month=month), date(2027, 3, 10)) == expected


@pytest.mark.parametrize("text, expected", [
    ("Сдали документы на испанскую визу", "Испания"), ("Хочу в Испанию с 20 апреля", "Испания"),
    ("Италия или Франция?", None), ("виза в Грецию", None)])
def test_find_country(text, expected):
    assert find_country(text) == expected


def test_understood_shows_what_was_used():
    asked = question(country="Италия", city="Санкт-Петербург", trip_month=3)
    assert understood_text(asked, TODAY) == "Италия, Санкт-Петербург, поездка 1 марта"
    assert understood_text(question(country="Италия", city="Тула"), TODAY) == "Италия, Тула"
    assert understood_text(question(), TODAY) is None


def test_plural():
    assert [days_text(n) for n in (1, 2, 11, 12, 21, 64)] == ["1 день", "2 дня", "11 дней", "12 дней", "21 день", "64 дня"]
    assert [reports_text(n) for n in (1, 3, 12)] == ["1 отчёт", "3 отчёта", "12 отчётов"]
    assert (range_text(26, 91), range_text(8, 19)) == ("от 26 до 91 дня", "от 8 до 19 дней")


@pytest.fixture
def ask(tmp_path, monkeypatch):
    """Отправляет вопрос настоящему серверу с поддельной моделью."""
    monkeypatch.setattr(llm.ask, "__defaults__", (tmp_path / "calls.jsonl",))
    monkeypatch.setattr(main, "asked", {})

    def send(reply, text="Италия, Москва", known=None):
        def create(**kwargs):
            send.message = kwargs["messages"][-1]["content"]
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply))],
                                   usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1))

        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        main.app.dependency_overrides = {main.get_client: lambda: client, main.get_reports: lambda: ITALY}
        return TestClient(main.app).post("/api/ask", json={"question": text, "known": known})

    yield send
    main.app.dependency_overrides = {}


def test_server_returns_shape_expected_by_chat(ask):
    body = ask(question(country="Италия", city="Москва").model_dump_json()).json()

    assert set(body) == {"label", "headline", "text", "dataDate", "evidence", "understood", "known", "suggestions"}
    assert body["evidence"]["reportCount"] == 12
    assert set(body["evidence"]["reports"][0]) == {"city", "submitted", "ready", "days"}


def test_server_finds_country_missed_by_model(ask):
    body = ask(question(city="Москва").model_dump_json(), "Когда дадут итальянскую визу в Москве?").json()
    assert body["understood"] == "Италия, Москва"


def test_server_omits_empty_fields(ask):
    assert set(ask(question(topic="другое").model_dump_json()).json()) == {"text"}


def test_server_continues_conversation(ask):
    first = ask(question(country="Италия", city="Казань").model_dump_json(), "Италия, Казань").json()
    assert ask.message == 'Уже известно: {"topic":"срок"}\nНовое сообщение: Италия, Казань'
    assert (first["headline"], first["understood"]) == ("60 дней", "Италия, Казань")

    second = ask(question(city="Санкт-Петербург").model_dump_json(), "А в Питере?", first["known"]).json()
    assert '"country":"Италия"' in ask.message
    assert (second["headline"], second["understood"]) == ("12 дней", "Италия, Санкт-Петербург")


def test_server_does_not_repeat_answer_when_nothing_understood(ask):
    known = {"topic": "срок", "country": "Италия", "city": "Москва"}
    body = ask(question().model_dump_json(), "А из Нарнии?", known).json()
    assert set(body) == {"text", "suggestions"}
    assert "прошлый ответ не меняю" in body["text"] and "Италия, Москва" in body["text"]


def test_server_repeats_list_of_cities(ask):
    known = {"topic": "города", "country": "Италия"}
    assert ask(question(topic="города").model_dump_json(), "какие города?", known).json()["headline"] == "Италия"


def test_server_does_not_store_messages(ask, tmp_path):
    ask(question(country="Италия").model_dump_json(), "Секретный текст", {"topic": "срок", "city": "Казань"})
    assert "Секретный текст" not in (tmp_path / "calls.jsonl").read_text(encoding="utf-8")


@pytest.mark.parametrize("known", [{"topic": "погода"}, {"topic": "срок", "country": "я" * 61}, {"topic": "срок", "trip_month": 13}])
def test_server_checks_known_from_browser(ask, known):
    assert ask("{}", known=known).status_code == 422


def test_server_errors(ask):
    assert ask(json.dumps({"topic": "погода"})).status_code == 503
    assert ask("{}", text="").status_code == 422
