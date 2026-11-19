#!/usr/bin/env python3
"""Rebuild additional national visa context from local, preserved sources.

No network requests. Original observations are referenced by ID rather than copied.
Run with the bundled Python runtime (openpyxl and pypdf are required).
"""
from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/processed/eu/comprehensive/national_context.json"
OBS: list[dict] = []
PDFS: dict[str, PdfReader] = {}
HASHES: dict[str, str] = {}
SKIPPED: list[dict] = []


def sha(path: str) -> str:
    if path not in HASHES:
        HASHES[path] = hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
    return HASHES[path]


def page(path: str, number: int) -> str:
    if path not in PDFS:
        PDFS[path] = PdfReader(ROOT / path)
    return PDFS[path].pages[number - 1].extract_text()


def csv_rows(path: str) -> list[dict]:
    with (ROOT / path).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def normalize_metric(metric: str) -> str:
    return {
        "issued": "visas_issued", "refused": "refusals",
        "visa_applications_requested": "applications",
        "visa_applicants_all_types": "applications",
        "visas_issued_all_types_context": "visas_issued",
        "published_visa_count_metric_type_unconfirmed": "visa_count_unspecified_context",
    }.get(metric, metric)


BASE = csv_rows("data/processed/eu/all_verified_observations.csv")
BASE += csv_rows("data/processed/eu/remaining12_round2/remaining12_ru_short_stay_additions.csv")
BASE += csv_rows("data/processed/eu/remaining12_round2/remaining12_ru_contextual_observations.csv")


def existing_match(item: dict) -> bool:
    for old in BASE:
        if (
            old.get("issuer_country") == item["issuer_country"]
            and str(old.get("year")) == str(item["year"])
            and old.get("source_file") == item["source_file"]
            and old.get("source_locator") == item["source_locator"]
            and float(old.get("value") or "nan") == item["value"]
        ):
            return True
    return False


def add(*, issuer: str, year: int, scope: str, metric: str, value: int | float,
        source: str, url: str, locator: str, basis: str = "citizenship",
        citizenship: str | None = "RUS", application: str | None = None,
        source_page: int | None = None, sheet: str | None = None,
        cell: str | None = None, role: str = "context", granularity: str = "country_total",
        consulate: str | None = None, precision: str = "exact_integer",
        flags: list[str] | None = None, notes: str = "", full_year: bool = True,
        start: str | None = None, end: str | None = None, unit: str | None = None,
        original_metric: str | None = None, research_pointer: str | None = None) -> None:
    assert isinstance(value, (int, float)) and not isinstance(value, bool)
    assert basis in {"citizenship", "application_location", "all_nationalities", "ambiguous_population"}
    if basis != "citizenship":
        assert citizenship is None
    item = {
        "record_id": "", "population_basis": basis, "citizenship": citizenship,
        "application_country": application, "issuer_country": issuer, "year": year,
        "period_start": start or f"{year}-01-01", "period_end": end or f"{year}-12-31",
        "full_year": full_year, "visa_scope": scope,
        "metric_original": original_metric or metric, "metric_normalized": normalize_metric(metric),
        "unit": unit or ("applications" if normalize_metric(metric) == "applications" else
                          "decisions" if normalize_metric(metric) == "refusals" else "visas"),
        "value": value, "precision": precision, "granularity": granularity,
        "consulate": consulate, "aggregation_role": role, "source_file": source,
        "source_url": url, "source_sheet": sheet, "source_cell": cell,
        "source_page": source_page, "source_locator": locator, "source_sha256": sha(source),
        "flags": sorted(set((flags or []) + ["not_additive_to_other_scopes"])),
        "notes_ru": notes, "use_status": "context" if role != "detail" else "subset",
        "include_in_short_stay_citizenship_totals": False,
    }
    if research_pointer:
        item["research_pointer"] = research_pointer
    if existing_match(item):
        SKIPPED.append({"reason": "already_in_baseline", "source_file": source,
                        "source_locator": locator, "year": year, "value": value})
        return
    identity = [issuer, basis, citizenship, application, year, scope, metric, source, locator, value]
    item["record_id"] = "national_ctx_" + hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()[:20]
    assert item["record_id"] not in {x["record_id"] for x in OBS}
    OBS.append(item)


