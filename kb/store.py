"""Версии документов: оригиналы в data/raw/kb по sha256, манифест и текст в data/processed/kb.

Оригиналы в git не входят и лежат локальным кэшем, адресованным по sha256: тот же файл
всегда попадает в то же место. Рядом, в latest/, лежит последняя загрузка каждого документа:
по ней тексты пересобираются даже там, где кэш пуст (свежий клон). В git идут манифест и
извлечённый текст, чтобы команда и индекс RAG работали с готовым корпусом без повторной загрузки.

Версию определяет извлечённый текст, а не байты оригинала: в HTML-страницах при каждом
запросе меняются служебные токены и случайные идентификаторы, и по байтам оригинала
фиктивная версия появлялась бы при каждом запуске. Хэш оригинала хранится для происхождения.
"""

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from kb.catalog import Centers, Document
from kb.extract import Extracted

MANIFEST_VERSION = 3
_RAW = Path("data/raw/kb")
_PROCESSED = Path("data/processed/kb")


@dataclass(slots=True)
class Version:
    sha256: str  # оригинал: файл с таким хэшем лежит в кэше
    text_sha256: str  # извлечённый текст: по нему решается, новая это версия или нет
    fetched_at: str  # ISO 8601, UTC; для одинакового текста остаётся дата первой загрузки
    bytes: int
    format: str  # pdf | html
    pages: int | None  # только для PDF
    fetch: str  # http | browser
    text_path: str  # относительно корня репозитория
    text_chars: int


@dataclass(slots=True)
class Entry:
    doc_id: str
    country: str
    operator: str
    kind: str
    title: str
    url: str
    lang: str | None
    applied_in: str  # страна подачи: где находится консульство или визовый центр
    relevance: str  # насколько применимо к гражданину РФ с паспортом РФ, см. catalog.RELEVANCES
    versions: list[Version] = field(default_factory=list)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def text_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(slots=True)
