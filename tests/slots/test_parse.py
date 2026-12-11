from datetime import datetime, timezone

import pytest

from etl.slots import parse, trackers
from etl.slots.preview import Post

UTC = timezone.utc
VFS = trackers.TRACKERS["vfsradar"]
LEAF_FR = trackers.TRACKERS["LeafVisaNotifications"]
LEAF_ES = trackers.TRACKERS["LeafVisaSpain"]
LEAF_IT = trackers.TRACKERS["LeafVisaItaly"]
ALM = trackers.TRACKERS["almaviva_it"]
AT = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)  # 15:00 по Москве


def post(text: str, tracker: trackers.Tracker = VFS, moment: datetime = AT) -> Post:
    return Post(tracker.channel, 1, moment, text)


def test_catalog_is_valid_and_every_parser_exists():
    assert trackers.errors() == []
    assert {tracker.parser for tracker in trackers.TRACKERS.values()} == set(parse.PARSERS)


def test_parse_post_dispatches_by_tracker():
    text = "Визовый центр Almaviva\nНаличие слотов на 28.11.2026 14:26\n\nМОСКВА\nдекабрь — 17"
    assert len(parse.parse_post(post(text, ALM), ALM)) == 1
    assert parse.parse_post(post(text), VFS) == []


# --- vfsradar ---

def test_vfsradar_offer_with_premium_time():
    text = (
        "⚡️ Новые места в Москве!\nТип: PRIME TIME (65 euros ) Short Stay All kind of other short stay visas\n"
        "Даты:\n\n- 03/12/2026\n- 04/12/2026\n\n👉 САЙТ VFS\n💵 АВТОМАТИЧЕСКАЯ ЗАПИСЬ"
    )
    (offer,) = parse.parse_vfsradar(post(text), VFS)
    assert (offer.kind, offer.city, offer.city_raw, offer.service) == ("offer", "Москва", "Москве", "premium")
    assert (offer.country, offer.operator) == ("FR", "vfs_global")
    assert offer.dates == ["2026-12-03", "2026-12-04"]
    assert (offer.posted_at, offer.observed_at, offer.ambiguous) == (AT, AT, False)


@pytest.mark.parametrize(
    ("city", "canonical"),
    [("Москве", "Москва"), ("Санкт-Петербурге", "Санкт-Петербург"), ("Калининграде", "Калининград"),
     ("Новосибирске", "Новосибирск"), ("Ростове-на-Дону", "Ростов-на-Дону")],
)
def test_vfsradar_old_heading_with_city_in_prepositional(city, canonical):
    text = f"⚡️ Есть место в {city}!\nТип: Short Stay All kind of other short stay visas\nДаты:\n- 19/12/2022\n- 09/01/2023"
    (offer,) = parse.parse_vfsradar(post(text, moment=datetime(2022, 12, 15, tzinfo=UTC)), VFS)
    assert (offer.city, offer.city_raw) == (canonical, city)
    assert offer.service == "standard"
    assert offer.dates == ["2022-12-19", "2023-01-09"]


def test_vfsradar_month_first_dates_of_2024():
    text = "⚡️ Есть место в Калининграде!\nТип: Short Stay\nДаты:\n- 10/30/2024\n- 10/04/2024\n- 11/20/2024"
    (offer,) = parse.parse_vfsradar(post(text, moment=datetime(2024, 10, 1, tzinfo=UTC)), VFS)
    assert offer.dates == ["2024-10-04", "2024-10-30", "2024-11-20"]
    assert offer.ambiguous is False


def test_vfsradar_ambiguous_dates_take_the_nearest_and_are_flagged():
    text = "⚡️ Новые места в Москве!\nТип: Short Stay\nДаты:\n- 05/03/2026"
    (offer,) = parse.parse_vfsradar(post(text, moment=datetime(2026, 2, 10, tzinfo=UTC)), VFS)
    assert offer.dates == ["2026-03-05"]  # 5 марта, а не 3 мая
    assert offer.ambiguous is True


