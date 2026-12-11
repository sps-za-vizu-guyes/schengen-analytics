"""Папка сохранённых страниц forum.awd.ru как источник данных.

Страница опознаётся по собственной ссылке ``<link rel="canonical">``, имя файла
значения не имеет. Сюда же складывается время сохранения файла: по нему
раскрываются относительные даты «Сегодня» и «Вчера».
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

_CANONICAL = re.compile(r'<link[^>]*rel="canonical"[^>]*>')
_HREF = re.compile(r'href="([^"]+)"')
_HEAD_BYTES = 32_768  # canonical стоит в <head>, целиком файл читать не нужно
_KINDS = {"/": "index", "/index.php": "index", "/viewforum.php": "forum", "/viewtopic.php": "topic"}


@dataclass(frozen=True)
class SavedPage:
    path: Path
    kind: str  # "index" | "forum" | "topic"
    forum_id: int | None
    topic_id: int | None
    start: int  # смещение пагинации, 0 у первой страницы
    fetched_at: datetime  # время сохранения файла, UTC
    size: int

    def read(self) -> str:
        return self.path.read_text(encoding="utf-8")


def identify(head: str) -> tuple[str, int | None, int | None, int] | None:
    """(kind, forum_id, topic_id, start) по canonical-ссылке или None, если это не страница форума."""
    tag = _CANONICAL.search(head)
    href = _HREF.search(tag.group(0)) if tag else None
    if href is None:
        return None
    url = urlparse(href.group(1).replace("&amp;", "&"))
    kind = _KINDS.get(url.path or "/")
    if kind is None:
        return None
    query = parse_qs(url.query)

    def number(name: str) -> int | None:
        return int(query[name][0]) if name in query else None

    return kind, number("f"), number("t"), number("start") or 0


def scan_pages(folder: Path) -> list[SavedPage]:
    """Все опознанные страницы папки. Из копий одной страницы остаётся сохранённая последней."""
    latest: dict[tuple, SavedPage] = {}
    for path in sorted(folder.glob("*.html")):
        with path.open(encoding="utf-8") as f:
            found = identify(f.read(_HEAD_BYTES))
        if found is None:
            continue
        stat = path.stat()
        page = SavedPage(path, *found, datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc), stat.st_size)
        if found not in latest or page.fetched_at > latest[found].fetched_at:
            latest[found] = page
    return list(latest.values())
