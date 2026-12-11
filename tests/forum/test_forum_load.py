import os
from datetime import datetime, timezone

from etl import db
from etl.forum.load import topic_messages
from etl.forum.pages import scan_pages
from etl.forum.parse import MSK, parse_topic_page
from etl.models import Message

SALT = b"test-salt"
FETCHED = datetime(2026, 11, 26, 11, 0, tzinfo=timezone.utc)


def post(post_id: int, user: int, when: str, body: str) -> str:
    return f"""
    <div class="post" id="p{post_id}"><div class="postbody">
      <p class="author"><a href="./viewtopic.php?p={post_id}#p{post_id}">#</a>
        <strong><a href="./memberlist.php?mode=viewprofile&amp;u={user}">nick{user}</a></strong> » {when}</p>
      <div class="content">{body}</div>
      <div class="signature">подпись с телефоном +7 916 123-45-67</div>
    </div></div>"""


def page(topic: int, start: int, n_pages: int, posts: str) -> str:
    url = f"https://forum.awd.ru/viewtopic.php?t={topic}" + (f"&amp;start={start}" if start else "")
    number = start // 50 + 1
    return f"""<html><head><link href="{url}" rel="canonical"/></head><body>
    <div class="pagination">Страница <strong>{number}</strong> из <strong>{n_pages}</strong></div>{posts}</body></html>"""


HEADER = post(100, 1, "01 фев 2021, 01:01", "Шапка темы: отвечайте по шаблону")
QUOTE = (
    '<blockquote><div><cite>nick2 писал(а) <a class="postlink-local" '
    'href="https://forum.awd.ru/viewtopic.php?t=7&amp;p=101#p101">ссылка</a></cite>'
    "подавался 05.10<blockquote><div>вложенная цитата</div></blockquote></div></blockquote>"
)
PAGE_1 = page(7, 0, 2, HEADER + post(101, 2, "05 окт 2026, 10:00", "Подача 05.10 в Москве,<br/>пишите на ivan@mail.ru"))
PAGE_2 = page(
    7, 50, 2,
    HEADER
    + post(102, 3, "06 окт 2026, 12:00", QUOTE + "а у меня 20 дней, дали мульти на год")
    + post(103, 3, "06 окт 2026, 12:05", '<img src="visa.jpg" class="postimage"/> паспорт забрал 06.10')
    + post(104, 2, "07 окт 2026, 09:00", QUOTE),
)


def test_parse_topic_page_drops_quotes_and_keeps_reply():
    parsed = parse_topic_page(PAGE_2, FETCHED)

    assert (parsed.page, parsed.n_pages) == (2, 2)
    assert [p.post_id for p in parsed.posts] == [100, 102, 103, 104]
    reply = parsed.posts[1]
    assert reply.text == "а у меня 20 дней, дали мульти на год"
    assert (reply.reply_to, reply.author_id, reply.has_media) == (101, 3, False)
    assert reply.posted_at == datetime(2026, 10, 6, 12, 0, tzinfo=MSK)
    assert parsed.posts[2].has_media
    assert parsed.posts[3].text == ""  # в сообщении только цитата


def save_pages(folder):
    for name, html in (("a.html", PAGE_1), ("b.html", PAGE_2)):
        path = folder / name
        path.write_text(html, encoding="utf-8")
        os.utime(path, (FETCHED.timestamp(), FETCHED.timestamp()))
    return scan_pages(folder)


def test_topic_messages(tmp_path):
    messages = topic_messages(7, save_pages(tmp_path), SALT)

    # шапка один раз, сообщение из одной цитаты пропущено
    assert [m.msg_id for m in messages] == [100, 101, 102, 103]
    first_post, report, reply, follow_up = messages
    assert (report.source, report.chat, report.date) == ("forum", "7", "2026-10-05T10:00:00")
    assert report.text == "Подача 05.10 в Москве,\nпишите на [email]"
    assert report.pii_removed == {"email": 1}
    assert len(report.author) == 16 and "nick" not in report.author
    assert report.author != first_post.author and reply.author == follow_up.author
    assert "подпись" not in follow_up.text  # подпись лежит вне div.content
    # ответ привязан к цитируемому сообщению, серия автора склеена в сегмент
    assert (reply.reply_to, reply.thread_id) == (101, 101)
    assert (reply.segment_id, follow_up.segment_id) == (102, 102)
    assert reply.is_case_candidate is False and "visa_terms" in reply.case_signals


def test_forum_rows_do_not_touch_telegram(tmp_path):
    conn = db.connect(tmp_path / "messages.sqlite")
    telegram = Message(
        source="telegram", chat="7", msg_id=101, date="2026-10-05T10:00:00", author="a" * 16, reply_to=None,
        is_forward=False, has_media=False, text="сообщение из чата", thread_id=101, segment_id=101,
    )
    db.replace_chat(conn, "telegram", "7", [telegram])
    messages = topic_messages(7, save_pages(tmp_path), SALT)

    db.replace_chat(conn, "forum", "7", messages)
    db.replace_chat(conn, "forum", "7", messages)  # повторная загрузка не плодит дубли

    counts = dict(conn.execute("SELECT source, COUNT(*) FROM messages GROUP BY source"))
    assert counts == {"forum": 4, "telegram": 1}
