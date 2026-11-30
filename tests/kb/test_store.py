import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from kb import catalog, extract, store

NOW = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)
DOC = catalog.Document(
    "es_pdf", "ES", "consulate", "checklist", "Перечень документов", "https://example.com/list.pdf",
    "applicants_rf",
)


def _extracted(text, pages=None):
    return extract.Extracted(text, pages)


def _manifest(st):
    return json.loads(st.manifest_path.read_text(encoding="utf-8"))


def test_first_version_writes_original_text_and_manifest(tmp_path):
    st = store.Store.load(tmp_path)

    version = st.add_version(DOC, b"%PDF-1.4 a", "pdf", _extracted("Перечень", pages=13), NOW)
    st.save([DOC], [])

    assert (version.fetched_at, version.pages, version.text_chars) == ("2026-11-23T12:00:00Z", 13, 8)
    assert (tmp_path / "data/raw/kb" / f"{version.sha256}.pdf").read_bytes() == b"%PDF-1.4 a"
    assert (tmp_path / version.text_path).read_text(encoding="utf-8") == "Перечень\n"
    entry = _manifest(st)["documents"][0]
    assert (entry["doc_id"], entry["country"], entry["operator"]) == ("es_pdf", "ES", "consulate")
    assert entry["versions"][0]["sha256"] == version.sha256


def test_changed_document_adds_version_and_keeps_old_text(tmp_path):
    st = store.Store.load(tmp_path)
    first = st.add_version(DOC, b"version 1", "html", _extracted("Первый текст"), NOW)
    second = st.add_version(DOC, b"version 2", "html", _extracted("Второй текст"), NOW)
    st.save([DOC], [])

    assert not st.is_current("es_pdf", store.text_digest("Первый текст"))
    assert st.is_current("es_pdf", second.text_sha256)
    assert (tmp_path / first.text_path).read_text(encoding="utf-8") == "Первый текст\n"
    assert (tmp_path / second.text_path).read_text(encoding="utf-8") == "Второй текст\n"
    assert len(_manifest(st)["documents"][0]["versions"]) == 2


def test_return_to_earlier_text_makes_it_current_again(tmp_path):
    # Страница на время отдавала другой текст, а потом вернулась к прежнему: прежний текст
    # снова последняя версия, а не «уже виденная»
    st = store.Store.load(tmp_path)
    st.add_version(DOC, b"v1", "html", _extracted("Чек-лист"), NOW)
    st.add_version(DOC, b"v2", "html", _extracted("Технические работы"), NOW)

    returned = st.add_version(DOC, b"v3", "html", _extracted("Чек-лист"), NOW)

    assert st.entries["es_pdf"].versions[-1] is returned
    assert st.is_current("es_pdf", store.text_digest("Чек-лист"))
    assert not st.is_current("es_pdf", store.text_digest("Технические работы"))


def test_load_reads_manifest_back(tmp_path):
    st = store.Store.load(tmp_path)
    st.add_version(DOC, b"%PDF-1.4 a", "pdf", _extracted("Текст"), NOW)
    st.save([DOC], [])

    restored = store.Store.load(tmp_path)

    assert restored.is_current("es_pdf", store.text_digest("Текст"))
    assert not restored.is_current("es_pdf", "0" * 64)
    assert restored.entries["es_pdf"].title == "Перечень документов"


def test_same_text_in_varying_markup_is_one_version(tmp_path):
    # В HTML-страницах при каждом запросе меняются токены и случайные идентификаторы
    first = "<html><body><p>Документы</p><input name=\"csrf\" value=\"aaa\"></body></html>".encode()
    second = "<html><body><p>Документы</p><input name=\"csrf\" value=\"bbb\"></body></html>".encode()
    st = store.Store.load(tmp_path)

    version = st.add_version(DOC, first, "html", extract.extract(first, "html"), NOW)

    assert version.sha256 == store.digest(first)
    assert version.text_sha256 == store.text_digest("Документы")
    assert st.is_current("es_pdf", store.text_digest("Документы"))
    assert Path(version.text_path).name == store.text_digest("Документы")[:12] + ".txt"
    assert extract.extract(second, "html").text == "Документы"


