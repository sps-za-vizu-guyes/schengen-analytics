"""Какие разделы forum.awd.ru относятся к шенгенским визам."""

from __future__ import annotations

from dataclasses import dataclass

from etl.forum.parse import ForumRow

EUROPE = "ЕВРОПА форум"

# Форум страны в категории «ЕВРОПА форум» -> (название для таблиц, страны Шенгена, ISO 3166-1 alpha-2).
# Коды те же, что в enum country в data/schemas/case.schema.json; у Лихтенштейна своего форума нет.
# Кипр, Великобритания, Ирландия и Балканы в Шенген не входят и сюда не попадают.
SCHENGEN_FORUMS = {
    "АВСТРИЯ": ("Австрия", ("AT",)),
    "БЕНИЛЮКС": ("Бенилюкс", ("BE", "NL", "LU")),
    "БОЛГАРИЯ": ("Болгария", ("BG",)),
    "ВЕНГРИЯ": ("Венгрия", ("HU",)),
    "ГЕРМАНИЯ": ("Германия", ("DE",)),
    "ГРЕЦИЯ": ("Греция", ("GR",)),
    "ИСЛАНДИЯ": ("Исландия", ("IS",)),
    "ИСПАНИЯ": ("Испания", ("ES",)),
    "ИТАЛИЯ": ("Италия", ("IT",)),
    "ЛАТВИЯ": ("Латвия", ("LV",)),
    "ЛИТВА": ("Литва", ("LT",)),
    "МАЛЬТА": ("Мальта", ("MT",)),
    "НОРВЕГИЯ": ("Норвегия", ("NO",)),
    "ПОЛЬША": ("Польша", ("PL",)),
    "ПОРТУГАЛИЯ": ("Португалия", ("PT",)),
    "РУМЫНИЯ": ("Румыния", ("RO",)),
    "СЛОВАКИЯ": ("Словакия", ("SK",)),
    "СЛОВЕНИЯ": ("Словения", ("SI",)),
    "ФИНЛЯНДИЯ": ("Финляндия", ("FI",)),
    "ФРАНЦИЯ": ("Франция", ("FR",)),
    "ХОРВАТИЯ": ("Хорватия", ("HR",)),
    "ЧЕХИЯ": ("Чехия", ("CZ",)),
    "ШВЕЙЦАРИЯ": ("Швейцария", ("CH",)),
    "ШВЕЦИЯ": ("Швеция и Дания", ("SE", "DK")),
    "ЭСТОНИЯ": ("Эстония", ("EE",)),
}
GENERAL_LABEL = "Шенген (общий)"


@dataclass(frozen=True)
class VisaSection:
    forum_id: int
    title: str  # название подфорума на сайте
    label: str  # «Италия», «Шенген (общий)»
    countries: tuple[str, ...]  # пусто у общего раздела


def visa_sections(rows: list[ForumRow]) -> list[VisaSection]:
    """Визовые подфорумы шенгенских стран и общий раздел про шенгенскую визу.

    Правило: в форуме шенгенской страны берётся подфорум со словом «виза» в названии,
    в остальных форумах Европы — подфорум, в названии которого есть «шенгенская виза».
    """
    sections = []
    for row in rows:
        if row.category != EUROPE:
            continue
        known = SCHENGEN_FORUMS.get(row.title.split()[0])
        for sub in row.subforums:
            name = sub.title.lower()
            if known and "виз" in name:
                sections.append(VisaSection(sub.forum_id, sub.title, known[0], known[1]))
            elif not known and "шенгенская виза" in name:
                sections.append(VisaSection(sub.forum_id, sub.title, GENERAL_LABEL, ()))
    return sections
