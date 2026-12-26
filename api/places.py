"""Где в России принимают документы на визу.

Источника два: города визовых центров из базы требований (kb) и города, по которым слот-трекеры видят запись.
Поодиночке они неполные: в базе требований нет центров Almaviva, которые принимают документы в Италию в регионах.
Посмотреть списки: python -m api.places
"""

import csv
import json
from functools import cache
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data/processed"
CODES = {"Италия": "IT", "Франция": "FR", "Испания": "ES"}
AS_OF = "ноябрь 2026"  # когда собраны оба источника, менять вместе с ними


@cache
def get_cities(country: str) -> list[str]:
    """Сначала Москва и Петербург, остальные по алфавиту."""
    centers = json.loads((DATA / "kb/centers.json").read_text(encoding="utf-8"))["RU"][CODES[country]]
    found = {city for center in centers.values() for city in center["cities"]}
    with (DATA / "slots/weekly.csv").open(encoding="utf-8") as f:
        found |= {row["city"] for row in csv.DictReader(f) if row["country"] == CODES[country] and row["city"]}
    return sorted(found, key=lambda city: (city != "Москва", city != "Санкт-Петербург", city))


if __name__ == "__main__":
    for name in CODES:
        print(f"{name}: {', '.join(get_cities(name))}")
