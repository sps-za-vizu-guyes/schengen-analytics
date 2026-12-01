"""Текст поста трекера -> наблюдения о слотах.

Посты в каналах трекеров пишут боты по жёстким шаблонам, поэтому разбор точный и бесплатный,
без LLM: LLM остаётся для свободного текста чатов. Шаблона три:

- offer    — «есть места»: трекер публикует пост, когда видит свободные даты в городе;
- drop     — итог раздачи: LeafVisa пишет, сколько длилась раздача и какие даты были;
- snapshot — снимок состояния: BuonaVisa несколько раз в день перечисляет города итальянских
             центров и свободные даты в каждом; города нет в снимке — слотов нет.

Дата слота считается от момента наблюдения, а не от публикации: у раздачи это её начало,
у живого поста — время обновления, у снимка — время проверки. Все времена — UTC,
календарный день — по Москве.
"""

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from etl.slots.cities import normalize
from etl.slots.preview import Post
from etl.slots.trackers import Tracker

MSK = timezone(timedelta(hours=3))  # в России нет перехода на летнее время, смещение постоянное
STANDARD, PREMIUM = "standard", "premium"
# Слот не может быть в прошлом: дата раньше недели до поста означает, что порядок дня и месяца прочли неверно
_PAST_TOLERANCE = timedelta(days=7)


@dataclass(slots=True)
class Observation:
    channel: str
    post_id: int
    posted_at: datetime  # UTC
    kind: str  # offer | drop | snapshot
    country: str  # код из схемы кейса
    operator: str  # код из схемы кейса
    observed_at: datetime  # UTC: момент, к которому относятся даты
    service: str  # standard | premium
    dates: list[str]  # ISO-даты слотов, по возрастанию
    city: str | None  # каноническое название; None — написание незнакомое
    city_raw: str  # как город написан в посте
    drop_minutes: int | None = None  # сколько длилась раздача
    ambiguous: bool = False  # порядок дня и месяца в датах пришлось выбирать из двух возможных


def _full_date(month: int, day: int, reference: date) -> date | None:
    """Дата без года в посте: берётся первая не раньше даты наблюдения.

    В декабре «январь — 11» значит следующий год, а в январе — этот.
    """
    for year in (reference.year - 1, reference.year, reference.year + 1):
        try:
            candidate = date(year, month, day)
        except ValueError:
            return None  # такого дня в этом месяце нет: например, 30 февраля
        if candidate >= reference:
            return candidate
    return None


def _sorted_dates(dates: set[date]) -> list[str]:
    return [day.isoformat() for day in sorted(dates)]


def _premium(service_text: str) -> str:
    return PREMIUM if re.search(r"PRIME TIME|\bPREMIUM\b", service_text.upper()) else STANDARD


# --- vfsradar: «⚡️ Новые места в Москве! / Тип: … / Даты: / - 03/12/2026».
# Заголовок менялся: «Есть место в …», «Доступные места в …», а перед некоторыми городами — «во» ---

_VFS_HEAD = re.compile(r"(?:Новые места|Есть место|Доступные места) (?:в|во) (?P<city>[^!\n]+)!")
_VFS_SLASH = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")


def _read_slash(tokens: list[tuple[str, str, str]], day_first: bool) -> list[date] | None:
    """Даты вида 03/12/2026 в заданном порядке. None — какая-то из дат так не читается."""
    dates = []
    for first, second, year in tokens:
        day, month = (first, second) if day_first else (second, first)
        try:
            dates.append(date(int(year), int(month), int(day)))
        except ValueError:
            return None
    return dates


def _vfs_tokens(post: Post) -> list[tuple[str, str, str]]:
    """Даты вида 03/12/2026 после заголовка поста."""
    head = _VFS_HEAD.search(post.text)
    return _VFS_SLASH.findall(post.text[head.end():]) if head else []


def _slash_orders(tokens: list[tuple[str, str, str]], reference: date) -> list[bool]:
    """Порядки дня и месяца, при которых все даты поста читаются и не уходят в прошлое."""
    return [
        day_first for day_first in (True, False)
        if (dates := _read_slash(tokens, day_first)) is not None
        and all(day >= reference - _PAST_TOLERANCE for day in dates)
    ]


