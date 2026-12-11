"""Разбор HTML-страниц forum.awd.ru (phpBB 3): главная, списки тем раздела и страницы тем."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup, Tag

MSK = timezone(timedelta(hours=3))

_MONTHS = {
    "янв": 1, "фев": 2, "мар": 3, "апр": 4, "май": 5, "мая": 5, "июн": 6,
    "июл": 7, "авг": 8, "сен": 9, "окт": 10, "ноя": 11, "дек": 12,
}
_ABS_DATE = re.compile(r"(\d{1,2}) (\w{3})\w* (\d{4}), (\d{1,2}):(\d{2})")
_REL_DATE = re.compile(r"(Сегодня|Вчера), (\d{1,2}):(\d{2})")
_MINUTES_AGO = re.compile(r"(?:(\d+) минут\w*|менее минуты) назад")
_PAGES = re.compile(r"Страница (\d+) из (\d+)")
_N_TOPICS = re.compile(r"Тем: (\d+)")


def parse_forum_date(text: str, fetched_at: datetime) -> datetime | None:
    """«13 май 2021, 12:29», «Сегодня, 06:31», «Вчера, 22:10», «5 минут назад» -> datetime (МСК)."""
    if m := _ABS_DATE.search(text):
        day, mon, year, hh, mm = m.groups()
        month = _MONTHS.get(mon.lower())
        if month is None:
            return None
        return datetime(int(year), month, int(day), int(hh), int(mm), tzinfo=MSK)
    if m := _REL_DATE.search(text):
        word, hh, mm = m.groups()
        day = fetched_at.astimezone(MSK).date()
        if word == "Вчера":
            day -= timedelta(days=1)
        return datetime(day.year, day.month, day.day, int(hh), int(mm), tzinfo=MSK)
    if m := _MINUTES_AGO.search(text):
        moment = fetched_at.astimezone(MSK) - timedelta(minutes=int(m.group(1) or 0))
        return moment.replace(second=0, microsecond=0)
    return None


def _query_int(href: str, name: str) -> int | None:
    m = re.search(rf"[?&;]{name}=(\d+)", href)
    return int(m.group(1)) if m else None


def _leading_int(tag: Tag | None) -> int | None:
    if tag is None:
        return None
    m = re.match(r"\s*(\d+)", tag.get_text(" ", strip=True))
    return int(m.group(1)) if m else None


@dataclass
class Subforum:
    forum_id: int
    title: str


@dataclass
class ForumRow:
    """Строка главной страницы: форум страны или темы и его подфорумы."""

    category: str  # «ЕВРОПА форум», «АЗИЯ форум» и т. д.
    forum_id: int
    title: str
    topics: int | None  # счётчики форума вместе с подфорумами
    posts: int | None
    subforums: list[Subforum]


def parse_index(html: str) -> list[ForumRow]:
    soup = BeautifulSoup(html, "lxml")
    rows = []
    for block in soup.select("div.forabg"):
        header = block.select_one("li.header dt")
        category = header.get_text(" ", strip=True) if header else ""
        for row in block.select("ul.topiclist.forums > li.row"):
            link = row.select_one("a.forumtitle")
            forum_id = _query_int(link["href"], "f") if link else None
            if forum_id is None:
                continue
            subforums = [
                Subforum(_query_int(a["href"], "f"), a.get_text(strip=True))
                for a in row.select("dt a[href*='viewforum.php']")
                if a is not link
            ]
            rows.append(
                ForumRow(
                    category=category,
                    forum_id=forum_id,
                    title=link.get_text(strip=True),
                    topics=_leading_int(row.select_one("dd.topics")),
                    posts=_leading_int(row.select_one("dd.posts")),
                    subforums=subforums,
                )
            )
    return rows


@dataclass
class TopicRow:
    topic_id: int
    title: str
    replies: int | None
    views: int | None
    is_sticky: bool
    created_at: datetime | None
    last_post_at: datetime | None


@dataclass
class ForumPage:
    page: int
    n_pages: int
    n_topics: int | None  # «Тем: N» в шапке раздела
    topics: list[TopicRow]


def _page_info(soup: BeautifulSoup) -> tuple[int, int]:
    for block in soup.select(".pagination"):
        if m := _PAGES.search(block.get_text(" ", strip=True)):
            return int(m.group(1)), int(m.group(2))
    return 1, 1


def parse_forum_page(html: str, fetched_at: datetime) -> ForumPage:
    soup = BeautifulSoup(html, "lxml")
    topics = []
    for row in soup.select("ul.topiclist li.row"):
        link = row.select_one("a.topictitle")
        if link is None:
            continue
        topic_id = _query_int(link["href"], "t")
        if topic_id is None:
            # У части закреплённых тем ссылка в заголовке рекламная;
            # номер темы тогда берётся из мини-пагинации или ссылки на последнее сообщение.
            for other in row.select("a[href*='viewtopic.php']"):
                topic_id = _query_int(other["href"], "t")
                if topic_id is not None:
                    break
        if topic_id is None:
            continue
        # Дата создания стоит после ника автора темы в левом блоке.
        created = None
        for box in row.select("dt span.left-box"):
            created = created or parse_forum_date(box.get_text(" ", strip=True), fetched_at)
        last = row.select_one("dd.lastpost")
        classes = row.get("class", [])
        topics.append(
            TopicRow(
                topic_id=topic_id,
                title=link.get_text(strip=True),
                replies=_leading_int(row.select_one("dd.posts")),
                views=_leading_int(row.select_one("dd.views")),
                is_sticky="sticky" in classes or "announce" in classes,
                created_at=created,
                last_post_at=parse_forum_date(last.get_text(" ", strip=True), fetched_at) if last else None,
            )
        )
    page, n_pages = _page_info(soup)
    m = _N_TOPICS.search(soup.get_text(" ", strip=True))
    return ForumPage(page=page, n_pages=n_pages, n_topics=int(m.group(1)) if m else None, topics=topics)


@dataclass
class Post:
    post_id: int
    author_id: int | None  # номер профиля на форуме; в базу идёт только псевдоним
    posted_at: datetime | None
    text: str  # без цитат
    reply_to: int | None  # сообщение, процитированное первым
    has_media: bool


@dataclass
class TopicPage:
    page: int
    n_pages: int
    posts: list[Post]


def _plain_text(content: Tag) -> str:
    for br in content.find_all("br"):
        br.replace_with("\n")
    text = re.sub(r"[ \t\xa0]+", " ", content.get_text(""))
    text = re.sub(r" *\n *", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def parse_topic_page(html: str, fetched_at: datetime) -> TopicPage:
    """Сообщения одной страницы темы.

    Первое сообщение темы форум повторяет вверху каждой страницы, поэтому
    при сборке темы сообщения нужно собирать по post_id.
    """
    soup = BeautifulSoup(html, "lxml")
    posts = []
    for div in soup.select("div.post[id^=p]"):
        content = div.select_one("div.content")
        if content is None:
            continue
        author = div.select_one("p.author")
        profile = author.select_one("a[href*='memberlist.php']") if author else None
        has_media = div.select_one("dl.attachbox, div.inline-attachment, div.content img:not(.smilies)") is not None
        # Цитаты в текст не идут: это копии чужих сообщений вместе с ником автора.
        reply_to = None
        while (quote := content.find("blockquote")) is not None:
            link = quote.select_one("cite a[href*='p=']")
            if reply_to is None and link is not None:
                reply_to = _query_int(link["href"], "p")
            quote.decompose()
        posts.append(
            Post(
                post_id=int(div["id"][1:]),
                author_id=_query_int(profile["href"], "u") if profile else None,
                posted_at=parse_forum_date(author.get_text(" ", strip=True), fetched_at) if author else None,
                text=_plain_text(content),
                reply_to=reply_to,
                has_media=has_media,
            )
        )
    page, n_pages = _page_info(soup)
    return TopicPage(page=page, n_pages=n_pages, posts=posts)