def import_preserved_context() -> None:
    for research in sorted((ROOT / "data/eu_data/expansion_research").glob("*.json")):
        data = json.loads(research.read_text())
        for key in ["contextual_observations", "context_observations"]:
            for index, item in enumerate(data.get(key, [])):
                # LU2025 is already obs_000687, although its metric name differs.
                if data["country"] == "LU" and item["year"] == 2025:
                    continue
                citizenship = item.get("citizenship")
                basis = "citizenship" if citizenship == "RUS" else "application_location"
                period = item.get("period", "").split("/")
                scope = item["visa_scope"]
                flags = ["national_context"]
                if item.get("is_provisional"):
                    flags.append("provisional")
                if data["country"] == "PT" and scope != "national_long_stay_estada_temporaria_and_residencia":
                    flags.append("subcategory_of_published_long_stay_total")
                add(issuer=data["country"], year=item["year"], scope=scope,
                    metric=item["metric"], value=item["value"], source=item["source_file"],
                    url=item["source_url"], locator=item["source_locator"],
                    basis=basis, citizenship=citizenship if basis == "citizenship" else None,
                    application="RUS" if item.get("application_country") == "RU" else None,
                    source_page=item.get("source_page"), sheet=item.get("source_sheet"),
                    cell=item.get("source_cell"), precision=item.get("precision", "exact_integer"),
                    full_year=item.get("full_year", True),
                    start=item.get("period_start") or (period[0] if len(period) == 2 else None),
                    end=item.get("period_end") or (period[1] if len(period) == 2 else None),
                    flags=flags, original_metric=item.get("metric_original"),
                    notes="Контекст из сохранённого национального источника. " + item.get("notes", "") + (item.get("caveat") or ""),
                    research_pointer=str(research.relative_to(ROOT)) + f"#/{key}/{index}")
    research = "data/eu_data/round2_research/IT.json"
    data = json.loads((ROOT / research).read_text())
    for index, item in enumerate(data["rejected_candidates"]):
        if isinstance(item.get("value"), (int, float)):
            add(issuer="IT", year=item["year"], scope=item["visa_scope"], metric=item["metric"],
                value=item["value"], source=item["source_file"], url=item["source_url"],
                locator=item["source_locator"], source_page=item["source_page"],
                basis="ambiguous_population", citizenship=None,
                flags=["population_ambiguity", "study_subset", "national_visa_not_C"],
                notes="Строка Russia в таблице VN study с заголовком nazionalità. Связанный отчёт EMN определяет nationality через консульскую географию; для этой таблицы гражданство и география не доказаны. Не приписывать RUS и не включать в гражданские итоги.",
                research_pointer=research + f"#/rejected_candidates/{index}")


FR_SOURCE = "data/eu_data/La délivrance de visas aux étrangers au 30 juin 2026.xlsx"
FR_URL = "https://www.immigration.interieur.gouv.fr/sites/dgef/files/medias/documents/2026-06/La%20d%C3%A9livrance%20de%20visas%20aux%20%C3%A9trangers%20au%2030%20juin%202026.xlsx"


