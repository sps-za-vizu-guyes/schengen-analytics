"""Render the four statistical populations, country tables and provenance.

Uses only local, verified evidence. Population layers remain separate throughout.
"""
from __future__ import annotations

import csv
import hashlib
import html
import json
import math
import os
import textwrap
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pypdfium2 as pdfium
from reportlab.graphics import renderPDF
from reportlab.graphics.shapes import Circle, Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/processed/eu/comprehensive"
FIG = OUT / "figures"
PDF = ROOT / "output/pdf/eu_visa_trends_2009_2025_report.pdf"
MD = ROOT / "docs/research/eu_visa_trends_2009_2025_report.md"
TMP = ROOT / "tmp/pdfs/comprehensive"
FONT = os.environ.get("VISA_FONT_REGULAR", "/System/Library/Fonts/Supplemental/Arial.ttf")
pdfmetrics.registerFont(TTFont("Arial", FONT))
pdfmetrics.registerFont(TTFont("ArialBold", os.environ.get("VISA_FONT_BOLD", "/System/Library/Fonts/Supplemental/Arial Bold.ttf")))
INK, MUTED, GRID = "#183042", "#607789", "#dde6ed"
BLUE, GREEN, RED, GOLD = "#286eb5", "#087e76", "#bb4255", "#cc8a20"
COLORS = {"applications": BLUE, "visas_issued": GREEN, "not_issued": RED,
          "refusals": RED, "positive_decisions": "#865ca6", "negative_decisions": GOLD}
LABELS = {"applications": "Заявления", "visas_issued": "Выдачи", "not_issued": "Не выдано",
          "refusals": "Отказы", "positive_decisions": "Положительные решения", "negative_decisions": "Отрицательные решения"}
COUNTRIES = {"AT":"Австрия","BE":"Бельгия","BG":"Болгария","HR":"Хорватия","CZ":"Чехия","DK":"Дания",
 "EE":"Эстония","FI":"Финляндия","FR":"Франция","DE":"Германия","GR":"Греция","HU":"Венгрия",
 "IS":"Исландия","IT":"Италия","LV":"Латвия","LI":"Лихтенштейн","LT":"Литва","LU":"Люксембург",
 "MT":"Мальта","NL":"Нидерланды","NO":"Норвегия","PL":"Польша","PT":"Португалия","RO":"Румыния",
 "SK":"Словакия","SI":"Словения","ES":"Испания","SE":"Швеция","CH":"Швейцария"}
ORDER = sorted(COUNTRIES, key=lambda c: COUNTRIES[c])


def read(stem):
    with (OUT / f"{stem}.csv").open(encoding="utf-8-sig", newline="") as f:
        result = list(csv.DictReader(f))
    for r in result:
        if "year" in r:
            r["year"] = int(r["year"])
            r["value"] = float(r["value"]) if r["value"] else None
            for k in ["input_record_ids", "flags"]:
                r[k] = json.loads(r[k] or "[]")
    return result


def fmt(n):
    if n is None:
        return "-"
    if isinstance(n, str):
        return n
    return f"{n:,.0f}".replace(",", " ")


def text(d, x, y, s, size=16, color=INK, bold=False):
    d.add(String(x, y, str(s), fontName="ArialBold" if bold else "Arial", fontSize=size, fillColor=colors.HexColor(color)))


def figure(title, subtitle="", width=1150, height=650):
    d = Drawing(width, height)
    d.add(Rect(0, 0, width, height, fillColor=colors.white, strokeColor=None))
    text(d, 30, height - 37, title, 25, bold=True)
    text(d, 30, height - 65, subtitle, 14, MUTED)
    return d


def ticks(maximum):
    if maximum <= 0:
        return [0, 1]
    raw = maximum / 4
    power = 10 ** math.floor(math.log10(raw))
    step = next(n * power for n in [1, 2, 2.5, 5, 10] if n * power >= raw)
    return [i * step for i in range(math.ceil(maximum / step) + 1)]