def _slash_dates(
    tokens: list[tuple[str, str, str]], reference: date, day_first: bool | None
) -> tuple[list[str], bool]:
    """Даты vfsradar и признак того, что порядок дня и месяца пришлось угадывать.

    Бот менял порядок: в 2024 году писал месяц первым (10/30/2024), в 2026 — дню первым
    (16/12/2026). Подходит тот порядок, при котором все даты читаются и не уходят в прошлое.
    Если подходят оба, решение берётся у соседних постов месяца (day_first); без него остаётся
    ближайшая к дате поста дата — слоты открывают на недели вперёд, а не на год, — и пост
    помечается неоднозначным.
    """
    orders = _slash_orders(tokens, reference)
    if not orders:
        return [], False
    differs = _read_slash(tokens, True) != _read_slash(tokens, False)
    if len(orders) == 1:
        chosen, ambiguous = orders[0], False
    elif day_first in orders:
        chosen, ambiguous = day_first, False
    else:
        chosen = min(orders, key=lambda order: min(_read_slash(tokens, order)))
        ambiguous = differs
    return _sorted_dates(set(_read_slash(tokens, chosen))), ambiguous


def vfsradar_day_first_by_month(posts: Iterable[Post]) -> dict[str, bool]:
    """Месяц публикации -> пишет ли vfsradar в нём день первым.

    В отдельном посте порядок бывает не виден: 09/11 читается и как 9 ноября, и как 11 сентября.
    Решают однозначные посты того же месяца: у 16/12 или 30/11 порядок один. Месяц, где все посты
    неоднозначны или голоса разделились, в словарь не попадает.
    """
    votes: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for post in posts:
        tokens = _vfs_tokens(post)
        local = post.posted_at.astimezone(MSK)
        orders = _slash_orders(tokens, local.date())
        if tokens and len(orders) == 1:
            votes[local.strftime("%Y-%m")][orders[0]] += 1
    return {month: counts[1] > counts[0] for month, counts in votes.items() if counts[0] != counts[1]}


def parse_vfsradar(post: Post, tracker: Tracker, day_first: bool | None = None) -> list[Observation]:
    tokens = _vfs_tokens(post)
    if not tokens:
        return []
    dates, ambiguous = _slash_dates(tokens, post.posted_at.astimezone(MSK).date(), day_first)
    if not dates:
        return []
    city_raw = _VFS_HEAD.search(post.text)["city"].strip()
    return [Observation(
        post.channel, post.post_id, post.posted_at, "offer", tracker.country, tracker.operator,
        post.posted_at, _premium(post.text), dates, normalize(city_raw), city_raw, ambiguous=ambiguous,
    )]


# --- LeafVisa: три канала (Франция, Испания, Италия) и четыре шаблона. Канал Италии пишет
# теми же итогами и живыми постами, но называет оператора рядом с городом: «Италия · VMS — Москва».
#
# Событие, Франция (до конца ноября 2026 года) — город заглавными, вид услуги отдельной строкой:
#   «🟢 ST. PETERSBURG / 🌍 PRIME TIME (66 euros ) Short Stay All kind of other short stay visas /
#    Доступная дата: 16.10»
# Событие, Испания (до конца ноября 2026 года) — город и вид услуги в одной строке:
#   «Moscow: Normal (Schengen Visa) / Свободные даты: 07.08 / Ссылка на запись»
# Итог раздачи:
#   «⚪️ Раздача завершена / 🇪🇸 Испания — Kazan, Normal (…) / Слоты закончились.
#    Раздача длилась 13 мин (19:34–19:47 мск). Всего 4 даты: 24.11, 25.11, 26.11, 30.11»
# Живой пост — редактируется, пока слоты держатся:
#   «🇫🇷 Слоты Франция / 🔵 Moscow — 🌍 PRIME TIME (…) / 🗓 Свободные даты: 09.12 / обновлено в 19:01 мск»

