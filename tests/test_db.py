import json

from etl import db
from etl.models import Message


def _msg(msg_id, chat="chat", **overrides):
    fields = dict(
        source="telegram", chat=chat, msg_id=msg_id, date=f"2025-06-{msg_id:02d}T10:00:00",
        author="a1", reply_to=None, is_forward=False, has_media=False, text=f"текст {msg_id}",
        pii_removed={"phone": 1}, thread_id=msg_id, segment_id=msg_id,
        case_signals=["date", "outcome"], is_case_candidate=msg_id % 2 == 0,
    )
    return Message(**(fields | overrides))


def _index_names(conn):
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL"
    ).fetchall()
    return {name for (name,) in rows}


def test_replace_chat_roundtrip(tmp_path):
    conn = db.connect(tmp_path / "nested" / "messages.sqlite")
    db.replace_chat(conn, "telegram", "chat", [_msg(1), _msg(2, reply_to=1, thread_id=1)])

    row = conn.execute(
        "SELECT thread_id, reply_to, is_case_candidate, case_signals, pii_removed, text"
        " FROM messages WHERE msg_id = 2"
    ).fetchone()

    assert row[:3] == (1, 1, 1)
    assert json.loads(row[3]) == ["date", "outcome"]
    assert json.loads(row[4]) == {"phone": 1}
    assert row[5] == "текст 2"


def test_replace_chat_is_idempotent_and_scoped(tmp_path):
    conn = db.connect(tmp_path / "messages.sqlite")
    db.replace_chat(conn, "telegram", "chat", [_msg(1), _msg(2), _msg(3)])
    db.replace_chat(conn, "telegram", "other", [_msg(1, chat="other")])

    db.replace_chat(conn, "telegram", "chat", [_msg(1), _msg(2)])

    counts = dict(conn.execute("SELECT chat, count(*) FROM messages GROUP BY chat"))
    assert counts == {"chat": 2, "other": 1}


def test_indexes_can_be_dropped_and_rebuilt(tmp_path):
    conn = db.connect(tmp_path / "messages.sqlite")
    db.create_indexes(conn)
    created = _index_names(conn)
    assert "idx_messages_thread" in created and "idx_messages_candidates" in created

    db.drop_indexes(conn)
    assert _index_names(conn) == set()

    db.create_indexes(conn)
    assert _index_names(conn) == created


def test_candidate_query_uses_partial_index(tmp_path):
    conn = db.connect(tmp_path / "messages.sqlite")
    db.replace_chat(conn, "telegram", "chat", [_msg(i) for i in range(1, 29)])
    db.create_indexes(conn)

    plan = conn.execute(
        "EXPLAIN QUERY PLAN SELECT msg_id FROM messages"
        " WHERE source = 'telegram' AND chat = 'chat' AND is_case_candidate = 1"
    ).fetchall()

    assert "idx_messages_candidates" in plan[0][-1]
