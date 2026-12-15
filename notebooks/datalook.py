"""Загрузка, разметка и чтение всех данных проекта для ноутбуков data_overview.ipynb и workbook.ipynb.

Общая база сообщений лежит вне git, в data/interim/messages.sqlite.
Официальная статистика, слоты и требования консульств берутся из репозитория, из data/processed/.
"""

from __future__ import annotations

import json
import re
import sqlite3
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data/interim/messages.sqlite"
FORUM_STATS = ROOT / "data/processed/forum_stats.json"
EC_STATS = ROOT / "data/processed/eu/comprehensive/comprehensive_country_statistics.csv"
EC_OBSERVATIONS = ROOT / "data/processed/eu/comprehensive/comprehensive_observations.csv"
SLOTS = ROOT / "data/processed/slots"
KB_MANIFEST = ROOT / "data/processed/kb/manifest.json"

# Страны Шенгена: код -> (название, как страну называют в тексте).
COUNTRIES = {
    "ES": ("Испания", r"испани|испанск"),
    "IT": ("Италия", r"итали|итальян"),
    "FR": ("Франция", r"франци|француз"),
    "GR": ("Греция", r"греци|греческ"),
    "HU": ("Венгрия", r"венгри|венгерск"),
    "DE": ("Германия", r"германи|немецк"),
    "FI": ("Финляндия", r"финлянд|финск|финк"),
    "PT": ("Португалия", r"португал"),
    "AT": ("Австрия", r"австри"),
    "CH": ("Швейцария", r"швейцар"),
    "BG": ("Болгария", r"болгар"),
    "HR": ("Хорватия", r"хорват"),
    "CZ": ("Чехия", r"чехи|чешск"),
    "PL": ("Польша", r"польш|польск"),
    "NL": ("Нидерланды", r"нидерланд|голланд"),
    "SI": ("Словения", r"словени"),
    "SK": ("Словакия", r"словаки|словацк"),
    "MT": ("Мальта", r"мальт"),
    "EE": ("Эстония", r"эстони"),
    "LV": ("Латвия", r"латви"),
    "LT": ("Литва", r"литв|литовск"),
    "NO": ("Норвегия", r"норвеги|норвежск"),
    "SE": ("Швеция", r"швеци|шведск"),
    "DK": ("Дания", r"\bдани[яиюей]\b|датск"),
    "BE": ("Бельгия", r"бельги"),
    "IS": ("Исландия", r"исланд"),
    "LU": ("Люксембург", r"люксембург"),
    "RO": ("Румыния", r"румын"),
    "LI": ("Лихтенштейн", r"лихтенштейн"),
}
COUNTRY_NAME = {code: name for code, (name, _) in COUNTRIES.items()}
# Раздел форума -> код страны. «Швеция и Дания» ведёт тему статистики только по Швеции.
SECTION_CODE = {name: code for code, name in COUNTRY_NAME.items()} | {"Швеция и Дания": "SE"}

# Темы вопросов. Словари собраны по словам, которые выделил разбор тем (question_topics),
# а не придуманы заранее. Одно сообщение может попасть в несколько тем.
THEMES = {
    "Запись и слоты": r"слот|запис[ьиаы]|записа|бот[аыуо]?\b|ловить|ловл|пойма|раздач|верификац|аккаунт|очеред",
    "Сайт визового центра": r"сайт|ошибк|не работает|не открыва|завис|\b50[23]\b|блок",
    "Финансы и работа": r"справк|выписк|сч[её]т|остат|движени|ндфл|доход|зарплат|спонсор|самозанят|\bип\b|пенсионер|безработн",
    "Брони, билеты, страховка": r"брон|отел|билет|страховк|маршрут|букинг|перел[её]т",
    "Анкета, фото, копии": r"анкет|фото|копи[яюйи]|распечат|нотариал|согласи|перевод",
    "Сроки и статус": r"срок|сколько (?:ждать|ждали|дней|делал)|рассм[ао]тр|статус|задерж|готовност|трек|когда прид",
    "Паспорт: выдача и доставка": r"забрать|забира|доставк|курьер|выдач[аеиу] паспорт|получени[еяю] паспорт",
    "Куда и где подаваться": r"куда (?:лучше |проще |сейчас )?(?:пода|обращ)|как(?:ую|ая) стран|в какой стран|прописк|регион|по месту|перв\w+ въезд|стран\w+ (?:первого )?въезд|основн\w+ стран",
    "Шансы и какую визу дадут": r"шанс|мульт|на сколько (?:да|выда)|какую визу да|чист\w+ паспорт|перв\w+ (?:виз|шенген)|визов\w+ истори|под даты|коридор",
    "Отказы": r"отказ|апелляц|аппеляц",
    "Поездка и граница": r"границ|пограничн|пересадк|транзит|90/180|\bees\b|штамп|пересеч",
    "Цена": r"сколько стоит|стоимост|\bцен[аыу]\b|сбор|оплат",
}

