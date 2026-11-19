#!/usr/bin/env python3
"""Extract the EC's 2009–2025 consular observations for application location Russia.

Read-only openpyxl ingestion. No nationality inference, missing-to-zero conversion,
rate averaging, or recomputation of the published spreadsheets is performed.
Run from any directory: python etl/eu/extract_ec_consulates.py
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import re
from typing import Any

import openpyxl
from openpyxl.utils import get_column_letter


ROOT = Path(__file__).resolve().parents[2]
SOURCE_ROOT = ROOT / "data/eu_data"
DEFAULT_OUTPUT = ROOT / "data/processed/eu/comprehensive/ec_consulates.json"
COUNTRIES = {
    "AUSTRIA": "AT", "BELGIUM": "BE", "BULGARIA": "BG", "CROATIA": "HR",
    "CYPRUS": "CY", "CZECH REPUBLIC": "CZ", "CZECH REP.": "CZ", "CZECHIA": "CZ",
    "DENMARK": "DK", "ESTONIA": "EE", "FINLAND": "FI", "FRANCE": "FR",
    "GERMANY": "DE", "GREECE": "GR", "HUNGARY": "HU", "ICELAND": "IS",
    "ITALY": "IT", "LATVIA": "LV", "LIECHTENSTEIN": "LI", "LITHUANIA": "LT",
    "LUXEMBOURG": "LU", "MALTA": "MT", "NETHERLANDS": "NL", "NORWAY": "NO",
    "POLAND": "PL", "PORTUGAL": "PT", "ROMANIA": "RO", "SLOVAKIA": "SK",
    "SLOVENIA": "SI", "SPAIN": "ES", "SWEDEN": "SE", "SWITZERLAND": "CH",
}
RUSSIA = {"RUSSIAN FEDERATION", "RUSSIA", "RUSSIAN FEDERATION (THE)", "RU", "RUS"}


def clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def iso_country(value: Any) -> str | None:
    name = clean(value).upper()
    if name == "EL":
        return "GR"
    if name in COUNTRIES.values():
        return name
    return COUNTRIES.get(name)


def numeric(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def row_ranges(rows: list[int]) -> list[list[int]]:
    ranges: list[list[int]] = []
    for number in sorted(set(rows)):
        if ranges and number == ranges[-1][1] + 1:
            ranges[-1][1] = number
        else:
            ranges.append([number, number])
    return ranges


def schema(year: int, title: str) -> dict | None:
    """Audited column families; each numeric column is still checked by its label."""
    if year == 2009 and title == "Visa Statistics 2009":
        return dict(issuer=4, location=2, consulate=3, first=5, last=18)
    if year == 2010 and title in {"SCHENGEN", "NON SCHENGEN"}:
        return dict(issuer=3, location=1, consulate=2, first=4,
                    last=19 if title == "SCHENGEN" else 18)
    if year in {2011, 2012} and title in {"SCHENGEN", "NON SCHENGEN", "Sheet1"}:
        regional = title != "NON SCHENGEN"
        return dict(issuer=1, location=3 if regional else 2,
                    consulate=4 if regional else 3, first=5 if regional else 4,
                    last=20 if regional else 19)
    if year >= 2013 and (title in {"Complete data", "Data for consulates", "Cyprus"}
                         or title.startswith("BG,")):
        return dict(issuer=1, location=2, consulate=3, first=4,
                    last=18 if 2015 <= year <= 2023 and title.startswith("BG,") else 19)
    return None


def metric_spec(label: str) -> tuple[str, str, str]:
    """Normalize the measure while preserving the complete published label."""
    text = clean(label).lower()
    text = re.sub(r"^sum of\s+", "", text)
    compact = re.sub(r"[\s\"\n]", "", text)
    if text.startswith("rate ltv"):
        return ("LTV_over_B_C" if "b+c" in compact else "LTV_over_C", "ltv_ratio", "ratio")
    if "a,b,c,ltv" in compact:
        scope = "A_B_C_LTV_D_DC"
    elif "a,b,c" in compact:
        scope = "A_B_C"
    elif "a,candltv" in compact:
        scope = "A_C_LTV"
    elif text.startswith("total a and c") or "atvs and" in text or "rate for a and c" in text:
        scope = "A_C_LTV" if "ltv" in text else "A_C"
    elif "ltv" in text:
        scope = "LTV"
    elif '"d+c"' in text:
        scope = "D_plus_C"
    elif text.startswith("d visas"):
        scope = "D"
    elif text.startswith("b visas"):
        scope = "B_transit"
    elif text.startswith("ads visas"):
        scope = "ADS_subset_of_C"
    elif ("uniform" in text or "short-stay" in text or "c visas" in text
          or "entry c " in text or "issued c " in text):
        scope = "C_uniform"
    elif re.search(r"\ba visas\b|\batvs\b|airport transit", text):
        scope = "A_airport_transit"
    elif text == "share of mevs":
        scope = "C_uniform"
    else:
        raise ValueError(f"Unmapped metric scope: {label!r}")
    if text.startswith("share of mev"):
        measure, unit = "mev_share", "ratio"
    elif "not issued rate" in text:
        measure, unit = "not_issued_rate", "ratio"
    elif "not issued" in text:
        measure, unit = "not_issued", "count"
    elif "applied for" in text:
        measure, unit = "applications", "count"
    elif text.startswith("multiple"):
        measure, unit = "mev_issued" if scope == "C_uniform" else "multiple_issued", "count"
    elif "issued" in text:
        measure, unit = "issued", "count"
    else:
        raise ValueError(f"Unmapped metric measure: {label!r}")
    return scope, measure, unit


def precision(number_format: str, unit: str) -> int | None:
    if unit == "count":
        return 0
    match = re.search(r"0(?:\.([0#]+))?%", number_format)
    if match:
        return len(match.group(1) or "") + 2  # decimal places of stored fraction
    match = re.search(r"0\.([0#]+)", number_format)
    return len(match.group(1)) if match else None


def period_info(year: int, issuer: str, title: str, row: tuple, description: dict) -> dict:
    start, end = f"{year}-01-01", f"{year}-12-31"
    evidence: list[dict] = []
    if year == 2009:
        for index, name in ((34, "period_start"), (35, "period_end")):
            value = row[index].value
            if isinstance(value, (date, datetime)):
                if name == "period_start":
                    start = value.date().isoformat() if isinstance(value, datetime) else value.isoformat()
                else:
                    end = value.date().isoformat() if isinstance(value, datetime) else value.isoformat()
    if year == 2024 and issuer in {"BG", "RO"}:
        if title == "Data for consulates":
            start = "2024-04-01"
            evidence = [dict(source_sheet="Description", source_cell="B20", text=description["B20"])]
            assert "after 31/03/2024" in description["B20"]
        else:
            end = "2024-03-31"
            evidence = [dict(source_sheet="Description", source_cell="B2", text=description["B2"]),
                        dict(source_sheet="Description", source_cell="B9", text=description["B9"])]
            assert "until 31/03/2024" in description["B2"] and "Q1 2024" in description["B9"]
    return dict(period_start=start, period_end=end,
                full_year=start == f"{year}-01-01" and end == f"{year}-12-31",
                period_evidence=evidence)


def regime(year: int, issuer: str, title: str) -> str:
    if year == 2009:
        return "national_non_schengen" if issuer in {"BG", "CY", "RO"} else "schengen"
    return ("national_non_schengen" if title == "NON SCHENGEN" or title.startswith("BG,")
            or title == "Cyprus" else "schengen")


def source_base(source: dict, sha: str) -> dict:
    return dict(source_id=source["source_id"],
                source_file="data/eu_data/" + source["local_path"],
                source_url=source["source_url"], source_sha256=sha)


def record_id(year: int, sheet: str, cell: str) -> str:
    suffix = hashlib.sha256(sheet.encode()).hexdigest()[:10]
    return f"ec-consulates-{year}-{suffix}-{cell}"


def derive_totals(observations: list[dict], missing: list[dict]) -> list[dict]:
    """Sum disjoint consulate rows, retaining incomplete groups as null totals."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for obs in observations + missing:
        if obs["unit"] == "count" and obs["aggregation_role"] == "detail":
            key = tuple(obs[k] for k in ("year", "issuer_country", "period_start", "period_end",
                                        "visa_scope", "metric_normalized", "source_sheet"))
            groups[key].append(obs)
    totals = []
    for key, inputs in sorted(groups.items()):
        cities = [x["consulate"] for x in inputs]
        if len(set(cities)) != len(cities):
            raise ValueError(f"Consulates are not disjoint: {key}")
        present = [x for x in inputs if x["value"] is not None]
        absent = [x for x in inputs if x["value"] is None]
        result = dict(inputs[0])
        result.update(record_id="ec-derived-" + hashlib.sha256(repr(key).encode()).hexdigest()[:20],
                      consulate=None, granularity="issuer_total", aggregation_role="derived_total",
                      source_cell=None, value=sum(x["value"] for x in present) if not absent else None,
                      status="observed" if not absent else "missing_inputs",
                      raw_value=None, source_number_format=None,
                      metric_original="SUM консульств: " + inputs[0]["metric_original"],
                      input_record_ids=sorted(x["record_id"] for x in inputs),
                      missing_input_record_ids=sorted(x["record_id"] for x in absent),
                      observed_subtotal=sum(x["value"] for x in present),
                      observed_input_count=len(present), expected_input_count=len(inputs),
                      formula="SUM(input_record_ids); return null if any input is missing",
                      aggregation_proof="Unique consulate labels within issuer, sheet, period and metric; only detail rows.",
                      flags=sorted(set(flag for item in inputs for flag in item["flags"])
                                   | {"derived_from_consulates"}
                                   | ({"incomplete_missing_inputs"} if absent else set())),
                      notes_ru="Сумма непересекающихся строк консульств по одному показателю; пустые ячейки не заменены нулями.")
        totals.append(result)
    return totals


