"""Страницы публичного превью для тестов: та же разметка, что отдаёт Telegram, с короткими текстами."""

from datetime import datetime, timedelta, timezone

BASE = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


def message(
    channel: str, post_id: int, text_html: str = "", *, hidden: bool = False, service: bool = False,
    broken: bool = False, moment: datetime | None = None,
) -> str:
    classes = "tgme_widget_message text_not_supported_wrap js-widget_message"
    classes += " service_message" if service else ""
    if hidden:
        body = '<div class="tgme_widget_message_error">Please open Telegram to view this post</div>'
    elif text_html:
        body = f'<div class="tgme_widget_message_text js-message_text" dir="auto">{text_html}</div>'
    else:
        body = ""
    stamp = "" if broken else (
        f'<time datetime="{(moment or BASE + timedelta(minutes=post_id)).isoformat()}" class="time">18:30</time>'
    )
    return (
        '<div class="tgme_widget_message_wrap js-widget_message_wrap">'
        f'<div class="{classes}" data-post="{channel}/{post_id}" data-view="x">'
        '<div class="tgme_widget_message_user"><i class="tgme_widget_message_user_photo bgcolor5">'
        '<img src="photo.jpg"></i></div>'
        f'<div class="tgme_widget_message_bubble">{body}'
        '<div class="tgme_widget_message_footer compact js-message_footer">'
        '<div class="tgme_widget_message_info short js-message_info">'
        '<span class="tgme_widget_message_views">2.88K</span><span class="copyonly"> views</span>'
        '<span class="tgme_widget_message_meta">'
        f'<a class="tgme_widget_message_date" href="https://t.me/{channel}/{post_id}">{stamp}</a>'
        "</span></div></div></div></div></div>"
    )


def page(*messages: str, before: int | None = None) -> str:
    more = (
        f'<a href="/s/x?before={before}" class="tme_messages_more js-messages_more" data-before="{before}"></a>'
        if before is not None else ""
    )
    return (
        "<!DOCTYPE html><html><head><title>Channel – Telegram</title></head><body>"
        '<div class="tgme_widget_message_centered js-messages_more_wrap"></div>'
        '<section class="tgme_channel_messages js-widget_messages" data-widget="x">'
        f'{"".join(messages)}{more}</section></body></html>'
    )


class FakeClient:
    """Выдаёт заготовленные страницы по номеру в ?before=; None — самая свежая страница."""

    def __init__(self, pages: dict[int | None, str]):
        self.pages = pages
        self.urls: list[str] = []

    def get(self, url: str) -> str:
        self.urls.append(url)
        before = url.partition("before=")[2]
        return self.pages[int(before) if before else None]
