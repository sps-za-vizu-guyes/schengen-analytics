"""Общая SQLite-база обезличенных сообщений для всех источников."""

import json
import sqlite3
from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path

from etl.models import Message

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "data" / "schemas"
TABLES_SQL = SCHEMA_DIR / "messages.sql"
INDEXES_SQL = SCHEMA_DIR / "messages_indexes.sql"

_INSERT = """
    INSERT INTO messages (
        source, chat, msg_id, date, author, reply_to, thread_id, segment_id,
        is_forward, has_media, is_case_candidate, case_signals, pii_removed, text
    ) VALUES (
        :source, :chat, :msg_id, :date, :author, :reply_to, :thread_id, :segment_id,
        :is_forward, :has_media, :is_case_candidate, :case_signals, :pii_removed, :text
    )
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(TABLES_SQL.read_text(encoding="utf-8"))
    return conn


def drop_indexes(conn: sqlite3.Connection) -> None:
    """Снимает индексы перед массовой загрузкой: вставка без них быстрее."""
    names = conn.execute(
        "SELECT name FROM sqlite_master"
        " WHERE type = 'index' AND tbl_name = 'messages' AND sql IS NOT NULL"
    ).fetchall()
    for (name,) in names:
        conn.execute(f'DROP INDEX "{name}"')


def create_indexes(conn: sqlite3.Connection) -> None:
    conn.executescript(INDEXES_SQL.read_text(encoding="utf-8"))
    conn.execute("ANALYZE")


def replace_chat(conn: sqlite3.Connection, source: str, chat: str, messages: Iterable[Message]) -> None:
    """Перезаписывает сообщения одного чата одной транзакцией, повторный прогон не плодит дубли."""
    with conn:
        conn.execute("DELETE FROM messages WHERE source = ? AND chat = ?", (source, chat))
        conn.executemany(_INSERT, (_to_params(m) for m in messages))


def _to_params(message: Message) -> dict:
    params = asdict(message)
    params["case_signals"] = json.dumps(message.case_signals, ensure_ascii=False)
    params["pii_removed"] = json.dumps(message.pii_removed, ensure_ascii=False)
    return params
