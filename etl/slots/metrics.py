"""Срок до слота: сколько дней остаётся до ближайшей свободной даты в момент наблюдения.

Одно наблюдение — миг: раздача закончилась через минуту, снимок устарел через часы. Поэтому
срок считается по городу за день, а из дней складывается неделя: так видно типичную картину,
а не случайный момент. У снимка город может отсутствовать — это «слотов нет», и такие дни
тоже попадают в расчёт.
"""

import statistics
from collections import defaultdict
from datetime import date, timedelta

from etl.slots.parse import MSK, Observation

DAILY_COLUMNS = (
    "channel", "country", "operator", "city", "service", "day", "posts", "lead_min", "lead_median",
    "horizon_max", "snapshots", "without_share", "drop_minutes_median",
)
WEEKLY_COLUMNS = (
    "channel", "country", "operator", "city", "service", "week", "days", "lead_min", "lead_median",
    "lead_max", "horizon_max", "without_share", "drop_minutes_median",
)


def day_of(observation: Observation) -> date:
    return observation.observed_at.astimezone(MSK).date()


def lead_days(observation: Observation) -> int | None:
    """Дней от момента наблюдения до ближайшей свободной даты. None — дат в наблюдении нет."""
    if not observation.dates:
        return None
    return (date.fromisoformat(observation.dates[0]) - day_of(observation)).days


def _median(values: list[float]) -> object:
    return round(statistics.median(values), 1) if values else None


def daily(observations: list[Observation]) -> list[dict]:
    """Наблюдения -> строки «город × день». Снимки считаются в пределах оператора: в одном
    канале бывают снимки Альмавивы и заметки VMS, и доля дней без слотов у них разная."""
    snapshots: dict[tuple[str, str, date], set[int]] = defaultdict(set)  # канал, оператор, день -> снимки
    seen: dict[tuple[str, str], set[tuple]] = defaultdict(set)  # канал, оператор -> город и сервис в его снимках
    grouped: dict[tuple, list[Observation]] = defaultdict(list)
    for observation in observations:
        day = day_of(observation)
        place = (observation.channel, observation.country, observation.operator, observation.city, observation.service)
        if observation.kind == "snapshot":
            snapshots[(observation.channel, observation.operator, day)].add(observation.post_id)
            seen[(observation.channel, observation.operator)].add(place)
        grouped[(*place, day)].append(observation)
    # Город, которого не было ни в одном снимке дня: слотов нет, и это тоже наблюдение
    for channel, operator, day in snapshots:
        for place in seen[(channel, operator)]:
            grouped.setdefault((*place, day), [])

    rows = []
    for (channel, country, operator, city, service, day), group in grouped.items():
        leads = [lead for observation in group if (lead := lead_days(observation)) is not None]
        drops = [drop for observation in group if (drop := observation.drop_minutes) is not None]
        total = len(snapshots.get((channel, operator, day), ()))
        rows.append({
            "channel": channel, "country": country, "operator": operator, "city": city or "",
            "service": service, "day": day.isoformat(), "posts": len({o.post_id for o in group}),
            "lead_min": min(leads) if leads else None,
            "lead_median": _median(leads),
            "horizon_max": max((slot for observation in group for slot in observation.dates), default=None),
            "snapshots": total,
            # Доля снимков дня, где города не было: пустая строка, если канал снимков не делает
            "without_share": round(1 - len({o.post_id for o in group}) / total, 3) if total else None,
            "drop_minutes_median": _median(drops),
        })
    return sorted(rows, key=lambda row: (row["channel"], row["day"], row["city"], row["service"]))


def _number(value: object) -> float | None:
    return float(value) if value not in (None, "") else None


def weekly(days: list[dict]) -> list[dict]:
    """Строки «город × день» -> строки «город × неделя» (неделя начинается в понедельник)."""
    grouped: dict[tuple, list[dict]] = defaultdict(list)
    for row in days:
        monday = date.fromisoformat(str(row["day"])) - timedelta(days=date.fromisoformat(str(row["day"])).weekday())
        grouped[(row["channel"], row["country"], row["operator"], row["city"], row["service"], monday)].append(row)
    rows = []
    for (channel, country, operator, city, service, monday), group in grouped.items():
        leads = [value for row in group if (value := _number(row["lead_min"])) is not None]
        typical = [value for row in group if (value := _number(row["lead_median"])) is not None]
        shares = [value for row in group if (value := _number(row["without_share"])) is not None]
        drops = [value for row in group if (value := _number(row["drop_minutes_median"])) is not None]
        rows.append({
            "channel": channel, "country": country, "operator": operator, "city": city,
            "service": service, "week": monday.isoformat(), "days": len(group),
            "lead_min": min(leads) if leads else None,
            "lead_median": _median(leads),
            "lead_max": max(typical) if typical else None,
            "horizon_max": max((row["horizon_max"] for row in group if row["horizon_max"]), default=None),
            "without_share": round(statistics.mean(shares), 3) if shares else None,
            "drop_minutes_median": _median(drops),
        })
    return sorted(rows, key=lambda row: (row["channel"], row["week"], row["city"], row["service"]))


def latest(observations: list[Observation]) -> list[dict]:
    """Последнее наблюдение по каждому городу: свежая картина для страниц стран."""
    last: dict[tuple, Observation] = {}
    for observation in observations:
        place = (observation.country, observation.operator, observation.city, observation.service)
        if place not in last or (observation.observed_at, observation.post_id) > (
            last[place].observed_at, last[place].post_id
        ):
            last[place] = observation
    return [
        {
            "country": observation.country, "operator": observation.operator,
            "city": observation.city, "service": observation.service, "channel": observation.channel,
            "observed_at": observation.observed_at.isoformat(), "lead_days": lead_days(observation),
            "nearest": observation.dates[0] if observation.dates else None,
            "horizon": observation.dates[-1] if observation.dates else None,
        }
        for observation in sorted(last.values(), key=lambda o: (o.country, o.operator, str(o.city), o.service))
    ]


def coverage(observations: list[Observation]) -> dict[str, dict]:
    """По каналам: сколько постов разобрано, за какой период, какие города и где написание не распознано."""
    channels: dict[str, list[Observation]] = defaultdict(list)
    for observation in observations:
        channels[observation.channel].append(observation)
    report = {}
    for channel, group in channels.items():
        unknown: dict[str, int] = defaultdict(int)
        for observation in group:
            if observation.city is None:
                unknown[observation.city_raw] += 1
        report[channel] = {
            # В одном канале бывают страны и операторы: у BuonaVisa снимки Альмавивы и заметки VMS
            "countries": sorted({observation.country for observation in group}),
            "operators": sorted({observation.operator for observation in group}),
            "posts": len({observation.post_id for observation in group}),
            "observations": len(group),
            "date_from": min(day_of(o) for o in group).isoformat(),
            "date_to": max(day_of(o) for o in group).isoformat(),
            "cities": sorted({o.city for o in group if o.city}),
            "unknown_cities": dict(sorted(unknown.items())),
            "ambiguous_posts": len({o.post_id for o in group if o.ambiguous}),
        }
    return dict(sorted(report.items()))