def plot(d, box, title, series, no_data="Нет наблюдений в этом разрезе"):
    x, y, w, h = box
    text(d, x, y + h + 23, title, 16, bold=True)
    values = [r["value"] for _, rows in series for r in rows if r["value"] is not None]
    for year in [2009, 2013, 2017, 2021, 2025]:
        xx = x + (year + .5 - 2009) / 17 * w
        text(d, xx - 20, y - 25, str(year), 15, MUTED)
    if not values:
        text(d, x + 12, y + h / 2, no_data, 15, MUTED)
        return []
    ts = ticks(max(values)); top = ts[-1] or 1
    for v in ts:
        yy = y + v / top * h
        d.add(Line(x, yy, x + w, yy, strokeColor=colors.HexColor(GRID), strokeWidth=.8))
        text(d, x - 93, yy - 5, fmt(v), 14, MUTED)
    ids = []
    legend_x = x
    for key, rows in series:
        color = COLORS.get(key, BLUE)
        d.add(Line(legend_x, y + h + 5, legend_x + 18, y + h + 5, strokeColor=colors.HexColor(color), strokeWidth=2))
        label = LABELS.get(key, key)
        text(d, legend_x + 23, y + h + 1, label, 14, MUTED)
        legend_x += max(145, len(label) * 8 + 45)
        previous = None
        for r in sorted(rows, key=lambda r: (r["year"], r.get("period_start") or "")):
            if r["value"] is None:
                previous = None
                continue
            full = str(r.get("full_year")).lower() == "true"
            xf = r["year"] + .5
            if not full and r.get("period_start") and r.get("period_end"):
                start = date.fromisoformat(r["period_start"]); end = date.fromisoformat(r["period_end"])
                mid = start + (end-start)/2
                xf = r["year"] + (mid-date(r["year"],1,1)).days / (date(r["year"]+1,1,1)-date(r["year"],1,1)).days
            xx = x + (xf - 2009) / 17 * w
            yy = y + r["value"] / top * h
            if previous and full and previous["full"] and r["year"] == previous["year"] + 1 and r["visa_scope"] == previous["scope"] and r.get("analysis_series_id") == previous["series"]:
                d.add(Line(previous["x"], previous["y"], xx, yy, strokeColor=colors.HexColor(color), strokeWidth=2))
            if full:
                d.add(Circle(xx, yy, 3.6, fillColor=colors.HexColor(color), strokeColor=colors.white, strokeWidth=.7))
            else:
                d.add(Polygon([xx, yy + 5, xx - 5, yy - 4, xx + 5, yy - 4], fillColor=colors.white, strokeColor=colors.HexColor(color), strokeWidth=1.5))
            previous = {"x": xx, "y": yy, "year": r["year"], "scope": r["visa_scope"], "full": full, "series":r.get("analysis_series_id")}
            ids.append(r["record_id"])
    return ids


