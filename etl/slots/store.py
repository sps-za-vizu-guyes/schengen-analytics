"""Наблюдения о слотах в CSV, накопительно.

Файл общий для команды, а сырые посты у каждого свои: поэтому строки не пересобираются с нуля,
а дополняются — наблюдения из чужого накопителя не теряются. Ключ — канал, пост и город.
При повторном разборе поста его прежние строки заменяются целиком: пост могли отредактировать,
и город из него исчезнуть.
"""

import csv
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from etl.slots.parse import Observation

COLUMNS = (
    "channel", "post_id", "kind", "posted_at", "observed_at", "country", "operator", "city",
    "city_raw", "service", "dates", "drop_minutes", "ambiguous",
)


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, list):
        return ";".join(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _value(column: str, cell: str) -> object:
    if column == "post_id":
        return int(cell)
    if column in ("posted_at", "observed_at"):
        return datetime.fromisoformat(cell)
    if column == "dates":
        return cell.split(";") if cell else []
    if column == "drop_minutes":
        return int(cell) if cell else None
    if column == "ambiguous":
        return cell == "1"
    if column == "city":
        return cell or None
    return cell


def key(observation: Observation) -> tuple[str, int, str]:
    return observation.channel, observation.post_id, observation.city_raw


def load(path: Path) -> dict[tuple[str, int, str], Observation]:
    """Читает сохранённые наблюдения. Пустой словарь, если файла ещё нет."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        next(reader, None)  # заголовок
        observations = [
            Observation(**{column: _value(column, cell) for column, cell in zip(COLUMNS, row)})
            for row in reader
        ]
    return {key(observation): observation for observation in observations}


def merge(
    rows: dict[tuple[str, int, str], Observation], observations: Iterable[Observation]
) -> int:
    """Вливает наблюдения в таблицу, заменяя строки повторно разобранных постов. Возвращает число постов."""
    observations = list(observations)
    fresh = {(observation.channel, observation.post_id) for observation in observations}
    for row_key in [k for k in rows if (k[0], k[1]) in fresh]:
        del rows[row_key]
    for observation in observations:
        rows[key(observation)] = observation
    return len(fresh)


def save(path: Path, rows: dict[tuple[str, int, str], Observation]) -> None:
    """Пишет таблицу в фиксированном порядке: без изменений файл побайтово тот же."""
    write_table(
        path, COLUMNS,
        ([_cell(getattr(rows[row_key], column)) for column in COLUMNS] for row_key in sorted(rows)),
    )


def write_table(path: Path, columns: tuple[str, ...], rows: Iterable[Iterable[object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(columns)
        for row in rows:
            writer.writerow(["" if cell is None else cell for cell in row])
