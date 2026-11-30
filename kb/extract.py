"""Оригинал -> текст: PDF постранично, HTML без навигации, но со структурой, DOCX по абзацам,
JSON с отступами.

Текст попадает в git и в индекс RAG, поэтому он детерминированный: тот же файл
всегда даёт тот же текст. Структуру (заголовки, пункты списков, строки таблиц)
оставляем: по ней документ режется на смысловые части.
"""

import io
import json
import re
import urllib.parse
import xml.etree.ElementTree as ElementTree
import zipfile
from dataclasses import dataclass

from bs4 import BeautifulSoup, NavigableString, Tag
from pypdf import PdfReader
from pypdf.errors import PdfReadError


class ExtractError(Exception):
    """Текст не извлёкся; текст исключения — причина для журнала и сводки."""


@dataclass(slots=True)
class Extracted:
    text: str
    pages: int | None  # только для PDF


# Разметка и навигация сайта. Иначе каждая страница базы будет начинаться с меню.
# form, header и footer сюда не входят: они бывают обёрткой содержимого — ASP.NET оборачивает
# страницу в form, а заголовок страницы часто лежит в header. Кнопки и блоки с атрибутом hidden
# тоже остаются: вопросы FAQ и заголовки секций верстаются кнопками, ответы лежат скрытыми
_NOISE = ("script", "style", "noscript", "svg", "template", "nav", "aside", "iframe")
_HEADINGS = ("title", "h1", "h2", "h3", "h4", "h5", "h6")
# Форма остаётся, только если держит в себе такую долю содержимого: это обёртка страницы.
# Форма поиска, опроса или подписки — небольшой виджет внутри текста
_WRAPPER_SHARE = 0.5
# Шапка или подвал с таким числом ссылок и больше — навигация сайта, даже если внутри есть заголовки
_CHROME_LINKS = 5
# Границы блоков: до и после них перевод строки, текст внутри блока склеивается
_BLOCKS = _HEADINGS + (
    "address", "article", "blockquote", "br", "caption", "center", "dd", "div", "dl", "dt",
    "fieldset", "figcaption", "figure", "hr", "li", "main", "ol", "p", "pre", "section",
    "table", "tbody", "tfoot", "thead", "tr", "ul",
)
_LISTS = ("ol", "ul")
# Блоки, которые делают ячейку таблицы сложной; переносы строки внутри ячейки не в счёт
_CELL_BLOCKS = tuple(name for name in _BLOCKS if name not in ("br", "table", "tbody", "tfoot", "thead", "tr"))
_FILE_LINK = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".rtf", ".zip")


def extract(data: bytes, fmt: str, *, url: str = "", selector: str | None = None) -> Extracted:
    if fmt == "pdf":
        text, pages = pdf_text(data)
        return Extracted(text, pages)
    if fmt == "html":
        return Extracted(html_text(data, selector, url), None)
    if fmt == "docx":
        return Extracted(docx_text(data), None)
    if fmt == "json":
        return Extracted(json_text(data), None)
    raise ValueError(f"неизвестный формат {fmt!r}")


def json_text(data: bytes) -> str:
    """Ответ API с отступами. HTML внутри строковых полей (тексты правил) разворачивается в обычный текст."""
    return json.dumps(_expand_html(json.loads(data.decode("utf-8"))), ensure_ascii=False, indent=2)


