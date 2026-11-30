import json

import pytest

from kb import catalog

BASE = {
    "country": "IT", "operator": "vms", "kind": "checklist",
    "title": "Документы", "url": "https://example.com/docs/", "relevance": "applicants_rf",
}


def _document(**fields):
    lines = [f"{name} = {json.dumps(value, ensure_ascii=False)}" for name, value in fields.items()]
    return "[document.doc]\n" + "\n".join(lines) + "\n"


def _load(tmp_path, text):
    path = tmp_path / "sources.toml"
    path.write_text(text, encoding="utf-8")
    return catalog.load(path)


def test_load_reads_document(tmp_path):
    cat = _load(tmp_path, _document(**BASE))

    assert cat.documents == [
        catalog.Document(
            "doc", "IT", "vms", "checklist", "Документы", "https://example.com/docs/", "applicants_rf"
        )
    ]
    assert cat.centers == []


def test_browser_document_keeps_file_name(tmp_path):
    cat = _load(tmp_path, _document(**BASE, fetch="browser", file="saved.pdf"))

    assert (cat.documents[0].fetch, cat.documents[0].file) == ("browser", "saved.pdf")


CENTERS = """
[[centers]]
country = "IT"
operator = "vms"
cities = ["Москва", "Санкт-Петербург"]
document = "doc"
"""


def test_load_reads_centers(tmp_path):
    assert _load(tmp_path, _document(**BASE) + CENTERS).centers == [
        catalog.Centers("IT", "vms", ["Москва", "Санкт-Петербург"], "doc")
    ]


@pytest.mark.parametrize(
    ("field", "value"),
    [("country", "XX"), ("operator", "italyvms"), ("kind", "rules"), ("fetch", "manual")],
)
def test_load_rejects_values_outside_enumerations(tmp_path, field, value):
    with pytest.raises(SystemExit, match=f"{field} = '{value}'"):
        _load(tmp_path, _document(**(BASE | {field: value})))


def test_load_collects_all_errors_at_once(tmp_path):
    with pytest.raises(SystemExit) as e:
        _load(tmp_path, _document(**(BASE | {"kind": "rules", "operator": "nope", "langue": "ru"})))

    message = str(e.value)
    assert "kind = 'rules'" in message and "operator = 'nope'" in message
    assert "неизвестное поле langue" in message


def test_browser_document_requires_file(tmp_path):
    with pytest.raises(SystemExit, match="file"):
        _load(tmp_path, _document(**BASE, fetch="browser"))


def test_file_is_only_for_browser_documents(tmp_path):
    # Источник перевели с браузерного режима и забыли убрать file
    with pytest.raises(SystemExit, match="file нужно только при fetch"):
        _load(tmp_path, _document(**BASE, file="saved.html"))


def test_document_can_describe_application_outside_russia(tmp_path):
    doc = _load(tmp_path, _document(**(BASE | {"applied_in": "KZ", "kind": "procedure"}))).documents[0]

    assert (doc.applied_in, doc.kind) == ("KZ", "procedure")


def test_load_rejects_country_of_application_outside_iso_format(tmp_path):
    with pytest.raises(SystemExit, match="applied_in = 'Kazakhstan'"):
        _load(tmp_path, _document(**BASE, applied_in="Kazakhstan"))


def test_document_can_belong_to_the_whole_eu(tmp_path):
    assert _load(tmp_path, _document(**(BASE | {"country": "EU"}))).documents[0].country == "EU"


def test_load_rejects_unknown_relevance(tmp_path):
    with pytest.raises(SystemExit, match="relevance = 'relevant'"):
        _load(tmp_path, _document(**(BASE | {"relevance": "relevant"})))


def test_load_requires_relevance(tmp_path):
    fields = {name: value for name, value in BASE.items() if name != "relevance"}

    with pytest.raises(SystemExit, match="нет поля relevance"):
        _load(tmp_path, _document(**fields))


def test_centers_refer_to_known_document(tmp_path):
    with pytest.raises(SystemExit, match="неизвестный документ 'missing'"):
        _load(tmp_path, _document(**BASE) + CENTERS.replace('"doc"', '"missing"'))


def test_load_reports_broken_toml(tmp_path):
    with pytest.raises(SystemExit, match="sources.toml"):
        _load(tmp_path, "[document.doc]\ncountry = ")


def test_enumerations_come_from_case_schema():
    assert "FR" in catalog.COUNTRIES and None not in catalog.COUNTRIES
    assert {"vms", "bls", "gvcw", "consulate"} <= catalog.OPERATORS


def test_repository_catalog_is_valid():
    cat = catalog.load()

    assert {d.country for d in cat.documents} >= {"IT", "ES", "GR", "FR", "EU"}
    assert {d.applied_in for d in cat.documents} >= {"RU", "ALL", "KZ", "AE", "GB"}
    assert {d.relevance for d in cat.documents} == catalog.RELEVANCES
    assert {c.country for c in cat.centers} >= {"IT", "ES"}
    assert all(c.document in {d.doc_id for d in cat.documents} for c in cat.centers)
