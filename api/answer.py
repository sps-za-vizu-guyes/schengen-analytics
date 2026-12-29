"""Ответ чата по шаблону: код выбирает фразу и подставляет в неё посчитанные числа (решение 41).

Форма ответа та же, что в app/src/types.ts.
"""

from collections import Counter
from datetime import date, timedelta

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from api import places, terms
from api.question import Known, Question, submit_date, trip_date
from etl.slots import cities

EXAMPLES_SHOWN = 5

TERM_LABEL = "От подачи до готового паспорта"
NO_SLOT_TERM = "Сколько ловить слот, я не знаю, это время заложите отдельно."
EXCEPT = {"кроме Санкт-Петербурга": ", кроме Петербурга", "другие города": ", кроме Москвы и Петербурга", "все города": ""}
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
          "ноября", "декабря"]
MONTHS_IN = ["январе", "феврале", "марте", "апреле", "мае", "июне", "июле", "августе", "сентябре", "октябре",
             "ноябре", "декабре"]
ROUGHLY = {range(26, 36): "около месяца", range(41, 50): "около полутора месяцев", range(55, 66): "около двух месяцев",
           range(85, 96): "около трёх месяцев"}

ASK_COUNTRY = {"Италия": "А в Италию?", "Франция": "А во Францию?", "Испания": "А в Испанию?"}
CITY_REPLIES = ["В Москве", "В Петербурге", "В Казани"]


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
    understood: str | None = None
    known: Known | None = None
    suggestions: list[str] | None = None


HELLO = Answer(text="Привет! Подскажу, сколько ждать паспорт с визой после подачи документов.\n\n"
                    "Куда едете и где подаёте? Например: «Италия, подаюсь в Казани».")
THANKS = Answer(text="Рад помочь! Если поменяется страна, город или дата поездки, напишите, пересчитаю.")
BYE = Answer(text="До свидания! Перед подачей загляните ещё раз: сроки меняются.")
OTHER_TOPIC = Answer(text="С этим пока не помогу. Я знаю, сколько ждать паспорт после подачи в Италию, Францию и Испанию "
                          "и где в России принимают документы.\n\nЕсли вопрос о документах или отказе, точнее всего "
                          "ответит визовый центр.")
ABOUT_CHAT = Answer(text="Я считаю по свежим отчётам людей, сколько ждать паспорт после подачи в Италию, Францию и Испанию. "
                         "Назовите город и дату поездки, и подскажу, до какого числа подать документы. Ещё знаю, где в "
                         "России их принимают.\n\nА вот сколько ловить слот, какие нужны документы и дадут ли визу, "
                         "не скажу.")
SLOT = Answer(label="Ожидание слота", headline="Не знаю",
              text="Люди редко пишут, сколько ловили слот, поэтому честной цифры у меня нет.\n\nЗато могу сказать, "
                   "сколько ждать паспорт после подачи.",
              suggestions=["А сколько ждать после подачи?", "Где принимают документы?"])


def days_text(n: int) -> str:
    """1 день, 2 дня, 5 дней."""
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} день"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} дня"
    return f"{n} дней"


def range_text(low: int, high: int) -> str:
    """от 26 до 91 дня, от 8 до 19 дней."""
    return f"от {low} до {of_days(high)}"


def of_days(n: int) -> str:
    """91 дня, 36 дней."""
    return f"{n} {'дня' if n % 10 == 1 and n % 100 != 11 else 'дней'}"


def reports_text(n: int) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} отчёт"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} отчёта"
    return f"{n} отчётов"


def day_text(day: date) -> str:
    return f"{day.day} {MONTHS[day.month - 1]}"


def join(*parts: list[str]) -> str:
    return "\n\n".join(" ".join(part) for part in parts if part)


def suggest(country: str, group: str, month: int | None = None) -> list[str]:
    """В Испании срок от города не зависит, поэтому другой город не предлагаем."""
    found = []
    if len(terms.GROUPS[country]) > 1:
        found.append("А в Москве?" if group == terms.SPB else "А в Петербурге?")
    if month:
        found.append(f"Еду в {MONTHS_IN[month - 1]}")
    return found + [text for name, text in ASK_COUNTRY.items() if name != country]