CITIES = {
    "Москва": r"москв|\bмск\b",
    "Санкт-Петербург": r"санкт|петербург|\bспб\b|питер",
    "Екатеринбург": r"екатеринбург|\bекб\b",
    "Казань": r"казан",
    "Самара": r"самар",
    "Новосибирск": r"новосиб",
    "Ростов-на-Дону": r"ростов",
    "Краснодар": r"краснодар",
    "Нижний Новгород": r"нижн\w+ новгород|\bнн\b",
    "Калининград": r"калининград",
    "Уфа": r"\bуф[аеы]\b",
    "Пермь": r"перм[ьи]",
    "Красноярск": r"красноярск",
    "Иркутск": r"иркутск",
    "Владивосток": r"владивосток",
}

# Кто спрашивает: что человек сам сказал о себе и поездке в тексте вопроса.
# Возраст, срок и цель поездки называют редко, поэтому словарь ловит только явные слова.
TRAITS = {
    "едет с детьми": r"\bдет[ией]|\bдетск|реб[её]н|несовершеннолет|\bсын|\bдоч",
    "едет с супругом": r"\bмуж|\bжен[аеуыо]\b|супруг",
    "едет с родителями": r"\bмам[аеуыо]\b|\bпап[аеуыо]\b|родител|бабушк|дедушк",
    "пенсионер": r"пенсионер|пенси[яюи]",
    "студент, школьник": r"студент|школьник|учусь|универ",
    "ИП, самозанятый, фриланс": r"\bип\b|самозанят|фриланс",
    "не работает": r"безработн|не работа[юе]|домохозяйк|декрет",
    "первый шенген": r"перв\w+ (?:шенген|виз)|чист\w+ паспорт|нет шенген|не было шенген",
    "цель: туризм": r"турист|туризм|отдых|отпуск",
    "цель: к родным, по приглашению": r"приглашен|родственник|к (?:мужу|жене|сыну|дочери|маме|родителям|парню|девушке)",
    "цель: работа, учёба": r"командировк|делов\w+ виз|учебн\w+ виз|студенческ\w+ виз|конференц|выставк",
    "недвижимость, ВНЖ": r"недвижимост|\bвнж\b|резидент|собственник",
    "регион, не Москва и не Петербург": "|".join(
        pattern for city, pattern in CITIES.items() if city not in ("Москва", "Санкт-Петербург")
    ) + r"|в регион|из регион|прописк",
}

_WORD = re.compile(r"[a-zа-яё]+(?:-[a-zа-яё]+)?")
_CONTENT_POS = {"NOUN", "VERB", "INFN", "ADJF", "ADJS", "PRTF", "PRTS"}
# Слова вежливости и общие глаголы: есть почти в каждом вопросе и тему не различают.
_STOP = set(
    "быть мочь это этот весь который такой свой наш ваш мой сам один другой какой "
    "вопрос подсказать пожалуйста спасибо добрый день вечер утро здравствовать привет ребята "
    "знать сказать говорить писать написать нужно надо можно хотеть стать год раз человек тот".split()
)
_REPORT_ITEM = re.compile(r"(?m)^\s*([1-6])\s*[.)]")
# «16 дней», «16 рабочих дней», «16 раб. дн.» и короткое «16 рабочих».
_DAYS = re.compile(r"(\d{1,3})\s*(?:(?:календарн\w*\s*|рабоч\w*\s*|раб\.?\s*)?(?:дн[яе]й?|день|дня|суток)|календарн\w+|рабоч\w+)")


