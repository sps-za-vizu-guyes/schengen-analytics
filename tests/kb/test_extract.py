import io
import json
import zipfile

import pytest

from kb import extract

PAGE = """<!doctype html>
<html><head><title>Документы</title><style>p { color: red }</style></head>
<body>
<nav><a href="/">Меню сайта</a></nav>
<header>Шапка сайта</header>
<main>
<h1>Необходимые документы</h1>
<script>document.write("скрипт")</script>
<p>Загранпаспорт, <b>действительный</b> ещё 3 месяца.
<a href="/files/list.pdf">Список</a> и <a href="/other-page">подробности</a>.</p>
<h2>Для несовершеннолетних</h2>
<ul>
  <li>Свидетельство о рождении<ul><li>Копия</li></ul></li>
  <li>Согласие родителя</li>
</ul>
<table><tr><th>Город</th><th>Сбор</th></tr><tr><td>Москва<br>Третьяковская</td><td>35&nbsp;€</td></tr></table>
<table>
<tr><th>Документ</th><th>Требования</th></tr>
<tr><td>Анкета</td><td><ul><li>Подписана</li><li>Заполнена</li></ul></td></tr>
</table>
</main>
<footer>© 2026</footer>
</body></html>
"""

EXPECTED = """\
# Необходимые документы
Загранпаспорт, действительный ещё 3 месяца. Список (https://italyvms.com/files/list.pdf) и подробности.
## Для несовершеннолетних
- Свидетельство о рождении
  - Копия
- Согласие родителя
Город | Сбор
Москва Третьяковская | 35 €
Документ | Требования
Анкета
- Подписана
- Заполнена"""


def test_html_text_keeps_structure_and_drops_navigation():
    text = extract.html_text(PAGE.encode("utf-8"), base_url="https://italyvms.com/docs/")

    assert text == EXPECTED


def test_html_text_ignores_comments_and_doctype():
    page = (
        "<!-- This website is powered by TYPO3\ninspiring people to share\n-->\n"
        "<!doctype html>\n<html><head><meta charset=\"utf-8\"></head><body>\n"
        "<!--[if lte IE 8]><div class=\"alert\">ВНИМАНИЕ,\nустаревший браузер</div><![endif]-->\n"
        "<p>Текст</p></body></html>"
    )

    assert extract.html_text(page.encode()) == "Текст"


def test_html_text_defaults_to_main_content():
    page = (
        "<html><head><title>Страница</title></head><body><div id=\"menu\">Меню сайта</div>"
        "<main><p>Документы</p></main><div id=\"footer\">Подвал</div></body></html>"
    )

    assert extract.html_text(page.encode()) == "Документы"


def test_html_text_keeps_main_wrapped_in_form():
    # ASP.NET оборачивает страницу в form: содержимое внутри формы не должно пропадать
    page = "<form id='aspnetForm'><main><h1>Docs</h1><p>Passport and photo</p></main></form>"

    assert extract.html_text(page.encode()) == "# Docs\nPassport and photo"


def test_html_text_keeps_heading_of_section_header():
    page = "<article><header><h1>Visa fee</h1></header><p>90 EUR</p></article>"

    assert extract.html_text(page.encode()) == "# Visa fee\n90 EUR"


def test_html_text_keeps_title_inside_selected_container():
    page = (
        "<body><div id='menu'>Меню сайта</div><div id='content'>"
        "<header><h1>Виза</h1><p>Паспорт</p></header><p>Анкета</p></div></body>"
    )

    assert extract.html_text(page.encode(), selector="#content") == "# Виза\nПаспорт\nАнкета"


def test_html_text_keeps_form_wrapping_content_inside_container():
    page = (
        "<body><div id='content'>"
        "<form id='aspnetForm'><h1>Docs</h1><p>Passport and photo</p></form></div></body>"
    )

    assert extract.html_text(page.encode(), selector="#content") == "# Docs\nPassport and photo"


def test_html_text_drops_feedback_form_inside_content():
    # У формы опроса есть и заголовки, и абзацы; от обёртки страницы её отличает доля в тексте
    content = "".join(
        f"<p>Пункт {n}: паспорт, фото, анкета, страховой полис, подтверждение проживания.</p>"
        for n in range(1, 9)
    )
    page = (
        f"<main><h1>Виза</h1>{content}<form action='#'>"
        "<h3>Была ли страница полезна?</h3><p>Оцените страницу</p>"
        "<input name='mail'><button type='submit'>Отправить</button></form></main>"
    )

    expected = "# Виза\n" + "\n".join(
        f"Пункт {n}: паспорт, фото, анкета, страховой полис, подтверждение проживания." for n in range(1, 9)
    )
    assert extract.html_text(page.encode()) == expected


