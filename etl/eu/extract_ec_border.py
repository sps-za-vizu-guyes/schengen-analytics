#!/usr/bin/env python3
"""Extract every published country/BCP number from the local EC border archive.

Run from any directory with Python and openpyxl installed. No network, CSV
writer, recalculation or imputation is used. Excel's stored formula results are
observations of the publication; formulas and their caches are both audited.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path

import openpyxl


ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data/eu_data"
MANIFEST = DATA / "eu_archive_manifest.json"
DEFAULT_OUTPUT = ROOT / "data/processed/eu/comprehensive/ec_border.json"
COUNTRIES = {
    "Austria": "AT", "Belgium": "BE", "Bulgaria": "BG", "Croatia": "HR",
    "Czech Republic": "CZ", "Denmark": "DK", "Estonia": "EE", "Finland": "FI",
    "France": "FR", "Germany": "DE", "Greece": "GR", "Hungary": "HU",
    "Iceland": "IS", "Italy": "IT", "Latvia": "LV", "Liechtenstein": "LI",
    "Lithuania": "LT", "Luxembourg": "LU", "Malta": "MT", "Netherlands": "NL",
    "Norway": "NO", "Poland": "PL", "Portugal": "PT", "Romania": "RO",
    "Slovakia": "SK", "Slovenia": "SI", "Spain": "ES", "Sweden": "SE",
    "Switzerland": "CH",
}
COUNTRIES.update({code: code for code in list(COUNTRIES.values())})
COUNTRIES["EL"] = "GR"
TARGET_COUNTRIES = sorted(set(COUNTRIES.values()))

# Original header, normalized indicator, visa scope. A/C/LTV remain disjoint
# unless the original source explicitly publishes their combined total.
ISSUED_2013 = [
    ("A visas issued", "issued", "A_airport_transit"),
    ("C visas issued", "issued", "C_uniform"),
    ("Total A, C visas issued", "issued", "A_C_uniform"),
    ("LTVs issued", "issued", "LTV"),
]
ISSUED_2014 = [
    ("ATVs issued", "issued", "A_airport_transit"),
    ("Uniform visas issued", "issued", "C_uniform"),
    ("Total ATVs, uniform visas issued", "issued", "A_C_uniform"),
    ("LTVs issued", "issued", "LTV"),
]
METRICS_2015_2023 = [
    ("ATVs applied for", "applications", "A_airport_transit"),
    ("ATVs issued", "issued", "A_airport_transit"),
    ("Uniform visas applied for", "applications", "C_uniform"),
    ("Uniform visas issued", "issued", "C_uniform"),
    ("Total ATVs, uniform visas issued", "issued", "A_C_uniform"),
    ("LTVs issued", "issued", "LTV"),
]
METRICS_2024_2025 = METRICS_2015_2023[:4] + [
    ("LTVs issued", "issued", "LTV"),
    ("Total ATVs and uniform visas applied for", "applications", "A_C_uniform"),
    ("Total ATVs, uniform visas and LTVs issued", "issued", "A_C_uniform_LTV"),
    ("Total visas not issued", "not_issued", "A_C_uniform_LTV"),
    ("Not issued rate", "not_issued_rate", "A_C_uniform_LTV"),
]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def clean(value: object) -> str:
    return " ".join(str(value or "").split())


def numeric(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def annual_metrics(year: int) -> list[tuple[str, str, str]]:
    if year == 2013:
        return ISSUED_2013
    if year == 2014:
        return ISSUED_2014
    if year <= 2023:
        return METRICS_2015_2023
    return METRICS_2024_2025


def observation(source: dict, sheet: str, cell, formula_cell, header: object,
                metric: str, scope: str, country: str, border_post: str | None,
                role: str, flags: list[str] | None = None) -> dict:
    year = source["year"]
    partial = country in {"BG", "RO"} and year == 2024
    row_flags = ["all_nationalities_no_citizenship_dimension"] + list(flags or [])
    if formula_cell.data_type == "f":
        row_flags.append("source_formula_cached_value")
    if partial:
        row_flags.append("partial_schengen_year")
    if metric == "not_issued" or metric == "not_issued_rate":
        row_flags.append("not_issued_includes_discontinued_examination")
    if scope in {"A_C_uniform", "A_C_uniform_LTV"}:
        row_flags.append("published_combined_scope_do_not_add_to_components")
    if scope == "LTV":
        row_flags.append("ltv_separate_from_uniform_c")
    note = "Все гражданства; страна — выдавшее государство, гражданство и страна подачи отсутствуют."
    if sheet == "Summary by Schengen State" and role == "detail":
        note += " Повторная публикация ведущего BCP в сводке; не суммировать с Full data."
    if partial:
        note += " Шенгенский режим BG/RO действует с 31.03.2024; год не является полным годом этого режима."
    if metric in {"not_issued", "not_issued_rate"}:
        note += " Not issued включает отказы и прекращённое рассмотрение по статье 8(2), не равно только отказам."
    if border_post is None and role == "detail":
        row_flags.append("border_post_name_missing_in_source")
    is_ratio = metric.endswith("_rate")
    record_id = hashlib.sha256(
        f"{source['source_id']}|{sheet}|{cell.coordinate}".encode()
    ).hexdigest()[:24]
    return {
        "record_id": f"ec_border_{record_id}",
        "population_basis": "all_nationalities_border", "citizenship": None,
        "application_country": None, "issuer_country": country, "year": year,
        "period_start": f"{year}-03-31" if partial else f"{year}-01-01",
        "period_end": f"{year}-12-31", "full_year": not partial,
        "visa_scope": scope, "metric_original": str(header),
        "metric_normalized": metric, "unit": "ratio" if is_ratio else "count",
        "value": cell.value,
        "precision": "source_fraction_display_1_decimal_percent" if is_ratio else "exact_integer_as_published",
        "granularity": "issuer_total" if role == "published_total" else "border_post",
        "consulate": None, "border_post": border_post,
        "aggregation_role": role, "source_file": source["source_file"],
        "source_url": source["source_url"], "source_sheet": sheet,
        "source_cell": cell.coordinate, "source_sha256": source["sha256"],
        "source_formula": formula_cell.value if formula_cell.data_type == "f" else None,
        "source_number_format": cell.number_format,
        "flags": sorted(set(row_flags)), "notes_ru": note,
    }


def extract() -> dict:
    manifest = json.loads(MANIFEST.read_text())
    annual = sorted((s for s in manifest["sources"] if s.get("series") == "border"
                     and 2009 <= s["year"] <= 2025), key=lambda s: s["year"])
    records, sources, publication_totals, source_notes, empty_cells = [], [], [], [], Counter()
    unobserved_formula_cells = []
    summary_reconciliation = []
    for entry in annual:
        path = DATA / entry["local_path"]
        sha = digest(path)
        if sha != entry["sha256"]:
            raise ValueError(f"Manifest SHA mismatch: {path}")
        source = {"source_id": entry["source_id"], "year": entry["year"],
                  "source_file": relative(path), "source_url": entry["source_url"],
                  "sha256": sha}
        wb = openpyxl.load_workbook(path, data_only=True)
        wf = openpyxl.load_workbook(path, data_only=False)
        sheet = wb["Full data"]
        fs = wf["Full data"]
        year = entry["year"]
        metrics = annual_metrics(year)
        headers = [sheet.cell(2, c).value for c in range(3, len(metrics) + 3)]
        expected = [m[0] for m in metrics]
        if [clean(h) for h in headers] != expected:
            raise ValueError(f"Unrecognized headers in {path}: {headers}")
        if str(year) not in str(sheet["A1"].value):
            raise ValueError(f"Workbook heading/year mismatch: {path}")
        source["header_checks"] = {"passed": True, "heading": sheet["A1"].value,
                                   "headers_original": headers}
        start = len(records)
        represented_countries = set()
        full_c_sums = Counter()
        full_c_cells = Counter()
        for row in sheet.iter_rows(min_row=3, max_col=len(metrics) + 2):
            label = clean(row[0].value)
            post = clean(row[1].value) or None
            country = COUNTRIES.get(label)
            has_values = any(numeric(c.value) for c in row[2:])
            if label and not country and has_values:
                raise ValueError(f"Unknown issuer {label!r}: {path}, row {row[0].row}")
            if not country:
                if has_values:
                    flags = ["cross_country_total_not_country_observation"]
                    if post and str(year) not in post:
                        flags.append("source_total_row_year_label_mismatch")
                    for cell, (header, metric, scope) in zip(row[2:], metrics):
                        if numeric(cell.value):
                            publication_totals.append({
                                **source, "source_sheet": sheet.title, "source_cell": cell.coordinate,
                                "row_label_original": row[1].value,
                                "metric_original": sheet.cell(2, cell.column).value,
                                "metric_normalized": metric, "visa_scope": scope,
                                "unit": "ratio" if metric.endswith("_rate") else "count",
                                "value": cell.value, "flags": flags,
                            })
                continue
            represented_countries.add(country)
            for cell, (header, metric, scope) in zip(row[2:], metrics):
                original = sheet.cell(2, cell.column).value
                if not numeric(cell.value):
                    if clean(cell.value):
                        raise ValueError(f"Non-numeric metric {cell.coordinate}: {cell.value!r}")
                    if fs[cell.coordinate].data_type == "f":
                        # Older EC IF formulas deliberately return an empty
                        # string when their sum is zero. A formula is not a
                        # numeric observation unless its stored cache is numeric.
                        unobserved_formula_cells.append({
                            "source_file": source["source_file"], "source_sheet": sheet.title,
                            "source_cell": cell.coordinate, "formula": fs[cell.coordinate].value,
                            "cached_value": cell.value, "reason": "non_numeric_formula_result_not_imputed",
                        })
                    empty_cells[f"{year}:{clean(original)}"] += 1
                    continue
                records.append(observation(source, sheet.title, cell, fs[cell.coordinate],
                                           original, metric, scope, country, post, "detail"))
                if metric == "issued" and scope == "C_uniform":
                    full_c_sums[country] += cell.value
                    full_c_cells[country] += 1
        summary = wb["Summary by Schengen State"]
        summary_formula = wf[summary.title]
        for country_col, value_col in ((1, 2), (3, 4)):
            last_country = None
            for row_num in range(3, summary.max_row + 1):
                label_cell = summary.cell(row_num, country_col)
                value_cell = summary.cell(row_num, value_col)
                label = clean(label_cell.value)
                if label.startswith("Note:") or label.startswith("Missing or no data"):
                    source_notes.append({**source, "source_sheet": summary.title,
                                         "source_cell": label_cell.coordinate, "text_original": label_cell.value})
                if not numeric(value_cell.value):
                    continue
                country = COUNTRIES.get(label)
                if country:
                    last_country = country
                    represented_countries.add(country)
                    role, post, flags = "published_total", None, []
                    summary_reconciliation.append({
                        "year": year, "issuer_country": country,
                        "published_c_uniform_issued": value_cell.value,
                        "sum_numeric_c_uniform_bcp_cells": full_c_sums[country],
                        "numeric_bcp_cell_count": full_c_cells[country],
                        "values_equal": value_cell.value == full_c_sums[country],
                        "note_ru": "Проверка суммы не восполняет пустые ячейки нулями и не создаёт новый итог.",
                    })
                elif label.lower().startswith("total"):
                    publication_totals.append({**source, "source_sheet": summary.title,
                        "source_cell": value_cell.coordinate, "row_label_original": label_cell.value,
                        "metric_original": summary.cell(2, value_col).value,
                        "metric_normalized": "issued", "visa_scope": "C_uniform",
                        "unit": "count", "value": value_cell.value,
                        "flags": ["cross_country_total_not_country_observation"]})
                    last_country = None
                    continue
                elif last_country:
                    country = last_country
                    role, post, flags = "detail", label or None, ["summary_top_bcp_repeat_for_context"]
                    if label in {"-", ""}:
                        post = None
                        flags.append("summary_top_bcp_placeholder")
                else:
                    raise ValueError(f"Unassigned summary number: {path}, {value_cell.coordinate}")
                records.append(observation(source, summary.title, value_cell,
                    summary_formula[value_cell.coordinate], summary.cell(2, value_col).value,
                    "issued", "C_uniform", country, post, role, flags))
        # Many editions put the cross-country total below its label, not beside it.
        for row in summary.iter_rows(min_row=3, max_col=4):
            for cell in row:
                if cell.column not in {1, 3} or not numeric(cell.value):
                    continue
                label = summary.cell(cell.row - 1, cell.column).value
                if not clean(label).lower().startswith("total"):
                    raise ValueError(f"Unexpected numeric label cell: {path}, {cell.coordinate}")
                publication_totals.append({**source, "source_sheet": summary.title,
                    "source_cell": cell.coordinate, "row_label_original": label,
                    "metric_original": "Uniform visas issued", "metric_normalized": "issued",
                    "visa_scope": "C_uniform", "unit": "count", "value": cell.value,
                    "flags": ["cross_country_total_not_country_observation"]})
        source["observations_count"] = len(records) - start
        source["issuer_countries"] = sorted(represented_countries)
        source["missing_issuer_rows"] = [
            {"issuer_country": c, "reason": (
                "represented_by_switzerland_no_own_schengen_visa_statistics" if c == "LI" else
                "before_schengen_visa_series_scope" if (c in {"BG", "RO"} and year < 2024)
                or (c == "HR" and year < 2023) else "no_published_country_row_not_zero")}
            for c in TARGET_COUNTRIES if c not in represented_countries]
        sources.append(source)
        wb.close()
        wf.close()

    aliases = []
    manual_manifest = DATA / "manual_sources_manifest.json"
    if manual_manifest.exists():
        for entry in json.loads(manual_manifest.read_text())["sources"]:
            if entry.get("source_id") != "MANUAL-EU-border-2025":
                continue
            path = DATA / entry["local_path"]
            aliases.append({"source_id": entry["source_id"], "source_file": relative(path),
                "sha256": digest(path), "duplicates_source_id": "EU-border-2025",
                "verified_identical": digest(path) == next(s["sha256"] for s in sources if s["year"] == 2025),
                "additional_observations": 0})
            if not aliases[-1]["verified_identical"]:
                raise ValueError("The manual 2025 alias differs from the annual archive")

    ids = [r["record_id"] for r in records]
    assert len(ids) == len(set(ids)), "Duplicate record ID"
    assert all(r["citizenship"] is None and r["application_country"] is None for r in records)
    assert all(r["issuer_country"] in TARGET_COUNTRIES and 2009 <= r["year"] <= 2025 for r in records)
    assert all(numeric(r["value"]) for r in records)
    assert all(r["unit"] == "ratio" or float(r["value"]).is_integer() for r in records)
    count_by_year = Counter(str(r["year"]) for r in records)
    counts = {"observations": len(records), "sources": len(sources),
        "by_year": dict(sorted(count_by_year.items())),
        "by_metric": dict(sorted(Counter(r["metric_normalized"] for r in records).items())),
        "by_granularity": dict(sorted(Counter(r["granularity"] for r in records).items())),
        "by_visa_scope": dict(sorted(Counter(r["visa_scope"] for r in records).items())),
        "explicit_numeric_zeros": sum(r["value"] == 0 for r in records),
        "summary_repeat_observations": sum("summary_top_bcp_repeat_for_context" in r["flags"] for r in records),
        "cross_country_publication_values": len(publication_totals)}
    return {"metadata": {
        "dataset": "European Commission external border crossing point visa statistics",
        "extractor": relative(Path(__file__)), "schema_version": "1.0",
        "population_basis": "all_nationalities_border", "requested_year_range": [2009, 2025],
        "observed_year_range": [min(s["year"] for s in sources), max(s["year"] for s in sources)],
        "missing_years": [y for y in range(2009, 2026) if str(y) not in count_by_year],
        "source_manifest": {"path": relative(MANIFEST), "sha256": digest(MANIFEST)},
        "sources": sources, "duplicate_source_aliases": aliases, "counts": counts,
        "checks": {"all_source_hashes_match_manifest": True, "all_headers_recognized": True,
            "all_record_ids_unique": True, "numeric_values_only": True,
            "no_missing_to_zero_imputation": True, "no_country_totals_derived": True,
            "summary_c_uniform_vs_sum_numeric_bcp_cells": summary_reconciliation,
            "summary_reconciliation_mismatch_count": sum(not r["values_equal"] for r in summary_reconciliation)},
        "unobserved_metric_cells_by_year_and_header": dict(sorted(empty_cells.items())),
        "unobserved_formula_cells": unobserved_formula_cells,
        "publication_totals": publication_totals, "source_notes": source_notes,
        "methodology_sources": [
            {"source_file": "data/eu_data/EU/archive/EU-quality-metadata.pdf", "page": 1,
             "sha256": digest(DATA / "EU/archive/EU-quality-metadata.pdf"),
             "source_url": "https://home-affairs.ec.europa.eu/document/download/b4626219-fa37-4650-8216-0c2bda466c74_en?filename=visa_statistics_-_quality_and_metadata_reporting.pdf"},
            {"source_file": "data/eu_data/EU/EU-02.xlsx", "source_sheet": "Description",
             "source_cells": ["B14", "B17", "B18", "B20"], "sha256": digest(DATA / "EU/EU-02.xlsx")},
            {"source_file": "data/eu_data/EU/EU-05.pdf", "page": 46,
             "sha256": digest(DATA / "EU/EU-05.pdf")},
            {"source_file": "data/eu_data/The Schengen area explained - Consilium.pdf", "page": 2,
             "sha256": digest(DATA / "The Schengen area explained - Consilium.pdf"),
             "source_url": "https://www.consilium.europa.eu/en/policies/schengen-area/"},
        ],
        "notes_ru": [
            "Гражданства отсутствуют; данные не являются статистикой граждан РФ и не относятся к стране подачи.",
            "A = аэропортовый транзит; C_uniform = единая краткосрочная виза; LTV — ограниченная территория, отдельно от uniform C.",
            "Not issued включает отказы и прекращённое рассмотрение, не равно только отказам. Доли сохранены как исходная дробь Excel.",
            "2009–2012: на сохранённой странице ЕК ссылки на пограничные таблицы отсутствуют; значения не создаются.",
            "Хорватия появляется в пограничной шенгенской серии с 2023, BG/RO — с 2024; национальные визы до этого не подменяют Schengen.",
            "BG/RO 2024: Schengen с 31.03.2024; снятие контроля сухопутных внутренних границ с 01.01.2025 не означает отсутствие Schengen-виз в 2024.",
            "LI не выдаёт собственные Schengen-визы и представлена CH; отсутствие строки LI не является нулём.",
            "Full data и top BCP в Summary повторяют показатели; summary details помечены и не складываются с Full data.",
            "Итоги issuer_total — только опубликованные национальные uniform C; другие национальные итоги не вычисляются.",
            "Cross-country totals и selection subtotals вынесены в metadata, не приписаны стране; ошибки года в подписи сохранены с флагом.",
            "Числовые нули сохранены, включая скрытые форматом Excel; пустые и отсутствующие значения остаются ненаблюдаемыми.",
            "Значения формул — сохранённый кэш публикации; пересчёт и исправление противоречий источника не производятся.",
        ],
    }, "observations": records}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    result = extract()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    print(json.dumps(result["metadata"]["counts"], ensure_ascii=False))


if __name__ == "__main__":
    main()