def load_messages() -> pd.DataFrame:
    """Вся таблица messages с датой и признаками «вопрос» и «начало ветки»."""
    with sqlite3.connect(DB) as con:
        frame = pd.read_sql(
            "SELECT source, chat, msg_id, date, author, reply_to, thread_id, text FROM messages", con
        )
    frame["date"] = pd.to_datetime(frame["date"])
    frame["is_question"] = frame["text"].str.contains("?", regex=False)
    frame["is_root"] = frame["reply_to"].isna()
    return frame


def _as_text_table(frame: pd.DataFrame, columns: list[str]):
    """Таблица для чтения: текст целиком, с переносами строк, без обрезки."""
    table = frame[[*columns, "text"]].copy()
    table["date"] = table["date"].dt.strftime("%d.%m.%Y")
    return table.style.hide(axis="index").format(precision=0, na_rep="—").set_properties(
        subset=["text"], **{"white-space": "pre-wrap", "text-align": "left", "max-width": "900px"}
    )


def read(frame: pd.DataFrame, count: int = 20, seed: int = 0, columns: tuple[str, ...] = ("date", "chat")):
    """Случайные сообщения целиком, чтобы читать глазами. Другой seed — другая выборка."""
    picked = frame.sample(min(count, len(frame)), random_state=seed)
    return _as_text_table(picked, list(columns))


def read_threads(messages: pd.DataFrame, roots: pd.DataFrame, count: int = 5, seed: int = 0, replies: int = 8):
    """Случайные ветки целиком: вопрос и первые ответы на него по порядку."""
    picked = roots.sample(min(count, len(roots)), random_state=seed)
    parts = []
    for number, root in enumerate(picked.itertuples(), start=1):
        thread = messages[(messages.chat == root.chat) & (messages.thread_id == root.thread_id)]
        thread = thread.sort_values("date").head(replies + 1)
        role = np.where(thread.msg_id == root.msg_id, "вопрос", "ответ")
        parts.append(thread.assign(ветка=number, кто=role))
    return _as_text_table(pd.concat(parts), ["ветка", "кто", "date"])


def find(frame: pd.DataFrame, pattern: str) -> pd.DataFrame:
    """Сообщения, где встречается шаблон (регулярное выражение, регистр не важен)."""
    return frame[frame["text"].str.contains(pattern, case=False, regex=True)]


def forum_topics() -> pd.DataFrame:
    """Темы форума из сводки загрузчика: раздел, заголовок и вид темы."""
    stats = json.loads(FORUM_STATS.read_text(encoding="utf-8"))
    topics = pd.DataFrame(
        {"chat": topic_id, "section": row["section"], "title": row["title"]} for topic_id, row in stats.items()
    )
    topics["kind"] = np.where(topics["title"].str.startswith("Статистика"), "статистика", "обсуждение")
    topics["country"] = topics["section"].map(SECTION_CODE)
    return topics


def flag(texts: pd.Series, patterns: dict[str, str]) -> pd.DataFrame:
    """По столбцу на каждый шаблон: встречается ли он в тексте."""
    lowered = texts.str.lower()
    return pd.DataFrame({name: lowered.str.contains(pattern, regex=True) for name, pattern in patterns.items()})


def country_mentions(texts: pd.Series) -> pd.DataFrame:
    return flag(texts, {code: pattern for code, (_, pattern) in COUNTRIES.items()})


def lemmatize(texts: pd.Series) -> pd.Series:
    """Тексты -> строки из начальных форм содержательных слов (существительные, глаголы, прилагательные)."""
    import pymorphy3

    morph = pymorphy3.MorphAnalyzer()

    @lru_cache(maxsize=None)
    def lemma(word: str) -> str | None:
        if word.isascii():
            return word if len(word) > 2 else None
        parsed = morph.parse(word)[0]
        if parsed.tag.POS not in _CONTENT_POS:
            return None
        normal = parsed.normal_form.replace("ё", "е")
        return None if normal in _STOP or len(normal) < 3 else normal

    def lemmas(text: str) -> str:
        return " ".join(found for word in _WORD.findall(text.lower()) if (found := lemma(word)))

    return texts.map(lemmas)