def understood_text(question: Question, today: date) -> str | None:
    city = question.city and (cities.normalize(question.city) or question.city)
    trip = trip_date(question, today)
    submit = submit_date(question, trip) if trip else None
    parts = [question.country, city, f"подача {day_text(submit)}" if submit else None,
             f"поездка {day_text(trip)}" if trip else None]
    return ", ".join(part for part in parts if part) or None


def not_understood(question: Question, today: date) -> Answer:
    last = understood_text(question, today)
    return Answer(text="Не вижу в сообщении новой страны, города или даты, поэтому прошлый ответ не меняю"
                       f"{f': {last}' if last else ''}.\n\nХотите сравнить? Назовите другой город или страну.",
                  suggestions=[text for name, text in ASK_COUNTRY.items() if name != question.country])


def make_evidence(fresh: list[dict], city: str | None) -> Evidence:
    """Несколько свежих отчётов, сначала из города, о котором спросили."""
    ordered = sorted(fresh, key=lambda r: (r["city"] == city, r["ready"]), reverse=True)
    reports = [Report(city=r["city"] or "не указан", submitted=f"{r['submit']:%d.%m}", ready=f"{r['ready']:%d.%m}",
                      days=terms.count_days(r)) for r in ordered[:EXAMPLES_SHOWN]]
    return Evidence(report_count=len(fresh), reports=reports)


def count_cities(reports: list[dict], country: str) -> Counter:
    fresh = [r for group in terms.GROUPS[country] for r in terms.get_fresh(reports, country, group)]
    return Counter(r["city"] for r in fresh if r["city"])


def list_cities(reports: list[dict], country: str | None) -> Answer:
    check = f"Это данные за {places.AS_OF}, перед подачей сверьтесь с сайтом визового центра."
    if country in terms.GROUPS:
        top = ", ".join(f"{city} ({n})" for city, n in count_cities(reports, country).most_common(3))
        often = [f"Больше всего свежих отчётов по городам: {top}."] if top else []
        return Answer(label="Где в России подают документы", headline=country,
                      text=join([f"{', '.join(places.get_cities(country))}."], often, [check, "Какой город вам подходит?"]),
                      suggestions=[*CITY_REPLIES, *(text for name, text in ASK_COUNTRY.items() if name != country)])

    first = f"По стране {country} данных у меня нет, но вот что знаю:" if country else "Зависит от того, куда едете:"
    lists = [[f"{name}: {', '.join(places.get_cities(name))}."] for name in terms.GROUPS]
    return Answer(text=join([first], *lists, [check]), suggestions=list(terms.GROUPS))


def ask_city(reports: list[dict], country: str, unknown_city: str | None) -> Answer:
    """Без города срок не назвать: между группами он отличается в разы."""
    known = [terms.get_term(reports, country, group) for group in terms.GROUPS[country]]
    others = "остальные города" if len(known) > 1 else "все города"
    parts = ", ".join(f"{others if term.group in EXCEPT else term.group} — {days_text(term.days)}"
                      for term in known if term.days is not None)
    if unknown_city:
        return Answer(text=join([f"По месту подачи «{unknown_city}» отчётов у меня нет, поэтому срок не назову."],
                                [f"В России документы принимают в городах: {', '.join(places.get_cities(country))}."],
                                [f"Обычный срок там: {parts}. Подойдёт какой-нибудь из них?"]),
                      suggestions=CITY_REPLIES)
    return Answer(text=join([f"Где подаёте документы? От города зависит срок: {parts}."]), suggestions=CITY_REPLIES)


def ask_country(question: Question) -> Answer:
    ask = "Куда едете?" if question.city else "Куда едете и где подаёте документы?"
    return Answer(text=f"{ask} Я знаю сроки для Италии, Франции и Испании.", suggestions=list(terms.GROUPS))