def build() -> dict:
    manifest = json.loads((SOURCE_ROOT / "eu_archive_manifest.json").read_text())
    sources = sorted((s for s in manifest["sources"] if s.get("series") == "consulates"),
                     key=lambda s: s["year"])
    assert [s["year"] for s in sources] == list(range(2009, 2026))
    observations, missing, inventory, controls, checks, unmapped, source_notes = [], [], [], [], [], [], []
    all_keys = set()
    for source in sources:
        year = source["year"]
        path = SOURCE_ROOT / source["local_path"]
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        assert sha == source["sha256"], f"Source checksum changed: {path}"
        base = source_base(source, sha)
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        description = ({c.coordinate: c.value for row in wb["Description"] for c in row
                        if isinstance(c.value, str)} if "Description" in wb.sheetnames else {})
        source_notes.extend(dict(**base, source_sheet="Description", source_cell=cell, text=text)
                            for cell, text in description.items())
        for ws in wb:
            conf = schema(year, ws.title)
            excluded: dict[str, list[int]] = defaultdict(list)
            included, headers = [], []
            if conf:
                head = next(ws.iter_rows(min_row=1, max_row=1))
                assert "country" in clean(head[conf["location"] - 1].value).lower()
                headers = [dict(source_cell=c.coordinate, metric_original=c.value,
                                visa_scope=metric_spec(c.value)[0],
                                metric_normalized=metric_spec(c.value)[1], unit=metric_spec(c.value)[2])
                           for c in head[conf["first"] - 1:conf["last"]]]
                for r, row in enumerate(ws, 1):
                    if not any(c.value is not None for c in row):
                        excluded["blank"].append(r)
                        continue
                    if r == 1:
                        excluded["header"].append(r)
                        continue
                    loc = clean(row[conf["location"] - 1].value).upper()
                    if loc not in RUSSIA:
                        reason = "other_application_country" if iso_country(row[conf["issuer"] - 1].value) else "global_total_or_note"
                        excluded[reason].append(r)
                        if reason == "global_total_or_note":
                            for c in row:
                                if isinstance(c.value, str) and len(c.value) > 35 and not c.value.startswith("="):
                                    source_notes.append(dict(**base, source_sheet=ws.title,
                                                             source_cell=c.coordinate, text=c.value))
                        continue
                    issuer = iso_country(row[conf["issuer"] - 1].value)
                    city = clean(row[conf["consulate"] - 1].value)
                    if not issuer or not city or re.search(r"\btotal\b|\bsubtotal\b", city, re.I):
                        unmapped.append(dict(**base, source_sheet=ws.title, source_row=r,
                                             reason="Unknown issuer or aggregate/empty consulate label",
                                             row_values=[str(c.value) if isinstance(c.value, (date, datetime)) else c.value for c in row]))
                        excluded["unmapped_russian_row"].append(r)
                        continue
                    rg = regime(year, issuer, ws.title)
                    period = period_info(year, issuer, ws.title, row, description)
                    unique = (year, issuer, city, ws.title, period["period_start"], period["period_end"])
                    assert unique not in all_keys, f"Duplicate consulate row: {unique}"
                    all_keys.add(unique)
                    included.append(r)
                    for col, (header, cell) in enumerate(zip(headers, row[conf["first"] - 1:conf["last"]]), conf["first"]):
                        coordinate = f"{get_column_letter(col)}{r}"
                        scope = header["visa_scope"]
                        flags = ["application_geography_not_citizenship"]
                        notes = "Место расположения консульства — Россия; гражданство заявителя не определено."
                        if rg == "national_non_schengen":
                            scope = "national_short_stay" if scope == "C_uniform" else "national_" + scope
                            flags.append("national_non_schengen_series")
                            notes += " Отдельный национальный визовый ряд, исключён из шенгенских сводок."
                            if "uniform" in clean(header["metric_original"]).lower():
                                flags.append("national_series_despite_uniform_column_label")
                        if issuer == "CY":
                            flags.append("non_schengen_member")
                        if not period["full_year"]:
                            flags.append("partial_year")
                        if year <= 2012:
                            flags.append("historical_visa_categories")
                        if header["metric_normalized"].startswith("not_issued"):
                            flags.append("not_issued_is_not_pure_refusals")
                            notes += " Not issued сохранено как в ЕК; включает также прекращение рассмотрения по статье 8(2)."
                        if year in {2013, 2014, 2015} and issuer == "DE" and header["metric_normalized"] in {"mev_issued", "mev_share"}:
                            flags.append("check_germany_mev_definition_source_note")
                        if (year == 2024 and issuer == "BG" and ws.title.startswith("BG,")
                                and numeric(row[9].value) and row[9].value > 0
                                and row[9].value == row[12].value
                                and header["visa_scope"] in {"LTV", "A_C_LTV"}):
                            flags.append("published_national_ltv_equals_issued_suspect")
                            notes += " В опубликованном национальном листе BG LTV совпадает с выдачами и входит в общий итог повторно; значения не исправлены."
                        obs = dict(record_id=record_id(year, ws.title, coordinate),
                                   population_basis="application_location", citizenship=None,
                                   application_country="RUS", issuer_country=issuer, year=year,
                                   **period, regime=rg, visa_scope=scope,
                                   visa_scope_original=header["visa_scope"],
                                   metric_original=header["metric_original"],
                                   metric_normalized=header["metric_normalized"], unit=header["unit"],
                                   value=cell.value if numeric(cell.value) else None,
                                   precision=precision(cell.number_format, header["unit"]),
                                   source_number_format=cell.number_format,
                                   granularity="consulate", consulate=city, aggregation_role="detail",
                                   **base, source_sheet=ws.title, source_cell=coordinate,
                                   flags=flags, notes_ru=notes,
                                   status="observed" if numeric(cell.value) else "missing",
                                   raw_value=cell.value)
                        if numeric(cell.value):
                            assert cell.value >= 0, f"Negative value: {obs['record_id']}"
                            if header["unit"] == "count":
                                nearest = round(cell.value)
                                if abs(nearest - cell.value) < 1e-8:
                                    obs["value"] = int(nearest)
                                    if cell.value != nearest:
                                        obs["flags"].append("source_float_integer_artifact")
                                else:
                                    obs["flags"].append("published_non_integer_count")
                            observations.append(obs)
                        else:
                            if cell.value is not None:
                                obs["flags"].append("source_text_missing_or_error")
                            missing.append(obs)
                checks.append(dict(**base, source_sheet=ws.title, check="audited_header_mapping",
                                   status="pass", mapped_metric_columns=len(headers), russian_rows=len(included)))
            else:
                for r, row in enumerate(ws, 1):
                    vals = [c.value for c in row]
                    if not any(v is not None for v in vals):
                        excluded["blank"].append(r)
                    elif ws.title.strip().lower().startswith("totals") and any(clean(v).upper() in RUSSIA for v in vals[:4]):
                        header_row = 4 if year == 2013 else 2
                        header = next(ws.iter_rows(min_row=header_row, max_row=header_row))
                        cells = []
                        for c, h in zip(row, header):
                            if numeric(c.value) and clean(h.value).lower() not in {"no.", "no", ""}:
                                try:
                                    scope, measure, unit = metric_spec(h.value)
                                except ValueError:
                                    continue
                                cells.append(dict(metric_original=h.value, metric_normalized=measure,
                                                  visa_scope=scope, unit=unit, value=c.value,
                                                  source_cell=c.coordinate, precision=precision(c.number_format, unit)))
                        controls.append(dict(**base, year=year, application_country="RUS", citizenship=None,
                                             population_basis="application_location", source_sheet=ws.title,
                                             source_row=r, aggregation_role="published_total_all_issuers",
                                             metrics=cells))
                        excluded["published_all_issuer_control_not_additive"].append(r)
                    else:
                        excluded["description_or_global_pivot_not_russia_detail"].append(r)
            if not included and not excluded and ws.max_row == 1:
                excluded["empty_sheet_declared_dimension"].append(1)
            accounted = set(included)
            for numbers in excluded.values():
                assert not accounted.intersection(numbers)
                accounted.update(numbers)
            assert accounted == set(range(1, ws.max_row + 1)), (year, ws.title, ws.max_row, len(accounted))
            inventory.append(dict(**base, year=year, source_sheet=ws.title,
                                  max_row=ws.max_row, max_column=ws.max_column,
                                  extracted_detail_rows=row_ranges(included),
                                  extracted_detail_row_count=len(included), headers=headers,
                                  excluded_rows={reason: dict(count=len(numbers), row_ranges=row_ranges(numbers))
                                                 for reason, numbers in sorted(excluded.items())}))
        wb.close()
    assert not unmapped, f"Unmapped Russian source rows: {len(unmapped)}"
    ids = [r["record_id"] for r in observations + missing]
    assert len(ids) == len(set(ids))
    # Published third-country controls exclude the separate national sheets.
    for control in controls:
        for metric in control["metrics"]:
            if metric["unit"] != "count":
                continue
            relevant = [o for o in observations + missing if o["year"] == control["year"]
                        and o["regime"] == "schengen" and o["visa_scope"] == metric["visa_scope"]
                        and o["metric_normalized"] == metric["metric_normalized"]]
            present = [o for o in relevant if o["value"] is not None]
            total = sum(o["value"] for o in present)
            if total != metric["value"]:
                for obs in relevant:
                    obs["flags"].append("source_detail_vs_published_total_mismatch")
            checks.append(dict(year=control["year"], check="detail_sum_against_published_russia_total",
                               metric_normalized=metric["metric_normalized"], visa_scope=metric["visa_scope"],
                               published_value=metric["value"], observed_detail_sum=total,
                               missing_detail_cells=len(relevant) - len(present),
                               difference=total - metric["value"],
                               status="pass" if total == metric["value"] else "source_mismatch",
                               source_sheet=control["source_sheet"], source_cell=metric["source_cell"],
                               input_record_ids=[o["record_id"] for o in present],
                               notes_ru="Контроль суммы известных значений; совпадение не превращает пустые клетки в ноль."))
    derived = derive_totals(observations, missing)
    by_year = []
    for year in range(2009, 2026):
        obs = [o for o in observations if o["year"] == year]
        miss = [o for o in missing if o["year"] == year]
        by_year.append(dict(year=year, consulate_rows=sum(i["extracted_detail_row_count"] for i in inventory if i["year"] == year),
                            issuer_countries=sorted({o["issuer_country"] for o in obs + miss}),
                            observed_cells=len(obs), literal_zeros=sum(o["value"] == 0 for o in obs), missing_cells=len(miss)))
    return dict(schema_version="1.0", dataset="EC consulates in Russia, 2009–2025",
                population_basis="application_location", citizenship=None, application_country="RUS",
                method_notes_ru=[
                    "Все 17 ежегодных книг читаются только локально; SHA256 сверяется с реестром. Исходники не изменяются.",
                    "Россия определяется по колонке страны расположения консульства. Это не гражданство и не все подачи граждан РФ в мире.",
                    "Числовые observations и missing_observations разделены; буквальные нули сохранены, пустые клетки не заменены нулями.",
                    "Единица ratio хранит исходное отношение, не проценты 0..100. Отношение LTV/C может превышать1. Precision описывает десятичные знаки исходного формата в единицах хранения; null означает General/неустановленную точность.",
                    "Счётчики в пределах 1e-8 от целого очищены от двоичного артефакта Excel; raw_value сохраняет исходное число и ставится source_float_integer_artifact.",
                    "Категории A/B/C/D/D+C/ADS, LTV и смешанные итоги 2009–2012 сохранены раздельно; старые not issued не переименованы в отказы.",
                    "Национальные листы стран вне Шенгена сохранены с префиксом national_ и режимом national_non_schengen; их нельзя прибавлять к uniform Schengen.",
                    "BG/RO2024 разделены по буквально опубликованным until/after31.03.2024 и Q1 из Description!B2/B9/B20. Cyprus остаётся полным национальным годом.",
                    "Сводные Russia third-country строки служат независимыми controls; не добавляются к detail observations.",
                    "Derived issuer totals суммируют только уникальные строки консульств в одном листе/периоде/показателе. При любом missing input итог null; observed_subtotal не объявляется полным итогом. Доли не суммируются и не усредняются.",
                    "Покрытие стран ограничено опубликованными строками. Отсутствие страны/консульства за год не означает нулевое значение.",
                    "Оставлены опубликованные подозрительные значения BG2024 national LTV и mixed totals, помеченные флагом; автоматическая коррекция не выполняется.",
                ], source_count=len(sources), summary_by_year=by_year,
                observations=observations, missing_observations=missing,
                derived_issuer_aggregates=derived, published_russia_controls=controls,
                source_inventory=inventory, unmapped_rows=unmapped,
                source_notes=source_notes, validation_checks=checks,
                validation_summary=dict(unique_record_ids=True, all_source_sha256_match=True,
                                        every_sheet_row_accounted_for=True,
                                        unmapped_russian_rows=len(unmapped),
                                        source_total_mismatches=sum(c["status"] == "source_mismatch" for c in checks),
                                        numeric_observations=len(observations), missing_observations=len(missing),
                                        literal_zeros=sum(o["value"] == 0 for o in observations),
                                        derived_issuer_aggregates=len(derived)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    data = build()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    print(json.dumps(dict(output=str(args.output), **data["validation_summary"]), ensure_ascii=False))


if __name__ == "__main__":
    main()