def question_topics(lemmas: pd.Series, n_topics: int = 30) -> tuple[pd.Series, pd.DataFrame]:
    """Темы без заранее заданного списка: TF-IDF по словам и парам слов, затем разложение NMF.

    Возвращает номер темы для каждого текста и таблицу тем: доля текстов и самые весомые слова.
    """
    from sklearn.decomposition import NMF
    from sklearn.feature_extraction.text import TfidfVectorizer

    vectorizer = TfidfVectorizer(min_df=15, max_df=0.25, ngram_range=(1, 2), sublinear_tf=True)
    matrix = vectorizer.fit_transform(lemmas)
    model = NMF(n_components=n_topics, init="nndsvd", random_state=0, max_iter=400)
    weights = model.fit_transform(matrix)
    assigned = pd.Series(weights.argmax(axis=1), index=lemmas.index, name="topic")
    terms = np.array(vectorizer.get_feature_names_out())
    table = pd.DataFrame({
        "доля": assigned.value_counts(normalize=True).reindex(range(n_topics), fill_value=0.0),
        "слова": [", ".join(terms[np.argsort(-row)[:8]]) for row in model.components_],
    })
    return assigned, table.sort_values("доля", ascending=False)


def parse_reports(texts: pd.Series) -> pd.DataFrame:
    """Грубый разбор отчётов форума регулярными выражениями: что в отчёте есть, а не точное извлечение.

    Отчёт по шаблону — сообщение, где есть хотя бы четыре нумерованных пункта из 1–6.
    Срок рассмотрения (days) — число перед словом «дней» в пункте 3 «сколько дней делалась виза», от 1 до 200.
    Если в пункте 3 срок записан иначе («месяц», две даты), срока нет: число из других пунктов не берётся.
    Вид дней (days_kind) — как автор назвал дни в пункте 3: рабочие, календарные или не указано.
    Отказ (refused) — слово «отказ» в пункте 5 «что дали», то есть исход этой подачи, а не прошлых.
    """
    lowered = texts.str.lower()
    items = report_items(texts)
    term = items["срок рассмотрения"]
    days = pd.to_numeric(term.str.extract(_DAYS)[0], errors="coerce")
    days = days.where(days.between(1, 200))
    kind = np.select([term.str.contains(r"\bраб"), term.str.contains("календ")], ["рабочие", "календарные"], "не указано")
    head = lowered.str.slice(0, 150)
    city = pd.Series(pd.NA, index=texts.index, dtype="object")
    for name, pattern in reversed(list(CITIES.items())):
        city = city.mask(head.str.contains(pattern, regex=True), name)
    return pd.DataFrame({
        "is_report": texts.map(lambda text: len(set(_REPORT_ITEM.findall(text))) >= 4),
        "city": city,
        "days": days,
        "days_kind": pd.Series(kind, index=texts.index).where(days.notna()),
        "refused": items["что дали"].str.contains("отказ"),
        "has_date": lowered.str.contains(r"\b\d{1,2}[./]\d{1,2}(?:[./]\d{2,4})?\b", regex=True),
        "multi": lowered.str.contains("мульт", regex=False),
        "single": lowered.str.contains("однократ", regex=False),
        "refusal": lowered.str.contains(r"\bотказ", regex=True),
        "history": lowered.str.contains(r"виз\w* истори|шенген\w* (?:не было|нет)|чист\w+ паспорт|были? (?:виз|шенген)|мульт\w* (?:за|в) 20", regex=True),
    })


# Пункты шаблона отчёта на форуме, как они заданы в шапке тем статистики.
# Пункты 1–5 одинаковы почти во всех темах. Пункты 6 и 7 от темы к теме разные:
# документы, цель поездки или примечания, поэтому у них нет общего названия.
REPORT_ITEMS = {
    1: "город",
    2: "дата подачи",
    3: "срок рассмотрения",
    4: "визовая история",
    5: "что дали",
    6: "пункт 6",
    7: "пункт 7",
}
# Слова, которыми в пункте «визовая история» пишут, что шенгенских виз раньше не было.
# Слова о цели поездки в пунктах 6 и 7 отчёта.
PURPOSES = {
    "цель: туризм": r"турист|туризм",
    "цель: к родным, по приглашению": r"родств|приглаш|в гости|гостев|частн\w+ (?:визит|поездк)|к (?:мужу|жене|родител|сыну|дочер|друз)",
    "цель: работа, учёба": r"делов|бизнес|командир|учеб|учёб|конфер",
}
NO_HISTORY = r"перв\w+ (?:виз|шенген)|не было|\bнет\b|не имел|чист|отсутств|никаких"
_ITEM_START = re.compile(r"(?m)^\s*([1-7])\s*[.)]")


