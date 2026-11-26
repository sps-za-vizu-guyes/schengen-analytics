"""HTTP-клиент для forum.awd.ru с кэшем HTML и паузой между запросами.

Каждая страница скачивается один раз и лежит в data/raw/forum/html/.
Повторный запуск берёт страницы из кэша и не ходит в сеть.
"""

from __future__ import annotations

import hashlib
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

import requests

log = logging.getLogger(__name__)

BASE_URL = "https://forum.awd.ru/"
USER_AGENT = "schengen-analytics/0.1 (ITMO student research project)"


class ForumClient:
    def __init__(self, cache_dir: Path, delay: float = 3.0, max_retries: int = 4):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.delay = delay
        self.max_retries = max_retries
        self.session = requests.Session()
        self.session.headers.update(
            {"User-Agent": USER_AGENT, "Accept-Language": "ru-RU,ru;q=0.9"}
        )
        self._last_request = 0.0
        self.network_requests = 0

    def cache_path(self, script: str, params: dict) -> Path:
        key = f"{script}?{urlencode(sorted(params.items()))}"
        digest = hashlib.sha1(key.encode()).hexdigest()[:16]
        return self.cache_dir / f"{script.removesuffix('.php')}_{digest}.html"

    def get(self, script: str, params: dict, refresh: bool = False) -> tuple[str, datetime]:
        """Возвращает HTML страницы и время скачивания (UTC)."""
        path = self.cache_path(script, params)
        if path.exists() and not refresh:
            fetched_at = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
            return path.read_text(encoding="utf-8"), fetched_at

        html = self._download(script, params)
        path.write_text(html, encoding="utf-8")
        return html, datetime.now(timezone.utc)

    def _download(self, script: str, params: dict) -> str:
        url = BASE_URL + script
        for attempt in range(1, self.max_retries + 1):
            wait = self.delay - (time.monotonic() - self._last_request)
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.monotonic()
            self.network_requests += 1
            try:
                resp = self.session.get(url, params=params, timeout=30)
            except requests.RequestException as exc:
                log.warning("%s %s: %s (попытка %d)", script, params, exc, attempt)
            else:
                if resp.status_code == 200:
                    return resp.text
                if resp.status_code not in (429, 500, 502, 503, 504):
                    resp.raise_for_status()
                log.warning("%s %s: HTTP %d (попытка %d)", script, params, resp.status_code, attempt)
            time.sleep(self.delay * 2**attempt)
        raise RuntimeError(f"не удалось скачать {url} {params}")
