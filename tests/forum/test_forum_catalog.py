import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pytest

from etl.forum.pages import identify, scan_pages
from etl.forum.parse import MSK, parse_forum_date, parse_forum_page, parse_index
from etl.forum.sections import SCHENGEN_FORUMS, visa_sections

ROOT = Path(__file__).resolve().parents[2]
FETCHED = datetime(2026, 10, 26, 10, 30, tzinfo=timezone.utc)  # 13:30 МСК


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("13 май 2021, 12:29", datetime(2021, 5, 13, 12, 29, tzinfo=MSK)),
        ("автор » 01 фев 2021, 01:01", datetime(2021, 2, 1, 1, 1, tzinfo=MSK)),
        ("Сегодня, 06:31", datetime(2026, 10, 26, 6, 31, tzinfo=MSK)),
        ("Вчера, 22:10", datetime(2026, 10, 25, 22, 10, tzinfo=MSK)),
        ("участник менее минуты назад", datetime(2026, 10, 26, 13, 30, tzinfo=MSK)),
        ("участник 12 минут назад", datetime(2026, 10, 26, 13, 18, tzinfo=MSK)),
        ("без даты", None),
    ],
)
def test_parse_forum_date(text, expected):
    assert parse_forum_date(text, FETCHED) == expected


def test_relative_date_uses_moscow_day():
    # 22:30 UTC 25 октября — в Москве уже 26-е
    late = datetime(2026, 10, 25, 22, 30, tzinfo=timezone.utc)
    assert parse_forum_date("Сегодня, 01:05", late).date().day == 26


@pytest.mark.parametrize(
    ("head", "expected"),
    [
        ('<link rel="canonical" href="https://forum.awd.ru/"/>', ("index", None, None, 0)),
        ('<link href="https://forum.awd.ru/viewforum.php?f=561" rel="canonical"/>', ("forum", 561, None, 0)),
        (
            '<link href="https://forum.awd.ru/viewforum.php?f=561&amp;start=131" rel="canonical"/>',
            ("forum", 561, None, 131),
        ),
        (
            '<link href="https://forum.awd.ru/viewtopic.php?t=400534&amp;start=50" rel="canonical"/>',
            ("topic", None, 400534, 50),
        ),
        ('<link href="https://forum.awd.ru/memberlist.php" rel="canonical"/>', None),
        ("<html><body>проверка</body></html>", None),
    ],
)
def test_identify(head, expected):
    assert identify(head) == expected


def test_scan_pages_keeps_latest_copy(tmp_path):
    page = '<html><head><link href="https://forum.awd.ru/viewforum.php?f=561" rel="canonical"/></head></html>'
    old, new = tmp_path / "a.html", tmp_path / "b.html"
    old.write_text(page, encoding="utf-8")
    new.write_text(page + "<!-- свежая копия -->", encoding="utf-8")
    os.utime(old, (1_000, 1_000))
    os.utime(new, (2_000, 2_000))
    (tmp_path / "other.html").write_text("<html></html>", encoding="utf-8")

    pages = scan_pages(tmp_path)

    assert [p.path.name for p in pages] == ["b.html"]
    assert pages[0].kind == "forum" and pages[0].forum_id == 561


INDEX_HTML = """
<div class="forabg"><ul class="topiclist"><li class="header"><dl><dt><a href="./viewforum.php?f=826">ЕВРОПА форум</a></dt></dl></li></ul>
<ul class="topiclist forums">
  <li class="row"><dl><dt>
    <a class="forumtitle" href="./viewforum.php?f=797&amp;sid=abc">Путешествия по Европе — визы, транспорт</a>
    <strong>Подфорумы: </strong>
    <a href="./viewforum.php?f=808&amp;sid=abc">Шенгенская виза самостоятельно</a> |
    <a href="./viewforum.php?f=1560&amp;sid=abc">Как сейчас попасть в Европу</a>
  </dt><dd class="topics">2203 <dfn>Темы</dfn></dd><dd class="posts">123805 <dfn>Сообщения</dfn></dd></dl></li>
  <li class="row"><dl><dt>
    <a class="forumtitle" href="./viewforum.php?f=159&amp;sid=abc">ИТАЛИЯ форум — путешествия</a>
    <a href="./viewforum.php?f=561&amp;sid=abc">Виза в Италию самостоятельно 2026</a> |
    <a href="./viewforum.php?f=562&amp;sid=abc">Отели и жильё в Италии</a>
  </dt><dd class="topics">5319 <dfn>Темы</dfn></dd><dd class="posts">337740 <dfn>Сообщения</dfn></dd></dl></li>
  <li class="row"><dl><dt>
    <a class="forumtitle" href="./viewforum.php?f=1297&amp;sid=abc">КИПР форум — отдых</a>
    <a href="./viewforum.php?f=1301&amp;sid=abc">Виза на Кипр самостоятельно</a>
  </dt><dd class="topics">658 <dfn>Темы</dfn></dd><dd class="posts">19042 <dfn>Сообщения</dfn></dd></dl></li>
</ul></div>
<div class="forabg"><ul class="topiclist"><li class="header"><dl><dt>АЗИЯ форум</dt></dl></li></ul>
<ul class="topiclist forums">
  <li class="row"><dl><dt>
    <a class="forumtitle" href="./viewforum.php?f=10">ТАИЛАНД форум</a>
    <a href="./viewforum.php?f=11">Виза в Таиланд</a>
  </dt><dd class="topics">10</dd><dd class="posts">20</dd></dl></li>
</ul></div>
"""