def test_vfsradar_unknown_city_is_kept_as_written():
    (offer,) = parse.parse_vfsradar(post("⚡️ Новые места в Туле!\nДаты:\n- 03/12/2026"), VFS)
    assert (offer.city, offer.city_raw) == (None, "Туле")
    assert offer.dates == ["2026-12-03"]


@pytest.mark.parametrize(
    "text",
    [
        "⚡️ Новые места в Москве!",  # дат нет: слоты разобрали и пост отредактировали
        "⚡️ Новые места в Москве!\nДаты:\n- 13/13/2026",
        "🍕 ФИНАЛЬНЫЕ ЧАСЫ СКИДОК! Запись ботом в ВЦ Франции",
    ],
)
def test_vfsradar_posts_without_slots_are_not_parsed(text):
    assert parse.parse_vfsradar(post(text), VFS) == []


# --- LeafVisa ---

DROP = (
    "⚪️ Раздача завершена\n🇪🇸 Испания — Nizhny Novgorod, Normal (Schengen Visa)\n\n"
    "Слоты больше не подтверждаются. Раздача длилась 1 ч 10 мин (19:34–20:45 мск).\n"
    "Всего 5 дат: 23.11, 24.11, 26.11, 27.11, 30.11\n\n📊 Статистика раздачи\n💬 Наш чат по визам в Испанию"
)


def test_leaf_drop_summary():
    posted = datetime(2026, 11, 20, 16, 34, 12, tzinfo=UTC)  # 19:34 по Москве
    (drop,) = parse.parse_leafvisa(post(DROP, LEAF_ES, posted), LEAF_ES)
    assert (drop.kind, drop.country, drop.operator) == ("drop", "ES", "bls")
    assert (drop.city, drop.city_raw, drop.service) == ("Нижний Новгород", "Nizhny Novgorod", "standard")
    assert drop.observed_at == datetime(2026, 11, 20, 16, 34, tzinfo=UTC)  # начало раздачи из текста
    assert drop.drop_minutes == 70
    assert drop.dates == ["2026-11-23", "2026-11-24", "2026-11-26", "2026-11-27", "2026-11-30"]


@pytest.mark.parametrize(
    ("sentence", "minutes"),
    [
        ("Раздача длилась 6 ч 04 мин (17:01–23:05 мск).", 364),
        ("Раздача длилась меньше минуты (21:29–21:30 мск).", 0),
        ("Раздача длилась 13 мин (19:34–19:47 мск).", 13),
    ],
)
def test_leaf_drop_durations(sentence, minutes):
    text = f"⚪️ Раздача завершена\n🇪🇸 Испания — Kazan, Normal (Schengen Visa)\n\n{sentence}\nВсего 2 даты: 24.11, 25.11"
    (drop,) = parse.parse_leafvisa(post(text, LEAF_ES), LEAF_ES)
    assert drop.drop_minutes == minutes


def test_leaf_drop_without_duration_is_timed_by_its_window():
    text = "⚪️ Раздача завершена\n🇫🇷 Франция — Moscow, Normal\n\nСлоты закончились (18:00–18:32 мск).\nВсего 1 дата: 01.12"
    (drop,) = parse.parse_leafvisa(post(text, LEAF_FR), LEAF_FR)
    assert drop.drop_minutes == 32 and drop.dates == ["2026-12-01"]


def test_leaf_drop_with_nearest_date_only_and_premium_time():
    text = (
        "⚪️ Раздача завершена\n🇫🇷 Франция — Moscow, 🌍 PRIME TIME (66 euros ) Short Stay All kind of other short stay visas\n\n"
        "Слоты закончились. Раздача длилась меньше минуты (23:30–23:30 мск).\nБлижайшая дата была 07.12."
    )
    (drop,) = parse.parse_leafvisa(post(text, LEAF_FR), LEAF_FR)
    assert (drop.city, drop.service, drop.country) == ("Москва", "premium", "FR")
    assert drop.dates == ["2026-12-07"] and drop.drop_minutes == 0