class Store:
    root: Path
    entries: dict[str, Entry] = field(default_factory=dict)

    @property
    def inbox_dir(self) -> Path:
        return self.root / _RAW / "inbox"

    @property
    def processed_dir(self) -> Path:
        return self.root / _PROCESSED

    @property
    def manifest_path(self) -> Path:
        return self.processed_dir / "manifest.json"

    @property
    def centers_path(self) -> Path:
        return self.processed_dir / "centers.json"

    @classmethod
    def load(cls, root: Path) -> "Store":
        """Читает существующий манифест; если его ещё нет, начинает с пустого."""
        store = cls(root)
        path = store.manifest_path
        if path.exists():
            try:
                for item in json.loads(path.read_text(encoding="utf-8"))["documents"]:
                    versions = [Version(**v) for v in item.pop("versions")]
                    item.setdefault("applied_in", "RU")  # манифесты версии 1 писались только про Россию
                    store.entries[item["doc_id"]] = Entry(**item, versions=versions)
            except (KeyError, TypeError, json.JSONDecodeError) as e:
                raise SystemExit(f"{path}: не читается как манифест версии {MANIFEST_VERSION}: {e}") from e
        return store

    def is_current(self, doc_id: str, text_sha256: str) -> bool:
        """Текст совпадает с последней версией: документ на сайте не менялся.

        Сравнивается только с последней версией, а не с любой из прежних. Иначе страница,
        которая на время отдавала другой текст, а потом вернулась к старому, осталась бы
        с временным текстом в роли последней версии.
        """
        entry = self.entries.get(doc_id)
        return entry is not None and bool(entry.versions) and entry.versions[-1].text_sha256 == text_sha256

    def raw_path(self, sha256: str, fmt: str) -> Path:
        return self.root / _RAW / f"{sha256}.{fmt}"

    def latest_path(self, doc_id: str, fmt: str) -> Path:
        return self.root / _RAW / "latest" / f"{doc_id}.{fmt}"

    def keep_latest(self, doc_id: str, fmt: str, data: bytes) -> None:
        """Сохраняет последнюю принятую загрузку документа под его именем.

        Оригинал по sha256 кладётся только с новой версией, а текст чаще всего не меняется.
        Без этой копии на свежем клоне нечего пересобирать после правки экстрактора.
        """
        for stale in self.latest_path(doc_id, "*").parent.glob(f"{doc_id}.*"):
            if stale != self.latest_path(doc_id, fmt):
                stale.unlink()  # формат документа сменился: прежняя загрузка больше ни к чему
        path = self.latest_path(doc_id, fmt)
        if not path.exists() or path.read_bytes() != data:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def keep_raw(self, sha256: str, fmt: str, data: bytes) -> None:
        path = self.raw_path(sha256, fmt)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def add_version(
        self, doc: Document, data: bytes, fmt: str, extracted: Extracted, now: datetime
    ) -> Version:
        """Записывает оригинал, текст и новую версию; прежние версии хранит, по ним видно, что менялось."""
        raw_sha256, text_sha256 = digest(data), text_digest(extracted.text)
        self.keep_raw(raw_sha256, fmt, data)
        version = Version(
            sha256=raw_sha256,
            text_sha256=text_sha256,
            fetched_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            bytes=len(data),
            format=fmt,
            pages=extracted.pages,
            fetch=doc.fetch,
            text_path=(_PROCESSED / "docs" / doc.doc_id / f"{text_sha256[:12]}.txt").as_posix(),
            text_chars=0,
        )
        self.write_text(version, extracted.text)
        if doc.doc_id not in self.entries:
            self.entries[doc.doc_id] = Entry(
                doc.doc_id, doc.country, doc.operator, doc.kind, doc.title, doc.url, doc.lang,
                doc.applied_in, doc.relevance,
            )
        self.entries[doc.doc_id].versions.append(version)
        return version

    def write_text(self, version: Version, text: str) -> None:
        """Пишет текст версии и обновляет его длину в манифесте."""
        path = self.root / version.text_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8", newline="\n")
        version.text_chars = len(text)

    def replace_text(self, version: Version, text: str) -> None:
        """Заменяет текст версии при пересборке. Файл зовётся по хэшу текста, поэтому переименовывается."""
        new_sha256 = text_digest(text)
        if new_sha256 == version.text_sha256:
            return
        old_path = self.root / version.text_path
        version.text_sha256 = new_sha256
        version.text_path = (_PROCESSED / "docs" / old_path.parent.name / f"{new_sha256[:12]}.txt").as_posix()
        self.write_text(version, text)
        old_path.unlink(missing_ok=True)

    def keep_only(self, doc_ids: set[str]) -> list[str]:
        """Убирает из манифеста документы, которых больше нет в каталоге. Возвращает их id."""
        stale = sorted(set(self.entries) - doc_ids)
        for doc_id in stale:
            del self.entries[doc_id]
        return stale

    def save(self, documents: list[Document], centers: list[Centers]) -> None:
        """Пишет манифест и города подачи. Порядок фиксированный: без изменений файлы не меняются."""
        # Название или язык в каталоге могли поправить: в манифесте они должны быть текущими
        for doc in documents:
            if doc.doc_id in self.entries:
                entry = self.entries[doc.doc_id]
                entry.country, entry.operator, entry.kind = doc.country, doc.operator, doc.kind
                entry.title, entry.url, entry.lang = doc.title, doc.url, doc.lang
                entry.applied_in = doc.applied_in
                entry.relevance = doc.relevance
        manifest = {
            "schema_version": MANIFEST_VERSION,
            "documents": [asdict(self.entries[doc_id]) for doc_id in sorted(self.entries)],
        }

        # Страна подачи → страна Шенгена → оператор: в одной стране подачи свои центры на каждую страну
        grouped: dict[str, dict[str, dict[str, dict]]] = {}
        for item in sorted(centers, key=lambda c: (c.applied_in, c.country, c.operator)):
            countries = grouped.setdefault(item.applied_in, {})
            groups = countries.setdefault(item.country, {})
            group = groups.setdefault(item.operator, {"cities": [], "documents": []})
            group["cities"] += [city for city in item.cities if city not in group["cities"]]
            if item.document not in group["documents"]:
                group["documents"].append(item.document)

        self.processed_dir.mkdir(parents=True, exist_ok=True)
        for path, payload in ((self.manifest_path, manifest), (self.centers_path, grouped)):
            path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
            )