def test_keep_latest_holds_last_download_per_document(tmp_path):
    st = store.Store.load(tmp_path)
    st.keep_latest("es_pdf", "html", b"first")
    st.keep_latest("es_pdf", "html", b"second")

    assert st.latest_path("es_pdf", "html").read_bytes() == b"second"

    st.keep_latest("es_pdf", "json", b"third")

    assert st.latest_path("es_pdf", "json").read_bytes() == b"third"
    assert not st.latest_path("es_pdf", "html").exists()  # формат сменился, прежняя загрузка убрана


def test_load_reports_unreadable_manifest(tmp_path):
    st = store.Store.load(tmp_path)
    st.processed_dir.mkdir(parents=True)
    st.manifest_path.write_text('{"documents": [{"doc_id": "x"}]}', encoding="utf-8")

    with pytest.raises(SystemExit, match="не читается как манифест"):
        store.Store.load(tmp_path)


def test_manifest_is_stable_and_sorted(tmp_path):
    st = store.Store.load(tmp_path)
    other = catalog.Document(
        "it_docs", "IT", "vms", "checklist", "Документы", "https://example.com/docs", "applicants_rf"
    )
    st.add_version(other, b"<html>a</html>", "html", _extracted("Документы"), NOW)
    st.add_version(DOC, b"%PDF-1.4 a", "pdf", _extracted("Текст"), NOW)
    st.save([DOC, other], [])
    before = st.manifest_path.read_bytes()

    st.save([DOC, other], [])

    assert st.manifest_path.read_bytes() == before
    assert [d["doc_id"] for d in _manifest(st)["documents"]] == ["es_pdf", "it_docs"]


def test_save_takes_current_titles_from_catalog(tmp_path):
    st = store.Store.load(tmp_path)
    st.add_version(DOC, b"%PDF-1.4 a", "pdf", _extracted("Текст"), NOW)
    renamed = catalog.Document(
        "es_pdf", "ES", "consulate", "checklist", "Новое название", DOC.url, "applicants_rf"
    )

    st.save([renamed], [])

    assert _manifest(st)["documents"][0]["title"] == "Новое название"


def test_keep_only_drops_documents_missing_from_catalog(tmp_path):
    st = store.Store.load(tmp_path)
    st.add_version(DOC, b"%PDF-1.4 a", "pdf", _extracted("Текст"), NOW)

    assert st.keep_only({"another"}) == ["es_pdf"]
    assert st.entries == {}


def test_manifest_records_country_of_application(tmp_path):
    st = store.Store.load(tmp_path)
    abroad = catalog.Document(
        "es_kz", "ES", "bls", "checklist", "Чек-лист", "https://example.com/kz", "residence_abroad",
        applied_in="KZ",
    )
    st.add_version(abroad, "<html>Текст</html>".encode(), "html", _extracted("Текст"), NOW)
    st.add_version(DOC, b"%PDF-1.4 a", "pdf", _extracted("Текст"), NOW)
    st.save([abroad, DOC], [])

    entries = {d["doc_id"]: (d["applied_in"], d["relevance"]) for d in _manifest(st)["documents"]}
    assert entries == {"es_kz": ("KZ", "residence_abroad"), "es_pdf": ("RU", "applicants_rf")}


def test_centers_are_grouped_by_country_of_application(tmp_path):
    st = store.Store.load(tmp_path)
    centers = [
        catalog.Centers("GR", "gvcw", ["Москва", "Ростов-на-Дону"], "gr_moscow"),
        catalog.Centers("ES", "bls", ["Москва"], "es_landing"),
        catalog.Centers("GR", "gvcw", ["Ростов-на-Дону", "Санкт-Петербург"], "gr_spb"),
        catalog.Centers("GR", "gvcw", ["Алматы"], "gr_kz", "KZ"),
    ]

    st.save([], centers)

    expected_gr = {
        "cities": ["Москва", "Ростов-на-Дону", "Санкт-Петербург"], "documents": ["gr_moscow", "gr_spb"],
    }
    assert json.loads(st.centers_path.read_text(encoding="utf-8")) == {
        "RU": {
            "ES": {"bls": {"cities": ["Москва"], "documents": ["es_landing"]}},
            "GR": {"gvcw": expected_gr},
        },
        "KZ": {"GR": {"gvcw": {"cities": ["Алматы"], "documents": ["gr_kz"]}}},
    }