def france_all_nationalities() -> None:
    book = load_workbook(ROOT / FR_SOURCE, data_only=True)
    definitions = [
        ("Général", 2, range(3, 20), [3, 4, 5, 6, 7, 8]),
        ("CS", 2, range(2, 19), range(3, 19)),
        ("LS", 2, range(6, 23), [4]),
        ("LS", 9, range(3, 20), range(10, 32)),
        ("LS", 37, range(3, 14), range(38, 46)),
    ]
    # CS total repeats Général row5. LS row3/32 repeat Général row7.
    # LS rows20/21 and43/44 contain the same one-component total.
    for sheet_name, header, columns, rows in definitions:
        sheet = book[sheet_name]
        assert "toutes nationalités" in str(sheet["A20"].value if sheet_name == "CS" else
                                            sheet["A11"].value if sheet_name == "Général" else sheet["B6"].value)
        parent_label = ""
        for row in rows:
            a, b = sheet.cell(row, 1).value, sheet.cell(row, 2).value
            if a:
                parent_label = str(a).strip()
            if sheet_name == "CS" and row == 17 or sheet_name == "LS" and row in [21, 44]:
                continue
            label = str(b or a).strip()
            if sheet_name == "Général":
                metric = "applications" if row == 3 else "refusals" if row == 4 else "visas_issued"
                scope = {3: "all_types", 4: "all_types", 5: "national_short_stay_with_overseas_exceptions",
                         6: "transit", 7: "national_long_stay", 8: "all_types"}[row]
                role, flags = "context", ["all_nationalities"]
            elif sheet_name == "CS":
                metric = "circulation_visas_issued" if row % 2 == 0 else "visas_issued"
                purpose = str(sheet.cell(row - 1 if row % 2 == 0 else row, 1).value).strip()
                scope = "national_short_stay_with_overseas_exceptions"
                label = purpose + (" / dont visas de circulation" if row % 2 == 0 else "")
                role, flags = "detail", ["all_nationalities", "purpose_or_circulation_subset"]
                if row == 18:
                    label = "Total / dont visas de circulation"
            else:
                metric, scope = "visas_issued", "national_long_stay"
                label = ("Passeport talent / " if header == 37 else "") + parent_label + " / " + label
                role, flags = "detail", ["all_nationalities", "long_stay_subcategory"]
            for column in columns:
                year, value = sheet.cell(header, column).value, sheet.cell(row, column).value
                if not isinstance(year, int) or not 2009 <= year <= 2025 or not isinstance(value, (int, float)):
                    continue  # Blank cells are not zeros.
                cell = sheet.cell(row, column).coordinate
                add(issuer="FR", year=year, scope=scope, metric=metric, value=value,
                    source=FR_SOURCE, url=FR_URL, locator=f"{sheet_name}!{cell}; year {sheet.cell(header,column).coordinate}; {label}",
                    sheet=sheet_name, cell=cell, basis="all_nationalities", citizenship=None,
                    role=role, flags=flags, original_metric=label,
                    notes="Все гражданства, опубликованный французский ряд. Court séjour имеет национальное определение с заморскими исключениями; circulation не переименована в все MEV. Категории и итоги пересекаются; не суммировать их повторно.")


LT_FILES = {
    2015: ("data/eu_data/yearbook2015.pdf", "https://migracija.lrv.lt/public/canonical/1726047556/876/yearbook2015.pdf"),
    2023: ("data/eu_data/yearbook2023.pdf", "https://migracija.lrv.lt/public/canonical/1724756643/856/yearbook2023.pdf"),
    2024: ("data/eu_data/MM 2024 EN.pdf", None),
    2025: ("data/eu_data/yearbook2025.pdf", "https://migracija.lrv.lt/public/canonical/1775713190/1573/yearbook2025.pdf"),
}


