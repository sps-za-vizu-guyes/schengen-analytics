"""Дешёвый предфильтр перед LLM-роутером: похоже ли сообщение на отчёт о подаче.

Настроен на полноту, а не на точность: его задача отсечь очевидный флуд
и сократить число вызовов модели. Решение «кейс или нет» принимает роутер.
"""

import re

_SIGNALS = {
    # Хештеги, которыми в чатах помечают отчёты
    "hashtag": re.compile(r"#(?:[cс]тат\w*|одобрени\w*|отказ\w*|отзыв\w*)", re.IGNORECASE),
    "outcome": re.compile(
        r"одобр|отказ|выдали|дали\s+(?:визу|мульт|одно|на\s+\d)"
        r"|паспорт\w*\s+(?:готов|забрал|получ)|забрал\w*\s+паспорт"
        r"|получил\w*\s+(?:визу|паспорт)|статус\s+сменил|\bсмс\b",
        re.IGNORECASE,
    ),
    "submit": re.compile(
        r"подач[аиуе]|подавал|подал(?:а|и|ись|ся)?\b|сдал\w*\s+документ"
        r"|запис(?:ь|ались|ался|алась)\s+на",
        re.IGNORECASE,
    ),
    "date": re.compile(
        r"(?<!\d)\d{1,2}[./]\d{1,2}(?:[./]\d{2,4})?(?!\d)"
        r"|\d{1,2}\s+(?:январ|феврал|март|апрел|ма[яй]|июн|июл|август|сентябр|октябр|ноябр|декабр)",
        re.IGNORECASE,
    ),
    "visa_terms": re.compile(
        r"мульт|однократ|двукрат|коридор|\d+\s*(?:дн[яей]|въезд)"
        r"|на\s+(?:год|полгода|\d+\s+(?:месяц|год|лет))",
        re.IGNORECASE,
    ),
}


def case_signals(text: str) -> list[str]:
    """Имена сработавших сигналов в фиксированном порядке."""
    return [name for name, pattern in _SIGNALS.items() if pattern.search(text)]


def is_case_candidate(signals: list[str]) -> bool:
    """Хештег отчёта либо дата вместе с исходом и деталями подачи или визы."""
    if "hashtag" in signals:
        return True
    return (
        "date" in signals
        and "outcome" in signals
        and ("submit" in signals or "visa_terms" in signals)
    )
