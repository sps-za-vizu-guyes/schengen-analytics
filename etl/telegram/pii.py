"""Обезличивание по 152-ФЗ: псевдоним автора и вырезание ПДн из текста.

ФИО в свободном тексте регулярками не ловятся, это известное ограничение.
"""

import hashlib
import hmac
import re
from collections import Counter

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# @username и ссылка на профиль или канал без номера поста
USERNAME = re.compile(
    r"(?<![\w/@.])@[A-Za-z][A-Za-z0-9_]{3,31}"
    r"|(?:https?://)?t\.me/(?!joinchat\b|c/|\+)[A-Za-z][A-Za-z0-9_]{3,31}(?![\w/])"
)
PHONE = re.compile(
    r"(?<![\d+])(?:\+\d[\d\s\-()]{8,16}\d|8[\s\-(]*\d{3}[\s\-)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2})(?!\d)"
)
_DATE = r"\d{1,2}[./]\d{1,2}[./]\d{2,4}"
# Дату вырезаем только рядом со словами о рождении, даты подачи и решения остаются
BIRTH_DATE = re.compile(
    rf"(?:дата рождения|родил(?:ся|ась)|д\.\s?р\.|г\.\s?р\.)\D{{0,15}}{_DATE}"
    rf"|{_DATE}\s*(?:г\.\s?р\.|года рождения)",
    re.IGNORECASE,
)
# Загранпаспорт (2 + 7 цифр) и внутренний паспорт (4 + 6 цифр)
PASSPORT = re.compile(r"(?<!\d)(?:\d{2}\s?\d{7}|\d{4}\s?\d{6})(?!\d)")

# Порядок важен: телефон раньше паспорта, иначе паспорт съест часть номера
_RULES = (
    ("email", EMAIL, "[email]"),
    ("username", USERNAME, "[username]"),
    ("phone", PHONE, "[телефон]"),
    ("birth_date", BIRTH_DATE, "[дата рождения]"),
    ("passport", PASSPORT, "[номер документа]"),
)


def pseudonymize(from_id: str, salt: bytes) -> str:
    """Стабильный псевдоним автора: HMAC-SHA256 от from_id, первые 16 hex-символов."""
    return hmac.new(salt, from_id.encode(), hashlib.sha256).hexdigest()[:16]


def scrub(text: str) -> tuple[str, Counter[str]]:
    """Заменяет ПДн плейсхолдерами. Возвращает текст и число замен по типам."""
    removed: Counter[str] = Counter()
    for kind, pattern, placeholder in _RULES:
        text, n = pattern.subn(placeholder, text)
        if n:
            removed[kind] += n
    return text, removed
