"""Сбор данных с форума Винского.

    python -m etl.forum discover              # каталог тем по разделам шенгенских стран
    python -m etl.forum scrape --topics 400534 # скачать ветки в кэш HTML
    python -m etl.forum build                  # кэш -> обезличенный posts.jsonl
    python -m etl.forum browse                 # читаемая копия кэша в data/raw/forum/browse/

Сеть нужна только discover и scrape; build и browse работают по кэшу.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
from dataclasses import asdict
from pathlib import Path

from etl.common.pii import Pseudonymizer, scrub_text
from etl.forum.browse import build_browse
from etl.forum.client import ForumClient
from etl.forum.parse import parse_forum_page, parse_topic_page

log = logging.getLogger("etl.forum")

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / "data/raw/forum/html"
BROWSE_DIR = ROOT / "data/raw/forum/browse"
TOPICS_CSV = ROOT / "data/processed/forum/topics.csv"
POSTS_JSONL = ROOT / "data/interim/forum/posts.jsonl"


# Разделы «Виза в <страну>» на forum.awd.ru -> ISO-код страны.
# BE/NL и SE/DK делят один раздел, 808 общий раздел про шенген.
SCHENGEN_FORUMS = {
    561: "IT", 552: "ES", 544: "FR", 955: "GR", 1282: "HU", 521: "DE", 945: "AT",
    964: "PT", 975: "CH", 1235: "HR", 1276: "BG", 1288: "RO", 1301: "CY", 1434: "MT",
    1320: "SI", 1294: "SK", 1095: "CZ", 1547: "FI", 1088: "NO", 578: "PL", 888: "LV",
    1704: "LT", 1529: "EE", 350: "SE/DK", 536: "BE/NL", 1206: "IS", 808: "SCHENGEN",
}


def discover(client: ForumClient) -> None:
    rows = []
    for forum_id, country in SCHENGEN_FORUMS.items():
        html, fetched_at = client.get("viewforum.php", {"f": forum_id}, refresh=True)
        first = parse_forum_page(html, fetched_at)
        pages = [first]
        n_pages = first.n_pages
        for page_no in range(1, n_pages):
            params = {"f": forum_id, "start": page_no * first.page_step}
            html, fetched_at = client.get("viewforum.php", params, refresh=True)
            pages.append(parse_forum_page(html, fetched_at))
        found = {t.topic_id for page in pages for t in page.topics}
        for page in pages:
            for t in page.topics:
                rows.append({"forum_id": forum_id, "country": country, **asdict(t)})
        log.info("f=%d %s: %d стр., тем %d (форум пишет %s)", forum_id, country, n_pages, len(found), first.n_topics)
        if first.n_topics is not None and len(found) < first.n_topics:
            log.warning("f=%d: собрано меньше тем, чем указано на форуме", forum_id)

    # Одна тема может попасть в список дважды (закреп на каждой странице).
    unique = {(r["forum_id"], r["topic_id"]): r for r in rows}
    TOPICS_CSV.parent.mkdir(parents=True, exist_ok=True)
    with TOPICS_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(unique.values())
    log.info("тем: %d -> %s", len(unique), TOPICS_CSV)


def scrape_topic(client: ForumClient, topic_id: int, max_pages: int | None) -> None:
    html, fetched_at = client.get("viewtopic.php", {"t": topic_id}, refresh=True)
    first = parse_topic_page(html, fetched_at)
    n_pages = first.n_pages if max_pages is None else min(first.n_pages, max_pages)
    log.info("t=%d «%s»: %d из %d стр.", topic_id, first.title[:60], n_pages, first.n_pages)
    for page_no in range(1, n_pages):
        params = {"t": topic_id, "start": page_no * first.page_step}
        # Последнюю страницу темы перекачиваем всегда: на неё дописываются сообщения.
        is_last = page_no == first.n_pages - 1
        client.get("viewtopic.php", params, refresh=is_last)
        if page_no % 10 == 0:
            log.info("  t=%d: %d/%d", topic_id, page_no + 1, n_pages)


def build(client: ForumClient, topic_ids: list[int]) -> None:
    pseudo = Pseudonymizer()
    POSTS_JSONL.parent.mkdir(parents=True, exist_ok=True)
    seen: set[int] = set()
    with POSTS_JSONL.open("w", encoding="utf-8") as out:
        for topic_id in topic_ids:
            page_no, n_pages, step, n_posts = 0, 1, None, 0
            while page_no < n_pages:
                params = {"t": topic_id}
                if page_no:
                    params["start"] = page_no * step
                if not client.cache_path("viewtopic.php", params).exists():
                    log.warning("t=%d: страница %d не скачана, тема обрезана", topic_id, page_no + 1)
                    break
                html, fetched_at = client.get("viewtopic.php", params)
                page = parse_topic_page(html, fetched_at)
                n_pages = page.n_pages
                step = step or page.page_step
                for p in page.posts:
                    if p.post_id in seen:  # сдвиг страниц после удаления сообщений
                        continue
                    seen.add(p.post_id)
                    record = {
                        "source": "forum",
                        "source_post_id": p.post_id,
                        "topic_id": topic_id,
                        "topic_title": page.title,
                        "forum_id": page.forum_id,
                        "country": SCHENGEN_FORUMS.get(page.forum_id),
                        "post_no": p.post_no,
                        "page": page_no + 1,
                        "author": pseudo("awd", p.author_id) if p.author_id else None,
                        "posted_at": p.posted_at.isoformat() if p.posted_at else None,
                        "text": scrub_text(p.text),
                        "quoted_text": scrub_text(p.quoted_text),
                        "has_quote": p.has_quote,
                        "fetched_at": fetched_at.isoformat(),
                    }
                    out.write(json.dumps(record, ensure_ascii=False) + "\n")
                    n_posts += 1
                page_no += 1
            log.info("t=%d: %d сообщений", topic_id, n_posts)
    log.info("всего %d сообщений -> %s", len(seen), POSTS_JSONL)


def browse(client: ForumClient) -> None:
    with TOPICS_CSV.open(encoding="utf-8") as f:
        pairs = [(int(r["topic_id"]), int(r["forum_id"])) for r in csv.DictReader(f)]
    n_links = build_browse(client, SCHENGEN_FORUMS, pairs, BROWSE_DIR)
    log.info("файлов: %d -> %s", n_links, BROWSE_DIR)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m etl.forum")
    parser.add_argument("--delay", type=float, default=3.0, help="пауза между запросами, сек")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("discover")
    p_scrape = sub.add_parser("scrape")
    p_scrape.add_argument("--topics", type=int, nargs="+", required=True)
    p_scrape.add_argument("--max-pages", type=int)
    p_build = sub.add_parser("build")
    p_build.add_argument("--topics", type=int, nargs="+", required=True)
    sub.add_parser("browse")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    client = ForumClient(CACHE_DIR, delay=args.delay)
    if args.cmd == "discover":
        discover(client)
    elif args.cmd == "scrape":
        for topic_id in args.topics:
            scrape_topic(client, topic_id, args.max_pages)
    elif args.cmd == "build":
        build(client, args.topics)
    else:
        browse(client)
    log.info("сетевых запросов: %d", client.network_requests)


if __name__ == "__main__":
    main()
