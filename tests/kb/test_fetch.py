import gzip
import io
import urllib.error
import zipfile
import zlib
from email.message import Message
from email.utils import formatdate

import pytest

from kb import fetch

PDF = b"%PDF-1.4 body"
HTML = "<!doctype html><html><body>Документы</body></html>".encode()


class Response:
    """Ответ вместо сетевого: тело и заголовки."""

    def __init__(self, data, headers=None):
        self.data = data
        self.headers = headers or {}

    def read(self, n=-1):
        return self.data[:n]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Opener:
    """Запоминает запросы и отвечает по сценарию: ответ или исключение."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append((request, timeout))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


class Clock:
    """Часы, которые двигает та же пауза: тесты не ждут по-настоящему."""

    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def _fetcher(opener, **kwargs):
    clock = Clock()
    return fetch.Fetcher(sleep=clock.sleep, clock=clock, opener=opener, **kwargs), clock


def test_headers_look_like_chrome():
    user_agent = fetch.HEADERS["User-Agent"]
    assert user_agent.startswith("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36")
    assert f"Chrome/{fetch.CHROME_VERSION}.0.0.0 Safari/537.36" in user_agent
    assert fetch.HEADERS["Accept-Encoding"] == "gzip, deflate"


def test_get_sends_browser_headers():
    opener = Opener(Response(HTML))
    fx, _ = _fetcher(opener)

    data, content_type = fx.get("https://example.com/docs")

    assert (data, content_type) == (HTML, "")
    request, timeout = opener.requests[0]
    assert {k.lower(): v for k, v in request.header_items()} == {
        k.lower(): v for k, v in fetch.HEADERS.items()
    }
    assert timeout == fx.timeout


def test_get_decompresses_gzip_answer():
    fx, _ = _fetcher(Opener(Response(gzip.compress(HTML), {"Content-Encoding": "gzip"})))

    assert fx.get("https://example.com/docs")[0] == HTML


def test_get_retries_server_error_after_pause():
    error = urllib.error.HTTPError("https://example.com/docs", 503, "Service Unavailable", None, None)
    opener = Opener(error, Response(HTML))
    fx, clock = _fetcher(opener, delay=3.0)

    assert fx.get("https://example.com/docs")[0] == HTML
    assert len(opener.requests) == 2
    assert clock.sleeps == [3.0]


@pytest.mark.parametrize("code", [403, 404])
def test_get_does_not_retry_client_errors(code):
    error = urllib.error.HTTPError("https://example.com/docs", code, "Refused", None, None)
    opener = Opener(error)
    fx, clock = _fetcher(opener)

    with pytest.raises(fetch.FetchError, match=f"HTTP {code}"):
        fx.get("https://example.com/docs")
    assert len(opener.requests) == 1
    assert clock.sleeps == []


def test_get_gives_up_after_retries():
    error = urllib.error.URLError("dns")
    fx, _ = _fetcher(Opener(error, error, error))
    opener = fx.opener

    with pytest.raises(fetch.FetchError, match="dns"):
        fx.get("https://example.com/docs")
    assert len(opener.requests) == fx.retries + 1


def test_get_keeps_pause_between_requests():
    opener = Opener(Response(HTML), Response(HTML))
    fx, clock = _fetcher(opener, delay=3.0)

    fx.get("https://example.com/a")
    clock.now += 1.0  # прошлый запрос был секунду назад
    fx.get("https://example.com/b")

    assert clock.sleeps == [2.0]


def test_get_rejects_oversized_document():
    fx, _ = _fetcher(Opener(Response(b"x" * 11)), max_bytes=10)

    with pytest.raises(fetch.FetchError, match="больше"):
        fx.get("https://example.com/docs")


def test_get_rejects_oversized_decompressed_document():
    # Лимит должен действовать на результат: сжатый ответ проходит проверку размера до распаковки
    packed = gzip.compress(b"x" * 5000)
    fx, _ = _fetcher(Opener(Response(packed, {"Content-Encoding": "gzip"})), max_bytes=1000)

    with pytest.raises(fetch.FetchError, match="после распаковки"):
        fx.get("https://example.com/docs")


def test_get_decompresses_deflate_answer():
    for headers in (zlib.MAX_WBITS, -zlib.MAX_WBITS):  # с заголовком zlib и без него
        engine = zlib.compressobj(wbits=headers)

        fx, _ = _fetcher(Opener(Response(
            engine.compress(HTML) + engine.flush(), {"Content-Encoding": "deflate"},
        )))

        assert fx.get("https://example.com/docs")[0] == HTML


def test_decode_reads_gzip_of_several_streams_and_rejects_truncated_answer():
    assert fetch._decode(gzip.compress(b"doc ") + gzip.compress(b"ument"), "gzip", 10_000) == b"doc ument"

    with pytest.raises(fetch.FetchError, match="оборван"):
        fetch._decode(gzip.compress(HTML)[:-4], "gzip", 10_000)


def _refusal(code, retry_after=None):
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError("https://example.com/docs", code, "Error", headers, None)


def test_get_waits_as_long_as_retry_after_says():
    fx, clock = _fetcher(Opener(_refusal(429, "120"), Response(HTML)))

    assert fx.get("https://example.com/docs")[0] == HTML
    assert clock.sleeps == [120.0]


def test_get_reads_http_date_in_retry_after():
    fx, clock = _fetcher(
        Opener(
            _refusal(503, formatdate(1_800_000_090, usegmt=True)), Response(HTML)
        ),
        now=lambda: 1_800_000_000.0,
    )

    assert fx.get("https://example.com/docs")[0] == HTML
    assert clock.sleeps == [90.0]


def test_get_keeps_own_pause_when_retry_after_is_shorter():
    fx, clock = _fetcher(Opener(_refusal(429, "1"), Response(HTML)), delay=3.0)

    fx.get("https://example.com/docs")

    assert clock.sleeps == [3.0]


def test_get_does_not_wait_longer_than_five_minutes():
    opener = Opener(_refusal(429, "3600"), Response(HTML))
    fx, clock = _fetcher(opener)

    with pytest.raises(fetch.FetchError, match="просит подождать 3600 с"):
        fx.get("https://example.com/docs")
    assert len(opener.requests) == 1
    assert clock.sleeps == []


@pytest.mark.parametrize(
    ("data", "content_type", "expected"),
    [
        (PDF, "", "pdf"),
        (PDF, "text/html", "pdf"),
        (HTML, "", "html"),
        (b"\n<!-- comment -->\n<html>", "", "html"),
        (b"<div>fragment</div>", "text/html; charset=utf-8", "html"),
    ],
)
def test_detect_format(data, content_type, expected):
    assert fetch.detect_format(data, content_type) == expected


def test_detect_format_recognizes_json_answers():
    assert fetch.detect_format(b'{"response": true}', "application/json") == "json"
    assert fetch.detect_format(b"  [ {\"a\": 1} ]") == "json"


def test_detect_format_does_not_trust_pdf_content_type():
    with pytest.raises(fetch.FetchError, match="не PDF, не DOCX, не JSON и не HTML"):
        fetch.detect_format(b"access denied", "application/pdf")


def _zip(members: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def test_detect_format_recognizes_word_by_archive_member():
    document = {"word/document.xml": "<w:document/>", "[Content_Types].xml": "<Types/>"}

    assert fetch.detect_format(_zip(document)) == "docx"
    with pytest.raises(fetch.FetchError):
        fetch.detect_format(_zip({"xl/workbook.xml": "<workbook/>"}))


def test_read_inbox_reports_missing_file(tmp_path):
    assert fetch.read_inbox(tmp_path / "missing.pdf") is None

    (tmp_path / "saved.pdf").write_bytes(PDF)

    assert fetch.read_inbox(tmp_path / "saved.pdf") == PDF