def lithuania() -> None:
    # Obtain the preserved original URL for the 2024 manual artifact.
    for row in csv_rows("data/processed/eu/all_sources_audit.csv"):
        if row["source_file"] == LT_FILES[2024][0]:
            LT_FILES[2024] = (LT_FILES[2024][0], row["source_url"])
    for year, physical_page, label, value in [(2023, 35, "Russia", 446), (2024, 38, "Russian Federation", 111), (2025, 25, "Russian Federation", 66)]:
        source, url = LT_FILES[year]
        text = page(source, physical_page)
        assert label in text and str(value) in text
        add(issuer="LT", year=year, scope="national_long_stay_D", metric="visas_issued", value=value,
            source=source, url=url, source_page=physical_page,
            locator=f"Table6.7; Citizenship row {label}; Types of visas National",
            original_metric="National visas issued", flags=["national_visa_not_C"],
            notes="Национальная виза D, гражданство РФ указано явно. Колонка National отделена от Schengen.")
    for year, physical_page, agency, value in [(2024, 35, "ESP", 1), (2025, 22, "ESP", 1), (2025, 22, "MD", 197)]:
        source, url = LT_FILES[year]
        assert "Russia" in page(source, physical_page)
        add(issuer="LT", year=year, scope="national_long_stay_D", metric="applications", value=value,
            source=source, url=url, source_page=physical_page,
            locator=f"Table6.3; Citizenship Russia; applications through {agency}",
            flags=["national_visa_not_C", "agency_or_channel_subset"], granularity="agency_channel",
            original_metric=f"National visa applications through {agency}",
            notes="Заявления граждан РФ через отдельный канал, не общий итог страны. ESP — внешний поставщик; MD — Migration Department.")
    # Latest preserved edition preferred for overlapping years. Explicit FTD/FRTD
    # counts are kept as transit documents, never as C visas or Schengen refusals.
    transit = {
        2019: ([16146, 158], [225909, 98]), 2020: ([1765, 9], [79665, 1518]),
        2021: ([288, 0], [180884, 49]), 2022: ([11724, 42], [211583, 27]),
        2023: ([14667, 170], [283902, 46]), 2024: ([4892, 170], [218750, 83]),
        2025: ([10254, 188], [485098, 113]),
    }
    for year, values in transit.items():
        edition, p = (2023, 37) if year < 2021 else (2025, 27)
        source, url = LT_FILES[edition]
        assert "6.9." in page(source, p)
        for kind, numbers in zip(["FTD", "FRTD"], values):
            for metric, value in zip(["documents_issued", "document_refusals"], numbers):
                add(issuer="LT", year=year, scope=f"facilitated_transit_document_{kind}_not_visa_C", metric=metric,
                    value=value, source=source, url=url, source_page=p, unit="documents",
                    locator=f"Table6.9; {kind} ({'STD' if kind == 'FTD' else 'STGD'} in2023edition); year{year}; {'to issue' if metric == 'documents_issued' else 'refuse to issue'}",
                    flags=["transit_document_not_C", "explicit_Russian_citizenship"],
                    notes="Упрощённый транзит граждан РФ. FTD/FRTD (STD/STGD в издании2023) — отдельные документы, их выдачи и отказы не являются визами C.")


