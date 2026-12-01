import csv
from datetime import datetime, timedelta, timezone

import pytest

from etl.slots import metrics, store
from etl.slots.parse import Observation

UTC = timezone.utc


def observation(
    channel: str, post_id: int, moment: datetime, dates: list[str], city: str = "Москва", *,
    kind: str = "offer", country: str = "FR", operator: str = "vfs_global", drop: int | None = None,
    service: str = "standard", raw: str | None = None, ambiguous: bool = False,
) -> Observation:
    return Observation(
        channel, post_id, moment, kind, country, operator, moment, service, dates, city,
        raw or city or "?", drop_minutes=drop, ambiguous=ambiguous,
    )


def at(day: int, hour: int = 12, month: int = 11) -> datetime:
    return datetime(2026, month, day, hour, tzinfo=UTC)


def test_lead_is_measured_in_moscow_days():
    late_evening = observation("vfsradar", 1, at(27, hour=22), ["2026-12-03"])  # 27 ноября 22:00 UTC — уже 28 ноября в Москве
    assert metrics.lead_days(late_evening) == 5
    assert metrics.lead_days(observation("x", 1, at(30), [])) is None


def test_daily_groups_by_city_and_moscow_day():
    rows = metrics.daily([
        observation("vfsradar", 1, at(30, hour=10), ["2026-12-03"]),  # 30 ноября
        observation("vfsradar", 2, at(30, hour=22), ["2026-12-05"]),  # уже 1 декабря по Москве
        observation("vfsradar", 3, at(30, hour=11), ["2026-12-04"], city="Пермь"),
    ])
    assert [(r["day"], r["city"], r["posts"], r["lead_min"], r["lead_median"], r["horizon_max"]) for r in rows] == [
        ("2026-11-30", "Москва", 1, 3, 3, "2026-12-03"),
        ("2026-11-30", "Пермь", 1, 4, 4, "2026-12-04"),
        ("2026-12-01", "Москва", 1, 4, 4, "2026-12-05"),
    ]
    assert all(r["without_share"] is None and r["snapshots"] == 0 for r in rows)


def test_daily_counts_snapshots_without_the_city():
    snapshot = "almaviva_it"
    rows = metrics.daily([
        observation(snapshot, 1, at(30, hour=10), ["2026-12-02"], city="Казань", kind="snapshot", country="IT", operator="almaviva"),
        observation(snapshot, 1, at(30, hour=10), ["2026-12-05"], city="Самара", kind="snapshot", country="IT", operator="almaviva"),
        observation(snapshot, 2, at(30, hour=16), ["2026-12-02"], city="Казань", kind="snapshot", country="IT", operator="almaviva"),
        observation(snapshot, 3, at(29, hour=10), ["2026-12-09"], city="Уфа", kind="snapshot", country="IT", operator="almaviva"),
    ])
    by_key = {(r["day"], r["city"]): r for r in rows}
    assert by_key[("2026-11-30", "Казань")]["without_share"] == 0
    assert (by_key[("2026-11-30", "Самара")]["without_share"], by_key[("2026-11-30", "Самара")]["posts"]) == (0.5, 1)
    # Города не было ни в одном снимке 30 ноября: слотов нет, и это тоже наблюдение
    missing = by_key[("2026-11-30", "Уфа")]
    assert (missing["posts"], missing["lead_min"], missing["without_share"], missing["snapshots"]) == (0, None, 1.0, 2)
    assert by_key[("2026-11-29", "Казань")]["without_share"] == 1.0


def test_snapshots_are_counted_within_their_operator():
    day = at(30, hour=10)
    rows = metrics.daily([
        observation("almaviva_it", 1, day, ["2026-12-17"], city="Москва", kind="snapshot", country="IT", operator="almaviva"),
        observation("almaviva_it", 1, day, ["2026-12-17"], city="Казань", kind="snapshot", country="IT", operator="almaviva"),
        observation("almaviva_it", 2, day, ["2026-12-17"], city="Москва", kind="snapshot", country="IT", operator="almaviva"),
        # Заметка VMS в тот же день: к снимкам Альмавивы отношения не имеет
        observation("almaviva_it", 3, day, ["2026-12-01"], city="Санкт-Петербург", kind="offer", country="IT", operator="vms"),
    ])
    by_key = {(row["city"], row["operator"]): row for row in rows}
    assert (by_key["Казань", "almaviva"]["without_share"], by_key["Москва", "almaviva"]["snapshots"]) == (0.5, 2)
    assert (by_key["Санкт-Петербург", "vms"]["without_share"], by_key["Санкт-Петербург", "vms"]["snapshots"]) == (None, 0)
    assert not any(row["city"] == "Санкт-Петербург" and row["operator"] == "almaviva" for row in rows)


