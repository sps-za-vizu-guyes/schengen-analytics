import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from api import main, places


def test_health_names_deployed_version(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "VERSION", tmp_path / "VERSION")
    assert main.health(client=None, reports=[{}]) == {"version": None, "reports": 1}

    main.VERSION.write_text("41ea45e\n")
    assert main.health(client=None, reports=[{}])["version"] == "41ea45e"


def test_health_fails_without_reports():
    with pytest.raises(HTTPException):
        main.health(client=None, reports=[])


def test_health_fails_without_cities(tmp_path, monkeypatch):
    places.get_cities.cache_clear()
    monkeypatch.setattr(places, "DATA", tmp_path)
    with pytest.raises(FileNotFoundError):
        main.health(client=None, reports=[{}])


def test_limit_is_per_address_and_resets_after_minute(monkeypatch):
    now = 1000.0
    monkeypatch.setattr(main, "asked", {})
    monkeypatch.setattr(main.time, "monotonic", lambda: now)

    def ask_from(address):
        asyncio.run(main.limit_rate(SimpleNamespace(client=SimpleNamespace(host=address))))

    for _ in range(main.PER_MINUTE):
        ask_from("1.1.1.1")
    with pytest.raises(HTTPException) as error:
        ask_from("1.1.1.1")
    assert error.value.status_code == 429
    ask_from("2.2.2.2")

    now += 60
    ask_from("1.1.1.1")
    assert list(main.asked) == ["1.1.1.1"]  # старые адреса не копятся