def test_html_text_drops_form_that_has_only_fields():
    page = (
        "<main><h1>Документы</h1><form action='/search'><label>Поиск</label><input name='q'>"
        "<button>Найти</button></form><p>Паспорт</p></main>"
    )

    assert extract.html_text(page.encode()) == "# Документы\nПаспорт"


def test_html_text_drops_site_footer_full_of_links():
    links = "".join(f"<a href='/page{n}'>Ссылка {n}</a>" for n in range(6))
    page = f"<html><body><p>Документы</p><footer><h4>Полезные ссылки</h4>{links}</footer></body></html>"

    assert extract.html_text(page.encode()) == "Документы"


def test_html_text_keeps_small_footer_with_contacts():
    page = (
        "<html><body><p>Документы</p><footer><h2>Контакты</h2>"
        "<address>Москва, Большая Никитская</address></footer></body></html>"
    )

    assert extract.html_text(page.encode()) == "Документы\n## Контакты\nМосква, Большая Никитская"


def test_html_text_keeps_row_with_nested_table_by_cells():
    page = (
        "<main><table><tr><td>Город</td><td>Адрес</td></tr>"
        "<tr><td>Москва</td><td><table><tr><td>улица Лесная, 1</td><td>пн–пт</td></tr></table></td></tr>"
        "</table></main>"
    )

    assert extract.html_text(page.encode()) == "Город | Адрес\nМосква\nулица Лесная, 1 | пн–пт"


_WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_PARAGRAPH = "<w:p><w:r><w:t>{}</w:t></w:r></w:p>"


def _docx(body: str) -> bytes:
    """Минимальный DOCX: zip-архив с word/document.xml. Тесту не нужен бинарный файл в репозитории."""
    document = f'<w:document xmlns:w="{_WORD_NS}"><w:body>{body}</w:body></w:document>'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", document)
    return buffer.getvalue()


def test_docx_text_reads_paragraphs_and_tables():
    body = (
        _PARAGRAPH.format("Заголовок")
        + "<w:sdt><w:sdtContent>" + _PARAGRAPH.format("Блок содержимого") + "</w:sdtContent></w:sdt>"
        + "<w:tbl><w:tr><w:tc>" + _PARAGRAPH.format("Город") + "</w:tc>"
        + "<w:tc>" + _PARAGRAPH.format("Сбор") + "</w:tc></w:tr></w:tbl>"
    )

    expected = "Заголовок\nБлок содержимого\nГород | Сбор"
    assert extract.extract(_docx(body), "docx") == extract.Extracted(expected, None)


def test_json_text_indents_and_unwraps_html():
    payload = '{"response": "<p><strong>Please note</strong>: 80 €</p>", "message": 216}'.encode()

    expected = json.dumps({"response": "Please note: 80 €", "message": 216}, ensure_ascii=False, indent=2)
    assert extract.extract(payload, "json") == extract.Extracted(expected, None)


def test_json_text_rejects_broken_answer():
    with pytest.raises(ValueError):
        extract.extract(b"{not json", "json")


def test_html_text_reads_windows_1251():
    page = '<html><head><meta charset="windows-1251"></head><body><p>Необходимые документы</p></body></html>'

    assert extract.html_text(page.encode("cp1251")) == "Необходимые документы"


def test_html_text_can_be_limited_to_content_container():
    page = "<html><body><article><p>Первый</p></article><article><p>Второй</p></article></body></html>"

    assert extract.html_text(page.encode(), selector="article") == "Первый"


def test_html_text_reports_missing_selector():
    with pytest.raises(extract.ExtractError, match="'#content'"):
        extract.html_text("<html><body><p>Текст</p></body></html>".encode(), selector="#content")


def _pdf(*lines):
    """Минимальный одностраничный PDF с текстом: тесту не нужен бинарный файл в репозитории."""
    stream = "".join(f"BT /F1 12 Tf 20 {700 - 20 * n} Td ({line}) Tj ET\n" for n, line in enumerate(lines))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}endstream".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    pdf += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    pdf += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(pdf)


def test_pdf_text_reads_pages():
    text, pages = extract.pdf_text(_pdf("Hello visa", "Second line"))

    assert (text, pages) == ("Hello visa\nSecond line", 1)


def test_pdf_text_rejects_broken_file():
    with pytest.raises(extract.ExtractError, match="PDF не прочитался"):
        extract.pdf_text(b"%PDF-1.4 broken")


def test_extract_dispatches_by_format():
    html = extract.extract("<html><body><p>Документы</p></body></html>".encode(), "html")

    assert html == extract.Extracted("Документы", None)
    with pytest.raises(ValueError):
        extract.extract(b"", "doc")
