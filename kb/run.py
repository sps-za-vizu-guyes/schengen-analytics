"""Сбор базы требований: оригиналы в data/raw/kb, версии и текст в data/processed/kb.

Запуск: python -m kb.run [--country IT,ES] [--only id,...] [--reextract]
"""

import argparse
import logging
from collections import Counter
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path

from kb import catalog, extract, fetch, store

log = logging.getLogger("kb.run")
ROOT = Path(__file__).resolve().parent.parent


def process(doc: catalog.Document, st: store.Store, fx: fetch.Fetcher, now: datetime) -> str:
    """Обрабатывает один документ и возвращает исход: updated, unchanged, browser, failed или pending."""
    inbox_file = st.inbox_dir / doc.file if doc.file else None
    try:
        if doc.fetch == "http":
            # Справочники API требуют дату, на которую действуют: без неё отвечают ошибкой
            data, content_type = fx.get(doc.url.replace("{today}", now.strftime("%d/%m/%Y")))
            fmt = fetch.detect_format(data, content_type)
        else:
            data = fetch.read_inbox(inbox_file)
            if data is None:
                entry = st.entries.get(doc.doc_id)
                if entry is not None and entry.versions:
                    # Снимок в базе есть; свежий появится, когда страницу снова снимут в браузере
                    log.info("%s: в базе снимок из браузера от %s",
                             doc.doc_id, entry.versions[-1].fetched_at[:10])
                    return "browser"
                log.info("%s: ждёт первый снимок из браузера %s", doc.doc_id, inbox_file)
                return "pending"
            fmt = fetch.detect_format(data)
    except fetch.FetchError as e:
        log.error("%s: %s", doc.doc_id, e)
        return "failed"

    try:
        extracted = extract.extract(data, fmt, url=doc.url, selector=doc.selector)
    except Exception as e:
        # pypdf и bs4 на битых файлах бросают что угодно, а один документ не должен ронять сбор
        log.error("%s: текст не извлёкся (%s: %s)", doc.doc_id, type(e).__name__, e)
        return "failed"
    if st.has_version(doc.doc_id, store.text_digest(extracted.text)):
        outcome = "unchanged"
    else:
        st.add_version(doc, data, fmt, extracted, now)
        outcome = "updated"
        if not extracted.text.strip():
            log.warning("%s: текст пустой, похоже на скан без распознавания", doc.doc_id)
    if inbox_file is not None:
        # Оригинал уже в кэше, в папке входящих файл больше не нужен
        st.keep_raw(store.digest(data), fmt, data)
        inbox_file.unlink()
    return outcome


def rebuild(doc: catalog.Document, st: store.Store) -> str:
    """Пересобирает текст последней версии из оригинала в кэше, без сети.

    Нужно после правки селектора в каталоге или самого экстрактора. Обычный прогон принял бы
    заново извлечённый текст за новую версию документа, хотя на сайте ничего не менялось.
    """
    entry = st.entries.get(doc.doc_id)
    if entry is None or not entry.versions:
        log.info("%s: версий в манифесте нет, пересобирать нечего", doc.doc_id)
        return "pending"
    version = entry.versions[-1]
    original = st.raw_path(version.sha256, version.format)
    if not original.exists():
        log.error("%s: оригинала нет в кэше, сначала скачайте обычным запуском", doc.doc_id)
        return "failed"
    try:
        extracted = extract.extract(original.read_bytes(), version.format, url=doc.url, selector=doc.selector)
    except Exception as e:
        log.error("%s: текст не извлёкся (%s: %s)", doc.doc_id, type(e).__name__, e)
        return "failed"
    st.replace_text(version, extracted.text)
    version.pages = extracted.pages
    return "rebuilt"


_OUTCOMES = (
    ("updated", "новых"), ("rebuilt", "пересобрано"), ("unchanged", "без изменений"),
    ("browser", "сняты в браузере, сами не обновляются"), ("failed", "не удалось"),
    ("pending", "ждут первый снимок из браузера"),
)


def run(
    cat: catalog.Catalog,
    st: store.Store,
    fx: fetch.Fetcher,
    *,
    countries: frozenset[str] = frozenset(),
    only: frozenset[str] = frozenset(),
    reextract: bool = False,
    now: datetime | None = None,
) -> int:
    """Обходит каталог и сохраняет манифест. Возвращает 1, если что-то не скачалось."""
    now = now or datetime.now(timezone.utc)
    documents = [
        d for d in cat.documents
        if (not countries or d.country in countries) and (not only or d.doc_id in only)
    ]
    outcomes = Counter(rebuild(doc, st) if reextract else process(doc, st, fx, now) for doc in documents)
    if not countries and not only:
        # Отбор по стране или id не должен вычищать из манифеста остальные документы
        stale = st.keep_only({d.doc_id for d in cat.documents})
        if stale:
            log.warning(
                "Их больше нет в каталоге, убраны из манифеста (тексты в docs/ остались): %s",
                ", ".join(stale),
            )
    st.save(cat.documents, cat.centers)
    log.info(
        "Итог: %s",
        ", ".join(f"{label} {outcomes[name]}" for name, label in _OUTCOMES if outcomes[name]),
    )
    return 1 if outcomes["failed"] else 0


def _split(value: str | None) -> frozenset[str]:
    return frozenset(part.strip() for part in value.split(",") if part.strip()) if value else frozenset()


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--country", help="только эти страны, через запятую: IT,ES")
    parser.add_argument("--only", help="только эти id документов, через запятую")
    parser.add_argument("--delay", type=float, default=3.0, help="пауза между запросами в секундах")
    parser.add_argument(
        "--reextract", action="store_true",
        help="не ходить в сеть, а пересобрать тексты последних версий из оригиналов в кэше",
    )
    parser.add_argument("--root", type=Path, default=ROOT, help="корень репозитория")
    args = parser.parse_args(list(argv) if argv is not None else None)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # pypdf предупреждает о шрифтах, до которых у него не доходит, на каждом PDF
    logging.getLogger("pypdf").setLevel(logging.ERROR)

    cat = catalog.load()
    countries, only = _split(args.country), _split(args.only)
    unknown = (countries - {d.country for d in cat.documents}) | (only - {d.doc_id for d in cat.documents})
    if unknown:
        raise SystemExit(f"Нет в каталоге: {', '.join(sorted(unknown))}")
    return run(
        cat, store.Store.load(args.root), fetch.Fetcher(delay=args.delay),
        countries=countries, only=only, reextract=args.reextract,
    )


if __name__ == "__main__":
    raise SystemExit(main())