FIXED = {"привет": HELLO, "спасибо": THANKS, "пока": BYE, "другое": OTHER_TOPIC, "о чате": ABOUT_CHAT, "слот": SLOT}


def make_answer(question: Question, reports: list[dict], today: date, known: Known | None = None) -> Answer:
    if question.topic in FIXED:
        return FIXED[question.topic]
    if question.topic == "города":
        return list_cities(reports, question.country)
    if question.country is None:
        return ask_country(question)
    if question.country not in terms.GROUPS:
        return Answer(label=TERM_LABEL, headline="Нет данных",
                      text=f"По стране {question.country} свежих отчётов у меня нет, а гадать не хочу. Могу подсказать про "
                           "Италию, Францию и Испанию.", suggestions=list(ASK_COUNTRY.values()))

    city = cities.normalize(question.city) if question.city else None
    group = terms.group_of(question.country, city)
    if group is None or (question.city and city is None):
        return ask_city(reports, question.country, question.city)

    term = terms.get_term(reports, question.country, group)
    if term.days is None:
        return Answer(label=TERM_LABEL, headline="Мало данных",
                      text=f"За последние {terms.WINDOW} дней у меня только {reports_text(term.reports)}. Срок по ним не "
                           "назову: он получился бы случайным.", suggestions=suggest(question.country, group))

    fresh = terms.get_fresh(reports, question.country, group)
    trip = trip_date(question, today)
    submit = submit_date(question, trip) if trip else None
    if submit:
        label, headline, main, after = fit_text(term, submit, trip, today, reports)
        month = None
    elif trip:
        label, headline, main, after = trip_text(term, trip, today, reports)
        month = None
    else:
        label, headline, main = TERM_LABEL, days_text(term.days), term_text(term)
        # Про слот и дату говорим один раз за разговор, иначе каждый ответ заканчивается одинаково
        after = [] if had_term(known) else [NO_SLOT_TERM, "Когда поездка? Подскажу, до какого числа подать документы."]
        month = (today + timedelta(days=term.high)).month % 12 + 1

    return Answer(label=label, headline=headline, text=join(main, group_text(term, city, fresh), after),
                  data_date=f"{term.as_of:%d.%m.%Y}", evidence=make_evidence(fresh, city),
                  suggestions=suggest(question.country, group, month))


def had_term(known: Known | None) -> bool:
    return (known is not None and known.topic == "срок"
            and terms.group_of(known.country, known.city and cities.normalize(known.city)) is not None)


def term_text(term: terms.Term) -> list[str]:
    roughly = next((text for days, text in ROUGHLY.items() if term.days in days), None)
    spread = f"у восьми из десяти человек вышло {range_text(term.low, term.high)}."
    if term.high - term.low >= 30:
        text = [f"Это {roughly}, но разброс большой: {spread}" if roughly else f"Разброс большой: {spread}"]
    else:
        text = [f"Это {roughly}."] if roughly else []
        text.append(spread.capitalize())

    if term.recent_days is not None:
        change = (term.recent_days - term.days) / term.days
        pace = "примерно так же" if abs(change) < 0.15 else "быстрее" if change < 0 else "дольше"
        text.append(f"В последний месяц {pace}: обычно {days_text(term.recent_days)}.")
    return text


def group_text(term: terms.Term, city: str | None, fresh: list[dict]) -> list[str]:
    text = []
    if term.group in EXCEPT:
        others = f"другими городами{EXCEPT[term.group]}"
        own = sum(r["city"] == city for r in fresh)
        if city is None:
            text.append(f"Считаю по всем городам вместе{EXCEPT[term.group]}.")
        elif own == 0:
            text.append(f"О подаче {cities.where(city)} отчётов у меня нет, поэтому сужу по другим городам{EXCEPT[term.group]}.")
        elif own < terms.ENOUGH:
            text.append(f"О подаче {cities.where(city)} у меня только {reports_text(own)}, поэтому считаю вместе с {others}.")
        else:
            text.append(f"Из {len(fresh)} отчётов {own} — о подаче {cities.where(city)}, остальные из других городов{EXCEPT[term.group]}.")
        if city and city not in places.get_cities(term.country):
            text.append(f"И проверьте, принимают ли там документы в эту страну: в моём списке города {city} нет.")
    if term.few:
        text.append("Отчётов пока мало, так что цифра приблизительная.")
    return text


