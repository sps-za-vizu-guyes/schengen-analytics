from datetime import datetime, timezone

import pytest

from etl.slots import cities

UTC = timezone.utc


@pytest.mark.parametrize(
    ("name", "city"),
    [
        ("Москва", "Москва"),
        ("москва", "Москва"),
        ("НИЖНИЙ НОВГОРОД", "Нижний Новгород"),
        ("РОСТОВ-НА-ДОНУ", "Ростов-на-Дону"),
        ("Москва ", "Москва"),
        # так пишет LeafVisa
        ("Moscow", "Москва"),
        ("St. Petersburg", "Санкт-Петербург"),
        ("Nizhny Novgorod", "Нижний Новгород"),
        ("Yekaterinburg", "Екатеринбург"),
        # так трекеры пишут с ошибкой
        ("Nizhniy Novgorod", "Нижний Новгород"),
        ("KRASNOYARK", "Красноярск"),
        # так писал vfsradar в 2022–2024 годах: «есть место в …»
        ("Москве", "Москва"),
        ("Калининграде", "Калининград"),
        ("Казани", "Казань"),
        ("Перми", "Пермь"),
        ("Ростове-на-Дону", "Ростов-на-Дону"),
    ],
)
def test_known_spellings(name, city):
    assert cities.normalize(name) == city


@pytest.mark.parametrize("name", ["Тула", "Paris", "Великий Новгород", ""])
def test_unknown_city_is_not_guessed(name):
    assert cities.normalize(name) is None


def test_city_list_has_no_clashing_spellings():
    names = [name.casefold() for city, aliases in cities._CITIES.items() for name in (city, *aliases)]
    assert len(names) == len(set(names))
