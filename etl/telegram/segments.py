"""Сегменты: серии сообщений одного автора, идущих с короткой паузой.

Автор часто пишет подачу и результат отдельными сообщениями без reply,
и reply-цепочка такой кейс разрывает. Сегмент склеивает его обратно.

Пауза считается по автору, а не по чату: в активном чате тишины в 30 минут
почти не бывает, и общий сегмент растягивается на тысячи сообщений.
"""

from datetime import datetime, timedelta

from etl.models import Message

DEFAULT_GAP = timedelta(minutes=10)


def assign_segments(messages: list[Message], gap: timedelta = DEFAULT_GAP) -> None:
    """Проставляет segment_id: msg_id первого сообщения серии.

    Сообщения должны идти по возрастанию даты. Пауза меряется от предыдущего
    сообщения автора, поэтому длинная серия не обрывается на gap от её начала.
    Сообщение без автора образует отдельный сегмент.
    """
    last_seen: dict[str, tuple[datetime, int]] = {}
    for message in messages:
        sent_at = datetime.fromisoformat(message.date)
        previous = last_seen.get(message.author) if message.author else None
        if previous and sent_at - previous[0] <= gap:
            message.segment_id = previous[1]
        else:
            message.segment_id = message.msg_id
        if message.author:
            last_seen[message.author] = (sent_at, message.segment_id)
