"""Запрос как из Chrome: редкие, по одному соединению, с повторами только там, где повтор помогает.

Проект не может рисковать банами, поэтому в превью Telegram ходим с заголовками браузера,
с паузой между запросами и только по команде.
"""

import http.client
import logging
import time
import urllib.error
import urllib.request
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

log = logging.getLogger("etl.slots.http")

# Стабильный Chrome под Windows. В User-Agent браузера младшие версии всегда 0.0.0,
# поэтому при выходе нового мажора (раз в четыре недели) меняем только CHROME_VERSION.
CHROME_VERSION = 158
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
        f"Chrome/{CHROME_VERSION}.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip",
}

# Повторяем только там, где повтор может помочь: сбой или перегрузка на стороне сайта.
# 403 и 404 не повторяем: это ответ сайту, а не сбой.
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
# Сколько ждать перед повтором, сайт говорит в Retry-After. Дольше пяти минут он не просит
# подождать вежливо — это отказ, и повторять нечего
_MAX_RETRY_AFTER = 300


class HttpError(Exception):
    """Страница не получена; текст исключения — причина для журнала."""


@dataclass(slots=True)
class HttpClient:
    delay: float = 3.0
    timeout: float = 30.0
    retries: int = 2
    max_bytes: int = 5 * 1024 * 1024
    # Заменяются в тестах, чтобы не ждать и не ходить в сеть
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    now: Callable[[], float] = time.time
    opener: Callable[..., object] = urllib.request.urlopen
    _last: float | None = None

    def get(self, url: str) -> str:
        """Возвращает текст страницы. Между запросами держит паузу не меньше delay."""
        reason, after = "", None
        for attempt in range(self.retries + 1):
            self._pace()
            try:
                return self._request(url)
            except HttpError:
                raise
            except urllib.error.HTTPError as e:
                reason = f"HTTP {e.code}"
                if e.code not in _RETRY_STATUS:
                    raise HttpError(reason) from e
                after = _retry_after(e.headers, self.now())
                if after is not None and after > _MAX_RETRY_AFTER:
                    raise HttpError(
                        f"{reason}: сайт просит подождать {after:.0f} с, это дольше {_MAX_RETRY_AFTER} с"
                    ) from e
            except (urllib.error.URLError, TimeoutError, http.client.HTTPException) as e:
                reason = f"сетевая ошибка: {getattr(e, 'reason', None) or e}"
            if attempt < self.retries:
                # Наша пауза — нижняя граница; больше сайт ждёт сам, если сказал в Retry-After
                pause = max(self.delay * (attempt + 1), after or 0)
                log.warning("%s: %s, повтор через %.0f с", url, reason, pause)
                self.sleep(pause)
        raise HttpError(reason)

    def _request(self, url: str) -> str:
        request = urllib.request.Request(url, headers=HEADERS)
        with self.opener(request, timeout=self.timeout) as response:
            data = response.read(self.max_bytes + 1)
            if len(data) > self.max_bytes:
                raise HttpError(f"страница больше {self.max_bytes / 1024 / 1024:g} МБ")
            if response.headers.get("Content-Encoding", "").strip().lower() == "gzip":
                data = _inflate(data, self.max_bytes)
            return data.decode("utf-8")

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


def _inflate(data: bytes, limit: int) -> bytes:
    """Раскодирует gzip, останавливаясь на limit байтов: сжатый ответ проходит проверку размера
    до распаковки, и без второй проверки десятки килобайт разворачиваются в гигабайты."""
    engine = zlib.decompressobj(16 + zlib.MAX_WBITS)
    out = bytearray()
    chunk = data
    while chunk:
        out += engine.decompress(chunk, limit + 1 - len(out))
        if len(out) > limit:
            raise HttpError(f"страница после распаковки больше {limit / 1024 / 1024:g} МБ")
        chunk = engine.unconsumed_tail
    return bytes(out)