def trip_text(term: terms.Term, trip: date, today: date, reports: list[dict]) -> tuple[str, str, list[str], list[str]]:
    """Крайний день подачи, чтобы паспорт был готов к поездке."""
    usual, careful = trip - timedelta(days=term.days), trip - timedelta(days=term.high)
    if usual < today:
        text = [f"Обычно ждут {days_text(term.days)}, значит, к {day_text(trip)} подать нужно было до {day_text(usual)}."]
        if trip - timedelta(days=term.low) >= today:
            text.append(f"Успеть можно, если повезёт: в {days_text(term.low)} или меньше укладывался один из десяти.")
        else:
            text.append(f"Даже быстрый срок, {days_text(term.low)}, уже не укладывается.")
        return "Подать документы", "Можно не успеть", text, faster_text(term, trip, today, reports) + [
            "Невозвратные билеты лучше пока не покупать."]

    text = [f"Это расчёт на обычный срок, {days_text(term.days)}, чтобы паспорт был готов к {day_text(trip)}."]
    if careful < today:
        text.append(f"Запаса мало: у одного из десяти выходило дольше, чем {days_text(term.high)}, тогда можно не успеть.")
    else:
        text.append(f"Спокойнее подать до {day_text(careful)}: тогда хватит и {of_days(term.high)}, дольше ждал только "
                    "один из десяти.")
    return "Подать документы", f"до {day_text(usual)}", text, [NO_SLOT_TERM]


def fit_text(term: terms.Term, submit: date, trip: date, today: date,
             reports: list[dict]) -> tuple[str, str, list[str], list[str]]:
    """Успеет ли паспорт к поездке, если дата подачи уже известна."""
    label = "Успеет ли паспорт к поездке"
    ready = submit + timedelta(days=term.days)
    usual, careful = trip - timedelta(days=term.days), trip - timedelta(days=term.high)
    text = [f"Обычно ждут {days_text(term.days)}, значит, при подаче {day_text(submit)} паспорт будет готов к {day_text(ready)}."]

    if submit <= careful:
        late = submit + timedelta(days=term.high)
        text.append(f"Даже если ждать {days_text(term.high)}, это {day_text(late)}, а поездка {day_text(trip)}. "
                    "Дольше ждал только один из десяти.")
        return label, "Должны успеть", text, []

    after = ["Невозвратные билеты лучше пока не покупать."]
    if submit <= usual:
        text.append(f"Но у одного из десяти выходило дольше, чем {days_text(term.high)}, тогда к {day_text(trip)} можно не успеть.")
        if careful >= today:
            after.insert(0, f"Если получится, подайте до {day_text(careful)}, так спокойнее.")
        return label, "Рискованно", text, after

    text.append(f"Это позже поездки {day_text(trip)}.")
    if submit + timedelta(days=term.low) <= trip:
        text.append(f"Успеть можно, если повезёт: в {days_text(term.low)} или меньше укладывался один из десяти.")
    if submit >= today:
        if usual >= today:
            after.insert(0, f"Чтобы успеть при обычном сроке, подайте до {day_text(usual)}.")
        after = faster_text(term, trip, submit, reports) + after
    return label, "Скорее всего, не успеете", text, after


def faster_text(term: terms.Term, trip: date, today: date, reports: list[dict]) -> list[str]:
    """Другие города той же страны, где при обычном сроке ещё можно успеть."""
    for group in terms.GROUPS[term.country]:
        other = terms.get_term(reports, term.country, group)
        if group != term.group and other.days is not None and trip - timedelta(days=other.days) >= today:
            where = "в других городах" if group in EXCEPT else cities.where(group)
            return [f"Быстрее сейчас {where}, обычно {days_text(other.days)}: уточните, можно ли вам подать документы там."]
    return []
