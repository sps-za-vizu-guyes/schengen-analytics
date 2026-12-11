import json
from datetime import timedelta

import pytest

from etl.slots import preview
from etl.slots.preview import Post
from pages import BASE, FakeClient, message, page

CHANNEL = "vfsradar"
VFS_POST = (
    '<i class="emoji" style="background-image:url(x)"><b>⚡️</b></i> <b>Новые места в Москве&#33;</b>'
    "<br/>Тип: Short Stay<br/>Даты:<br/><br/>- <b><u>03/12/2026</u></b>"
    '<br/><a href="https://example.com" onclick="return confirm(1)">&#128073; САЙТ</a>'
)


def two_pages(channel: str = CHANNEL) -> dict[int | None, str]:
    latest = page(*(message(channel, n, f"пост {n}") for n in range(11, 14)), before=11)
    older = page(*(message(channel, n, f"пост {n}") for n in range(1, 11)), before=1)
    return {None: latest, 11: older, 1: page()}


def test_text_comes_without_markup_and_with_line_breaks():
    (post,) = preview.parse_page(page(message(CHANNEL, 7, VFS_POST), before=7), CHANNEL).posts
    assert (post.channel, post.post_id, post.posted_at) == (CHANNEL, 7, BASE.replace(minute=7))
    assert post.text == "⚡️ Новые места в Москве!\nТип: Short Stay\nДаты:\n\n- 03/12/2026\n👉 САЙТ"


def test_posts_keep_page_order_from_oldest_to_newest():
    html = page(message(CHANNEL, 1, "a"), message(CHANNEL, 2, "b"), message(CHANNEL, 3, "c"))
    assert [post.post_id for post in preview.parse_page(html, CHANNEL).posts] == [1, 2, 3]


def test_photo_only_post_has_no_text_and_is_not_hidden():
    result = preview.parse_page(page(message(CHANNEL, 1, ""), message(CHANNEL, 2, "текст")), CHANNEL)
    assert [post.text for post in result.posts] == ["", "текст"]
    assert result.hidden is False


def test_hidden_texts_are_flagged():
    html = page(message(CHANNEL, 1, hidden=True), message(CHANNEL, 2, hidden=True))
    result = preview.parse_page(html, CHANNEL)
    assert result.hidden is True
    assert [post.text for post in result.posts] == ["", ""]


def test_other_channels_and_service_messages_are_ignored():
    html = page(message("other", 5, "чужой"), message(CHANNEL, 6, "", service=True), message(CHANNEL, 7, "свой"))
    assert [post.post_id for post in preview.parse_page(html, CHANNEL).posts] == [7]


def test_markup_change_is_an_error_rather_than_silent_loss():
    with pytest.raises(ValueError, match="разметка превью изменилась"):
        preview.parse_page(page(message(CHANNEL, 1, "a", broken=True)), CHANNEL)


def test_unclosed_tag_inside_post_does_not_swallow_the_next_post():
    html = page(message(CHANNEL, 1, "<div>не закрыт<br/>текст"), message(CHANNEL, 2, "второй"))
    posts = preview.parse_page(html, CHANNEL).posts
    assert [(post.post_id, post.text) for post in posts] == [(1, "не закрыт\nтекст"), (2, "второй")]


def test_store_round_trip_keeps_order_and_escapes(tmp_path):
    path = tmp_path / "x.jsonl"
    store = {2: Post(CHANNEL, 2, BASE, 'b "q"'), 1: Post(CHANNEL, 1, BASE, "a\nб")}
    preview.save_store(path, store)
    assert preview.load_store(path, CHANNEL) == store
    assert [json.loads(line)["id"] for line in path.read_text(encoding="utf-8").splitlines()] == [1, 2]


def test_missing_store_is_empty(tmp_path):
    assert preview.load_store(tmp_path / "no.jsonl", CHANNEL) == {}


