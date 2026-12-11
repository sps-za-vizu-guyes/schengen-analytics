"""Загрузка сообщений форума в общую таблицу messages и агрегаты в data/processed.

Запуск: python -m etl.forum.load

Берутся страницы тем из папки снимка, которые есть в каталоге topics.csv.
Чатом считается тема: в поле chat пишется её номер. Обезличивание, цепочки
ответов, сегменты и предфильтр кейсов те же, что у телеграм-чатов.
"""

import argparse
import csv
import json
import logging
from collections import defaultdict
from pathlib import Path

from etl import db
from etl.forum.pages import SavedPage, scan_pages
from etl.forum.parse import parse_topic_page
from etl.models import Message
from etl.telegram.candidates import case_signals, is_case_candidate
from etl.telegram.parse import assign_threads
from etl.telegram.pii import pseudonymize, scrub
from etl.telegram.run import chat_stats, load_salt
from etl.telegram.segments import assign_segments

log = logging.getLogger("etl.forum")
SOURCE = "forum"


def topic_messages(topic_id: int, pages: list[SavedPage], salt: bytes) -> list[Message]:
    """Обезличенные сообщения одной темы по возрастанию даты.

    Шапка темы повторяется вверху каждой страницы, поэтому сообщения собираются
    по номеру. Сообщения без даты и без собственного текста (одна цитата или
    картинка) пропускаются.
    """
    found: dict[int, Message] = {}
    for page in sorted(pages, key=lambda p: p.start):
        for post in parse_topic_page(page.read(), page.fetched_at).posts:
            if post.post_id in found or post.posted_at is None:
                continue
            text, removed = scrub(post.text)
            if not text.strip():
                continue
            found[post.post_id] = Message(
                source=SOURCE,
                chat=str(topic_id),
                msg_id=post.post_id,
                date=post.posted_at.replace(tzinfo=None).isoformat(),  # московское время, как на форуме
                author=pseudonymize(f"{SOURCE}:{post.author_id}", salt) if post.author_id else None,
                reply_to=post.reply_to,
                is_forward=False,
                has_media=post.has_media,
                text=text,
                pii_removed=dict(removed),
            )
    messages = sorted(found.values(), key=lambda m: (m.date, m.msg_id))
    assign_threads(messages)
    assign_segments(messages)
    for m in messages:
        m.case_signals = case_signals(m.text)
        m.is_case_candidate = is_case_candidate(m.case_signals)
    return messages


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=Path, default=Path("data/raw/forum/html"))
    parser.add_argument("--topics", type=Path, default=Path("data/processed/forum/topics.csv"))
    parser.add_argument("--db", type=Path, default=Path("data/interim/messages.sqlite"))
    parser.add_argument("--stats", type=Path, default=Path("data/processed/forum_stats.json"))
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    salt = load_salt(args.env_file)
    with args.topics.open(encoding="utf-8") as f:
        catalog = {int(row["topic_id"]): row for row in csv.DictReader(f)}
    by_topic: dict[int, list[SavedPage]] = defaultdict(list)
    for page in scan_pages(args.pages):
        if page.kind == "topic" and page.topic_id in catalog:
            by_topic[page.topic_id].append(page)
    if not by_topic:
        raise SystemExit(f"В {args.pages} нет страниц тем из каталога {args.topics}")

    conn = db.connect(args.db)
    stats = {}
    for topic_id, pages in sorted(by_topic.items()):
        messages = topic_messages(topic_id, pages, salt)
        db.replace_chat(conn, SOURCE, str(topic_id), messages)
        topic = catalog[topic_id]
        stats[str(topic_id)] = {
            "section": topic["section"], "title": topic["title"], "pages": len(pages), **chat_stats(messages),
        }
        log.info("t=%d %s: %d стр., %d сообщений", topic_id, topic["section"], len(pages), len(messages))
    db.create_indexes(conn)
    conn.close()
    args.stats.write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log.info("Тем: %d, сообщений: %d -> %s", len(stats), sum(s["messages"] for s in stats.values()), args.db)
    log.info("Агрегаты записаны в %s", args.stats)


if __name__ == "__main__":
    main()
