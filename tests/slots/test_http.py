import gzip
import io
import urllib.error
from email.message import Message

import pytest

from etl.slots import http


class FakeResponse(io.BytesIO):
    def __init__(self, body: bytes, headers: dict | None = None):
        super().__init__(body)
        self.headers = headers or {}


def error(code: int, retry_after: str | None = None) -> urllib.error.HTTPError:
    headers = Message()
    if retry_after:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError("https://t.me/s/x", code, "error", headers, None)


def fake_client(responses: list, step: float = 100.0) -> tuple[http.HttpClient, list, list]:
    """Клиент без ожиданий: время и пауза подставлены, ответы выдаются по очереди."""
    requests, sleeps, ticks = [], [], [0.0]

    def opener(request, timeout):
        requests.append(request)
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return FakeResponse(*item) if isinstance(item, tuple) else FakeResponse(item)

    def clock():
        ticks[0] += step
        return ticks[0]

    client = http.HttpClient(sleep=sleeps.append, clock=clock, now=lambda: 0.0, opener=opener)
    return client, requests, sleeps


def test_request_carries_chrome_headers():
    client, requests, _ = fake_client([b"<html>ok</html>"])
    assert client.get("https://t.me/s/x") == "<html>ok</html>"
    (request,) = requests
    assert request.full_url == "https://t.me/s/x"
    assert "Chrome/" in request.headers["User-agent"]
    assert request.headers["Accept-language"].startswith("ru-RU")
    assert request.headers["Accept-encoding"] == "gzip"


def test_pause_is_kept_between_requests():
    client, _, sleeps = fake_client([b"a", b"b"], step=1.0)
    client.get("https://t.me/s/x")
    client.get("https://t.me/s/x")
    assert sleeps == [2.0]  # 3 секунды паузы минус 1 секунда на первый запрос


def test_gzip_is_decoded():
    client, _, _ = fake_client([(gzip.compress("<html>привет</html>".encode()), {"Content-Encoding": "gzip"})])
    assert client.get("https://t.me/s/x") == "<html>привет</html>"


def test_retry_on_429_waits_as_long_as_the_site_asked():
    client, requests, sleeps = fake_client([error(429, "7"), b"ok"])
    assert client.get("https://t.me/s/x") == "ok"
    assert len(requests) == 2 and sleeps == [7.0]


def test_long_retry_after_is_a_refusal():
    client, requests, sleeps = fake_client([error(429, "400"), b"ok"])
    with pytest.raises(http.HttpError, match="дольше 300"):
        client.get("https://t.me/s/x")
    assert len(requests) == 1 and sleeps == []


def test_403_is_not_retried():
    client, requests, sleeps = fake_client([error(403), b"ok"])
    with pytest.raises(http.HttpError, match="HTTP 403"):
        client.get("https://t.me/s/x")
    assert len(requests) == 1 and sleeps == []


def test_network_error_is_retried_with_growing_pause():
    client, requests, sleeps = fake_client([urllib.error.URLError("timeout")] * 3)
    with pytest.raises(http.HttpError, match="сетевая ошибка"):
        client.get("https://t.me/s/x")
    assert len(requests) == 3 and sleeps == [3.0, 6.0]


def test_size_limits_apply_before_and_after_inflation():
    client, _, _ = fake_client([(gzip.compress(b"x" * 1000), {"Content-Encoding": "gzip"})])
    client.max_bytes = 100
    with pytest.raises(http.HttpError, match="после распаковки"):
        client.get("https://t.me/s/x")
    client, _, _ = fake_client([b"x" * 1000])
    client.max_bytes = 100
    with pytest.raises(http.HttpError, match="страница больше"):
        client.get("https://t.me/s/x")