def test_leaf_drop_dates_cross_the_year():
    text = "⚪️ Раздача завершена\n🇫🇷 Франция — Moscow, Normal\n\nРаздача длилась 5 мин (23:00–23:05 мск).\nВсего 1 дата: 02.01"
    (drop,) = parse.parse_leafvisa(post(text, LEAF_FR, datetime(2026, 12, 30, 20, 0, tzinfo=UTC)), LEAF_FR)
    assert drop.dates == ["2027-01-02"]


def test_leaf_live_post_is_dated_by_its_update():
    text = (
        "🇫🇷 Слоты Франция\n🔵 Moscow — 🌍 PRIME TIME (66 euros ) Short Stay All kind of other short stay visas\n\n"
        "🗓 Свободные даты: 09.12\nобновлено в 19:01 мск\n\n➡️ Перейти к записи"
    )
    (offer,) = parse.parse_leafvisa(post(text, LEAF_FR, datetime(2026, 11, 30, 16, 0, 17, tzinfo=UTC)), LEAF_FR)
    assert (offer.kind, offer.city, offer.service, offer.dates) == ("offer", "Москва", "premium", ["2026-12-09"])
    assert offer.observed_at == datetime(2026, 11, 30, 16, 1, tzinfo=UTC)  # 19:01 по Москве


def test_leaf_offer_event_from_before_november():
    text = "🟢 ST. PETERSBURG\n🌍 PRIME TIME (66 euros ) Short Stay All kind of other short stay visas\nДоступная дата: 16.10\n\n💬 Наш чат по визам во Францию"
    (offer,) = parse.parse_leafvisa(post(text, LEAF_FR, datetime(2026, 9, 20, 9, 0, 45, tzinfo=UTC)), LEAF_FR)
    assert (offer.kind, offer.city, offer.city_raw, offer.service, offer.dates) == (
        "offer", "Санкт-Петербург", "ST. PETERSBURG", "premium", ["2026-10-16"],
    )
    assert offer.observed_at == datetime(2026, 9, 20, 9, 0, 45, tzinfo=UTC)


def test_leaf_announcement_is_not_parsed():
    text = "Мы завершили разработку бота для бронирования слотов и убедились в его стабильной работе."
    assert parse.parse_leafvisa(post(text, LEAF_ES), LEAF_ES) == []


# --- BuonaVisa ---

SNAPSHOT = (
    "Визовый центр Almaviva\nНаличие слотов на 28.11.2026 14:26\n\nЕКАТЕРИНБУРГ\nдекабрь — 18 30\n\n"
    "КРАСНОДАР(PREMIUM)\nноябрь — 30\nдекабрь — 1 2 3\n\nМОСКВА\nноябрь — 30\n\n"
    "__________________________\nСайт визового центра\nЗапись ботом в Almaviva / VMS: @almaviva_it_admin"
)