def report_items(texts: pd.Series) -> pd.DataFrame:
    """Отчёт -> столбец на пункт шаблона: текст от номера пункта до следующего номера, в нижнем регистре.

    Если номер встречается дважды, берётся первый. Пункта нет в отчёте — пустая строка.
    """

    def split(text: str) -> dict[str, str]:
        found: dict[str, str] = {}
        marks = list(_ITEM_START.finditer(text))
        for mark, following in zip(marks, [*marks[1:], None]):
            name = REPORT_ITEMS[int(mark.group(1))]
            end = following.start() if following else len(text)
            found.setdefault(name, text[mark.end():end].strip().lower())
        return found

    items = pd.DataFrame([split(text) for text in texts], index=texts.index)
    return items.reindex(columns=list(REPORT_ITEMS.values())).fillna("")


# Отчёты в чатах Telegram. В чате одной страны отчёт помечают тегом #статистика, в общем чате
# пишут по шаблону «страна подачи / дата подачи / дата вклейки». Номеров пунктов, как на форуме, нет.
CHAT_COUNTRY = {"spain_visa_chat": "ES", "france_visa_chat": "FR", "italy_travelask_chat": "IT"}
_CHAT_REPORT = r"#[сc]тат|страна подачи|дата подачи|город подачи|дата вклейки"
_SUBMITTED = r"пода[чвлёе]"
# Визу вклеили, пришло СМС о готовности или паспорт забрали: между этими событиями обычно один-три дня.
_READY = r"вкле|получ|готов|курьер|доставк|забра|выда[лч]|смс|sms|статус"
_SUBMIT_PLACE = _SUBMITTED + r"|город|\bвц\b|визов|вмс|vms|альмавив|almaviva|bls|vfs|капаго|capago"
_DATE = re.compile(r"(?<!\d)(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?(?!\d)")


def _date_by_word(text: str, words: str, posted: pd.Timestamp) -> pd.Timestamp:
    """Дата из первой строки, где есть одно из слов: та, что стоит после слова, иначе первая в строке.

    Год в отчётах обычно не пишут. Тогда берётся год сообщения, а если дата выходит позже
    сообщения, то предыдущий год: так читается январский отчёт о подаче «03.12».
    """
    for line in text.lower().split("\n"):
        word = re.search(words, line)
        found = word and (_DATE.search(line, word.start()) or _DATE.search(line))
        if not found:
            continue
        day, month, year = int(found.group(1)), int(found.group(2)), found.group(3)
        full_year = posted.year if year is None else int(year) + (2000 if len(year) == 2 else 0)
        try:
            value = pd.Timestamp(year=full_year, month=month, day=day)
        except ValueError:
            continue
        if year is None and value > posted + pd.Timedelta(days=3):
            value -= pd.DateOffset(years=1)
        return value
    return pd.NaT


def _report_country(text: str, chat: str) -> str | None:
    """Страна подачи: названная в пункте «страна подачи», иначе тег страны, иначе страна чата."""
    lowered = text.lower()
    named = re.search(r"страна подачи\W*([а-яё]+)", lowered)
    tagged = []
    for code, (_, pattern) in COUNTRIES.items():
        if named and re.search(pattern, named.group(1)):
            return code
        if re.search(rf"#(?:{pattern})", lowered):
            tagged.append(code)
    return tagged[0] if len(tagged) == 1 else CHAT_COUNTRY.get(chat)


def _submit_city(text: str) -> str | None:
    """Город из первой строки, где сказано о подаче или назван визовый центр."""
    for line in text.lower().split("\n"):
        if re.search(_SUBMIT_PLACE, line):
            for city, pattern in CITIES.items():
                if re.search(pattern, line):
                    return city
    return None