_LEAF_DROP_WHERE = re.compile(r"([А-ЯЁа-яёA-Za-z ]+?)\s*—\s*([^,\n]+?),\s*([^\n]+)")
_LEAF_LIVE_HEAD = re.compile(r"Слоты ([А-ЯЁа-яёA-Za-z ]+?)(?: · ([^·\n]+))?$", re.MULTILINE)
_LEAF_LIVE_WHERE = re.compile(r"([A-Za-zА-Яа-яЁё .()\-]+?)\s*—\s*([^\n]+)")
_LEAF_UPPER_CITY = re.compile(r"^\S+ (?P<city>[A-Z][A-Z .\-]*?)\s*$", re.MULTILINE)
_LEAF_COLON_CITY = re.compile(r"^\S+ (?P<city>[A-Za-z .\-]+?): (?P<service>[^\n]+)$", re.MULTILINE)
_LEAF_COUNTRIES = {"Франция": "FR", "Испания": "ES", "Италия": "IT"}
# Так канал Италии называет оператора рядом с городом: «Италия · VMS — Москва (Толмачевский), Turismo»
_LEAF_OPERATORS = {"VMS": "vms", "Альмавива": "almaviva"}
# Окно раздачи: «(16:48–18:22 мск)», а если раздача шла не один день — с датами: «(29.11 20:33 – 30.11 09:05 мск)»
_LEAF_WINDOW = re.compile(r"\((?:(\d{1,2}\.\d{2}) )?(\d{1,2}:\d{2})\s*[–-]\s*(?:(\d{1,2}\.\d{2}) )?(\d{1,2}:\d{2}) мск\)")
# «длилась 1 ч 33 мин», «вёлся 2 д», «меньше минуты»
_LEAF_DURATION = re.compile(r"(?:длилась|вёлся) (меньше минуты|(?:(\d+) д )?(?:(\d+) ч )?(?:(\d+) мин)?)")
_LEAF_LISTED = re.compile(
    r"(?:Всего \d+ (?:дат[аы]?|слот\w* на \d+ дат\w*)|Свободные даты(?: сейчас)?|Доступная дата|Ближайшая дата)"
    r": ([\d., ]+)"
)
# «и ещё 7 (до 30.12)»: ряд дат оборван, известна только последняя
_LEAF_UNTIL = re.compile(r"\(до (\d{2}\.\d{2})\)")
_LEAF_NEAREST = re.compile(r"Ближайшая дата была (\d{2}\.\d{2})")
_LEAF_UPDATED = re.compile(r"обновлено в (\d{1,2}:\d{2}) мск")


def _clock(text: str, moment: datetime) -> datetime:
    """ЧЧ:ММ из поста на дне того же момента по Москве."""
    hour, minute = map(int, text.split(":"))
    return moment.replace(hour=hour, minute=minute, second=0, microsecond=0)


def _day_month(text: str) -> tuple[int, int]:
    day, month = (int(part) for part in text.split("."))
    return day, month


def _nearest_date(month: int, day: int, anchor: date) -> date | None:
    """Дата без года, ближайшая к якорю: так читается «29.11» в окне раздачи, начавшейся накануне."""
    candidates = []
    for year in (anchor.year - 1, anchor.year, anchor.year + 1):
        try:
            candidates.append(date(year, month, day))
        except ValueError:
            return None
    return min(candidates, key=lambda candidate: abs((candidate - anchor).days))


def _window_moment(text_date: str | None, text_time: str, local: datetime) -> datetime:
    """Момент из окна раздачи: время на дне публикации, а если в окне есть дата — на ней."""
    moment = _clock(text_time, local)
    if text_date:
        day, month = _day_month(text_date)
        anchored = _nearest_date(month, day, local.date())
        if anchored:
            moment = moment.replace(year=anchored.year, month=anchored.month, day=anchored.day)
    return moment


def _duration_minutes(duration: re.Match) -> int | None:
    """Длительность из текста. None — единиц времени в нём не нашлось."""
    if duration.group(1) == "меньше минуты":
        return 0
    days, hours, minutes = (int(duration.group(n) or 0) for n in (2, 3, 4))
    return days * 1440 + hours * 60 + minutes if (days or hours or minutes) else None


def _city_without_center(raw: str) -> str:
    """Город без названия центра в скобках: «Москва (Толмачевский)» -> «Москва»."""
    return re.sub(r"\s*\([^)]*\)", "", raw).strip()


def _day_month_dates(text: str, reference: date) -> set[date]:
    """Даты вида 24.11 без года: списком, одна ближайшая или последняя оборванного ряда."""
    dates: set[date] = set()
    listed = _LEAF_LISTED.search(text)
    nearest = _LEAF_NEAREST.search(text)
    until = _LEAF_UNTIL.search(text)
    tokens = (
        (listed.group(1).split(", ") if listed else [])
        + ([nearest.group(1)] if nearest else [])
        + ([until.group(1)] if until else [])
    )
    for token in tokens:
        day, month = _day_month(token)
        full = _full_date(month, day, reference)
        if full is not None:
            dates.add(full)
    return dates


