import json
import logging
import shutil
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


def _page(text):
    return f"<html><body><main><p>{text}</p></main></body></html>".encode()


def _texts(st, doc_id, tmp_path):
    return [(tmp_path / v.text_path).read_text(encoding="utf-8") for v in st.entries[doc_id].versions]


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


def test_reextract_reports_missing_original(tmp_path, caplog):
    cat, st, fx, _ = _setup(tmp_path)
    run.run(cat, st, fx, now=NOW)
    shutil.rmtree(tmp_path / "data/raw")

    code = run.run(cat, st, Offline(), reextract=True)

    assert code == 1
    assert "оригинала нет в кэше, скачайте обычным запуском" in caplog.text


def test_reextract_tells_how_to_restore_browser_page(tmp_path, caplog):
    cat, st, fx, _ = _setup(tmp_path)
    run.run(cat, st, fx, now=NOW)
    st.inbox_dir.mkdir(parents=True)
    (st.inbox_dir / "france-visas.html").write_bytes(DOCS)
    run.run(cat, st, fx, now=NOW)
    shutil.rmtree(tmp_path / "data/raw")

    assert run.run(cat, st, Offline(), reextract=True) == 1

    assert "положите снимок страницы в data/raw/kb/inbox/france-visas.html" in caplog.text


def test_normal_run_keeps_originals_for_reextract_on_fresh_clone(tmp_path):
    # В свежем клоне есть манифест и тексты, но нет кэша. Обычный прогон ничего не меняет,
    # но должен оставить загруженные оригиналы — иначе тексты после правки экстрактора не пересобрать
    page_with_menu = "<html><body><p>Меню сайта</p><article><p>Документы</p></article></body></html>"
    cat, st, fx, site = _setup(tmp_path)
    site.pages[ADDRESS] = page_with_menu.encode()
    run.run(cat, st, fx, now=NOW)
    shutil.rmtree(tmp_path / "data/raw")

    assert run.run(cat, st, fx, now=NOW) == 0
    narrowed = [replace(d, selector="article") if d.doc_id == "it_docs" else d for d in cat.documents]

    code = run.run(replace(cat, documents=narrowed), st, Offline(), reextract=True)

    assert code == 0
    version = st.entries["it_docs"].versions[-1]
    assert (tmp_path / version.text_path).read_text(encoding="utf-8") == "Документы\n"


def test_return_to_earlier_text_makes_it_latest_version(tmp_path):
    # «чек-лист → другой текст → чек-лист»: последний ответ снова чек-лист, и он же последняя версия
    cat, st, fx, site = _setup(tmp_path)
    site.pages[ADDRESS] = _page("Полный перечень документов на заявку")

    run.run(cat, st, fx, now=NOW)
    site.pages[ADDRESS] = _page("Страница временно недоступна, зайдите позже")
    run.run(cat, st, fx, now=NOW)
    site.pages[ADDRESS] = _page("Полный перечень документов на заявку")

    assert run.run(cat, st, fx, now=NOW) == 0

    assert _texts(st, "it_docs", tmp_path) == [
        "Полный перечень документов на заявку\n",
        "Страница временно недоступна, зайдите позже\n",
        "Полный перечень документов на заявку\n",
    ]


ADDRESS = "https://italyvms.com/docs/"


def _collect_long_checklist(tmp_path):
    """База с длинным чек-листом; страницу в возвращённом сайте можно подменить."""
    cat, st, fx, site = _setup(tmp_path)
    site.pages[ADDRESS] = _page("Перечень документов. " * 200)

    run.run(cat, st, fx, now=NOW)

    return cat, st, fx, site


def test_antibot_stub_is_not_saved_as_version(tmp_path, caplog):
    cat, st, fx, site = _collect_long_checklist(tmp_path)
    site.pages[ADDRESS] = b"<html><body><p>Just a moment...</p></body></html>"

    assert run.run(cat, st, fx, now=NOW) == 1

    assert len(st.entries["it_docs"].versions) == 1
    assert "похоже на заглушку" in caplog.text and "--accept it_docs" in caplog.text


def test_stub_is_refused_even_for_first_download(tmp_path):
    cat, st, fx, site = _setup(tmp_path)
    site.pages[ADDRESS] = b"<html><body><p>Access denied</p></body></html>"

    assert run.run(cat, st, fx, now=NOW) == 1

    assert "it_docs" not in st.entries


def test_drastically_shorter_text_is_not_saved_without_accept(tmp_path, caplog):
    cat, st, fx, site = _collect_long_checklist(tmp_path)
    site.pages[ADDRESS] = _page("Недоступно")

    assert run.run(cat, st, fx, now=NOW) == 1

    assert "сократился" in caplog.text
    assert len(st.entries["it_docs"].versions) == 1


def test_format_change_needs_accept(tmp_path, caplog):
    # Удалённый документ иногда отдаёт редирект на страницу сайта: смена формата — не новая версия
    cat, st, fx, site = _setup(tmp_path)
    site.pages[ADDRESS] = b'{"visa": true}'
    run.run(cat, st, fx, now=NOW)
    site.pages[ADDRESS] = _page("Главная страница сайта")

    assert run.run(cat, st, fx, now=NOW) == 1
    assert "формат сменился с json на html" in caplog.text

    assert run.run(cat, st, fx, accepted=frozenset({"it_docs"}), now=NOW) == 0

    assert [v.format for v in st.entries["it_docs"].versions] == ["json", "html"]


def test_main_rejects_unknown_ids():
    with pytest.raises(SystemExit, match="Нет в каталоге: nope"):
        run.main(["--only", "nope"])
    with pytest.raises(SystemExit, match="Нет в каталоге: nope"):
        run.main(["--accept", "nope"])
