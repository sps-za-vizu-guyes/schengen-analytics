"""Читаемая копия кэша HTML: папки и имена файлов как на сайте.

Кэш в data/raw/forum/html/ хранит страницы под техническими именами
(хэш параметров запроса), по ним скрапер находит уже скачанное.
Здесь собирается data/raw/forum/browse/ с жёсткими ссылками на те же файлы:

    00 Главная страница форума.html
    01 Путешествия по Европе/
        Шенгенская виза самостоятельно [f808]/
            Список тем, стр. 1 из 2.html
    02 АВСТРИЯ форум/
        Виза в Австрию самостоятельно [f945]/
            Список тем, стр. 1 из 1.html
            Статистика получения визы в Австрию россиянами 2026 [t385047]/
                стр. 001 из 005.html

Порядок разделов взят с главной страницы форума. Папку можно удалить
и собрать заново, кэш при этом не меняется.
"""

from __future__ import annotations

import os
import re
import shutil
from collections import defaultdict
from pathlib import Path

from bs4 import BeautifulSoup

from etl.forum.client import ForumClient
from etl.forum.parse import parse_forum_page, parse_topic_page


def _safe(name: str, limit: int = 90) -> str:
    name = re.sub(r'[/\\:*?"<>|]', "-", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name if len(name) <= limit else name[: limit - 1].rstrip() + "…"


def _short(forum_title: str) -> str:
    """«ИТАЛИЯ форум — путешествия, отдых…» -> «ИТАЛИЯ форум»."""
    return forum_title.split(" — ")[0].strip()


def _link(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.link(src, dst)


def _breadcrumbs(html: str) -> list[tuple[str, int]]:
    """[(название, номер раздела)] от «ЕВРОПА форум» до текущего раздела."""
    soup = BeautifulSoup(html, "lxml")
    return [
        (a.get_text(strip=True), int(re.search(r"f=(\d+)", a["href"]).group(1)))
        for a in soup.select("ul.navlinks li a[href*='viewforum.php']")
    ]


def build_browse(client: ForumClient, forums: dict[int, str], topic_forum: list[tuple[int, int]], out: Path) -> int:
    """Собирает читаемую копию; возвращает число ссылок."""
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    n_links = 0

    index_path = client.cache_path("index.php", {})
    index_html = index_path.read_text(encoding="utf-8")
    _link(index_path, out / "00 Главная страница форума.html")
    n_links += 1

    # Порядок разделов как на главной странице.
    order = []
    for href in re.findall(r'viewforum\.php\?f=(\d+)', index_html):
        f = int(href)
        if f in forums and f not in order:
            order.append(f)

    topics_by_forum: dict[int, list[int]] = defaultdict(list)
    for topic_id, forum_id in topic_forum:
        topics_by_forum[forum_id].append(topic_id)

    parent_dirs: dict[str, Path] = {}
    for forum_id in order:
        first_path = client.cache_path("viewforum.php", {"f": forum_id})
        if not first_path.exists():
            continue
        html, fetched_at = client.get("viewforum.php", {"f": forum_id})
        crumbs = _breadcrumbs(html)
        (parent, _), (section, section_id) = crumbs[-2], crumbs[-1]
        # Ссылка «Виза в Исландию» (f=1206) открывает раздел Швеции и Дании (f=350).
        if section_id != forum_id:
            continue
        parent_key = _short(parent)
        if parent_key not in parent_dirs:
            parent_dirs[parent_key] = out / f"{len(parent_dirs) + 1:02d} {_safe(parent_key)}"
        section_dir = parent_dirs[parent_key] / f"{_safe(section)} [f{forum_id}]"

        first = parse_forum_page(html, fetched_at)
        for page_no in range(first.n_pages):
            params = {"f": forum_id}
            if page_no:
                params["start"] = page_no * first.page_step
            src = client.cache_path("viewforum.php", params)
            if not src.exists():
                continue
            _link(src, section_dir / f"Список тем, стр. {page_no + 1} из {first.n_pages}.html")
            n_links += 1
            page = parse_forum_page(src.read_text(encoding="utf-8"), fetched_at)
            topics = {t.topic_id: t.title for t in page.topics}
            for topic_id in topics_by_forum.get(forum_id, []):
                if topic_id in topics:
                    n_links += _link_topic(client, topic_id, topics[topic_id], section_dir)
    return n_links


def _link_topic(client: ForumClient, topic_id: int, title: str, section_dir: Path) -> int:
    first_path = client.cache_path("viewtopic.php", {"t": topic_id})
    if not first_path.exists():
        return 0
    html, fetched_at = client.get("viewtopic.php", {"t": topic_id})
    first = parse_topic_page(html, fetched_at)
    topic_dir = section_dir / f"{_safe(title)} [t{topic_id}]"
    if topic_dir.exists():  # тема уже разложена с другой страницы списка
        return 0
    width = len(str(first.n_pages))
    n = 0
    for page_no in range(first.n_pages):
        params = {"t": topic_id}
        if page_no:
            params["start"] = page_no * first.page_step
        src = client.cache_path("viewtopic.php", params)
        if src.exists():
            _link(src, topic_dir / f"стр. {page_no + 1:0{width}d} из {first.n_pages}.html")
            n += 1
    return n
