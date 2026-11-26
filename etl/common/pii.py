"""Обезличивание по 152-ФЗ: псевдоним автора и вырезание ПДн из текста.

Используется и для форума, и для телеграм-экспортов.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re

from dotenv import load_dotenv

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<!\d)(?:\+7|8)[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}(?!\d)")
# Внутренний паспорт: 4512 345678; загранпаспорт: 75 1234567.
_PASSPORT = re.compile(r"(?<!\d)(?:\d{2}\s?\d{2}\s?\d{6}|\d{2}\s?\d{7})(?!\d)")
_BIRTH_DATE = re.compile(
    r"(?i)(д\.?\s?р\.?|дата рождения|родил(?:ся|ась)|г\.?\s?р\.?)\s*[:\-]?\s*\d{1,2}[./]\d{1,2}[./]\d{2,4}"
)
_MENTION = re.compile(r"(?<![\w.])@[A-Za-z]\w{3,}")


def scrub_text(text: str) -> str:
    """Заменяет email, телефоны, номера паспортов, даты рождения и @-упоминания на метки."""
    text = _EMAIL.sub("[EMAIL]", text)
    text = _BIRTH_DATE.sub(lambda m: f"{m.group(1)} [BIRTH_DATE]", text)
    text = _PHONE.sub("[PHONE]", text)
    text = _PASSPORT.sub("[PASSPORT]", text)
    text = _MENTION.sub("[USER]", text)
    return text


class Pseudonymizer:
    """HMAC-SHA256 от идентификатора автора с солью из .env (PII_SALT)."""

    def __init__(self, salt: str | None = None):
        if salt is None:
            load_dotenv()
            salt = os.environ.get("PII_SALT")
        if not salt:
            raise RuntimeError("PII_SALT не задан: добавьте его в .env (см. .env.example)")
        self._key = salt.encode()

    def __call__(self, source: str, author_id: str) -> str:
        msg = f"{source}:{author_id}".encode()
        return hmac.new(self._key, msg, hashlib.sha256).hexdigest()[:16]