def test_parse_index():
    rows = parse_index(INDEX_HTML)

    assert [(r.category, r.forum_id) for r in rows] == [
        ("ЕВРОПА форум", 797), ("ЕВРОПА форум", 159), ("ЕВРОПА форум", 1297), ("АЗИЯ форум", 10),
    ]
    italy = rows[1]
    assert (italy.title, italy.topics, italy.posts) == ("ИТАЛИЯ форум — путешествия", 5319, 337740)
    assert [(s.forum_id, s.title) for s in italy.subforums] == [
        (561, "Виза в Италию самостоятельно 2026"), (562, "Отели и жильё в Италии"),
    ]


def test_visa_sections_take_schengen_only():
    sections = visa_sections(parse_index(INDEX_HTML))

    assert [(s.forum_id, s.label, s.countries) for s in sections] == [
        (808, "Шенген (общий)", ()),
        (561, "Италия", ("IT",)),
    ]


def test_schengen_codes_match_case_schema():
    schema = json.loads((ROOT / "data/schemas/case.schema.json").read_text(encoding="utf-8"))
    allowed = set(schema["properties"]["country"]["enum"]) - {None}
    used = {code for _, codes in SCHENGEN_FORUMS.values() for code in codes}

    assert used <= allowed
    assert allowed - used == {"LI"}  # у Лихтенштейна нет своего форума


FORUM_HTML = """
<div class="pagination">Тем: 330 • Страница <strong>2</strong> из <strong>3</strong></div>
<ul class="topiclist topics">
  <li class="row sticky"><dl>
    <dt><a class="topictitle" href="./viewtopic.php?f=561&amp;t=400534&amp;sid=abc">Статистика получения визы</a>
        <span class="left-box">автор » 01 фев 2021, 01:01</span></dt>
    <dd class="posts">5771 <dfn>Ответы</dfn></dd><dd class="views">3204159 <dfn>Просмотры</dfn></dd>
    <dd class="lastpost"><span>участник Сегодня, 06:31</span></dd>
  </dl></li>
  <li class="row"><dl>
    <dt><a class="topictitle" href="https://example.com/ad">Рекламная тема</a>
        <a href="./viewtopic.php?f=561&amp;t=434605&amp;start=50">2</a>
        <span class="left-box">автор » 17 мар 2025, 21:07</span></dt>
    <dd class="posts">175</dd><dd class="views">49217</dd>
    <dd class="lastpost"><span>участник 24 окт 2026, 17:01</span></dd>
  </dl></li>
  <li class="row"><dl><dt>строка без ссылки на тему</dt></dl></li>
</ul>
"""


def test_parse_forum_page():
    page = parse_forum_page(FORUM_HTML, FETCHED)

    assert (page.page, page.n_pages, page.n_topics) == (2, 3, 330)
    assert [t.topic_id for t in page.topics] == [400534, 434605]
    stats, ad = page.topics
    assert (stats.title, stats.replies, stats.views, stats.is_sticky) == (
        "Статистика получения визы", 5771, 3204159, True,
    )
    assert stats.created_at == datetime(2021, 2, 1, 1, 1, tzinfo=MSK)
    assert stats.last_post_at == datetime(2026, 10, 26, 6, 31, tzinfo=MSK)
    assert not ad.is_sticky and ad.last_post_at == datetime(2026, 10, 24, 17, 1, tzinfo=MSK)