def _leaf_drop(post: Post, tracker: Tracker) -> list[Observation]:
    where = _LEAF_DROP_WHERE.search(post.text)
    if where is None:
        return []
    local = post.posted_at.astimezone(MSK)

    # Пост выходит в начале раздачи и дополняется в конце: начало раздачи берётся из окна в тексте,
    # а не из даты публикации. Длительность — тоже из текста; без неё — по окну
    start, minutes = local, None
    window = _LEAF_WINDOW.search(post.text)
    if window:
        start = _window_moment(window.group(1), window.group(2), local)
        end = _window_moment(window.group(3), window.group(4), local)
        if end < start:
            end += timedelta(days=1)  # раздача через полночь: 23:50–00:05
        minutes = int((end - start).total_seconds() // 60)
    duration = _LEAF_DURATION.search(post.text)
    if duration is not None and _duration_minutes(duration) is not None:
        minutes = _duration_minutes(duration)

    city_raw = _city_without_center(where.group(2))
    return [Observation(
        post.channel, post.post_id, post.posted_at, "drop",
        # Страна из поста: у LeafVisa на страну свой канал, но шаблон общий. У Франции и Испании
        # перед тире — страна, у Италии — оператор («Италия · VMS — …»), его и берём
        _LEAF_COUNTRIES.get(where.group(1).strip(), tracker.country),
        _LEAF_OPERATORS.get(where.group(1).strip(), tracker.operator),
        start.astimezone(timezone.utc), _premium(where.group(3)),
        _sorted_dates(_day_month_dates(post.text, start.date())), normalize(city_raw), city_raw,
        drop_minutes=minutes,
    )]


def _leaf_live(post: Post, tracker: Tracker) -> list[Observation]:
    head = _LEAF_LIVE_HEAD.search(post.text)
    where = _LEAF_LIVE_WHERE.search(post.text)
    if head is None or where is None:
        return []
    local = post.posted_at.astimezone(MSK)
    updated = _LEAF_UPDATED.search(post.text)
    # Пост редактируют, пока слоты держатся: даты относятся к времени обновления
    moment = _clock(updated.group(1), local) if updated else local
    operator = _LEAF_OPERATORS.get(head.group(2).strip(), tracker.operator) if head.group(2) else tracker.operator
    city_raw = _city_without_center(where.group(1))
    return [Observation(
        post.channel, post.post_id, post.posted_at, "offer",
        _LEAF_COUNTRIES.get(head.group(1).strip(), tracker.country), operator,
        moment.astimezone(timezone.utc), _premium(where.group(2)),
        _sorted_dates(_day_month_dates(post.text, moment.date())), normalize(city_raw), city_raw,
    )]


def _leaf_offer(post: Post, tracker: Tracker) -> list[Observation]:
    listed = _LEAF_LISTED.search(post.text)
    upper = _LEAF_UPPER_CITY.search(post.text)
    colon = _LEAF_COLON_CITY.search(post.text)
    if listed is None or (upper is None and colon is None):
        return []
    found = upper or colon
    city_raw = found["city"].strip()
    # Франция — город заглавными, вид услуги отдельной строкой; Испания — «Город: вид услуги».
    # Канал Италии до конца ноября писал только город и «Свободные даты: ?» — дат в нём нет
    service = post.text if upper else colon["service"]
    return [Observation(
        post.channel, post.post_id, post.posted_at, "offer", tracker.country, tracker.operator,
        post.posted_at, _premium(service),
        _sorted_dates(_day_month_dates(post.text, post.posted_at.astimezone(MSK).date())),
        normalize(city_raw), city_raw,
    )]


def parse_leafvisa(post: Post, tracker: Tracker) -> list[Observation]:
    if re.search(r"Раздача (завершена|продолжается)", post.text):
        return _leaf_drop(post, tracker)
    if _LEAF_LIVE_HEAD.search(post.text):
        return _leaf_live(post, tracker)
    return _leaf_offer(post, tracker)


# --- BuonaVisa, два шаблона ---
#
# Снимок: «Визовый центр Almaviva / Наличие слотов на 30.11.2026 18:30 / МОСКВА(PREMIUM) /
#         декабрь — 17 22 23 / …»
# Заметка про VMS — свободный текст: «Есть место в VMS в Питере на завтра!»,
#   «Появились места в VMS в Санкт-Петербурге на следующую неделю!»

_ALM_HEAD = re.compile(r"^Визовый центр (Almaviva|VMS)\s*$", re.MULTILINE)
_ALM_CHECK = re.compile(r"Наличие слотов на (\d{2})\.(\d{2})\.(\d{4}) (\d{2}):(\d{2})")
_ALM_CITY = re.compile(r"(?P<name>[А-ЯЁ][А-ЯЁ \-]*?)(?:\((?P<tier>[A-Z]+)\))?")
_ALM_MONTH = re.compile(r"(?P<month>[а-яё]+) — (?P<days>\d[\d ]*)")
# Заметка разбирается узким правилом: первый абзац, слово о местах и точное относительное время.
# «На следующей неделе» считается ближайшим понедельником — это нижняя граница недели, а не
# обещанный день. Заметки «места закончились» и месячные («открыта запись на ноябрь») не разбираются
_ALM_NOTE_CITY = re.compile(r"Санкт-Петербур\w*|Питер\w*|Москв\w*", re.IGNORECASE)
_ALM_NOTE_ROOM = re.compile(r"мест|слот|око", re.IGNORECASE)
_ALM_NOTE_GONE = re.compile(r"закончил|разобрал|улетел", re.IGNORECASE)
_ALM_NOTE_DAY = re.compile(r"\bпослезавтра|\bзавтра|понедельник|следующ\w* недел", re.IGNORECASE)
_MONTHS = {
    "январь": 1, "февраль": 2, "март": 3, "апрель": 4, "май": 5, "июнь": 6,
    "июль": 7, "август": 8, "сентябрь": 9, "октябрь": 10, "ноябрь": 11, "декабрь": 12,
}


def _alm_snapshot(post: Post, tracker: Tracker) -> list[Observation]:
    lines = post.text.splitlines()
    first = next((n for n, line in enumerate(lines) if _ALM_CHECK.fullmatch(line.strip())), None)
    if first is None:
        return []
    day, month, year, hour, minute = map(int, _ALM_CHECK.fullmatch(lines[first].strip()).groups())
    try:
        checked = datetime(year, month, day, hour, minute, tzinfo=MSK)
    except ValueError:
        return []
    operator = _ALM_HEAD.search(post.text)
    operator = operator.group(1).lower() if operator else tracker.operator

    # Город -> его свободные даты: у города бывает по строке на каждый месяц
    cities: dict[str, tuple[str, set[date]]] = {}
    current = None
    for line in lines[first + 1:]:
        stripped = line.strip()
        if stripped.startswith("___"):
            break  # подвал с рекламой бота
        city = _ALM_CITY.fullmatch(stripped)
        if city and city.group("name"):
            current = city.group("name").strip()
            cities.setdefault(current, (PREMIUM if city.group("tier") else STANDARD, set()))
            continue
        month_line = _ALM_MONTH.fullmatch(stripped)
        if month_line and current is not None:
            month_number = _MONTHS.get(month_line.group("month"))
            for number in month_line.group("days").split():
                full = _full_date(month_number, int(number), checked.date()) if month_number else None
                if full is not None:
                    cities[current][1].add(full)

    return [
        Observation(
            post.channel, post.post_id, post.posted_at, "snapshot", tracker.country, operator,
            checked.astimezone(timezone.utc), service, _sorted_dates(dates),
            normalize(name), name,
        )
        for name, (service, dates) in cities.items() if dates
    ]


def _alm_note(post: Post, tracker: Tracker) -> list[Observation]:
    first = post.text.split("\n", 1)[0]  # заметка — одна строка, дальше реклама бота или пояснение
    city = _ALM_NOTE_CITY.search(first)
    if city is None or not _ALM_NOTE_DAY.search(first) or not _ALM_NOTE_ROOM.search(first):
        return []
    if _ALM_NOTE_GONE.search(first):
        return []  # «места на следующей неделе закончились» — это не предложение
    today = post.posted_at.astimezone(MSK).date()
    days = set()
    if re.search(r"\bпослезавтра", first, re.IGNORECASE):
        days.add(today + timedelta(days=2))
    if re.search(r"\bзавтра", first, re.IGNORECASE):
        days.add(today + timedelta(days=1))
    if re.search(r"понедельник|следующ\w* недел", first, re.IGNORECASE):
        days.add(today + timedelta(days=(6 - today.weekday()) % 7 + 1))  # ближайший понедельник
    city_raw = city.group(0)
    return [Observation(
        post.channel, post.post_id, post.posted_at, "offer", tracker.country, "vms",
        post.posted_at, STANDARD, [day.isoformat() for day in sorted(days)],
        "Москва" if city_raw.lower().startswith("москв") else "Санкт-Петербург", city_raw,
    )]


def parse_almaviva(post: Post, tracker: Tracker) -> list[Observation]:
    if "Наличие слотов на" in post.text:
        return _alm_snapshot(post, tracker)
    return _alm_note(post, tracker)


PARSERS = {"vfsradar": parse_vfsradar, "leafvisa": parse_leafvisa, "almaviva": parse_almaviva}


def parse_post(post: Post, tracker: Tracker, day_first: bool | None = None) -> list[Observation]:
    """Пост -> наблюдения. Пустой список — пост не по шаблону: реклама, заметка, изменившийся формат.

    day_first — порядок дня и месяца в датах vfsradar, решённый по постам месяца (см.
    vfsradar_day_first_by_month); остальным шаблонам не нужен.
    """
    if tracker.parser == "vfsradar":
        return parse_vfsradar(post, tracker, day_first)
    return PARSERS[tracker.parser](post, tracker)