def _expand_html(node):
    if isinstance(node, dict):
        return {key: _expand_html(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_expand_html(value) for value in node]
    if isinstance(node, str) and node.lstrip().startswith("<"):
        return html_text(node.encode("utf-8"))
    return node


def pdf_text(data: bytes) -> tuple[str, int]:
    """Возвращает текст и число страниц; страницы разделены пустой строкой."""
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = ["\n".join(_lines(page.extract_text() or "")) for page in reader.pages]
    except PdfReadError as e:
        raise ExtractError(f"PDF не прочитался: {e}") from e
    return "\n\n".join(pages), len(pages)


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def docx_text(data: bytes) -> str:
    """Текст документа Word из word/document.xml стандартной библиотекой: абзацы и строки таблиц."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        body = ElementTree.fromstring(archive.read("word/document.xml")).find(_W + "body")
    return "\n".join(_docx_lines(body))


def _docx_lines(parent: ElementTree.Element | None) -> list[str]:
    if parent is None:
        return []
    lines = []
    for block in parent:
        if block.tag == _W + "p":
            lines += _lines(_runs(block))
        elif block.tag == _W + "tbl":
            for row in block.iter(_W + "tr"):
                cells = [
                    " ".join(_runs(p) for p in cell.iter(_W + "p")).strip() for cell in row.findall(_W + "tc")
                ]
                if any(cells):
                    lines.append(" | ".join(cells))
        elif block.tag == _W + "sdt":  # блок содержимого: внутри те же абзацы и таблицы
            lines += _docx_lines(block.find(_W + "sdtContent"))
    return lines


def _runs(paragraph: ElementTree.Element) -> str:
    """Один абзац в Word разрезан на прогоны; это один текст, склеиваем без пробелов."""
    return "".join(node.text or "" for node in paragraph.iter(_W + "t"))


def html_text(data: bytes, selector: str | None = None, base_url: str = "") -> str:
    soup = BeautifulSoup(data, "html.parser")
    # Без селектора содержимое берём из main: в самой разметке это главный блок страницы,
    # меню и подвал остаются за его пределами
    root = soup.select_one(selector) if selector else (soup.find("main") or soup)
    if root is None:
        raise ExtractError(f"селектор {selector!r} ничего не нашёл на странице")
    # Шум убирается после выбора корня, и только внутри него: тег-обёртка не должен
    # уносить содержимое с собой
    _drop_noise(root)
    # Комментарии и объявления для bs4 тоже строки, причём многострочные: подписи CMS и условные
    # комментарии IE попали бы в текст при схлопывании пробелов
    for node in root.find_all(string=_is_comment):
        node.extract()
    _flatten_whitespace(root)
    _mark_file_links(root, base_url)
    _mark_rows(root)
    for tag in root.find_all(_BLOCKS):
        if tag.name == "br":
            tag.replace_with(NavigableString("\n"))
        else:
            tag.insert_before(NavigableString("\n" + _prefix(tag)))
            tag.insert_after(NavigableString("\n"))
    return "\n".join(_lines(root.get_text()))


def _drop_noise(root: Tag) -> None:
    """Убирает из содержимого разметку и навигацию сайта."""
    for tag in root.find_all(_NOISE):
        tag.decompose()
    size = max(1, len(root.get_text(strip=True)))
    for tag in root.find_all("form"):
        # Обёртка страницы держит в себе почти весь текст. Форма опроса со своими заголовками
        # и абзацами выглядит похоже, но составляет малую долю содержимого
        if len(tag.get_text(strip=True)) < size * _WRAPPER_SHARE:
            tag.decompose()
    for tag in root.find_all(("header", "footer")):
        if _is_site_chrome(tag):
            tag.decompose()


def _is_site_chrome(tag: Tag) -> bool:
    """Шапка или подвал сайта, а не заголовок раздела: в них нет заголовка или почти одни ссылки."""
    return tag.find(_HEADINGS) is None or len(tag.find_all("a")) > _CHROME_LINKS


def _mark_rows(root: Tag) -> None:
    """Простую строку таблицы склеивает в одну линию через « | », чтобы таблица сборов осталась таблицей.

    Если внутри ячеек есть абзацы, списки или вложенная таблица, склейка даёт кашу. Такая строка
    идёт по ячейкам, каждая с новой строки: например, адреса визовых центров, свёрстанные в две колонки.
    """
    for row in root.find_all("tr"):
        cells = row.find_all(("td", "th"), recursive=False)
        if not cells:
            continue
        simple = all(
            cell.find(_CELL_BLOCKS) is None and cell.find("table") is None for cell in cells
        )
        for cell in cells[1:]:
            cell.insert_before(NavigableString(" | " if simple else "\n"))
        if simple:
            for br in row.find_all("br"):
                br.replace_with(NavigableString(" "))


def _prefix(tag: Tag) -> str:
    """Маркер начала строки: у заголовка решётки, у пункта списка тире с отступом по вложенности."""
    if tag.name in _HEADINGS:
        level = 1 if tag.name == "title" else int(tag.name[1])
        return "#" * level + " "
    if tag.name == "li":
        depth = sum(parent.name in _LISTS for parent in tag.parents) - 1
        return "  " * depth + "- "
    return ""


def _is_comment(node) -> bool:
    # Обычный текст имеет ровно тип NavigableString, комментарии и объявления — его подклассы
    return type(node) is not NavigableString


def _flatten_whitespace(root: Tag) -> None:
    """Перенос строки в исходнике HTML — просто пробел. Убирает их до того, как появятся свои."""
    for node in root.find_all(string=True):
        if node.find_parent("pre") is None and re.search(r"[\r\n\t]", node):
            node.replace_with(NavigableString(re.sub(r"[\r\n\t]+", " ", node)))


def _mark_file_links(root: Tag, base_url: str) -> None:
    """Ссылки на файлы дублирует адресом: навигация уже вырезана, остались ссылки из текста."""
    for link in root.find_all("a", href=True):
        url = urllib.parse.urljoin(base_url, link["href"])
        if url.partition("?")[0].lower().endswith(_FILE_LINK):
            link.append(f" ({url})")


def _lines(text: str) -> list[str]:
    """Схлопывает лишние пробелы и убирает пустые строки. Отступ перед пунктом списка сохраняет."""
    result = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        bare = re.sub(r"\s+", " ", line).strip()
        if not bare.strip("#-| "):  # пустой заголовок или строка таблицы из одних разделителей
            continue
        if bare.startswith("- "):
            # Отступ считается до схлопывания пробелов: каждые два пробела — уровень списка
            bare = "  " * ((len(line) - len(line.lstrip(" "))) // 2) + bare
        result.append(bare)
    return result
