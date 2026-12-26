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
