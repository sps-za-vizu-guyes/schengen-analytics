import json
from dataclasses import asdict
from datetime import timedelta

import pytest

from etl.telegram.candidates import case_signals, is_case_candidate
from etl.models import Message
from etl.telegram.parse import assign_threads, flatten_text, parse_export
from etl.telegram.pii import pseudonymize, scrub
from etl.telegram.segments import assign_segments

SALT = b"test-salt"


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("пишите на ivan.petrov@mail.ru", "email"),
        ("мой ник @ivan_petrov", "username"),
        ("профиль https://t.me/ivan_petrov", "username"),
        ("звоните +7 (916) 123-45-67", "phone"),
        ("звоните 8 916 123 45 67", "phone"),
        ("дата рождения: 01.02.1990", "birth_date"),
        ("паспорт 75 1234567", "passport"),
        ("паспорт 4510 123456", "passport"),
    ],
)
def test_scrub_removes_pii(text, kind):
    cleaned, removed = scrub(text)
    assert removed[kind] == 1
    assert not any(ch.isdigit() for ch in cleaned)
    assert "ivan" not in cleaned


@pytest.mark.parametrize(
    "text",
    [
        "Подача 04.06, статус сменился 01.07.2025",
        "остаток 500 000 руб, 30 дней, 2 въезда",
        "пост https://t.me/vfsradar/1234",
        "#статистика@spain_visa_chat",
    ],
)
def test_scrub_keeps_case_details(text):
    cleaned, removed = scrub(text)
    assert cleaned == text
    assert not removed


def test_pseudonym_is_stable_and_depends_on_salt():
    assert pseudonymize("user1", SALT) == pseudonymize("user1", SALT)
    assert pseudonymize("user1", SALT) != pseudonymize("user2", SALT)
    assert pseudonymize("user1", SALT) != pseudonymize("user1", b"other")
    assert "user1" not in pseudonymize("user1", SALT)


def test_flatten_text_replaces_pii_entities():
    raw = [
        "спасибо, ",
        {"type": "mention_name", "text": "Иван Петров", "user_id": 1},
        " и ",
        {"type": "mention", "text": "@ivan"},
        {"type": "bold", "text": " одобрили"},
    ]
    text, removed = flatten_text(raw)
    assert text == "спасибо, [имя] и [username] одобрили"
    assert removed["username"] == 2


def test_parse_export_drops_identity_and_empty_messages(tmp_path):
    export = {
        "name": "чат",
        "messages": [
            {"id": 1, "type": "service", "date": "2025-01-01T10:00:00", "text": "", "action": "join"},
            {"id": 2, "type": "message", "date": "2025-01-01T10:01:00", "from": "Иван Петров",
             "from_id": "user42", "text": "Подача 04.06, одобрили 01.07"},
            {"id": 3, "type": "message", "date": "2025-01-01T10:02:00", "from": "Иван Петров",
             "from_id": "user42", "text": "", "photo": "(File not included.)"},
            {"id": 4, "type": "message", "date": "2025-01-01T10:03:00", "from": "Канал",
             "from_id": "channel7", "text": "реклама", "forwarded_from": "Канал",
             "reply_to_message_id": 2},
        ],
    }
    path = tmp_path / "some_chat.json"
    path.write_text(json.dumps(export, ensure_ascii=False), encoding="utf-8")

    messages = list(parse_export(path, SALT))

    assert [m.msg_id for m in messages] == [2, 4]
    assert messages[0].chat == "some_chat"
    assert messages[0].author == pseudonymize("user42", SALT)
    assert messages[1].is_forward and messages[1].reply_to == 2
    dumped = json.dumps([asdict(m) for m in messages], ensure_ascii=False)
    assert "Иван" not in dumped and "user42" not in dumped


def _msg(msg_id, reply_to=None):
    return Message(source="telegram", chat="c", msg_id=msg_id, date="2025-01-01T00:00:00", author=None,
                   reply_to=reply_to, is_forward=False, has_media=False, text="t")


def test_assign_threads_follows_reply_chain():
    messages = [_msg(1), _msg(2, reply_to=1), _msg(3, reply_to=2), _msg(4), _msg(5, reply_to=999)]
    assign_threads(messages)
    assert [m.thread_id for m in messages] == [1, 1, 1, 4, 5]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("#статистика\nПодача 04.06, статус сменился 01.07. Однократная, 15 дней", True),
        ("Подавались 18.02 в Москве, вчера забрали паспорта, дали на 30 дней", True),
        ("Подскажите, какие документы нужны для подачи?", False),
        ("Шенген дают в 99% при правильных документах, визы одобряют", False),
    ],
)
def test_case_candidate(text, expected):
    assert is_case_candidate(case_signals(text)) is expected


def _timed(msg_id, author, time):
    return Message(source="telegram", chat="c", msg_id=msg_id, date=f"2025-06-04T{time}",
                   author=author, reply_to=None, is_forward=False, has_media=False, text="t")


def test_assign_segments_groups_author_bursts():
    messages = [
        _timed(1, "a", "10:00:00"),
        _timed(2, "b", "10:01:00"),  # чужое сообщение серию не рвёт
        _timed(3, "a", "10:08:00"),
        _timed(4, "a", "10:17:00"),  # 9 минут от предыдущего, хотя 17 от начала серии
        _timed(5, "a", "10:28:00"),  # пауза 11 минут: новая серия
        _timed(6, None, "10:28:30"),
        _timed(7, None, "10:28:40"),
    ]
    assign_segments(messages, gap=timedelta(minutes=10))
    assert [m.segment_id for m in messages] == [1, 2, 1, 1, 5, 6, 7]