def other_preserved_primary_context() -> None:
    source = "data/eu_data/LI/round2/LI-round2-2025-visa-web-extract.json"
    data = json.loads((ROOT / source).read_text())
    for year, value in [(2024, 1050), (2025, 1083)]:
        assert ("1'050" if year == 2024 else "1'083") in data["result"]
        add(issuer="LI", year=year, scope="short_visit_and_long_stay_unsplit", metric="visas_issued",
            value=value, source=source, url=data["url"], basis="all_nationalities", citizenship=None,
            source_page=34, locator=f"Official report physical pp33–34, printed248–249; Visa paragraph; {'Vorjahr' if year == 2024 else 'Im Berichtsjahr'}",
            flags=["all_nationalities", "mixed_C_D", "web_text_preserved_not_original_pdf", "destination_Liechtenstein"],
            notes="Визы для краткого посещения или длительного пребывания в Лихтенштейне; все гражданства. Решение частично принимает Швейцария, частично APA; не считать все визы визами РФ или визами C.")
    source = "data/eu_data/IS/round2/IS-MFA-report-2022.web-extract.txt"
    assert "Moskva 2.505 436 153 180" in (ROOT / source).read_text()
    for year, value in zip(range(2019, 2023), [2505, 436, 153, 180]):
        add(issuer="IS", year=year, scope="C_short_stay", metric="visas_issued", value=value,
            source=source, url="https://www.althingi.is/altext/pdf/153/fylgiskjol/s1323-f_I.pdf",
            basis="application_location", citizenship=None, application="RUS", consulate="Moscow",
            granularity="consulate", source_page=99, locator=f"Printed98/physical99; Fjöldi útgefinna C-áritana2019–2022; Moskva; year{year}",
            flags=["geography_not_citizenship", "overlaps_EC_consular_series", "web_text_preserved_not_original_pdf"],
            notes="Выдачи C московским посольством; гражданство заявителей не установлено. Может повторять географический ряд ЕК, поэтому только контекст и не складывается с ним.")
    source = "data/eu_data/GR/round2/GR-EMN-national-2011-annex-II.web-extract.txt"
    text = (ROOT / source).read_text()
    for post, d, total, refusals, needle in [
        ("Moscow", 849, 328697, 1610, "MOSCOW 7 0 30 327.811 18.972 329.421 327.848 329.458 1.610 0,49% 0 849 0 328.697"),
        ("St Petersburg", 194, 35248, 170, "PETERSBURG 13 35.041 908 35.211 35.054 35.224 170 0,48% 194 35.248"),
        ("Novorossiysk", 11, 11720, 119, "NOVOROSSIISK 3 11.706 531 11.825 11.709 11.828 119 1,01% 11 11.720"),
    ]:
        assert needle in text
        for scope, metric, value, label in [
            ("national_long_stay_D", "visas_issued", d, "D visas issued"),
            ("A_B_C_LTV_D_DplusC_unsplit", "visas_issued", total, "Total A,B,C,LTV,D,D+C visas issued"),
            ("A_B_C_unsplit", "refusals", refusals, "Total A,B,C visas not issued"),
        ]:
            add(issuer="GR", year=2010, scope=scope, metric=metric, value=value,
                source=source, url="https://home-affairs.ec.europa.eu/system/files/2020-09/gr_20120319_visapolicy_en_version_en.pdf",
                basis="application_location", citizenship=None, application="RUS", consulate=post,
                granularity="consulate", source_page=50, locator=f"AnnexII, printed49–50/physical50–51; StatisticsRussia2010; {post}; {label}",
                original_metric=label, flags=["geography_not_citizenship", "EMN_reproduces_EC_consular_template", "web_text_preserved_not_original_pdf"],
                notes="Таблица по консульским постам в России, не по гражданству. Категории и опубликованный итог пересекаются. Смешанные A/B/C отказы не выдаются за отказы C.")
    source = "data/eu_data/SI/round2/SI-MZZ-report-2017.pdf"
    text = page(source, 101)
    for scope, value in [("C_short_stay", 30457), ("national_long_stay_D", 954)]:
        assert str(value) in text.replace(".", "").replace(" ", "")
        add(issuer="SI", year=2017, scope=scope, metric="visas_issued", value=value,
            source=source, url="https://www.gov.si/assets/ministrstva/MZEZ/Dokumenti/javne-objave/letna-porocila/PorociloMZZ_2017.pdf",
            source_page=101, locator=f"p101; visas issued; {'C' if value == 30457 else 'D'}; all citizenships",
            basis="all_nationalities", citizenship=None, flags=["all_nationalities"],
            notes="Общий национальный итог всех гражданств; не приписывать гражданам РФ.")


