"""Разбор HTML phpBB-страниц forum.awd.ru: списки тем и страницы тем."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup, Tag

MSK = timezone(timedelta(hours=3))

_MONTHS = {
    "янв": 1, "фев": 2, "мар": 3, "апр": 4, "май": 5, "мая": 5, "июн": 6,
    "июл": 7, "авг": 8, "сен": 9, "окт": 10, "ноя": 11, "дек": 12,
}
_ABS_DATE = re.compile(r"(\d{1,2}) (\w{3})\w* (\d{4}), (\d{1,2}):(\d{2})")
_REL_DATE = re.compile(r"(Сегодня|Вчера), (\d{1,2}):(\d{2})")
_PAGES = re.compile(r"Страница (\d+) из (\d+)")
_N_TOPICS = re.compile(r"Тем: (\d+)")


def parse_forum_date(text: str, fetched_at: datetime) -> datetime | None:
    """«13 май 2021, 12:29», «Сегодня, 06:31», «Вчера, 22:10» -> datetime (МСК)."""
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
    return None


def _query_int(href: str, name: str) -> int | None:
    m = re.search(rf"[?&;]{name}=(\d+)", href)
    return int(m.group(1)) if m else None


def _page_info(soup: BeautifulSoup) -> tuple[int, int]:
    for block in soup.select(".pagination"):
        if m := _PAGES.search(block.get_text(" ", strip=True)):
            return int(m.group(1)), int(m.group(2))
    return 1, 1


def _page_step(soup: BeautifulSoup) -> int | None:
    """Шаг параметра start из пагинации страницы.

    Берутся только блоки «Страница X из Y»: у строк списка тем есть своя
    мини-пагинация по сообщениям темы с другим шагом.
    """
    for block in soup.select(".pagination"):
        if not _PAGES.search(block.get_text(" ", strip=True)):
            continue
        starts = [_query_int(a.get("href", ""), "start") for a in block.select("a[href*='start=']")]
        positive = [s for s in starts if s]
        if positive:
            return min(positive)
    return None


def _leading_int(tag: Tag | None) -> int | None:
    if tag is None:
        return None
    m = re.match(r"\s*(\d+)", tag.get_text(" ", strip=True))
    return int(m.group(1)) if m else None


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
    page_step: int | None
    n_topics: int | None  # «Тем: N» в шапке раздела, без глобальных объявлений
    topics: list[TopicRow]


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
        topics.append(
            TopicRow(
                topic_id=topic_id,
                title=link.get_text(strip=True),
                replies=_leading_int(row.select_one("dd.posts")),
                views=_leading_int(row.select_one("dd.views")),
                is_sticky="sticky" in row.get("class", []) or "announce" in row.get("class", []),
                created_at=created,
                last_post_at=parse_forum_date(last.get_text(" ", strip=True), fetched_at) if last else None,
            )
        )
    page, n_pages = _page_info(soup)
    m = _N_TOPICS.search(soup.get_text(" ", strip=True))
    return ForumPage(
        page=page,
        n_pages=n_pages,
        page_step=_page_step(soup),
        n_topics=int(m.group(1)) if m else None,
        topics=topics,
    )


@dataclass
class Post:
    post_id: int
    post_no: int | None
    author_id: str | None  # id профиля на форуме; дальше заменяется на HMAC
    posted_at: datetime | None
    text: str
    quoted_text: str
    has_quote: bool


@dataclass
class TopicPage:
    title: str
    forum_id: int | None
    page: int
    n_pages: int
    page_step: int | None
    posts: list[Post] = field(default_factory=list)


def _content_to_text(content: Tag) -> tuple[str, str]:
    """Текст поста без цитат и отдельно текст цитат."""
    quotes = []
    for bq in content.find_all("blockquote"):
        cite = bq.find("cite")
        if cite:
            cite.decompose()  # «X писал(а):» содержит ник
        quotes.append(bq.get_text("\n", strip=True))
        bq.decompose()
    for br in content.find_all("br"):
        br.replace_with("\n")
    text = content.get_text("")
    text = re.sub(r"[ \t\xa0]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text, "\n---\n".join(quotes)


def parse_topic_page(html: str, fetched_at: datetime) -> TopicPage:
    soup = BeautifulSoup(html, "lxml")
    # Отдельного заголовка темы в разметке нет; h2 встречаются только внутри постов.
    title_tag = soup.find("title")
    forum_id = None
    for crumb in soup.select("li.icon-home a, .navlinks a, a[href*='viewforum.php?f=']"):
        forum_id = _query_int(crumb.get("href", ""), "f") or forum_id
    page, n_pages = _page_info(soup)
    result = TopicPage(
        title=title_tag.get_text(strip=True) if title_tag else "",
        forum_id=forum_id,
        page=page,
        n_pages=n_pages,
        page_step=_page_step(soup),
    )

    for div in soup.select("div.post[id^=p]"):
        post_id = int(div["id"][1:])
        content = div.select_one("div.content")
        if content is None:
            continue
        number = None
        for a in div.select("div.postbody a[href*='viewtopic.php?p=']"):
            if m := re.fullmatch(r"#(\d+)", a.get_text(strip=True)):
                number = int(m.group(1))
        author = div.select_one("p.author")
        author_link = author.select_one("a[href*='memberlist.php']") if author else None
        author_id = _query_int(author_link["href"], "u") if author_link else None
        text, quoted = _content_to_text(content)
        result.posts.append(
            Post(
                post_id=post_id,
                post_no=number,
                author_id=str(author_id) if author_id is not None else None,
                posted_at=parse_forum_date(author.get_text(" ", strip=True), fetched_at) if author else None,
                text=text,
                quoted_text=quoted,
                has_quote=bool(quoted),
            )
        )
    return result
