"""Извлечение полей кейса регулярками, без LLM.

Нужен для разведки данных и как базовая линия, с которой сравнивается
LLM-извлечение на gold set. Точность невысокая; все поля могут быть None.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

_MONTHS_GEN = {
    "январ": 1, "феврал": 2, "март": 3, "апрел": 4, "ма": 5, "июн": 6,
    "июл": 7, "август": 8, "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12,
}
_DATE_NUM = re.compile(r"(?<![\d.])(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?(?![\d])")
_DATE_WORD = re.compile(
    r"(?<!\d)(\d{1,2})(?:-?го)?\s+(январ|феврал|март|апрел|ма[йя]|июн|июл|август|сентябр|октябр|ноябр|декабр)[а-я]*\.?(?:\s+(\d{4}))?",
    re.IGNORECASE,
)
# Явный срок берём только в календарных днях: «25 дней» часто означает длину визы,
# «32 рабочих дня» не сравнимы с разницей дат.
_CALENDAR_DAYS = re.compile(r"(?<!\d)(\d{1,3})\s*календарн", re.IGNORECASE)
# Слова рядом с датой готовности паспорта.
_RESULT_HINT = re.compile(
    r"вклеен|готов|смс|sms|получ|выдал|выдан|забрал|статус|оповещ|уведом|доставл|отказ|пришл|решени"
    r"|рассмотр|корзин",
    re.IGNORECASE,
)
# Промежуточные даты: передача из визового центра в консульство, повторная подача.
_INTERMEDIATE_HINT = re.compile(r"консульств|в консул|передан|передал|подач|подал", re.IGNORECASE)
_BEFORE, _AFTER = 25, 15
_NUMBERED_LINE = re.compile(r"^\s*\d{1,2}\s*[.)]", re.MULTILINE)

# Берётся город, упомянутый в тексте первым.
CITIES = {
    "Москва": r"москв|\bмск\b",
    "Санкт-Петербург": r"санкт|петербург|спб|питер",
    "Екатеринбург": r"екатеринбург|екб",
    "Нижний Новгород": r"нижн\w* новгород|н\.\s?новгород|\bнн\b",
    "Казань": r"казан",
    "Новосибирск": r"новосибирск",
    "Самара": r"самар",
    "Ростов-на-Дону": r"ростов",
    "Краснодар": r"краснодар",
    "Калининград": r"калининград",
    "Мурманск": r"мурманск",
    "Петрозаводск": r"петрозаводск",
    "Пермь": r"перм[ьи]",
    "Уфа": r"\bуф[аеы]\b",
    "Воронеж": r"воронеж",
    "Красноярск": r"красноярск",
    "Владивосток": r"владивосток",
    "Иркутск": r"иркутск",
    "Тюмень": r"тюмен",
    "Челябинск": r"челябинск",
    "Омск": r"\bомск",
    "Сочи": r"\bсочи",
    "Волгоград": r"волгоград",
    "Саратов": r"саратов",
    "Хабаровск": r"хабаровск",
    "Ярославль": r"ярослав",
    "Новгород": r"новгород",
}
_CITY_RE = {name: re.compile(pat, re.IGNORECASE) for name, pat in CITIES.items()}

OPERATORS = {
    "VMS": r"\bvms\b|вмс",
    "Almaviva": r"almaviva|альмавив",
    "VFS": r"\bvfs\b|вфс",
    "BLS": r"\bbls\b",
    "VisaMetric": r"visametric|визаметрик",
    "GVCW": r"gvcw|gvc world",
    "Консульство": r"консульств",
}
_OPERATOR_RE = {name: re.compile(pat, re.IGNORECASE) for name, pat in OPERATORS.items()}

_MULTI = re.compile(r"мульт|mult|многократ|\bmev\b", re.IGNORECASE)
_SINGLE = re.compile(r"однократ|\bsingle\b|под даты|\b1 въезд", re.IGNORECASE)
# Отказ как результат подачи: строка шаблона «5. Отказ п.3» или «пришёл отказ».
# Упоминания прошлых отказов в визовой истории («2022 - отказ Венгрия») не считаются.
_REFUSAL = re.compile(
    r"(?im)^\s*(?:\d{1,2}\s*[.)]\s*)?(?:результат\W*|итог\W*|решение\W*)?отказ\b"
    r"|(?:получил[аи]?|пришел|пришёл|дали|влепили|результат|итог|решение)\W{0,15}отказ"
)


@dataclass
class RuleCase:
    n_numbered_lines: int
    looks_like_report: bool
    city: str | None
    operator: str | None
    submit_date: date | None
    result_date: date | None
    processing_days: int | None
    processing_days_source: str | None  # "dates" | "explicit"
    explicit_calendar_days: int | None  # «N календарных дней» в тексте
    entries: str | None  # "multiple" | "single"
    refused: bool


def _year(raw: str | None, posted: date) -> int:
    if raw is None:
        return posted.year
    y = int(raw)
    return y + 2000 if y < 100 else y


def find_dates(text: str, posted: date) -> list[tuple[int, date]]:
    """Все даты в тексте с позициями; год без указания берётся из даты поста."""
    found = []
    for m in _DATE_NUM.finditer(text):
        d, mth, y = m.groups()
        found.append((m.start(), d, mth, y))
    for m in _DATE_WORD.finditer(text):
        d, word, y = m.groups()
        mth = next(v for k, v in _MONTHS_GEN.items() if word.lower().startswith(k))
        found.append((m.start(), d, mth, y))

    result = []
    for pos, d, mth, y in sorted(found):
        try:
            value = date(_year(y, posted), int(mth), int(d))
        except ValueError:
            continue
        # «05.05» в январском посте относится к прошлому году.
        if y is None and value > posted + timedelta(days=1):
            value = value.replace(year=value.year - 1)
        result.append((pos, value))
    return result


def _processing_from_dates(
    text: str, dates: list[tuple[int, date]], posted: date
) -> tuple[date, date] | None:
    """Пара «подача -> готовность».

    Подача: первая дата в тексте не позже даты поста и не старше 400 дней.
    Готовность: следующая дата в пределах 1–180 дней от подачи и не позже поста;
    даты рядом с «консульство», «передан» пропускаются (это промежуточный этап),
    предпочтение дате, рядом с которой стоит «вклеена», «смс», «готов» и т.п.
    """
    for i, (_, submit) in enumerate(dates):
        if posted - timedelta(days=400) <= submit <= posted:
            break
    else:
        return None
    candidates = [
        (pos, d) for pos, d in dates[i + 1:]
        if 1 <= (d - submit).days <= 180 and d <= posted + timedelta(days=1)
    ]
    candidates = [
        (pos, d) for pos, d in candidates
        if not _INTERMEDIATE_HINT.search(text[max(0, pos - _BEFORE): pos + _AFTER])
    ]
    if not candidates:
        return None
    for pos, d in candidates:
        if _RESULT_HINT.search(text[max(0, pos - _BEFORE): pos + _AFTER]):
            return submit, d
    return submit, candidates[0][1]


def _first(patterns: dict[str, re.Pattern], text: str) -> str | None:
    best = None
    for name, pat in patterns.items():
        if m := pat.search(text):
            if best is None or m.start() < best[0]:
                best = (m.start(), name)
    return best[1] if best else None


def extract(text: str, posted_at: datetime) -> RuleCase:
    posted = posted_at.date()
    numbered = len(_NUMBERED_LINE.findall(text))
    pair = _processing_from_dates(text, find_dates(text, posted), posted)
    m = _CALENDAR_DAYS.search(text)
    explicit = int(m.group(1)) if m and 1 <= int(m.group(1)) <= 180 else None

    days, source = None, None
    if pair:
        days, source = (pair[1] - pair[0]).days, "dates"
    elif explicit is not None:
        days, source = explicit, "explicit"

    multi, single = _MULTI.search(text), _SINGLE.search(text)
    entries = None
    if multi and not single:
        entries = "multiple"
    elif single and not multi:
        entries = "single"

    refused = bool(_REFUSAL.search(text))
    return RuleCase(
        n_numbered_lines=numbered,
        looks_like_report=numbered >= 4 or pair is not None,
        city=_first(_CITY_RE, text),
        operator=_first(_OPERATOR_RE, text),
        submit_date=pair[0] if pair else None,
        result_date=pair[1] if pair else None,
        processing_days=days,
        processing_days_source=source,
        explicit_calendar_days=explicit,
        entries=entries,
        refused=refused,
    )
