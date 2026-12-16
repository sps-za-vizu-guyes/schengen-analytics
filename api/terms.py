"""Срок от подачи до готового паспорта по отчётам из таблицы cases. Модель здесь не участвует.

Решения 11 и 26 в docs/product/plan.md: группы городов и срок тех, у кого паспорт готов за последние 60 дней.
Посмотреть все сроки: python -m api.terms
"""

import sqlite3
from datetime import date, timedelta
from pathlib import Path
from statistics import median, quantiles

from pydantic import BaseModel

from etl.extract import dates
from etl.extract.run import DB, MODEL

WINDOW, RECENT = 60, 30   # дней: основной срок и свежий
ENOUGH, MINIMUM = 10, 5   # отчётов: меньше ENOUGH — «мало данных», меньше MINIMUM — срок не показываем

SPB, MOSCOW = "Санкт-Петербург", "Москва"
GROUPS = {
    "Италия": [SPB, "кроме Санкт-Петербурга"],
    "Франция": [MOSCOW, SPB, "другие города"],
    "Испания": ["все города"],
}


class Term(BaseModel):
    country: str
    group: str
    days: int | None = None         # медиана за WINDOW дней
    low: int | None = None          # между low и high уложились 80% людей
    high: int | None = None
    reports: int
    few: bool                       # отчётов мало, срок ненадёжный
    recent_days: int | None = None  # медиана за RECENT дней
    recent_reports: int
    as_of: date | None = None       # дата последнего отчёта по стране


def group_of(country: str, city: str | None) -> str | None:
    """Группа, по которой считаем срок. None: страны нет в списке или без города не понять."""
    if country not in GROUPS:
        return None
    if country == "Испания":
        return "все города"
    if city is None:
        return None
    return city if city in GROUPS[country] else GROUPS[country][-1]


def load_reports(conn: sqlite3.Connection) -> list[dict]:
    """Отчёты последней версии промпта вместе с датой сообщения.

    Человек может написать об одной подаче дважды. Считаем её один раз, берём сообщение, где назван город.
    """
    rows = conn.execute("""
        SELECT c.country, c.city, c.submit, c.ready, substr(m.date, 1, 10), m.author
        FROM cases c JOIN messages m USING (source, chat, msg_id)
        WHERE c.is_report = 1 AND c.model = ? AND c.prompt_version = ?
        ORDER BY c.city IS NULL, c.ready IS NULL, m.date
    """, [MODEL, dates.PROMPT_VERSION])

    reports, seen = [], set()
    for country, city, submit, ready, posted, author in rows:
        if author and submit:
            if (author, country, submit) in seen:
                continue
            seen.add((author, country, submit))
        reports.append({
            "country": country, "city": city, "group": group_of(country, city), "posted": date.fromisoformat(posted),
            "submit": date.fromisoformat(submit) if submit else None,
            "ready": date.fromisoformat(ready) if ready else None,
        })
    return reports


def get_fresh(reports: list[dict], country: str, group: str, window: int = WINDOW) -> list[dict]:
    """Отчёты группы с обеими датами, где паспорт готов за последние window дней."""
    if not reports:
        return []
    # Отсчёт от последнего отчёта, а не от сегодня: чаты выгружаем вручную.
    since = max(r["posted"] for r in reports) - timedelta(days=window)
    return [r for r in reports if r["country"] == country and r["group"] == group
            and r["submit"] and r["ready"] and r["ready"] >= since]


def count_days(report: dict) -> int:
    return (report["ready"] - report["submit"]).days


def get_term(reports: list[dict], country: str, group: str) -> Term:
    days = [count_days(r) for r in get_fresh(reports, country, group)]
    recent = [count_days(r) for r in get_fresh(reports, country, group, RECENT)]
    as_of = max((r["posted"] for r in reports if r["country"] == country), default=None)

    term = Term(country=country, group=group, reports=len(days), few=len(days) < ENOUGH, recent_reports=len(recent),
                as_of=as_of)
    if len(days) >= MINIMUM:
        tenths = quantiles(days, n=10, method="inclusive")
        term.days, term.low, term.high = round(median(days)), round(tenths[0]), round(tenths[-1])
    if len(recent) >= MINIMUM:
        term.recent_days = round(median(recent))

    return term


def get_all_terms(reports: list[dict]) -> list[Term]:
    return [get_term(reports, country, group) for country, groups in GROUPS.items() for group in groups]


def describe(term: Term) -> str:
    head = f"{term.country}, {term.group}: "
    if term.days is None:
        return head + f"данных не хватает, отчётов {term.reports}"

    text = head + f"{term.days} дн., у 80% от {term.low} до {term.high}, отчётов {term.reports}"
    if term.few:
        text += ", мало данных"
    if term.recent_days is not None:
        text += f"; за {RECENT} дней {term.recent_days} дн., отчётов {term.recent_reports}"
    return text + f"; данные на {term.as_of:%d.%m.%Y}"


def main() -> None:
    if not Path(DB).exists():
        raise SystemExit(f"Нет базы {DB}, где её взять: docs/data.md")
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    for term in get_all_terms(load_reports(conn)):
        print(describe(term))


if __name__ == "__main__":
    main()
