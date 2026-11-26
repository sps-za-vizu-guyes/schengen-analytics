"""Загрузка страниц форума Винского через Playwright.

Форум forum.awd.ru с ноября 2026 отдаёт простым HTTP-клиентам (requests, curl)
HTTP 418 и JS-проверку, которая ставит cookie BPC и редиректит на ту же страницу
с ?attempt=1.  Playwright запускает реальный браузер — JS выполняется, cookie ставится,
редирект проходит, и мы получаем итоговый HTML с контентом.

Использование:
    # Одна страница — результат на stdout:
    python -m etl.forum.fetch "https://forum.awd.ru/viewforum.php?f=826"

    # Сохранить в файл:
    python -m etl.forum.fetch "https://forum.awd.ru/viewforum.php?f=826" -o page.html

    # Как библиотека:
    from etl.forum.fetch import fetch_page
    html = fetch_page("https://forum.awd.ru/viewforum.php?f=826")
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright, TimeoutError as PwTimeout


_ALLOWED_HOST = "forum.awd.ru"

_DEFAULT_TIMEOUT_MS = 30_000
_NAV_WAIT: str = "domcontentloaded"


def fetch_page(
    url: str,
    *,
    timeout_ms: int = _DEFAULT_TIMEOUT_MS,
    headless: bool = True,
) -> str:
    """Загружает *url* через headless Chromium и возвращает итоговый HTML.

    Браузер выполняет JS-проверку форума (cookie BPC + redirect) автоматически.
    После загрузки ждёт ``domcontentloaded`` и дополнительно 1 с на случай
    клиентских скриптов.

    Raises:
        ValueError: если хост не forum.awd.ru.
        RuntimeError: если страница вернула не-200 после прохождения проверки.
    """
    from urllib.parse import urlparse

    parsed = urlparse(url)
    if parsed.hostname != _ALLOWED_HOST:
        raise ValueError(f"Скрипт работает только с {_ALLOWED_HOST}, получен {parsed.hostname}")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=headless)
        ctx = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="ru-RU",
        )
        page = ctx.new_page()

        try:
            resp = page.goto(url, timeout=timeout_ms, wait_until=_NAV_WAIT)
        except PwTimeout as exc:
            browser.close()
            raise RuntimeError(f"Таймаут при загрузке {url}") from exc

        # Ждём возможный JS-редирект (BPC cookie → attempt=1)
        try:
            page.wait_for_load_state("networkidle", timeout=10_000)
        except PwTimeout:
            pass  # если networkidle не наступил — контент всё равно может быть готов

        # Небольшая пауза для финальных клиентских скриптов
        time.sleep(1)

        final_url = page.url
        html = page.content()
        browser.close()

    # Проверяем, что мы не застряли на странице проверки
    if "418" in (resp.status_text if resp else "") or len(html) < 500:
        raise RuntimeError(
            f"Похоже, JS-проверка не прошла. Финальный URL: {final_url}, "
            f"длина HTML: {len(html)}"
        )

    return html


def main() -> None:
    parser = argparse.ArgumentParser(description="Загрузка страницы форума Винского")
    parser.add_argument("url", help="URL страницы forum.awd.ru")
    parser.add_argument("-o", "--output", type=Path, help="Файл для сохранения HTML")
    parser.add_argument(
        "--no-headless",
        action="store_true",
        help="Показать окно браузера (для отладки)",
    )
    args = parser.parse_args()

    html = fetch_page(args.url, headless=not args.no_headless)

    if args.output:
        args.output.write_text(html, encoding="utf-8")
        print(f"Сохранено: {args.output} ({len(html)} байт)", file=sys.stderr)
    else:
        sys.stdout.write(html)


if __name__ == "__main__":
    main()
