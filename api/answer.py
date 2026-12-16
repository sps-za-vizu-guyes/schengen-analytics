"""Ответ чата по шаблону: код выбирает фразу и подставляет в неё посчитанные числа (решение 41).

Форма ответа та же, что в app/src/types.ts.
"""

from datetime import date, timedelta

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from api import terms
from api.question import Question, trip_date
from etl.slots import cities

EXAMPLES_SHOWN = 5

TERM_LABEL = "От подачи до готового паспорта"
NO_SLOT_TERM = "Сколько ждать слота, неизвестно."
TOGETHER = {
    "кроме Санкт-Петербурга": "Считаем вместе все города, кроме Петербурга",
    "другие города": "Считаем вместе все города, кроме Москвы и Петербурга",
    "все города": "Считаем вместе все города",
}
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
          "ноября", "декабря"]


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class Report(CamelModel):
    city: str
    submitted: str
    ready: str
    days: int


class Evidence(CamelModel):
    report_count: int
    reports: list[Report]


class Answer(CamelModel):
    label: str | None = None
    headline: str | None = None
    text: str
    data_date: str | None = None
    evidence: Evidence | None = None


OTHER_TOPIC = Answer(text="Пока отвечаем только на вопрос, сколько ждать визу после подачи. Напишите страну и город "
                          "подачи, например: «Италия, подаюсь в Казани. Сколько ждать?»")
NO_COUNTRY = Answer(text="Напишите, в какую страну нужна виза и где подаёте документы. Отвечаем про Италию, Францию "
                         "и Испанию.")
SLOT = Answer(label="Ожидание слота", headline="Неизвестно",
              text="Сколько дней люди ловят слот, в наших данных не видно. Можем сказать, сколько ждать паспорт после "
                   "подачи.")


def days_text(n: int) -> str:
    """1 день, 2 дня, 5 дней."""
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} день"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} дня"
    return f"{n} дней"


def range_text(low: int, high: int) -> str:
    """от 26 до 91 дня, от 8 до 19 дней."""
    word = "дня" if high % 10 == 1 and high % 100 != 11 else "дней"
    return f"от {low} до {high} {word}"


def day_text(day: date) -> str:
    return f"{day.day} {MONTHS[day.month - 1]}"


def make_evidence(fresh: list[dict], city: str | None) -> Evidence:
    """Несколько свежих отчётов, сначала из города, о котором спросили."""
    ordered = sorted(fresh, key=lambda r: (r["city"] == city, r["ready"]), reverse=True)
    reports = [Report(city=r["city"] or "не указан", submitted=f"{r['submit']:%d.%m}", ready=f"{r['ready']:%d.%m}",
                      days=terms.count_days(r)) for r in ordered[:EXAMPLES_SHOWN]]
    return Evidence(report_count=len(fresh), reports=reports)


def ask_city(reports: list[dict], country: str) -> Answer:
    """Без города срок не назвать: между группами он отличается в разы."""
    known = [terms.get_term(reports, country, group) for group in terms.GROUPS[country]]
    parts = [f"{'остальные города' if term.group in TOGETHER else term.group} — {days_text(term.days)}" for term in known if term.days is not None]
    return Answer(text=f"Срок зависит от города подачи: {', '.join(parts)}. Напишите страну и город вместе, например: "
                       f"«{country}, подаюсь в Казани».")


def make_answer(question: Question, reports: list[dict], today: date) -> Answer:
    if question.topic == "другое":
        return OTHER_TOPIC
    if question.topic == "слот":
        return SLOT
    if question.country is None:
        return NO_COUNTRY
    if question.country not in terms.GROUPS:
        return Answer(label=TERM_LABEL, headline="Нет данных",
                      text=f"Страна {question.country}: свежих отчётов у нас нет. Сейчас отвечаем про Италию, Францию "
                           "и Испанию.")

    city = cities.normalize(question.city) if question.city else None
    group = terms.group_of(question.country, city)
    if group is None:
        return ask_city(reports, question.country)

    term = terms.get_term(reports, question.country, group)
    if term.days is None:
        return Answer(label=TERM_LABEL, headline="Мало данных",
                      text=f"За последние {terms.WINDOW} дней отчётов всего {term.reports}, срок по ним не посчитать.")

    fresh = terms.get_fresh(reports, question.country, group)
    trip = trip_date(question, today)
    if trip:
        label, headline, text = trip_text(term, trip, today)
    else:
        label, headline = TERM_LABEL, days_text(term.days)
        text = [f"У 80% людей вышло {range_text(term.low, term.high)}."]
        if term.recent_days is not None:
            text.append(f"За последний месяц обычный срок — {days_text(term.recent_days)}.")
        text.append(NO_SLOT_TERM)

    if group in TOGETHER:
        own = sum(r["city"] == city for r in fresh)
        text.append(TOGETHER[group] + (f", из города {city} отчётов {own}." if city else "."))
    if term.few:
        text.append("Отчётов мало, цифра приблизительная.")

    return Answer(label=label, headline=headline, text=" ".join(text), data_date=f"{term.as_of:%d.%m.%Y}",
                  evidence=make_evidence(fresh, city))


def trip_text(term: terms.Term, trip: date, today: date) -> tuple[str, str, list[str]]:
    """Крайний день подачи, чтобы паспорт был готов к поездке."""
    usual, careful = trip - timedelta(days=term.days), trip - timedelta(days=term.high)

    if usual < today:
        return "Подать документы", "Можно не успеть", [
            f"Чтобы паспорт был готов к {day_text(trip)}, при обычном сроке, {days_text(term.days)}, подать нужно было "
            f"до {day_text(usual)}. У 80% людей вышло {range_text(term.low, term.high)}."]

    text = [f"Это при обычном сроке, {days_text(term.days)}, чтобы паспорт был готов к {day_text(trip)}."]
    if careful < today:
        text.append(f"Если ждать придётся долго, {days_text(term.high)}, можно не успеть.")
    else:
        text.append(f"С запасом, на долгий срок в {days_text(term.high)}, — до {day_text(careful)}.")
    return "Подать документы", f"до {day_text(usual)}", text + ["Поиск слота сюда не входит."]
