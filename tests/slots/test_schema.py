"""Схема данных слот-трекеров — договор между кодом, файлами в git и data/schemas/slots.sql:
все трое обязаны совпадать. Тесты загружают настоящие файлы из data/processed/slots в базу по этой схеме."""

import csv
import sqlite3
from pathlib import Path

import pytest

from etl.slots import metrics, store, trackers

ROOT = Path(__file__).resolve().parent.parent.parent
SCHEMA = ROOT / "data" / "schemas" / "slots.sql"
DATA = ROOT / "data" / "processed" / "slots"
# таблица -> (файл, столбцы в коде)
TABLES = {
    "slot_observations": ("observations.csv", store.COLUMNS),
    "slot_daily": ("daily.csv", metrics.DAILY_COLUMNS),
    "slot_weekly": ("weekly.csv", metrics.WEEKLY_COLUMNS),
}


def _value(sql_type: str, cell: str):
    """Пустая ячейка — NULL, остальное приводится по типу столбца."""
    if cell == "":
        return None
    if sql_type == "INTEGER":
        return int(cell)
    if sql_type == "REAL":
        return float(cell)
    return cell


def _schema() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    return conn


def _columns(conn: sqlite3.Connection, name: str) -> list[tuple[str, str]]:
    return [(column[1], column[2]) for column in conn.execute(f"PRAGMA table_info({name})")]


@pytest.fixture(scope="module")
def loaded() -> sqlite3.Connection:
    """База в памяти по схеме из репозитория, загруженная файлами из git."""
    conn = _schema()
    for name, (filename, _) in TABLES.items():
        columns = _columns(conn, name)
        with (DATA / filename).open(encoding="utf-8", newline="") as f:
            reader = csv.reader(f)
            next(reader)
            rows = [[_value(kind, cell) for (_, kind), cell in zip(columns, row)] for row in reader]
        conn.executemany(f"INSERT INTO {name} VALUES ({','.join('?' * len(columns))})", rows)
    return conn


@pytest.mark.parametrize("name", sorted(TABLES))
def test_columns_are_the_same_in_schema_code_and_files(name):
    with (DATA / TABLES[name][0]).open(encoding="utf-8", newline="") as f:
        header = next(csv.reader(f))
    assert header == [column for column, _ in _columns(_schema(), name)] == list(TABLES[name][1])


def test_every_file_loads_into_its_table(loaded):
    for name, (filename, _) in TABLES.items():
        with (DATA / filename).open(encoding="utf-8") as f:
            lines = sum(1 for _ in f) - 1  # без заголовка
        assert loaded.execute(f"SELECT count(*) FROM {name}").fetchone()[0] == lines > 0


def test_codes_are_those_of_the_case_schema(loaded):
    countries = {row[0] for row in loaded.execute("SELECT DISTINCT country FROM slot_observations")}
    operators = {row[0] for row in loaded.execute("SELECT DISTINCT operator FROM slot_observations")}
    assert countries and countries <= trackers.COUNTRIES
    assert operators and operators <= trackers.OPERATORS


def test_schema_rejects_values_outside_the_enum():
    conn = _schema()
    placeholders = ",".join("?" * len(store.COLUMNS))
    good = {
        "channel": "vfsradar", "post_id": 1, "kind": "offer", "posted_at": "2026-11-30T16:00:00+00:00",
        "observed_at": "2026-11-30T16:00:00+00:00", "country": "FR", "operator": "vfs_global",
        "city": "Москва", "city_raw": "Москве", "service": "standard", "dates": "2026-12-09",
        "drop_minutes": None, "ambiguous": 0,
    }
    conn.execute(f"INSERT INTO slot_observations VALUES ({placeholders})", list(good.values()))
    for post_id, bad in enumerate(({"kind": "other"}, {"service": "vip"}, {"ambiguous": 2}), start=2):
        row = {**good, "post_id": post_id, **bad}
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(f"INSERT INTO slot_observations VALUES ({placeholders})", list(row.values()))