def save(d, stem, record):
    path = FIG / f"{stem}.png"
    temp = TMP / f"{stem}.pdf"
    renderPDF.drawToFile(d, str(temp))
    page = pdfium.PdfDocument(str(temp))[0]
    page.render(scale=1.4).to_pil().save(path)
    record.update(figure_id=stem, file=str(path.relative_to(ROOT)), png_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    FIGURES.append(record)
    return path


def geo_series(cc, metric, scope="C_uniform"):
    return [r for r in STAT if r["layer"] == "consulates_in_russia" and r["issuer_country"] == cc and r["visa_scope"] == scope and r["metric_normalized"] == metric and r["granularity"] == "issuer_total"]


def geo_value(cc, year, metric, scope="C_uniform"):
    rows = [r for r in geo_series(cc, metric, scope) if r["year"] == year]
    if len(rows) > 1:
        # Separate national and Schengen periods/scopes must not share this view.
        raise ValueError((cc, year, metric, scope, [r["record_id"] for r in rows]))
    return rows[0] if rows else None


def citizen_series(cc):
    # These are the earlier selected source series; Austrian consulate details
    # retain their original heatmaps rather than inventing a national total.
    rr = [r for r in OBS if r["layer"] == "citizenship_short_stay" and r["issuer_country"] == cc and r["granularity"] not in ["consulate", "consulate_total"]]
    if cc == "ES":
        rr = [r for r in OBS if r["issuer_country"] == "ES" and r["use_status"] == "preferred" and r["visa_scope"] == "C_total_including_LTV"]
    grouped = defaultdict(list)
    for r in rr:
        if r["metric_normalized"] in COLORS:
            grouped[r["metric_normalized"]].append(r)
    return list(grouped.items())


def pct(a, b):
    return None if a is None or not b else (a / b - 1) * 100


def main():
    global OBS, STAT, FIGURES
    FIG.mkdir(parents=True, exist_ok=True); TMP.mkdir(parents=True, exist_ok=True)
    OBS = read("comprehensive_observations"); STAT = read("comprehensive_country_statistics")
    meta = json.loads((OUT / "collection.metadata.json").read_text())
    old = json.loads((ROOT / "data/processed/eu/trends_2009_2025/plot_manifest.json").read_text())
    FIGURES = []; country_figures = {}; country_changes = {}
    for cc in ORDER:
        d = figure(COUNTRIES[cc], "2009-2025. Верх: место подачи. Низ: гражданство РФ. Эти ряды не складываются.")
        geo = [(m, geo_series(cc, m)) for m in ["applications", "visas_issued", "not_issued"]]
        topids = plot(d, (110, 360, 990, 165), "Консульства в России - все гражданства, uniform C", geo)
        lowerids = plot(d, (110, 92, 990, 155), "Граждане РФ - опубликованные категории и охват источников", citizen_series(cc),
            "Австрия: см. отдельные теплокарты 52 постов" if cc == "AT" else "В прежнем отборе подходящего числового ряда нет")
        text(d, 30, 20, "Пустое место - нет значения; треугольник - неполный период. LTV и старые A/B/C/D категории - в таблицах/CSV.", 12, MUTED)
        country_figures[cc] = save(d, f"country_{cc}", {"issuer_country": cc, "geography_statistic_ids": topids, "citizenship_observation_ids": lowerids})
        change_rows = []
        for metric in ["applications", "visas_issued", "not_issued"]:
            a = geo_value(cc,2024,metric); b = geo_value(cc,2025,metric)
            if a and b and a['value'] is not None and b['value'] is not None and a['value'] and a['full_year']=='true' and b['full_year']=='true':
                change_rows.append({'metric':metric,'from_statistic_id':a['record_id'],'to_statistic_id':b['record_id'],
                    'from_value':a['value'],'to_value':b['value'],'percent_change':pct(b['value'],a['value'])})
        country_changes[cc] = change_rows

    overall = {}
    for metric in ["applications", "visas_issued", "not_issued"]:
        series = []
        for y in range(2009, 2026):
            rr = [r for r in STAT if r["layer"] == "consulates_in_russia" and r["issuer_country"] == "SCHENGEN" and r["year"] == y and r["visa_scope"] == "C_uniform" and r["metric_normalized"] == metric]
            selected = next((r for r in rr if r["use_status"] == "control_total"), None) or next((r for r in rr if r["use_status"] == "preferred"), None)
            if selected:
                series.append(selected)
        overall[metric] = series
    d = figure("Подачи в России: общий ряд", "Все гражданства, консульства стран Шенгена в России. Гражданство из этого ряда не определяется.", height=580)
    ids = plot(d, (115, 80, 985, 350), "Uniform C - заявления, выдачи и невыдачи", list(overall.items()))
    text(d, 30, 20, "2013: опубликованный итог расходится с деталями на 80 заявлений и 1 невыдачу; варианты сохранены отдельно.", 12, MUTED)
    overview = save(d, "overview", {"statistic_ids": ids})

    d = figure("Покрытие двух разрезов", "Левая клетка: uniform C по месту подачи в России. Правая: любая метрика прежнего отбора по гражданству РФ.", height=830)
    cells = []
    for j, year in enumerate(range(2009, 2026)):
        text(d, 245 + j * 50, 725, str(year), 10, MUTED)
    for i, cc in enumerate(ORDER):
        y = 700 - i * 22
        text(d, 25, y + 2, COUNTRIES[cc], 12)
        for j, year in enumerate(range(2009, 2026)):
            a = any(r["value"] is not None for m in ["applications", "visas_issued", "not_issued"] for r in geo_series(cc, m) if r["year"] == year)
            b = any(r["layer"] == "citizenship_short_stay" and r["issuer_country"] == cc and r["year"] == year for r in OBS)
            for offset, exists, color in [(0, a, BLUE), (18, b, GREEN)]:
                d.add(Rect(245 + j * 50 + offset, y, 15, 15, fillColor=colors.HexColor(color if exists else "#eef2f5"), strokeColor=None))
            cells.append({"issuer_country": cc, "year": year, "geography_available": a, "citizenship_available": b})
    coverage = save(d, "coverage", {"cells": cells})

    border = [r for r in STAT if r["layer"] == "border_all_nationalities" and r["issuer_country"] in COUNTRIES and r["metric_normalized"] == "visas_issued" and r["visa_scope"] == "C_uniform" and r["year"] == 2025 and r["value"] is not None]
    border.sort(key=lambda r: r["value"], reverse=True)
    d = figure("Выдачи на границе, 2025", "Все гражданства. Все 28 опубликованных страновых итогов uniform C; российское гражданство не выделено.", height=850)
    maximum = max((r["value"] for r in border), default=1) or 1
    for i, r in enumerate(border):
        y = 730 - i * 24
        text(d, 25, y, COUNTRIES.get(r["issuer_country"], r["issuer_country"]), 13)
        d.add(Rect(220, y - 2, 730 * r["value"] / maximum, 14, fillColor=colors.HexColor(BLUE), strokeColor=None))
        text(d, 960, y, fmt(r["value"]), 12)
    borderfig = save(d, "border_2025", {"statistic_ids": [r["record_id"] for r in border]})

    fr = [r for r in STAT if r["issuer_country"] == "FR" and r["population_basis"] == "citizenship" and r["visa_scope"] == "all_types_not_short_stay" and r["metric_normalized"] == "visas_issued"]
    d = figure("Возвращённый национальный контекст", "Франция: граждане РФ, выдачи всех типов виз вместе. Долгосрочные визы входят в этот показатель.", height=520)
    ids = plot(d, (110, 75, 990, 290), "Выдачи всех типов - самостоятельный ряд", [("visas_issued", fr)])
    contextfig = save(d, "context_FR_all_types", {"statistic_ids": ids})

    # Narrative values are selected from the exact statistic IDs plotted above.
    allvalues = {(m, r["year"]): r["value"] for m, rr in overall.items() for r in rr}
    v25 = allvalues.get(("applications", 2025)); v24 = allvalues.get(("applications", 2024)); v19 = allvalues.get(("applications", 2019))
    countgeo = len({(r["issuer_country"],r["year"]) for r in STAT if r["layer"] == "consulates_in_russia" and r["issuer_country"] in COUNTRIES and r["visa_scope"] == "C_uniform" and r["value"] is not None})
    ccount = Counter(r["layer"] for r in OBS)
    NUMERIC = sum(r["value"] is not None for r in OBS)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="Ru", fontName="Arial", fontSize=9, leading=13, textColor=colors.HexColor(INK), spaceAfter=7))
    styles.add(ParagraphStyle(name="RuSmall", parent=styles["Ru"], fontSize=7.4, leading=10, spaceAfter=4))
    styles.add(ParagraphStyle(name="RuTitle", fontName="ArialBold", fontSize=21, leading=26, spaceAfter=15, textColor=colors.HexColor(INK)))
    styles.add(ParagraphStyle(name="RuH", fontName="ArialBold", fontSize=14, leading=18, spaceAfter=10, textColor=colors.HexColor(INK)))
    story = []; md = []
    def p(s, style="Ru"):
        story.append(Paragraph(s, styles[style]))
    def heading(s):
        p(s, "RuH"); md.append("\n## " + s + "\n")
    def para(s):
        p(html.escape(s)); md.append(s + "\n")
    def img(path, height=None):
        from PIL import Image as PILImage
        im = PILImage.open(path); w = 523; h = w * im.height / im.width
        story.append(Image(str(path), width=w, height=h))
        md.append(f"![График](<{os.path.relpath(path, MD.parent).replace(os.sep, '/') }>)\n")
    def table(headers, rows, widths, font=7.3):
        matrix = [[Paragraph(html.escape(str(v)), styles["RuSmall"]) for v in headers]]
        matrix += [[Paragraph(html.escape(str(v)), styles["RuSmall"]) for v in rr] for rr in rows]
        t = Table(matrix, colWidths=widths, repeatRows=1, hAlign="LEFT")
        t.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,0), colors.HexColor("#e8f0f5")),
            ("VALIGN", (0,0), (-1,-1), "TOP"), ("LEFTPADDING", (0,0), (-1,-1), 5),
            ("RIGHTPADDING", (0,0), (-1,-1), 5), ("TOPPADDING", (0,0), (-1,-1), 2),
            ("BOTTOMPADDING", (0,0), (-1,-1), 1), ("LINEBELOW", (0,0), (-1,0), .7, colors.HexColor(GRID))]))
        story.append(t)
        md.append("| " + " | ".join(headers) + " |\n|" + "|".join(["---"] * len(headers)) + "|")
        md.extend("| " + " | ".join(map(str, rr)) + " |" for rr in rows); md.append("")
    p("Визовая статистика 2009-2025:<br/>гражданство и место подачи", "RuTitle")
    md.append("# Визовая статистика 2009-2025: гражданство и место подачи\n")
    para("Обновлено 28 октября 2026 года. Включены числовые слои всех ранее собранных источников, относящиеся к теме: граждане РФ, консульства в России, пограничные выдачи всех гражданств и национальные категории другого охвата. Полные мировые консульские таблицы остаются в исходниках; здесь извлечён российский географический срез.")
    para(f"В реестре {fmt(len(OBS))} строк доказательств, из них {fmt(NUMERIC)} числовых; {fmt(len(STAT))} строк страновых показателей, включая неполные и отсутствующие значения. Объём строк отражает детализацию, а не число независимых временных рядов. Стран с хотя бы одним uniform-C показателем консульств в России: {len({r['issuer_country'] for r in STAT if r['layer']=='consulates_in_russia' and r['issuer_country'] in COUNTRIES and r['visa_scope']=='C_uniform' and r['value'] is not None})}; покрыто {countgeo} из 493 сочетаний страна-год.")
    if v25 is not None and v24 and v19:
        para(f"По опубликованному российскому географическому срезу в 2025 году подано {fmt(v25)} заявлений uniform C: {pct(v25,v24):+.1f}% к 2024 и {pct(v25,v19):+.1f}% к 2019. Это подача в России, а не число обращений всех граждан РФ по миру. Выдано uniform C: {fmt(allvalues.get(('visas_issued',2025)))}; не выдано: {fmt(allvalues.get(('not_issued',2025)))}.")
    img(overview)
    p("Не выдано (not issued) включает отказы и прекращённое рассмотрение. Его нельзя подписывать точным числом отказов. Заявления и решения могут относиться к разным потокам дел; разность не равна отказам.", "RuSmall")
    story.append(PageBreak())
    heading("Охват и правила чтения")
    table(["Слой", "Строк", "Что измеряет"], [
        ["Гражданство РФ / прежний отбор", fmt(ccount['citizenship_short_stay']), "РФ-гражданство; разные национальные категории, периоды и ограничения"],
        ["Консульства в России", fmt(ccount['consulates_in_russia']), "Все гражданства; uniform C, LTV и исторические категории; есть пустые ячейки"],
        ["Пограничные пункты", fmt(ccount['border_all_nationalities']), "Все гражданства; детализация и опубликованные страновые итоги"],
        ["Другие национальные показатели", fmt(ccount['national_other']), "Все типы, D, FTD/FRTD, цели, подкатегории, версии и неоднозначный контекст"]], [140,55,328])
    para("Слои не суммируются друг с другом. Итоги и их компоненты, uniform C и MEV-подмножества, годовые и месячные строки, разные редакции одного отчёта не складываются. В CSV для этого есть population_basis, visa_scope, aggregation_role, use_status и parent_record_ids. Пропуск оставлен пустым; буквальный ноль сохранён только из источника.")
    para("В верхних панелях стран показан только uniform C по месту подачи. LTV дан отдельно в числовой таблице. В нижних панелях - прежний отбор по гражданству РФ с исходными оговорками. Верх и низ имеют самостоятельные шкалы. Подкатегории, смешанные A/B/C, D и другие цели доступны в расширенных CSV.")
    img(coverage)
    story.append(PageBreak())
    heading("Италия, Греция и Венгрия: теперь есть географический ряд")
    rows = []
    for cc in ["IT", "GR", "HU"]:
        a = geo_value(cc, 2019, "applications"); b = geo_value(cc, 2025, "applications")
        c = geo_value(cc, 2025, "visas_issued"); e = geo_value(cc, 2025, "not_issued")
        rows.append([COUNTRIES[cc],fmt(a and a['value']),fmt(b and b['value']),fmt(c and c['value']),fmt(e and e['value'])])
    table(["Страна", "Заявления 2019", "Заявления 2025", "Выдачи C 2025", "Не выдано C 2025"],rows,[90,105,110,110,108])
    para("Это строки консульств, расположенных в России; гражданство РФ не установлено. Они заполняют географический слой по этим странам, сохраняя пробел в требуемом совместном разрезе гражданство РФ × короткая виза × исход. Нельзя описывать их как восстановленную статистику всех граждан РФ.")
    para("Сопоставления 2009-2025 учитывают изменения классификации: в 2009 часть итогов включает A/B/C; с 2010 изменён состав категорий. Болгария и Румыния в 2024 разделены на национальный Q1 и шенгенский период после 31 марта по формулировке таблицы. Хорватия до 2023 - национальный режим. Лихтенштейн представлен Швейцарией: отсутствие собственной строки не равно нулю. Кипр сохранён в CSV как дополнительная национальная серия и не включён в графики 29 стран Шенгена.")
    para("За 2013 год опубликованный Russia total меньше суммы консульств на 80 заявлений и 1 невыдачу. В общем графике выбран опубликованный итог; в страновых таблицах - суммы непересекающихся консульских строк. Оба варианта доступны в CSV; конфликт не исправлен предположением.")
    for cc in ORDER:
        story.append(PageBreak()); heading(COUNTRIES[cc])
        changes=country_changes[cc]
        if changes:
            para("Консульства в России, 2024 → 2025: "+"; ".join(f"{LABELS[r['metric']].lower()} {fmt(r['from_value'])} → {fmt(r['to_value'])} ({r['percent_change']:+.1f}%)" for r in changes)+". Все гражданства, uniform C.")
        img(country_figures[cc])
        notes = old.get("country_notes", {}).get(cc, {})
        if isinstance(notes, dict):
            note = " ".join(notes.get("scope_notes_ru", []) + notes.get("methodology_notes_ru", []))
        else:
            note = str(notes)
        if note:
            p("Примечания к прежнему ряду гражданства РФ: "+html.escape(note), "RuSmall")
        rows = []
        for year in range(2009,2026):
            cells = []
            for metric, scope in [("applications","C_uniform"),("visas_issued","C_uniform"),("visas_issued","LTV"),("not_issued","C_uniform")]:
                r = geo_value(cc,year,metric,scope)
                cells.append(fmt(r and r['value']) + ("*" if r and r['full_year'] != 'true' else ""))
            rows.append([str(year),*cells])
        table(["Год", "Заявления C в РФ", "Выдано uniform C", "Выдано LTV", "Не выдано C"],rows,[42,127,127,108,119])
        p("Числа таблицы: все гражданства, консульства в России. * Неполный период. '-' = значение отсутствует, а не ноль. Для 2009-2010 невыдачи A/B/C не подставляются вместо C. Точные исходные ячейки и входы сумм - в comprehensive_country_statistics.csv.","RuSmall")
        paths=sorted({r['source_url'] for r in STAT if r['layer']=='consulates_in_russia' and r['issuer_country']==cc and r['source_url']})
        if paths:
            p('Источники: ежегодные таблицы ЕК; <link href="'+html.escape(paths[-1],quote=True)+'">пример исходной книги</link>. Полный список URL и ячеек - в реестре источников.',"RuSmall")
    story.append(PageBreak()); heading("Другие категории и национальные показатели");img(contextfig)
    para("Раньше этот ряд Франции был исключён из анализа коротких виз: теперь все типы представлены отдельной серией по гражданству РФ. Использована более поздняя таблица от 30.06.2026; за 2024 сохранено исправленное 141 448, прежние 141 458 остаются в аудите как superseded.")
    para("Другие включённые категории: D Литвы, Латвии, Португалии и Румынии; FTD/FRTD Литвы; общие и целевые показатели Франции; исторические географические данные Италии и Греции; общие показатели Лихтенштейна и Словении. Неоднозначные данные Люксембурга и учебные VN Италии помечены ambiguous_population и не включены в подтверждённый ряд гражданства РФ.")
    national = [r for r in STAT if r['layer']=='national_other']
    table(["Страна", "Строк страновых показателей", "Наличие по годам"], [[COUNTRIES.get(c,c),str(len(rr)),', '.join(map(str,sorted({r['year'] for r in rr})))] for c in sorted({r['issuer_country'] for r in national}) for rr in [[r for r in national if r['issuer_country']==c]]], [110,150,263])
    story.append(PageBreak());heading("Пограничная статистика - все гражданства");img(borderfig)
    para("Сохранены все числовые пограничные строки из 13 таблиц ЕК за 2013-2025, включая аэропорты, порты и опубликованные итоги стран. 306 повторных публикаций ведущих пунктов из сводок помечены duplicate_publication. Они не добавляются к исходной детализации. Пустые результаты формул сохранены в метаданных, нули не выдуманы.")
    para("Этот слой показывает канал выдачи на границе и не используется для оценки российского гражданства или отказов в консульствах. Доля невыдачи публикуется как ratio; в исходниках встречаются неверные подписи годов отдельных итогов - они отмечены в реестре извлечения.")
    story.append(PageBreak());heading("Файлы для анализа и воспроизводимость")
    for filename, desc in [("comprehensive_country_statistics.csv","Страновые показатели: отдельные категории, периоды и слои; суммы имеют входные IDs и формулу."),("comprehensive_observations.csv","Полная детализация, прежние исключения, версии и явные пропуски; таблица не предназначена для безусловного SUM."),("comprehensive_sources.csv","Реестр всех стадий сбора, файлы, URL, SHA и количество использованных наблюдений.")]:
        p('<b>'+filename+'</b>: '+desc)
        md.append(f"[{filename}](<{os.path.relpath(OUT/filename, MD.parent).replace(os.sep, '/') }>) - {desc}\n")
    para("Исходные 751 записи и прежний отбор 599 строк сохранены без изменения. Новый реестр возвращает все 165 исключений с отметками subset/context/superseded/preferred; 32 испанских компонента связаны с опубликованными C+LTV итогами. Прошлые графики гражданства РФ, включая теплокарты Австрии, сохранены в data/processed/eu/trends_2009_2025.")
    para("Новый отчёт не заявляет извлечение каждой числовой ячейки всех мировых таблиц: консульский архив ЕК использован для российского места подачи; национальные документы - для визовых показателей, связанных с РФ, и явно обозначенного общего контекста. Текстовые каталоги, правовые документы и недоступные приложения остаются источниками методологии или поиска, не числовыми наблюдениями.")
    relevant = {(r['source_file'],r['source_url']) for r in STAT if r.get('source_file') and r.get('source_url')}
    heading("Исходные файлы страновых показателей")
    for i,(file,url) in enumerate(sorted(relevant),1):
        p(f'{i}. '+html.escape(file)+'<br/><link href="'+html.escape(url,quote=True)+'">'+html.escape(url)+'</link>',"RuSmall")
        md.append(f"{i}. [{file}]({url})\n")

    def footer(canvas, doc):
        canvas.setFont("Arial",8);canvas.setFillColor(colors.HexColor(MUTED))
        canvas.drawString(36,22,"Визовая статистика: гражданство / место подачи / другие категории")
        canvas.drawRightString(A4[0]-36,22,str(doc.page))
    doc = SimpleDocTemplate(str(PDF),pagesize=A4,leftMargin=36,rightMargin=36,topMargin=32,bottomMargin=38,
        title="Визовая статистика 2009-2025: гражданство и место подачи",author="Schengen Analytics")
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
    MD.write_text("\n".join(md).rstrip()+"\n")
    manifest = {"created_on":"2026-10-28","figures":FIGURES,"counts":meta['counts'],
        "geographic_country_year_pairs":countgeo,"overall_statistic_ids":{k:[r['record_id'] for r in rr] for k,rr in overall.items()},
        "display_policy":{"missing_is_not_zero":True,"not_issued_is_not_refusals":True,"layers_not_additive":True,
                          "geographic_slice":"consulates located in Russia; all citizenships", "full_world_tables_extracted":False},
        "collection_metadata_sha256":hashlib.sha256((OUT/'collection.metadata.json').read_bytes()).hexdigest(),
        "earlier_citizenship_charts":"data/processed/eu/trends_2009_2025/plot_manifest.json",
        "country_changes":country_changes}
    (OUT/"plot_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n")
    with ZipFile(OUT/"country_trend_charts_2009_2025.zip","w",ZIP_DEFLATED) as z:
        for f in FIGURES:z.write(ROOT/f['file'],Path(f['file']).name)
        z.write(OUT/'plot_manifest.json','plot_manifest.json')
    print(json.dumps({"figures":len(FIGURES),"geographic_country_year_pairs":countgeo,"numeric_evidence_rows":NUMERIC,"pdf":str(PDF)}))


if __name__ == "__main__":
    main()