def test_daily_reports_drop_duration():
    rows = metrics.daily([
        observation("LeafVisaSpain", 1, at(20, hour=10), ["2026-11-23"], city="Москва", kind="drop", country="ES", operator="bls", drop=18),
        observation("LeafVisaSpain", 2, at(20, hour=16), ["2026-11-25"], city="Москва", kind="drop", country="ES", operator="bls", drop=36),
        observation("LeafVisaSpain", 3, at(20, hour=18), ["2026-11-30"], city="Москва", kind="drop", country="ES", operator="bls", drop=2),
    ])
    assert [(r["posts"], r["drop_minutes_median"], r["lead_min"], r["lead_median"]) for r in rows] == [(3, 18, 3, 5)]


def test_weekly_takes_medians_over_days():
    # 23 ноября – 6 декабря, срок до слота растёт на день каждый день: 4–17 дней.
    # 30 ноября — понедельник, поэтому вторая неделя начинается с n = 8
    offers = []
    for n in range(1, 15):
        moment = datetime(2026, 11, 22, 12, tzinfo=UTC) + timedelta(days=n)
        offers.append(observation("vfsradar", n, moment, [(moment.date() + timedelta(days=n + 3)).isoformat()]))
    weeks = {(row["city"], row["week"]): row for row in metrics.weekly(metrics.daily(
        offers + [observation("vfsradar", 99, at(20), ["2026-12-25"], city="Пермь")]
    ))}
    def shape(row):
        return (row["days"], row["lead_min"], row["lead_median"], row["lead_max"], row["horizon_max"])

    assert shape(weeks[("Москва", "2026-11-23")]) == (7, 4, 7.0, 10, "2026-12-09")
    assert shape(weeks[("Москва", "2026-11-30")]) == (7, 11, 14.0, 17, "2026-12-23")
    assert shape(weeks[("Пермь", "2026-11-16")]) == (1, 35, 35, 35, "2026-12-25")


def test_latest_keeps_the_freshest_observation_per_city():
    fresh = metrics.latest([
        observation("vfsradar", 1, at(28), ["2026-12-10"], city="Москва"),
        observation("LeafVisaNotifications", 2, at(30, hour=18), ["2026-12-02"], city="Москва", kind="drop"),
        observation("vfsradar", 3, at(29), ["2026-12-07"], city="Пермь"),
    ])
    assert [(row["city"], row["channel"], row["lead_days"], row["nearest"], row["horizon"]) for row in fresh] == [
        ("Москва", "LeafVisaNotifications", 2, "2026-12-02", "2026-12-02"),
        ("Пермь", "vfsradar", 8, "2026-12-07", "2026-12-07"),
    ]


def test_coverage_lists_cities_and_unknown_spellings():
    report = metrics.coverage([
        observation("vfsradar", 1, at(28), ["2026-12-10"]),
        observation("vfsradar", 2, at(30), ["2026-12-02"], city=None, raw="Туле", ambiguous=True),
        observation("vfsradar", 2, at(30), ["2026-12-02"], city=None, raw="Туле"),
    ])
    vfsradar = report["vfsradar"]
    assert (vfsradar["countries"], vfsradar["operators"]) == (["FR"], ["vfs_global"])
    assert (vfsradar["posts"], vfsradar["observations"], vfsradar["cities"], vfsradar["ambiguous_posts"]) == (
        2, 3, ["Москва"], 1,
    )
    assert (vfsradar["date_from"], vfsradar["date_to"], vfsradar["unknown_cities"]) == (
        "2026-11-28", "2026-11-30", {"Туле": 2},
    )


def test_merge_replaces_rows_of_a_reparsed_post_and_keeps_the_rest():
    rows = {}
    store.merge(rows, [observation("vfsradar", 1, at(28), ["2026-12-10"]), observation("vfsradar", 1, at(28), ["2026-12-11"], city="Пермь")])
    store.merge(rows, [observation("almaviva_it", 9, at(28), ["2026-12-11"], city="Казань", country="IT", operator="almaviva", kind="snapshot")])
    # Пост отредактировали: Пермь из него исчезла
    store.merge(rows, [observation("vfsradar", 1, at(28), ["2026-12-10"])])
    assert sorted(key[2] for key in rows) == ["Казань", "Москва"]


def test_rows_survive_a_round_trip_through_csv(tmp_path):
    path = tmp_path / "observations.csv"
    rows = {}
    store.merge(rows, [
        observation("vfsradar", 1, at(28), ["2026-12-10", "2026-12-11"], ambiguous=True),
        observation("LeafVisaSpain", 2, at(20), [], city=None, raw="Toledo", kind="drop", country="ES", operator="bls", drop=0, service="premium"),
    ])
    store.save(path, rows)
    assert store.load(path) == rows
    with path.open(encoding="utf-8", newline="") as f:
        assert next(csv.reader(f)) == list(store.COLUMNS)


def test_saved_table_is_byte_identical_for_the_same_rows(tmp_path):
    path = tmp_path / "observations.csv"
    rows = {}
    store.merge(rows, [observation("vfsradar", n, at(n), ["2026-12-10"]) for n in (3, 1, 2)])
    store.save(path, rows)
    first = path.read_bytes()
    store.save(path, dict(reversed(list(rows.items()))))
    assert path.read_bytes() == first and b"\r" not in first