def exclusion_mapping() -> tuple[list[dict], list[dict]]:
    mappings, overrides = [], []
    for old in csv_rows("data/processed/eu/analysis_exclusions.csv"):
        reason = old["exclusion_reason"]
        rid = old["input_record_id"]
        preferred = old["preferred_version_input_record_id"] or None
        if preferred and preferred != rid:
            status = "superseded"
            note = "Сохранить для истории источника, актуальная версия связана по preferred_version_input_record_id. В суммах не использовать."
        elif reason == "context_outside_verified_short_stay_measure":
            status = "subset" if "multiple_entries" in old["visa_scope"] else "context"
            note = "Вернуть в расширенную статистику с исходным типом и ограничениями; не включать в общий краткосрочный итог." if status == "context" else "Вернуть как отдельную испанскую подкатегорию entrada multiple; не переименовывать в все MEV и не прибавлять к C-итогу."
        elif reason == "parent_total_complete_partition_retained":
            status = "preferred"
            note = "Вернуть опубликованный C+LTV итог в новом годовом слое; uniform/LTV сохранить компонентами. Старые599/ID/канонический слой не менять."
            for child in old["replacement_input_record_ids"].split(";"):
                overrides.append({"input_record_id": child, "new_annual_use_status": "subset",
                                  "parent_input_record_id": rid, "notes_ru": "Компонент опубликованного испанского C+LTV итога; не повторять при суммировании."})
        elif reason in ["superseded_report_edition", "version_preference_with_scope_definition_difference"]:
            status, note = "superseded", "Сохранить прежнюю версию с прежним определением охвата; использовать связанное предпочтительное издание."
        elif reason == "decisions_total_outcome_partition_retained":
            status, note = "context", "Опубликованный итог решений полезен отдельно; это не заявления. Не прибавлять к выданным/отказанным решениям."
        elif reason == "overlapping_alternative_series_first_instance_preferred" and "annual_total" in old["metric"]:
            status, note = "context", "Альтернативный годовой ряд решений перекрывается с first-instance; сохранить отдельно без сложения."
        else:
            status, note = "subset", "Вернуть подкатегорию, географическую/месячную деталь или перекрывающийся период; использовать только как детализацию связанного итога."
        mappings.append({
            "input_record_id": rid, "input_csv_record_number": int(old["input_csv_record_number"]),
            "input_row_sha256": old["input_row_sha256"], "use_status": status,
            "restore_in_comprehensive": True, "eligible_for_sum": status == "preferred",
            "original_exclusion_reason": reason, "preferred_version_input_record_id": preferred,
            "related_input_record_ids": [x for x in old["replacement_input_record_ids"].split(";") if x],
            "notes_ru": note,
        })
    return mappings, overrides


def main() -> None:
    import_preserved_context()
    france_all_nationalities()
    lithuania()
    other_preserved_primary_context()
    mapping, overrides = exclusion_mapping()
    OBS.sort(key=lambda x: (x["issuer_country"], x["year"], x["population_basis"], x["visa_scope"], x["source_locator"]))
    payload = {
        "schema_version": "national-context-1.0", "generated_by": "etl/eu/extract_national_context.py",
        "scope_note_ru": "Только дополнительные наблюдения из локальных источников и ID-mapping прежних165исключений. Отсутствие наблюдения не означает ноль. Все новые строки контекстные или детали и не входят в гражданские краткосрочные суммы.",
        "observations": OBS, "legacy_mapping": mapping,
        "child_status_overrides": overrides, "already_present_skipped": SKIPPED,
        "gaps": [{"issuer_country": "FR", "population_basis": "citizenship", "citizenship": "RUS",
                  "years": list(range(2009, 2014)), "visa_scope": "all_types",
                  "reason_ru": "Локальные таблицы Nationalités начинаются с2014; не создавать RUS значения из общих итогов листа Général."}],
        "validation": {"observations": len(OBS), "existing_exclusion_mapping": len(mapping),
                       "by_country": dict(Counter(x["issuer_country"] for x in OBS)),
                       "by_population_basis": dict(Counter(x["population_basis"] for x in OBS)),
                       "exclusion_statuses": dict(Counter(x["use_status"] for x in mapping)),
                       "source_files": len(HASHES), "network_requests": 0,
                       "all_values_numeric": all(isinstance(x["value"], (int, float)) for x in OBS),
                       "all_record_ids_unique": len({x["record_id"] for x in OBS}) == len(OBS)},
    }
    assert len(mapping) == 165
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(payload["validation"], ensure_ascii=False))


if __name__ == "__main__":
    main()
