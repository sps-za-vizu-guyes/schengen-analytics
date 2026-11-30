"""Скачивание оригиналов: запрос как из Chrome, паузы и повторы, распознавание формата.

Проект не может рисковать банами, поэтому запросы редкие, по одному соединению
и с заголовками браузера.
"""

import http.client
import io
import logging
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

log = logging.getLogger("kb.fetch")

# Стабильный Chrome под Windows. В User-Agent браузера младшие версии всегда 0.0.0,
# поэтому при выходе нового мажора (раз в четыре недели) меняем только CHROME_VERSION.
CHROME_VERSION = 158
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
        f"Chrome/{CHROME_VERSION}.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,image/apng,*/*;q=0.8"
    ),
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate",
}

# Повторяем только там, где повтор может помочь: сбой или перегрузка на стороне сайта.
# 403 и 404 не повторяем: это ответ сайту, а не сбой.
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
# Сколько ждать перед повтором, сайт говорит в Retry-After. Дольше пяти минут он не просит
# подождать вежливо — это отказ, и повторять нечего
_MAX_RETRY_AFTER = 300
_PDF_SIGNATURE = b"%PDF-"


class FetchError(Exception):
    """Документ не получен; текст исключения — причина для журнала и сводки."""


@dataclass(slots=True)
class Fetcher:
    delay: float = 3.0
    timeout: float = 30.0
    retries: int = 2
    max_bytes: int = 20 * 1024 * 1024
    # Заменяются в тестах, чтобы не ждать и не ходить в сеть
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    now: Callable[[], float] = time.time
    opener: Callable[..., object] = urllib.request.urlopen
    _last: float | None = None

    def get(self, url: str) -> tuple[bytes, str]:
        """Возвращает тело документа и Content-Type. Между запросами держит паузу не меньше delay."""
        reason, after = "", None
        for attempt in range(self.retries + 1):
            self._pace()
            try:
                return self._request(url)
            except FetchError:
                raise
            except urllib.error.HTTPError as e:
                reason = f"HTTP {e.code}"
                if e.code not in _RETRY_STATUS:
                    raise FetchError(reason) from e
                after = _retry_after(e.headers, self.now())
                if after is not None and after > _MAX_RETRY_AFTER:
                    raise FetchError(
                        f"{reason}: сайт просит подождать {after:.0f} с, это дольше {_MAX_RETRY_AFTER} с"
                    ) from e
            except (urllib.error.URLError, TimeoutError, http.client.HTTPException) as e:
                reason = f"сетевая ошибка: {getattr(e, 'reason', None) or e}"
            if attempt < self.retries:
                # Наша пауза — нижняя граница; больше сайт ждёт сам, если сказал в Retry-After
                pause = max(self.delay * (attempt + 1), after or 0)
                log.warning("%s: %s, повтор через %.0f с", url, reason, pause)
                self.sleep(pause)
        raise FetchError(reason)

    def _request(self, url: str) -> tuple[bytes, str]:
        request = urllib.request.Request(url, headers=HEADERS)
        with self.opener(request, timeout=self.timeout) as response:
            data = response.read(self.max_bytes + 1)
            if len(data) > self.max_bytes:
                raise FetchError(f"документ больше {self.max_bytes / 1024 / 1024:g} МБ")
            encoding = response.headers.get("Content-Encoding", "").strip().lower()
            return _decode(data, encoding, self.max_bytes), response.headers.get("Content-Type", "")

    def _pace(self) -> None:
        if self._last is not None:
            rest = self.delay - (self.clock() - self._last)
            if rest > 0:
                self.sleep(rest)
        self._last = self.clock()


def _retry_after(headers, now: float) -> float | None:
    """Сколько секунд ждать до повтора: в Retry-After число секунд или дата. None — сайт не сказал."""
    if headers is None:
        return None
    value = headers.get("Retry-After", "").strip()
    if value.isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value) if value else None
    except (TypeError, ValueError):
        return None
    if when is None:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (when - datetime.fromtimestamp(now, timezone.utc)).total_seconds())


def _decode(data: bytes, content_encoding: str, max_bytes: int) -> bytes:
    """Раскодирует gzip и deflate: браузерный Accept-Encoding обязывает уметь их читать.

    Лимит действует и на результат: сжатый ответ проходит проверку размера до распаковки,
    и без второй проверки 50 КБ gzip разворачиваются в гигабайты.
    """
    try:
        if content_encoding == "gzip":
            return _inflate(data, 16 + zlib.MAX_WBITS, max_bytes)
        if content_encoding == "deflate":
            try:
                return _inflate(data, zlib.MAX_WBITS, max_bytes)
            except zlib.error:
                # Редкие серверы шлют deflate без заголовка zlib
                return _inflate(data, -zlib.MAX_WBITS, max_bytes)
    except (OSError, zlib.error) as e:
        raise FetchError(f"ответ не раскодировался ({content_encoding})") from e
    return data


def _inflate(data: bytes, wbits: int, limit: int) -> bytes:
    """Раскодирует поток zlib (wbits задаёт обёртку), останавливаясь на limit байтов."""
    out = bytearray()
    while data:
        engine = zlib.decompressobj(wbits)
        chunk = data
        while chunk:
            out += engine.decompress(chunk, limit + 1 - len(out))
            if len(out) > limit:
                raise FetchError(f"документ после распаковки больше {limit / 1024 / 1024:g} МБ")
            chunk = engine.unconsumed_tail
        if not engine.eof:
            raise FetchError("ответ оборван: сжатый поток не дошёл до конца")
        data = engine.unused_data  # ответ может состоять из нескольких потоков подряд
    return bytes(out)


def detect_format(data: bytes, content_type: str = "") -> str:
    """pdf, docx, json или html. Формат проверяем по содержимому, а не по типу ответа."""
    if data.startswith(_PDF_SIGNATURE):
        return "pdf"
    if data[:2] == b"PK" and _is_word(data):
        return "docx"
    head = data[:2048].lower()
    if b"<html" in head or b"<!doctype html" in head or "html" in content_type.lower():
        return "html"
    if data.lstrip()[:1] in (b"{", b"[") or "json" in content_type.lower():
        return "json"
    raise FetchError("получено не PDF, не DOCX, не JSON и не HTML: сайт, похоже, закрыл доступ")


def _is_word(data: bytes) -> bool:
    """DOCX — это zip-архив; Word от таблиц Excel отличает запись word/document.xml."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return "word/document.xml" in archive.namelist()
    except (zipfile.BadZipFile, OSError, EOFError):
        return False


def read_inbox(path: Path) -> bytes | None:
    """Страница, снятая в браузере для источника, который закрыт для скриптов. None — её ещё не сняли."""
    return path.read_bytes() if path.exists() else None
