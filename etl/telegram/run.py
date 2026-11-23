"""Прогон экспортов из data/raw: обезличенные сообщения в JSONL и SQLite, агрегаты в data/processed.

Запуск: python -m etl.telegram.run
"""

import argparse
import json
import logging
import os
import sqlite3
import statistics
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from etl import db
from etl.models import Message
from etl.telegram.candidates import case_signals, is_case_candidate
from etl.telegram.parse import assign_threads, parse_export
from etl.telegram.segments import assign_segments

log = logging.getLogger("etl.telegram")
SALT_VAR = "PII_HMAC_SALT"


def load_salt(env_file: Path) -> bytes:
    """Соль берётся из окружения, иначе из .env. Без соли прогон не стартует."""
    value = os.environ.get(SALT_VAR)
    if not value and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, _, raw = line.partition("=")
            if key.strip() == SALT_VAR:
                value = raw.strip().strip("'\"")
    if not value:
        raise SystemExit(f"Не задана {SALT_VAR}: добавьте её в .env (см. .env.example)")
    return value.encode()


def chat_stats(messages: list[Message]) -> dict:
    """Агрегаты по одному чату. Текстов и идентификаторов авторов здесь нет."""
    if not messages:
        return {"messages": 0}
    by_month: Counter[str] = Counter()
    candidates_by_month: Counter[str] = Counter()
    signals: Counter[str] = Counter()
    pii: Counter[str] = Counter()
    for m in messages:
        month = m.date[:7]
        by_month[month] += 1
        pii.update(m.pii_removed)
        if m.is_case_candidate:
            candidates_by_month[month] += 1
            signals["hashtag" if "hashtag" in m.case_signals else "heuristic"] += 1
    thread_sizes = sorted(Counter(m.thread_id for m in messages).values())
    segment_sizes = sorted(Counter(m.segment_id for m in messages).values())
    lengths = sorted(len(m.text) for m in messages)
    n_candidates = sum(candidates_by_month.values())
    return {
        "messages": len(messages),
        "authors": len({m.author for m in messages if m.author}),
        "date_from": messages[0].date[:10],
        "date_to": messages[-1].date[:10],
        "replies_share": round(sum(m.reply_to is not None for m in messages) / len(messages), 3),
        "forwards": sum(m.is_forward for m in messages),
        "text_len_median": statistics.median(lengths),
        "text_len_p90": lengths[int(len(lengths) * 0.9)],
        "threads": len(thread_sizes),
        "threads_with_replies": sum(size > 1 for size in thread_sizes),
        "thread_size_p90": thread_sizes[int(len(thread_sizes) * 0.9)],
        "thread_size_max": thread_sizes[-1],
        "segments": len(segment_sizes),
        "segments_multi_message": sum(size > 1 for size in segment_sizes),
        "segment_size_p99": segment_sizes[int(len(segment_sizes) * 0.99)],
        "segment_size_max": segment_sizes[-1],
        "case_candidates": n_candidates,
        "case_candidates_share": round(n_candidates / len(messages), 4),
        "case_candidates_by_rule": dict(signals),
        "pii_removed": dict(pii),
        "messages_by_month": dict(sorted(by_month.items())),
        "case_candidates_by_month": dict(sorted(candidates_by_month.items())),
    }


def process_export(path: Path, out_dir: Path, conn: sqlite3.Connection, salt: bytes) -> dict:
    messages = list(parse_export(path, salt))
    assign_threads(messages)
    assign_segments(messages)
    for m in messages:
        m.case_signals = case_signals(m.text)
        m.is_case_candidate = is_case_candidate(m.case_signals)
    out_path = out_dir / f"{path.stem}.jsonl"
    with out_path.open("w", encoding="utf-8") as f:
        for m in messages:
            f.write(json.dumps(asdict(m), ensure_ascii=False) + "\n")
    db.replace_chat(conn, "telegram", path.stem, messages)
    stats = chat_stats(messages)
    if not messages:
        log.warning("%s: в экспорте нет сообщений с текстом", path.name)
    else:
        log.info(
            "%s: %d сообщений, %d кандидатов в кейсы -> %s",
            path.name, stats["messages"], stats["case_candidates"], out_path,
        )
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    parser.add_argument("--out", type=Path, default=Path("data/interim/telegram"))
    parser.add_argument("--db", type=Path, default=Path("data/interim/messages.sqlite"))
    parser.add_argument("--stats", type=Path, default=Path("data/processed/telegram_stats.json"))
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    salt = load_salt(args.env_file)
    exports = sorted(args.raw.glob("*.json"))
    if not exports:
        raise SystemExit(f"В {args.raw} нет экспортов *.json")
    args.out.mkdir(parents=True, exist_ok=True)

    conn = db.connect(args.db)
    db.drop_indexes(conn)
    stats = {path.stem: process_export(path, args.out, conn, salt) for path in exports}
    db.create_indexes(conn)
    conn.close()
    log.info("База с индексами: %s", args.db)
    args.stats.write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log.info("Агрегаты записаны в %s", args.stats)


if __name__ == "__main__":
    main()
