import json
import logging
import urllib.error
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from kb import catalog, fetch, run, store

NOW = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)
DOCS = "<html><body><p>Документы</p></body></html>".encode()
FEES = "<html><body><p>Сборы</p></body></html>".encode()

CATALOG = """
[document.it_docs]
country = "IT"
operator = "vms"
kind = "checklist"
title = "Документы"
url = "https://italyvms.com/docs/"
lang = "ru"
relevance = "applicants_rf"

[document.it_fees]
country = "IT"
operator = "vms"
kind = "fees"
title = "Сборы"
url = "https://italyvms.com/fees/"
relevance = "applicants_rf"

[document.fr_page]
country = "FR"
operator = "consulate"
kind = "checklist"
title = "France-Visas"
url = "https://france-visas.gouv.fr/ru/russie"
relevance = "applicants_rf"
fetch = "browser"
file = "france-visas.html"

[[centers]]
country = "IT"
operator = "vms"
cities = ["Москва"]
document = "it_docs"
"""


class Response:
    def __init__(self, data):
        self.data = data
        self.headers = {}

    def read(self, n=-1):
        return self.data[:n]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Site:
    """Сайт вместо сети: отвечает по адресу, неизвестное — 404."""

    def __init__(self, pages):
        self.pages = pages

    def __call__(self, request, timeout):
        if request.full_url not in self.pages:
            raise urllib.error.HTTPError(request.full_url, 404, "Not Found", None, None)
        return Response(self.pages[request.full_url])


def _setup(tmp_path):
    path = tmp_path / "sources.toml"
    path.write_text(CATALOG, encoding="utf-8")
    site = Site({"https://italyvms.com/docs/": DOCS, "https://italyvms.com/fees/": FEES})
    return catalog.load(path), store.Store.load(tmp_path), fetch.Fetcher(delay=0, opener=site), site


def _doc_ids(st):
    return [d["doc_id"] for d in json.loads(st.manifest_path.read_text(encoding="utf-8"))["documents"]]


def test_run_collects_documents_and_reports_pending_browser_page(tmp_path):
    cat, st, fx, _ = _setup(tmp_path)

    code = run.run(cat, st, fx, now=NOW)

    assert code == 0
    assert _doc_ids(st) == ["it_docs", "it_fees"]
    assert [v.fetched_at for v in st.entries["it_docs"].versions] == ["2026-11-23T12:00:00Z"]
    assert json.loads(st.centers_path.read_text(encoding="utf-8")) == {
        "RU": {"IT": {"vms": {"cities": ["Москва"], "documents": ["it_docs"]}}}
    }


def test_second_run_changes_nothing(tmp_path):
    cat, st, fx, _ = _setup(tmp_path)
    run.run(cat, st, fx, now=NOW)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    run.run(cat, store.Store.load(tmp_path), fx, now=NOW)

    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before


def test_browser_page_is_taken_from_inbox(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger="kb.run")
    cat, st, fx, _ = _setup(tmp_path)
    run.run(cat, st, fx, now=NOW)
    st.inbox_dir.mkdir(parents=True)
    (st.inbox_dir / "france-visas.html").write_bytes(DOCS)

    code = run.run(cat, st, fx, now=NOW)

    assert code == 0
    assert not (st.inbox_dir / "france-visas.html").exists()
    version = st.entries["fr_page"].versions[0]
    assert (version.fetch, version.format) == ("browser", "html")
    assert (tmp_path / "data/raw/kb" / f"{version.sha256}.html").exists()

    # Снимок уже в базе: следующий запуск не считает страницу пропавшей и не плодит версии
    assert run.run(cat, st, fx, now=NOW) == 0
    assert len(st.entries["fr_page"].versions) == 1
    assert "сняты в браузере, сами не обновляются 1" in caplog.text


def test_failed_document_does_not_stop_the_run(tmp_path):
    cat, st, fx, site = _setup(tmp_path)
    del site.pages["https://italyvms.com/fees/"]

    code = run.run(cat, st, fx, now=NOW)

    assert code == 1
    assert _doc_ids(st) == ["it_docs"]


def test_selection_by_country_keeps_other_documents_in_manifest(tmp_path):
    cat, st, fx, _ = _setup(tmp_path)
    run.run(cat, st, fx, now=NOW)

    run.run(cat, st, fx, countries=frozenset({"FR"}), now=NOW)

    assert set(st.entries) == {"it_docs", "it_fees"}


def test_url_gets_current_date_for_reference_apis(tmp_path):
    cat, st, fx, site = _setup(tmp_path)
    site.pages["https://italyvms.com/docs/?validityDate=23/11/2026"] = DOCS
    docs = [
        replace(d, url=d.url + "?validityDate={today}") if d.doc_id == "it_docs" else d for d in cat.documents
    ]

    code = run.run(replace(cat, documents=docs), st, fx, now=NOW)

    assert code == 0
    assert len(st.entries["it_docs"].versions) == 1
    # В манифесте остаётся шаблон, а не дата: иначе каждый день адрес считался бы другим
    assert st.entries["it_docs"].url == "https://italyvms.com/docs/?validityDate={today}"


class VolatileSite(Site):
    """Сайт, у которого при каждом запросе меняется служебная разметка, а не текст."""

    def __init__(self, pages):
        super().__init__(pages)
        self.hits = 0

    def __call__(self, request, timeout):
        response = super().__call__(request, timeout)
        self.hits += 1
        response.data = response.data.replace(
            b"</body>", f'<input name="csrf" value="{self.hits}"></body>'.encode()
        )
        return response


def test_volatile_markup_does_not_create_new_versions(tmp_path):
    cat, st, fx, site = _setup(tmp_path)
    fx.opener = VolatileSite(site.pages)

    run.run(cat, st, fx, now=NOW)
    run.run(cat, store.Store.load(tmp_path), fx, now=NOW)

    assert [len(entry.versions) for entry in st.entries.values()] == [1, 1]


class Offline:
    """Сеть, которой нет: любой запрос считался бы ошибкой теста."""

    def __call__(self, request, timeout):
        raise AssertionError("повторное извлечение не должно ходить в сеть")


def test_reextract_rebuilds_text_from_cache_without_network(tmp_path):
    page = "<html><body><p>Меню сайта</p><article><p>Документы</p></article></body></html>".encode()
    cat, st, fx, site = _setup(tmp_path)
    site.pages["https://italyvms.com/docs/"] = page
    run.run(cat, st, fx, now=NOW)
    narrowed = [replace(d, selector="article") if d.doc_id == "it_docs" else d for d in cat.documents]

    code = run.run(replace(cat, documents=narrowed), st, Offline(), reextract=True)

    assert code == 0
    version = st.entries["it_docs"].versions[0]
    assert (tmp_path / version.text_path).read_text(encoding="utf-8") == "Документы\n"
    assert version.text_chars == 9


def test_reextract_reports_missing_original(tmp_path):
    cat, st, fx, _ = _setup(tmp_path)
    run.run(cat, st, fx, now=NOW)
    for original in (tmp_path / "data/raw/kb").iterdir():
        original.unlink()

    code = run.run(cat, st, Offline(), reextract=True)

    assert code == 1


def test_main_rejects_unknown_ids():
    with pytest.raises(SystemExit, match="Нет в каталоге: nope"):
        run.main(["--only", "nope"])