def parse_chat_reports(messages: pd.DataFrame) -> pd.DataFrame:
    """Отчёты о подаче из чатов Telegram: грубый разбор правилами, как parse_reports для форума.

    Отчёт — сообщение с тегом #статистика или пунктом шаблона («дата подачи», «дата вклейки»),
    где есть слово про подачу, слово про готовность и хотя бы две даты.
    submit и ready — даты рядом с этими словами, days — календарные дни между ними.
    Срок вне 1–200 дней считается ошибкой разбора: в days тогда пусто.
    Возвращает строки исходной таблицы с добавленными country, city, submit, ready, days.
    """
    text = messages.text
    is_report = (
        text.str.contains(_CHAT_REPORT, case=False)
        & text.str.contains(_SUBMITTED, case=False)
        & text.str.contains(_READY, case=False)
        & (text.str.count(_DATE.pattern) >= 2)
    )
    reports = messages[is_report].copy()
    reports["country"] = [_report_country(body, chat) for body, chat in zip(reports.text, reports.chat)]
    reports["city"] = reports.text.map(_submit_city)
    for column, words in (("submit", _SUBMITTED), ("ready", _READY)):
        reports[column] = pd.to_datetime([_date_by_word(body, words, posted) for body, posted in zip(reports.text, reports.date)])
    days = (reports.ready - reports.submit).dt.days
    reports["days"] = days.where(days.between(1, 200))
    return reports


def load_ec() -> pd.DataFrame:
    """Статистика Еврокомиссии по консульствам в России: строка на страну и год, визы категории C.

    Столбцы: applications, visas_issued, not_issued, mev_issued и доли refusal_rate, mev_share.
    """
    stats = pd.read_csv(EC_STATS, low_memory=False)
    rows = stats[
        (stats["layer"] == "consulates_in_russia")
        & (stats["visa_scope"] == "C_uniform")
        & (stats["granularity"] == "issuer_total")
    ]
    table = rows.pivot_table(index=["issuer_country", "year"], columns="metric_normalized", values="value", aggfunc="sum")
    table = table.reset_index().rename(columns={"issuer_country": "country"})
    table["refusal_rate"] = table["not_issued"] / table["applications"]
    table["mev_share"] = table["mev_issued"] / table["visas_issued"]
    return table


def load_ec_cities() -> pd.DataFrame:
    """Те же показатели по городам России: строка на страну, город консульства и год."""
    columns = ["layer", "visa_scope", "issuer_country", "consulate", "year", "metric_normalized", "value"]
    rows = pd.read_csv(EC_OBSERVATIONS, usecols=columns, low_memory=False)
    rows = rows[(rows["layer"] == "consulates_in_russia") & (rows["visa_scope"] == "C_uniform") & rows["consulate"].notna()]
    table = rows.pivot_table(index=["issuer_country", "consulate", "year"], columns="metric_normalized", values="value", aggfunc="max")
    return table.reset_index().rename(columns={"issuer_country": "country"})


def load_slots() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Наблюдения ботов-трекеров и дневная сводка срока до ближайшего слота."""
    observations = pd.read_csv(SLOTS / "observations.csv", parse_dates=["posted_at"])
    daily = pd.read_csv(SLOTS / "daily.csv", parse_dates=["day"])
    return observations, daily


def load_kb() -> pd.DataFrame:
    """Документы базы требований: строка на документ, размер текста последней версии."""
    documents = json.loads(KB_MANIFEST.read_text(encoding="utf-8"))["documents"]
    fields = ["doc_id", "country", "operator", "kind", "lang", "applied_in", "relevance", "title"]
    return pd.DataFrame(
        {field: document.get(field) for field in fields}
        | {"chars": document["versions"][-1]["text_chars"], "versions": len(document["versions"])}
        for document in documents
    )


def kb_text(doc_id: str) -> str:
    """Текст последней версии документа из базы требований."""
    documents = json.loads(KB_MANIFEST.read_text(encoding="utf-8"))["documents"]
    document = next(document for document in documents if document["doc_id"] == doc_id)
    return (ROOT / document["versions"][-1]["text_path"]).read_text(encoding="utf-8")
