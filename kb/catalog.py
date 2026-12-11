"""Каталог источников базы требований: документы и города подачи.

Каталог лежит в kb/sources.toml и правится руками: так новый источник добавляется
строкой, без правки кода. Здесь он читается и проверяется.
"""

import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

CATALOG_FILE = Path(__file__).resolve().parent / "sources.toml"
CASE_SCHEMA = Path(__file__).resolve().parent.parent / "data" / "schemas" / "case.schema.json"

# Коды стран и операторы не дублируем, а берём из схемы кейса: городу и оператору из базы
# требований потом сверяться с полями country и vac_operator извлечённых кейсов.
_CASE_ENUMS = json.loads(CASE_SCHEMA.read_text(encoding="utf-8"))["properties"]
COUNTRIES = frozenset(code for code in _CASE_ENUMS["country"]["enum"] if code)
OPERATORS = frozenset(code for code in _CASE_ENUMS["vac_operator"]["enum"] if code)
KINDS = frozenset({"checklist", "requirements", "fees", "centers", "forms", "notice", "procedure"})
FETCH_MODES = frozenset({"http", "browser"})
# Насколько документ применим к читателю базы, гражданину РФ с паспортом РФ. Проставлено по аудиту
# всех документов 23–24.11.2026 (три независимых просмотра с выборочной сверкой цитат).
RELEVANCES = frozenset({"applicants_rf", "residence_abroad", "limited", "general"})

# Страна подачи: код ISO 3166-1 alpha-2 или ALL для документов, действующих везде
_PLACE = re.compile(r"[A-Z]{2,3}")


@dataclass(slots=True, frozen=True)
class Document:
    doc_id: str
    country: str
    operator: str
    kind: str
    title: str
    url: str
    # applicants_rf — прямо для граждан РФ и заявителей в России; residence_abroad — только с видом на
    # жительство в стране подачи; limited — узкие категории или верно лишь частично; general — общие сведения
    relevance: str
    fetch: str = "http"  # http качает сам сборщик; browser — страницу снимают в браузере
    file: str | None = None  # имя файла в data/raw/kb/inbox для браузерного источника
    lang: str | None = None
    # CSS-селектор контейнера содержимого, если меню сайта не помечено тегами nav и header
    selector: str | None = None
    applied_in: str = "RU"  # страна подачи: где находится консульство или визовый центр


@dataclass(slots=True, frozen=True)
class Centers:
    country: str
    operator: str
    cities: list[str]
    document: str  # id документа, подтверждающего список
    applied_in: str = "RU"


@dataclass(slots=True, frozen=True)
class Catalog:
    documents: list[Document]
    centers: list[Centers]


def _text(value: object) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _in(allowed: frozenset[str]):
    return lambda value: isinstance(value, str) and value in allowed


def _code(value: object) -> bool:
    return isinstance(value, str) and _PLACE.fullmatch(value) is not None


_CHECKS = {
    "country": (lambda v: v == "EU" or _in(COUNTRIES)(v), lambda: "EU, " + ", ".join(sorted(COUNTRIES))),
    "operator": (_in(OPERATORS), lambda: ", ".join(sorted(OPERATORS))),
    "kind": (_in(KINDS), lambda: ", ".join(sorted(KINDS))),
    "fetch": (_in(FETCH_MODES), lambda: ", ".join(sorted(FETCH_MODES))),
    "url": (lambda v: _text(v) and v.startswith(("http://", "https://")), None),
    "title": (_text, None),
    "file": (_text, None),
    "lang": (_text, None),
    "selector": (_text, None),
    "applied_in": (_code, None),
    "relevance": (_in(RELEVANCES), lambda: ", ".join(sorted(RELEVANCES))),
}
_DOCUMENT_REQUIRED = ("country", "operator", "kind", "title", "url", "relevance")
_CENTERS_REQUIRED = ("country", "operator", "cities", "document")
_CENTER_FIELDS = {"country", "operator", "cities", "document", "applied_in"}


def _field_errors(record: str, fields: dict, required: tuple[str, ...], known: set[str]) -> list[str]:
    """Проверяет поля по одному. Проверки перечислений выдают список допустимых значений."""
    errors = [f"{record}: нет поля {name}" for name in required if name not in fields]
    for name in sorted(set(fields) - known):
        errors.append(f"{record}: неизвестное поле {name}")
    for name in sorted(set(fields) & set(_CHECKS)):
        check, allowed = _CHECKS[name]
        if not check(fields[name]):
            suffix = f", допустимо: {allowed()}" if allowed else ""
            errors.append(f"{record}: недопустимое значение {name} = {fields[name]!r}{suffix}")
    return errors


def load(path: Path = CATALOG_FILE) -> Catalog:
    """Читает и проверяет каталог. Собирает все ошибки сразу: чинить каталог за один проход удобнее."""
    try:
        with path.open("rb") as f:
            data = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise SystemExit(f"{path}: {e}") from e

    errors: list[str] = []
    documents: list[Document] = []
    for doc_id, fields in data.get("document", {}).items():
        record = f"document.{doc_id}"
        problems = _field_errors(record, fields, _DOCUMENT_REQUIRED, set(_CHECKS))
        if not problems and fields.get("fetch") == "browser" and "file" not in fields:
            problems = [f'{record}: при fetch = "browser" нужно поле file, имя файла в data/raw/kb/inbox']
        if not problems and fields.get("fetch", "http") != "browser" and "file" in fields:
            # Источник перевели с браузерного режима и забыли убрать file: без этой проверки
            # сборщик падал бы на нём в конце каждого прогона
            problems = [f'{record}: поле file нужно только при fetch = "browser"']
        if problems:
            errors += problems
        else:
            documents.append(Document(doc_id=doc_id, **fields))

    centers: list[Centers] = []
    doc_ids = {d.doc_id for d in documents}
    for n, fields in enumerate(data.get("centers", []), 1):
        record = f"centers[{n}]"
        problems = _field_errors(record, fields, _CENTERS_REQUIRED, _CENTER_FIELDS)
        cities = fields.get("cities")
        if not isinstance(cities, list) or not cities or not all(_text(city) for city in cities):
            problems.append(f"{record}: cities должен быть непустым списком названий")
        if "document" in fields and fields["document"] not in doc_ids:
            problems.append(f"{record}: document ссылается на неизвестный документ {fields['document']!r}")
        if problems:
            errors += problems
        else:
            centers.append(Centers(fields["country"], fields["operator"], cities, fields["document"],
                                   fields.get("applied_in", "RU")))

    if errors:
        raise SystemExit(f"Ошибки в {path}:\n" + "\n".join(f"- {e}" for e in errors))
    return Catalog(documents=documents, centers=centers)
