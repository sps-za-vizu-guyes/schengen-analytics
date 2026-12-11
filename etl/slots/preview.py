"""Публичное превью канала: страницы по 20 постов и накопитель прочитанного.

t.me/s/<канал> отдаёт страницу с 20 последними постами, а ?before=<номер> — 20 постов старше
этого номера (строго). Тексты лежат в самой разметке, и её хватает: не нужен ни вход в аккаунт,
ни исполнение скриптов. Канал со скрытым текстом так не читается: виджет вместо поста
показывает «Please open Telegram to view this post».

Сырые тексты остаются локальным накопителем в data/raw/slots и в git не попадают.
"""

import json
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

from etl.slots.http import HttpClient

log = logging.getLogger("etl.slots.preview")

PREVIEW = "https://t.me/s/{channel}"
_HIDDEN_NOTICE = "Please open Telegram to view this post"
# Теги без закрывающего тега: они не меняют вложенность, по которой ищутся границы блока
_VOID = frozenset({
    "br", "img", "input", "meta", "link", "hr", "source", "wbr", "area", "base", "col", "embed",
    "param", "track",
})
# Закрытие этих тегов внутри текста — конец абзаца или строки таблицы: в тексте это перенос строки
_BLOCKS = frozenset({"p", "div", "li", "tr", "blockquote", "pre", "table", "tg-spoiler"})


@dataclass(slots=True)
class Post:
    channel: str
    post_id: int
    posted_at: datetime  # UTC
    text: str  # пустая строка — пост без текста, например одно фото


@dataclass(slots=True)
class Page:
    posts: list[Post]  # от старых к новым
    hidden: bool  # тексты постов в превью скрыты


@dataclass(slots=True)
class FetchReport:
    added: int  # новых постов
    updated: int  # известных постов с другим текстом: пост отредактирован
    pages: int
    stop: str  # причина остановки
    hidden: bool = False


class _Widget(HTMLParser):
    """Вынимает из страницы посты: номер, дату и текст без оформления."""

    def __init__(self, channel: str):
        super().__init__(convert_charrefs=True)
        self.channel = channel
        self.posts: list[Post] = []
        self.malformed = 0  # посты без даты: признак того, что разметка виджета изменилась
        self._post_id: int | None = None
        self._date: datetime | None = None
        self._depth = 0  # число открытых тегов; у корня поста равно 1
        self._text_depth: int | None = None  # глубина блока с текстом; None — текст не собирается
        self._lines: list[str] = []
        self._text: str | None = None  # собранный текст; None — блока с текстом в посте нет

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        if tag == "div" and "js-widget_message" in classes and "service_message" not in classes:
            # Корень поста узнаётся по номеру вида «канал/123»: класс-обёртка бывает и у других блоков
            owner, _, number = (attributes.get("data-post") or "").rpartition("/")
            if owner == self.channel and number.isdigit():
                if self._post_id is not None:
                    self._close_post()  # прежний пост не закрылся в разметке: следующий корень его заканчивает
                self._post_id = int(number)
                self._depth = 1
            return
        if self._post_id is None:
            return
        if tag == "div" and "tgme_widget_message_footer" in classes:
            self._finish_text()  # подвал — граница текста, даже если внутри текста не закрылся тег
        if tag == "br":
            if self._text_depth is not None:
                self._lines.append("\n")
            return
        if tag not in _VOID:
            self._depth += 1
        if tag == "time" and attributes.get("datetime"):
            self._date = datetime.fromisoformat(attributes["datetime"])
        if tag == "div" and "tgme_widget_message_text" in classes and self._text_depth is None:
            self._text_depth = self._depth
            self._lines = []

    def handle_endtag(self, tag: str) -> None:
        if self._post_id is None or tag in _VOID:
            return
        self._depth -= 1
        if self._text_depth is not None:
            if self._depth >= self._text_depth and tag in _BLOCKS:
                self._lines.append("\n")
            elif self._depth < self._text_depth:
                self._finish_text()
        if self._depth == 0:
            self._close_post()

    def handle_data(self, data: str) -> None:
        if self._text_depth is not None and self._depth >= self._text_depth:
            self._lines.append(data)

    def _finish_text(self) -> None:
        self._text = "".join(self._lines)
        self._text_depth = None

    def _close_post(self) -> None:
        """Закрывает текущий пост. Вызывается и тогда, когда пост не закрылся в разметке: следующий
        корень или конец страницы тоже его заканчивают, иначе один битый пост утащил бы все следующие."""
        if self._date is None:
            self.malformed += 1
        else:
            self.posts.append(Post(self.channel, self._post_id, self._date, (self._text or "").strip()))
        self._post_id, self._date, self._text_depth, self._text = None, None, None, None

    def close(self) -> None:
        super().close()
        if self._post_id is not None:
            self._close_post()


