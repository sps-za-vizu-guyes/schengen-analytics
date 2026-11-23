"""Разбор экспорта Telegram Desktop (result.json) в обезличенные сообщения."""

import json
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

from etl.models import Message
from etl.telegram.pii import pseudonymize, scrub

# Сущности экспорта, которые сами являются ПДн
_ENTITY_PLACEHOLDERS = {
    "mention": "[username]",
    "mention_name": "[имя]",
    "phone": "[телефон]",
    "email": "[email]",
}


def flatten_text(raw: str | list | None) -> tuple[str, Counter[str]]:
    """Склеивает текст из частей экспорта, заменяя сущности с ПДн плейсхолдерами."""
    removed: Counter[str] = Counter()
    if raw is None:
        return "", removed
    if isinstance(raw, str):
        return raw, removed
    parts = []
    for part in raw:
        if isinstance(part, str):
            parts.append(part)
            continue
        kind = part.get("type")
        if kind in _ENTITY_PLACEHOLDERS:
            parts.append(_ENTITY_PLACEHOLDERS[kind])
            removed["username" if kind.startswith("mention") else kind] += 1
        else:
            parts.append(part.get("text", ""))
    return "".join(parts), removed


def parse_export(path: Path, salt: bytes) -> Iterator[Message]:
    """Читает один экспорт. Служебные сообщения и сообщения без текста пропускает."""
    with path.open(encoding="utf-8") as f:
        export = json.load(f)
    chat = path.stem
    for raw in export.get("messages", []):
        if raw.get("type") != "message":
            continue
        text, removed = flatten_text(raw.get("text"))
        text, removed_by_regex = scrub(text.strip())
        if not text:
            continue
        from_id = raw.get("from_id")
        yield Message(
            source="telegram",
            chat=chat,
            msg_id=raw["id"],
            date=raw["date"],
            author=pseudonymize(from_id, salt) if from_id else None,
            reply_to=raw.get("reply_to_message_id"),
            is_forward="forwarded_from" in raw,
            has_media=any(k in raw for k in ("photo", "file", "media_type")),
            text=text,
            pii_removed=dict(removed + removed_by_regex),
        )


def assign_threads(messages: list[Message]) -> None:
    """Проставляет thread_id: id корня reply-цепочки.

    Если ответ ведёт на сообщение вне выгрузки, корнем считается
    самый ранний известный предок.
    """
    by_id = {m.msg_id: m for m in messages}
    roots: dict[int, int] = {}
    for message in messages:
        chain = []
        current = message
        while current.msg_id not in roots:
            chain.append(current.msg_id)
            parent = by_id.get(current.reply_to) if current.reply_to else None
            if parent is None or parent.msg_id in chain:
                roots[current.msg_id] = current.msg_id
                break
            current = parent
        root = roots[current.msg_id]
        for msg_id in chain:
            roots[msg_id] = root
        message.thread_id = root
