"""Общая модель обезличенного сообщения для всех источников."""

from dataclasses import dataclass, field


@dataclass(slots=True)
class Message:
    source: str
    chat: str
    msg_id: int
    date: str
    author: str | None
    reply_to: int | None
    is_forward: bool
    has_media: bool
    text: str
    pii_removed: dict[str, int] = field(default_factory=dict)
    thread_id: int | None = None
    segment_id: int | None = None
    case_signals: list[str] = field(default_factory=list)
    is_case_candidate: bool = False