def test_almaviva_snapshot_gives_an_observation_per_city():
    found = parse.parse_almaviva(post(SNAPSHOT, ALM, datetime(2026, 11, 28, 11, 26, 23, tzinfo=UTC)), ALM)
    by_city = {observation.city: observation for observation in found}
    assert set(by_city) == {"Екатеринбург", "Краснодар", "Москва"}
    krasnodar = by_city["Краснодар"]
    assert (krasnodar.service, krasnodar.dates) == ("premium", ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"])
    assert (by_city["Москва"].service, by_city["Москва"].dates) == ("standard", ["2026-11-30"])
    assert {(o.kind, o.operator, o.country, o.post_id) for o in found} == {("snapshot", "almaviva", "IT", 1)}
    assert {o.observed_at for o in found} == {datetime(2026, 11, 28, 11, 26, tzinfo=UTC)}  # время проверки из текста


def test_almaviva_months_belong_to_the_nearest_year():
    december = "Визовый центр Almaviva\nНаличие слотов на 30.11.2026 18:30\n\nМОСКВА\nянварь — 11 12"
    (offer,) = parse.parse_almaviva(post(december, ALM), ALM)
    assert offer.dates == ["2027-01-11", "2027-01-12"]
    january = "Визовый центр Almaviva\nНаличие слотов на 15.01.2026 10:00\n\nМОСКВА\nянварь — 20\nдекабрь — 1"
    (offer,) = parse.parse_almaviva(post(january, ALM, datetime(2026, 1, 15, 7, 0, tzinfo=UTC)), ALM)
    assert offer.dates == ["2026-01-20", "2026-12-01"]


def test_almaviva_header_names_the_operator():
    text = "Визовый центр VMS\nНаличие слотов на 30.11.2026 18:30\n\nМОСКВА\nдекабрь — 17"
    (offer,) = parse.parse_almaviva(post(text, ALM), ALM)
    assert (offer.operator, offer.city) == ("vms", "Москва")


def test_almaviva_note_about_tomorrow_is_an_offer_from_vms():
    (offer,) = parse.parse_almaviva(post("Доступны слоты в VMS в Санкт-Петербурге на завтра!", ALM), ALM)
    assert (offer.kind, offer.operator, offer.city, offer.dates) == ("offer", "vms", "Санкт-Петербург", ["2026-12-01"])
    assert offer.observed_at == AT


def test_almaviva_ad_is_not_parsed():
    text = "🍕 ФИНАЛЬНЫЕ ЧАСЫ СКИДОК ДО 33% В BUONAVISA!\n\nДо конца дня сохраняем специальные цены на запись ботом."
    assert parse.parse_almaviva(post(text, ALM), ALM) == []


@pytest.mark.parametrize(
    ("heading", "city"), [("Новые места во Владивостоке", "Владивосток"), ("Доступные места в Иркутске", "Иркутск")]
)
def test_vfsradar_other_headings(heading, city):
    text = f"{heading}!\nТип: Short Stay All kind of other short stay visas\nДаты:\n\n- 30/11/2026"
    (offer,) = parse.parse_vfsradar(post(text, moment=datetime(2026, 9, 9, 6, 34, tzinfo=UTC)), VFS)
    assert (offer.city, offer.dates) == (city, ["2026-11-30"])


def test_vfsradar_ambiguous_date_follows_the_month_majority():
    # Реальный пост от 11 сентября: 09/11 — это 9 ноября, а не 11 сентября
    text = "Доступные места в Иркутске!\nТип: Short Stay\nДаты:\n\n- 09/11/2026"
    september = datetime(2026, 9, 11, 20, 49, tzinfo=UTC)
    (offer,) = parse.parse_vfsradar(post(text, moment=september), VFS, day_first=True)
    assert (offer.dates, offer.ambiguous) == (["2026-11-09"], False)
    (offer,) = parse.parse_vfsradar(post(text, moment=september), VFS, day_first=False)
    assert (offer.dates, offer.ambiguous) == (["2026-09-11"], False)
    # Без решения по месяцу остаётся ближайшая дата, и пост помечается
    (offer,) = parse.parse_vfsradar(post(text, moment=september), VFS)
    assert (offer.dates, offer.ambiguous) == (["2026-09-11"], True)


def test_vfsradar_month_order_is_voted_by_unambiguous_posts():
    def offer(body, moment):
        return post(f"Новые места в Москве!\nДаты:\n- {body}", moment=moment)

    votes = parse.vfsradar_day_first_by_month([
        offer("16/09/2026", datetime(2026, 9, 3, tzinfo=UTC)),    # читается только днём первым
        offer("09/11/2026", datetime(2026, 9, 11, tzinfo=UTC)),   # неоднозначный — не голосует
        offer("10/30/2024", datetime(2024, 10, 1, tzinfo=UTC)),   # читается только месяцем первым
    ])
    assert votes == {"2026-09": True, "2024-10": False}


def test_leaf_spain_event_from_before_november():
    text = "🟢 Moscow: Premium (Schengen Visa)\n\nСвободные даты: 07.08, 09.08\nСсылка на запись"
    (offer,) = parse.parse_leafvisa(post(text, LEAF_ES, datetime(2026, 7, 30, 8, 50, tzinfo=UTC)), LEAF_ES)
    assert (offer.kind, offer.city, offer.city_raw, offer.service) == ("offer", "Москва", "Moscow", "premium")
    assert (offer.country, offer.operator, offer.dates) == ("ES", "bls", ["2026-08-07", "2026-08-09"])


def test_leaf_spain_event_without_dates_is_not_parsed():
    text = "🟢 Moscow: Normal (Schengen Visa)\n\nСвободные даты:\nСсылка на запись"
    assert parse.parse_leafvisa(post(text, LEAF_ES), LEAF_ES) == []


def test_leaf_spain_update_post_shows_dates_left():
    # Пост-обновление: даты разобрали, в нём остаётся то, что ещё свободно
    text = "🔄 Samara: Normal (Schengen Visa)\n➖ Часть дат разобрали\n\nСвободные даты сейчас: 24.11, 30.11\nСсылка на запись"
    (offer,) = parse.parse_leafvisa(post(text, LEAF_ES, datetime(2026, 11, 20, 16, 34, tzinfo=UTC)), LEAF_ES)
    assert (offer.kind, offer.city, offer.service, offer.dates) == ("offer", "Самара", "standard", ["2026-11-24", "2026-11-30"])


def test_leaf_live_post_without_update_time():
    text = "🇫🇷 Слоты Франция\n🟢 Kaliningrad — 🌍 All kind of other short stay visas\n\n🗓 Ближайшая дата: 25.12\n➡️ Перейти к записи"
    moment = datetime(2026, 11, 30, 16, 6, 29, tzinfo=UTC)
    (offer,) = parse.parse_leafvisa(post(text, LEAF_FR, moment), LEAF_FR)
    assert (offer.kind, offer.city, offer.service, offer.dates) == ("offer", "Калининград", "standard", ["2026-12-25"])
    assert offer.observed_at == moment  # без времени обновления — дата публикации


def test_leaf_italy_live_post_names_the_operator_and_the_center():
    text = (
        "🇮🇹 Слоты Италия · VMS\n📍 Москва (Толмачевский) — Turismo\n\n"
        "🗓 Свободные даты: 08.12, 09.12, 25.12 и ещё 3 (до 30.12) — 229 слотов\nобновлено в 18:56 мск"
    )
    (offer,) = parse.parse_leafvisa(post(text, LEAF_IT, datetime(2026, 11, 30, 14, 6, 6, tzinfo=UTC)), LEAF_IT)
    assert (offer.kind, offer.country, offer.operator) == ("offer", "IT", "vms")
    assert (offer.city, offer.city_raw, offer.service) == ("Москва", "Москва", "standard")
    assert offer.dates == ["2026-12-08", "2026-12-09", "2026-12-25", "2026-12-30"]  # оборванный ряд — по последнюю дату
    assert offer.observed_at == datetime(2026, 11, 30, 15, 56, tzinfo=UTC)


def test_leaf_italy_drop_lasted_days_and_started_the_day_before():
    text = (
        "⚪️ Раздача продолжается в новом посте\n"
        "🇮🇹 Италия · VMS — Москва (Толмачевский), Turismo\n\n"
        "Появились даты ближе — актуальный список в новом посте. Этот вёлся 12 ч 32 мин (29.11 20:33 – 30.11 09:05 мск).\n"
        "Всего 251 слот на 21 дату: 01.12, 02.12, 03.12 и ещё 7 (до 30.12)"
    )
    (drop,) = parse.parse_leafvisa(post(text, LEAF_IT, datetime(2026, 11, 30, 17, 33, 13, tzinfo=UTC)), LEAF_IT)
    assert (drop.kind, drop.operator, drop.city, drop.city_raw) == ("drop", "vms", "Москва", "Москва")
    assert drop.observed_at == datetime(2026, 11, 29, 17, 33, tzinfo=UTC)  # 29.11 20:33 по Москве
    assert (drop.drop_minutes, drop.dates[:3], drop.dates[-1]) == (752, ["2026-12-01", "2026-12-02", "2026-12-03"], "2026-12-30")


@pytest.mark.parametrize(
    ("sentence", "minutes"),
    [
        ("Раздача длилась 1 ч 33 мин (16:48–18:22 мск).", 93),
        ("Раздача длилась 1 д (27.11 21:06 – 28.11 21:09 мск).", 1440),
        ("Этот вёлся 2 д (27.11 14:40 – 29.11 14:41 мск).", 2880),
        ("Этот вёлся 1 д 1 ч (28.11 18:58 – 29.11 20:33 мск).", 1500),
    ],
)
def test_leaf_italy_drops_lasting_more_than_a_day(sentence, minutes):
    text = f"⚪️ Раздача завершена\n🇮🇹 Италия · Альмавива — Krasnodar, Tourism - C · Premium\n\n{sentence}\nВсего 10 слотов на 1 дату: 10.12"
    (drop,) = parse.parse_leafvisa(post(text, LEAF_IT), LEAF_IT)
    assert (drop.operator, drop.service, drop.drop_minutes) == ("almaviva", "premium", minutes)


def test_leaf_italy_drop_without_units_in_duration_falls_back_to_the_window():
    text = "⚪️ Раздача завершена\n🇮🇹 Италия · Альмавива — Samara, Tourism - C\n\nСлоты ещё есть.\nВсего 3 слота на 2 даты: 10.12, 11.12"
    (drop,) = parse.parse_leafvisa(post(text, LEAF_IT), LEAF_IT)
    assert drop.drop_minutes is None and drop.dates == ["2026-12-10", "2026-12-11"]


def test_almaviva_notes_with_exact_relative_dates():
    friday = datetime(2026, 9, 11, 9, 0, tzinfo=UTC)  # пятница: следующая неделя начинается 14-го
    cases = [
        ("Появились места в VMS в Питере на следующую неделю!", "Санкт-Петербург", ["2026-09-14"]),
        ("Есть места на завтра и послезавтра в Питере в VMS", "Санкт-Петербург", ["2026-09-12", "2026-09-13"]),
        ("В VMS Москва есть одно место на следующую неделю!", "Москва", ["2026-09-14"]),
        ("Есть место на завтрашнее утро в VMS в Санкт-Петербурге!", "Санкт-Петербург", ["2026-09-12"]),
        # Реклама бота идёт после заметки с пустой строкой и не мешает
        ("Есть место на завтра в визовом центре VMS в Санкт-Петербурге!\n\n🍕 Принимаем заявки на запись.", "Санкт-Петербург", ["2026-09-12"]),    ]
    for text, city, dates in cases:
        (offer,) = parse.parse_almaviva(post(text, ALM, friday), ALM)
        assert (offer.kind, offer.operator, offer.city, offer.dates) == ("offer", "vms", city, dates)


@pytest.mark.parametrize(
    "text",
    [
        "Места в Питере очень быстро закончились",
        "Отказные места на следующей неделе закончились",
        "Открыты места в VMS в Питере на ноябрь",  # месяц, а не дата
        "Внимание! Отказной слот на Альмавива Москва на ноябрь!",
        "🍕🍕🍕Принимаем заявки на запись в VMS и Almaviva во все города, в т.ч. Санкт-Петербург.",
        # Двухстрочное пояснение про Москву: Петербург в нём только для сравнения
        "Ловим места не только в Санкт-Петербурге, но и в Москве в VMS на более ранние даты.\n"
        "На текущий момент ближайшая дата для записи в Москве - 24 ноября, поймаем слот уже на следующей неделе.",
    ],
)
def test_almaviva_notes_without_an_exact_date_are_not_parsed(text):
    assert parse.parse_almaviva(post(text, ALM), ALM) == []
