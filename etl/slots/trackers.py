"""Каталог трекеров слотов: какие каналы читаем и каким парсером разбираем.

Новый трекер — запись в TRACKERS. Страна и оператор берутся из схемы кейса, чтобы потом
сверяться с полями country и vac_operator извлечённых кейсов. Парсер у каждого трекера свой:
посты в канале пишет бот по своему шаблону.
"""

import json
from dataclasses import dataclass
from pathlib import Path

CASE_SCHEMA = Path(__file__).resolve().parent.parent.parent / "data" / "schemas" / "case.schema.json"
_CASE_ENUMS = json.loads(CASE_SCHEMA.read_text(encoding="utf-8"))["properties"]
COUNTRIES = frozenset(code for code in _CASE_ENUMS["country"]["enum"] if code)
OPERATORS = frozenset(code for code in _CASE_ENUMS["vac_operator"]["enum"] if code)


@dataclass(slots=True, frozen=True)
class Tracker:
    channel: str  # имя канала без @, оно же имя накопителя в data/raw/slots
    title: str  # название канала для людей
    country: str  # страна Шенгена, код из схемы кейса
    operator: str  # оператор визового центра, код из схемы кейса
    parser: str  # имя парсера в etl.slots.parse

    @property
    def url(self) -> str:
        return f"https://t.me/s/{self.channel}"


# Каналы с открытым превью. Каналы со скрытым текстом (например, @vfs_france) сюда не попадают:
# виджет вместо поста показывает «Please open Telegram to view this post»
TRACKERS = {
    "vfsradar": Tracker(
        "vfsradar", "Бот для записи в ВЦ Франции (VFS)", "FR", "vfs_global", "vfsradar",
    ),
    "LeafVisaNotifications": Tracker(
        "LeafVisaNotifications", "Уведомления Leaf Visa: Франция", "FR", "vfs_global", "leafvisa",
    ),
    "LeafVisaSpain": Tracker(
        "LeafVisaSpain", "Уведомления Leaf Visa: Испания", "ES", "bls", "leafvisa",
    ),
    # В канале Италии два оператора, VMS и Almaviva; оператор берётся из каждого поста
    "LeafVisaItaly": Tracker(
        "LeafVisaItaly", "Уведомления Leaf Visa: Италия", "IT", "other", "leafvisa",
    ),
    "almaviva_it": Tracker(
        "almaviva_it", "Бот для записи в ВЦ Италии (BuonaVisa)", "IT", "almaviva", "almaviva",
    ),
}


def errors() -> list[str]:
    """Проверяет каталог. Пустой список — всё в порядке."""
    problems = []
    for name, tracker in TRACKERS.items():
        if name != tracker.channel:
            problems.append(f"{name}: ключ не совпадает с именем канала {tracker.channel!r}")
        if tracker.country not in COUNTRIES:
            problems.append(f"{name}: недопустимая страна {tracker.country!r}")
        if tracker.operator not in OPERATORS:
            problems.append(f"{name}: недопустимый оператор {tracker.operator!r}")
    return problems