def test_first_refresh_walks_back_to_the_empty_page_and_saves_every_page():
    client, saves = FakeClient(two_pages()), []
    store = {}
    report = preview.fetch_new(client, CHANNEL, store, lambda: saves.append(1))
    assert sorted(store) == list(range(1, 14))
    assert (report.added, report.updated, report.pages, report.stop) == (13, 0, 3, "на странице нет постов")
    assert len(saves) == 3
    assert client.urls[-1].endswith("?before=1")


def test_refresh_stops_once_the_page_reaches_a_known_post():
    client, store = FakeClient(two_pages()), {}
    preview.fetch_new(client, CHANNEL, store, lambda: None)
    report = preview.fetch_new(client, CHANNEL, store, lambda: None)
    assert (report.added, report.pages, report.stop) == (0, 1, "дошли до уже известных постов")
    assert len(client.urls) == 4


def test_page_with_a_known_post_ends_the_walk_even_if_others_are_new():
    # В накопителе только пост 13: страница 11–13 дошла до него, значит новее постов нет
    client, store = FakeClient(two_pages()), {13: Post(CHANNEL, 13, BASE, "пост 13")}
    report = preview.fetch_new(client, CHANNEL, store, lambda: None)
    assert (report.pages, sorted(store)) == (1, [11, 12, 13])


def test_more_than_a_page_of_new_posts_is_read_in_full():
    latest = page(*(message(CHANNEL, n, "новый") for n in range(31, 34)), before=31)
    middle = page(*(message(CHANNEL, n, "пост") for n in range(11, 14)), before=11)
    client = FakeClient({None: latest, 31: middle, 11: two_pages()[11], 1: page()})
    store = {n: Post(CHANNEL, n, BASE, "пост") for n in range(1, 11)}
    report = preview.fetch_new(client, CHANNEL, store, lambda: None)
    assert (report.added, report.pages) == (6, 3)  # 31–33 и 11–13, а третья страница уже известна
    assert sorted(store) == [*range(1, 14), 31, 32, 33]


def test_posts_known_from_observations_stop_the_walk_on_an_empty_store():
    # Свежий клон: накопителя нет, но посты страницы уже записаны в таблицу наблюдений
    client, store = FakeClient(two_pages()), {}
    report = preview.fetch_new(client, CHANNEL, store, lambda: None, known_ids=[11, 12, 13])
    assert (report.added, report.pages, report.stop) == (3, 1, "дошли до уже известных постов")
    assert sorted(store) == [11, 12, 13]  # страница сохранена в накопитель


def test_since_walks_back_to_the_date():
    client, store = FakeClient(two_pages()), {}
    since = BASE + timedelta(minutes=5)
    report = preview.fetch_new(client, CHANNEL, store, lambda: None, since=since)
    assert (report.pages, report.stop) == (2, f"дошли до {since.date()}")
    assert sorted(store) == list(range(1, 14))


def test_page_limit_stops_the_walk():
    client, store = FakeClient(two_pages()), {}
    report = preview.fetch_new(client, CHANNEL, store, lambda: None, max_pages=1)
    assert (report.pages, report.stop) == (1, "лимит страниц за прогон: 1")
    assert sorted(store) == [11, 12, 13]


def test_post_ids_that_stop_decreasing_end_the_walk():
    same = page(*(message(CHANNEL, n, "x") for n in range(11, 14)), before=11)
    report = preview.fetch_new(FakeClient({None: same, 11: same}), CHANNEL, {}, lambda: None)
    assert (report.pages, report.stop) == (2, "номера постов перестали уменьшаться")


def test_edited_post_gets_its_new_text():
    client = FakeClient({None: page(message(CHANNEL, 5, "новый текст"), before=5)})
    store = {5: Post(CHANNEL, 5, BASE, "старый текст")}
    report = preview.fetch_new(client, CHANNEL, store, lambda: None)
    assert (report.added, report.updated) == (0, 1)
    assert store[5].text == "новый текст"


def test_hidden_channel_is_reported_and_not_stored():
    client = FakeClient({None: page(message(CHANNEL, 5, hidden=True), before=5)})
    store = {}
    report = preview.fetch_new(client, CHANNEL, store, lambda: pytest.fail("скрытые посты не сохраняются"))
    assert report.hidden is True and store == {}