def parse_page(html: str, channel: str) -> Page:
    """Страница превью -> посты от старых к новым. Ошибка, если разметка изменилась."""
    widget = _Widget(channel)
    widget.feed(html)
    widget.close()
    if widget.malformed:
        raise ValueError(f"разметка превью изменилась: у {widget.malformed} постов нет даты")
    hidden = bool(widget.posts) and not any(post.text for post in widget.posts) and _HIDDEN_NOTICE in html
    return Page(widget.posts, hidden)


def store_path(raw_dir: Path, channel: str) -> Path:
    return raw_dir / f"{channel}.jsonl"


def load_store(path: Path, channel: str) -> dict[int, Post]:
    """Накопитель канала: прочитанные посты по номерам."""
    if not path.exists():
        return {}
    posts = {}
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                item = json.loads(line)
                posts[item["id"]] = Post(channel, item["id"], datetime.fromisoformat(item["date"]), item["text"])
    return posts


def save_store(path: Path, store: dict[int, Post]) -> None:
    """Пишет накопитель целиком, по возрастанию номера: посты приходят страницами и не по порядку,
    поэтому дописывать в конец нельзя, а файл небольшой."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps(
            {"id": post_id, "date": post.posted_at.isoformat(), "text": post.text}, ensure_ascii=False
        )
        for post_id, post in sorted(store.items())
    ]
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8", newline="\n")


def fetch_new(
    client: HttpClient,
    channel: str,
    store: dict[int, Post],
    save: Callable[[], None],
    *,
    since: datetime | None = None,
    max_pages: int = 20,
    known_ids: Iterable[int] = (),
) -> FetchReport:
    """Дописывает в накопитель новые посты канала, начиная с самых свежих.

    Без since читает до страницы, которая дошла до уже известного поста: номера постов растут
    со временем, и всё, что старше, уже прочитано. Обычное обновление занимает одну страницу.
    С since уходит в прошлое до этой даты. Накопитель сохраняется после каждой страницы —
    прерванный прогон не теряет прочитанное.

    known_ids — посты, которые известны по таблице наблюдений, но которых нет в накопителе.
    На свежем клоне накопитель пуст, а таблица с наблюдениями в git есть: без неё первый запуск
    читал бы весь лимит страниц вместо одной.
    """
    newest = max(set(store) | set(known_ids), default=None)
    before, pages, added, updated = None, 0, 0, 0
    while True:
        url = PREVIEW.format(channel=channel) + (f"?before={before}" if before is not None else "")
        page = parse_page(client.get(url), channel)
        pages += 1
        if page.hidden:
            report = FetchReport(added, updated, pages, "тексты постов в превью скрыты", hidden=True)
            break
        added += sum(post.post_id not in store for post in page.posts)
        updated += sum(
            post.post_id in store and store[post.post_id].text != post.text for post in page.posts
        )
        store.update((post.post_id, post) for post in page.posts)
        save()
        if not page.posts:
            report = FetchReport(added, updated, pages, "на странице нет постов")
            break
        oldest_id = min(post.post_id for post in page.posts)
        oldest_date = min(post.posted_at for post in page.posts)
        if since is not None and oldest_date < since:
            report = FetchReport(added, updated, pages, f"дошли до {since.date()}")
            break
        if since is None and newest is not None and oldest_id <= newest:
            report = FetchReport(added, updated, pages, "дошли до уже известных постов")
            break
        if pages >= max_pages:
            report = FetchReport(added, updated, pages, f"лимит страниц за прогон: {max_pages}")
            break
        if before is not None and oldest_id >= before:
            report = FetchReport(added, updated, pages, "номера постов перестали уменьшаться")
            break
        before = oldest_id
    log.info(
        "%s: страниц %d, в накопитель добавлено %d, изменено %d — %s",
        channel, report.pages, added, updated, report.stop,
    )
    return report
