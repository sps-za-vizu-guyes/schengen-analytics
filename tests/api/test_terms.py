import sqlite3
from datetime import date, timedelta

import pytest

from api import terms
from etl import db
from etl.extract import dates, run

LAST = date(2026, 12, 15)


def report(days, ready=LAST, group="все города", country="Испания"):
    return {"country": country, "group": group, "posted": ready, "submit": ready - timedelta(days=days), "ready": ready}


@pytest.mark.parametrize("country, city, expected", [
    ("Италия", "Санкт-Петербург", "Санкт-Петербург"),
    ("Италия", "Казань", "кроме Санкт-Петербурга"),
    ("Италия", None, None),             # мог быть и Петербург
    ("Франция", "Москва", "Москва"),
    ("Франция", "Омск", "другие города"),
    ("Испания", None, "все города"),
    ("Греция", "Москва", None),
])
def test_group_of(country, city, expected):
    assert terms.group_of(country, city) == expected


def test_median_and_range():
    term = terms.get_term([report(days) for days in range(10, 21)], "Испания", "все города")
    assert (term.days, term.low, term.high, term.reports, term.few) == (15, 11, 19, 11, False)


@pytest.mark.parametrize("count, days, few", [(10, 20, False), (9, 20, True), (5, 20, True), (4, None, True), (0, None, True)])
def test_thresholds(count, days, few):
    term = terms.get_term([report(20)] * count, "Испания", "все города")
    assert (term.days, term.reports, term.few) == (days, count, few)


def test_old_reports_are_not_counted():
    old = [report(90, ready=LAST - timedelta(days=61))] * 10
    month_ago = [report(40, ready=LAST - timedelta(days=45))] * 6
    fresh = [report(20)] * 5

    term = terms.get_term(old + month_ago + fresh, "Испания", "все города")

    assert (term.days, term.reports) == (40, 11)
    assert (term.recent_days, term.recent_reports) == (20, 5)


def test_report_without_one_date_is_not_counted():
    waiting = report(20) | {"ready": None}
    no_submit = report(20) | {"submit": None}
    assert terms.get_term([waiting, no_submit], "Испания", "все города").reports == 0


def test_as_of_is_last_report_of_the_country():
    spain = [report(20, ready=date(2026, 11, 17))] * 5
    italy = [report(60, country="Италия", group="кроме Санкт-Петербурга")]
    assert terms.get_term(spain + italy, "Испания", "все города").as_of == date(2026, 11, 17)


def test_load_reports_takes_current_prompt_version(tmp_path):
    conn = db.connect(tmp_path / "messages.sqlite")
    conn.executescript(run.CASES_SQL.read_text(encoding="utf-8"))
    conn.execute("INSERT INTO messages VALUES ('telegram','c',1,'2026-12-15T10:00:00',NULL,NULL,1,1,0,0,1,'[]','{}','т')")
    for version, city in [(dates.PROMPT_VERSION, "Казань"), ("старая", "Москва")]:
        conn.execute("INSERT INTO cases VALUES ('telegram','c',1,?,?,1,'Италия',?,'2026-11-01','2026-12-01',NULL,NULL,0,'[]','{}')",
                     [run.MODEL, version, city])

    assert terms.load_reports(conn) == [{
        "country": "Италия", "city": "Казань", "group": "кроме Санкт-Петербурга", "posted": LAST,
        "submit": date(2026, 11, 1), "ready": date(2026, 12, 1),
    }]


def test_same_submission_is_counted_once(tmp_path):
    conn = db.connect(tmp_path / "messages.sqlite")
    conn.executescript(run.CASES_SQL.read_text(encoding="utf-8"))
    for msg_id, author, city in [(1, "a1", None), (2, "a1", "Казань"), (3, "a2", "Казань")]:
        conn.execute("INSERT INTO messages VALUES ('telegram','c',?,'2026-12-15T10:00:00',?,NULL,1,1,0,0,1,'[]','{}','т')",
                     [msg_id, author])
        conn.execute("INSERT INTO cases VALUES ('telegram','c',?,?,?,1,'Италия',?,'2026-11-01','2026-12-01',NULL,NULL,0,'[]','{}')",
                     [msg_id, run.MODEL, dates.PROMPT_VERSION, city])

    assert [r["city"] for r in terms.load_reports(conn)] == ["Казань", "Казань"]
