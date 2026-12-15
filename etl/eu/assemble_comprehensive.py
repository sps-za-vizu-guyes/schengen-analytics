"""Combine local visa evidence without conflating citizenship and geography.

Run after the three extractors. This prepares JSON for Artifact Tool CSV export;
it never rewrites the original evidence or the earlier 599-row selection.
"""
from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data/processed/eu"
OUT = DATA / "comprehensive"


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def truth(value):
    return value is True or str(value).lower() == "true"


def number(value):
    if value in (None, ""):
        return None
    value = float(value)
    return int(value) if value.is_integer() else value


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


FIELDS = [
    "record_id", "analysis_series_id", "layer", "population_basis", "issuer_country", "citizenship",
    "source_population_label", "application_country", "year", "period_start",
    "period_end", "full_year", "visa_scope", "metric_normalized", "metric_original",
    "value", "unit", "precision", "granularity", "consulate", "border_post",
    "purpose_original", "regime", "observation_status", "period_evidence", "parent_record_ids", "aggregation_role", "use_status", "is_derived",
    "is_partial_period", "has_limited_coverage", "flags", "notes_ru",
    "input_record_ids", "formula", "source_id", "source_url", "source_file",
    "source_sheet", "source_cell", "source_page", "source_locator", "source_sha256",
    "original_record_id", "original_csv", "original_csv_record", "extraction_file", "original_row_json",
]


def normalize_new(r, layer):
    d = {k: r.get(k) for k in FIELDS}
    d.update(layer=layer, value=number(r.get("value")), year=int(r["year"]),
             full_year=truth(r.get("full_year", True)),
             metric_normalized=r.get("metric_normalized", r.get("metric")),
             is_derived=bool(r.get("input_record_ids")) or truth(r.get("is_derived", False)),
             input_record_ids=r.get("input_record_ids", []),
             is_partial_period=not truth(r.get("full_year", True)),
             has_limited_coverage=truth(r.get("has_limited_coverage", True)),
             use_status=r.get("use_status", "preferred"),
             observation_status=r.get("status", "observed" if r.get("value") is not None else "missing"),
             flags=r.get("flags", []), original_record_id=r.get("record_id"),
             extraction_file={"consulates_in_russia":"data/processed/eu/comprehensive/ec_consulates.json",
                              "border_all_nationalities":"data/processed/eu/comprehensive/ec_border.json",
                              "national_other":"data/processed/eu/comprehensive/national_context.json"}.get(layer),
             original_row_json=None)
    if d["metric_normalized"] == "issued":
        d["metric_normalized"] = "visas_issued"
    if not d["record_id"]:
        d["record_id"] = "new_" + hashlib.sha256(compact(r).encode()).hexdigest()[:20]
    if r.get("aggregation_role") == "detail" and "use_status" not in r:
        d["use_status"] = "detail"
    if "summary_top_bcp_repeat_for_context" in d["flags"]:
        d["use_status"] = "duplicate_publication"
    return d


def legacy(r, record_id, clean=None, exclusion=None):
    basis = "citizenship" if r.get("citizenship") == "RUS" and r.get("coverage_type") != "not_verified" else "ambiguous_population"
    status = "preferred" if clean else "subset"
    if exclusion:
        reason = exclusion["exclusion_reason"]
        if reason == "context_outside_verified_short_stay_measure":
            status = "context"
        elif "version" in reason or "superseded" in reason:
            status = "superseded"
        elif reason == "parent_total_complete_partition_retained":
            status = "published_parent_total"
        else:
            status = "overlapping_subset"
    flags = [s for s in (r.get("quality_flags", "") + ";" + (clean or {}).get("analysis_quality_flags", "")).split(";") if s]
    notes = " ".join(s for s in [r.get("notes_ru"), (exclusion or {}).get("exclusion_note_ru"), (clean or {}).get("selection_note_ru")] if s)
    d = {k: r.get(k) for k in FIELDS}
    d.update(record_id=record_id, layer="citizenship_short_stay" if clean else "national_other",
             population_basis=basis, citizenship="RUS" if basis == "citizenship" else None,
             source_population_label=r.get("citizenship"), year=int(r["year"]),
             value=number(r["value"]), full_year=truth(r["full_year"]),
             metric_normalized=(clean or {}).get("metric_normalized", r["metric"]),
             is_partial_period=not truth(r["full_year"]),
             has_limited_coverage=truth((clean or {}).get("has_limited_coverage", True)),
             use_status=status, is_derived=False, flags=sorted(set(flags)), notes_ru=notes,
             observation_status="observed", period_evidence=[], parent_record_ids=[],
             aggregation_role="detail" if r.get("granularity") in ["consulate", "consulate_total", "purpose"] else "published_total",
             analysis_series_id=(clean or {}).get("analysis_series_id"),
             input_record_ids=[], original_record_id=record_id, original_row_json=r)
    if d["metric_normalized"] == "visas_issued_all_types_context":
        d["metric_normalized"] = "visas_issued"
    return d


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cleaned = read_csv(DATA / "analysis_ready_observations_expanded.csv")
    by_input = {r["input_record_id"]: r for r in cleaned}
    exclusions = {r["input_record_id"]: r for r in read_csv(DATA / "analysis_exclusions.csv")}
    raw_path = DATA / "all_verified_observations.csv"
    raw = read_csv(raw_path)
    observations = []
    for i, r in enumerate(raw, 1):
        rid = f"obs_{i:06d}"
        d = legacy(r, rid, by_input.get(rid), exclusions.get(rid))
        d.update(original_csv=str(raw_path.relative_to(ROOT)), original_csv_record=i + 1)
        observations.append(d)
    for r in cleaned:
        if not r["input_record_id"].startswith("obs_"):
            d = legacy(r, r["input_record_id"], r)
            d.update(original_csv="data/processed/eu/remaining_15_ru_verified_observations.csv",
                     original_csv_record=r.get("input_csv_record_number"))
            observations.append(d)
    ctx_path = DATA / "remaining12_round2/remaining12_ru_contextual_observations.csv"
    for i, r in enumerate(read_csv(ctx_path), 2):
        d = normalize_new({**r, "record_id": r["context_observation_id"],
             "population_basis": "ambiguous_population" if r["has_population_definition_ambiguity"] == "true" else "citizenship",
             "metric_normalized": r["metric"], "use_status": "ambiguous" if not r["citizenship"] else "context",
             "granularity": "country_total", "aggregation_role": "context",
             "flags": ["not_short_stay_citizenship_series", r["citizenship_scope_status"]]}, "national_other")
        d.update(original_csv=str(ctx_path.relative_to(ROOT)), original_csv_record=i)
        d["extraction_file"] = str(ctx_path.relative_to(ROOT))
        observations.append(d)

    inputs = {}
    for stem in ["ec_consulates", "ec_border", "national_context"]:
        path = OUT / (stem + ".json")
        inputs[stem] = json.loads(path.read_text())
        layer = {"ec_consulates": "consulates_in_russia", "ec_border": "border_all_nationalities", "national_context": "national_other"}[stem]
        for r in inputs[stem]["observations"]:
            observations.append(normalize_new(r, layer))
        for r in inputs[stem].get("missing_observations", []):
            observations.append(normalize_new(r, layer))
    # Retain the publisher's Russia totals independently of country-level sums.
    for control in inputs["ec_consulates"].get("published_russia_controls", []):
        for metric in control["metrics"]:
            if metric.get("value") is None:
                continue
            r = {**control, **metric, "issuer_country": "SCHENGEN",
                 "period_start": f"{control['year']}-01-01", "period_end": f"{control['year']}-12-31",
                 "full_year": True, "granularity": "all_issuers_total", "use_status": "control_total",
                 "record_id": f"ec-control-{control['year']}-{metric['source_cell']}",
                 "flags": ["all_issuers_published_control", "application_geography_not_citizenship"]}
            if control["year"] == 2013 and metric["metric_normalized"] in ["applications", "not_issued"]:
                r["flags"].append("published_total_differs_from_detail_sum")
            observations.append(normalize_new(r, "consulates_in_russia"))
    for control in inputs["ec_border"].get("metadata", {}).get("publication_totals", []):
        r = {**control, "issuer_country": "SCHENGEN", "population_basis": "all_nationalities_border",
             "citizenship": None, "source_sha256": control["sha256"],
             "period_start": f"{control['year']}-01-01", "period_end": f"{control['year']}-12-31",
             "full_year": True, "granularity": "cross_country_control",
             "aggregation_role": "cross_country_control", "use_status": "control_only",
             "record_id": "border-control-" + hashlib.sha256(compact(control).encode()).hexdigest()[:20],
             "notes_ru": "Опубликованный межстрановой итог или subtotal текущей выборки; не добавлять к страновым итогам. " + control.get("row_label_original", "")}
        observations.append(normalize_new(r, "border_all_nationalities"))
    # The extractor explicitly classifies earlier excluded national evidence.
    mappings = inputs["national_context"].get("legacy_mapping", [])
    if isinstance(mappings, dict):
        mappings = [dict(v, record_id=k) for k, v in mappings.items()]
    status_by_id = {r.get("record_id", r.get("input_record_id")): r for r in mappings}
    for r in observations:
        if r["record_id"] in status_by_id:
            m = status_by_id[r["record_id"]]
            r["use_status"] = m["use_status"]
            r["notes_ru"] = (r["notes_ru"] or "") + " " + m.get("notes_ru", "")
    for override in inputs["national_context"].get("child_status_overrides", []):
        for r in observations:
            if r["record_id"] == override["input_record_id"]:
                r["use_status"] = override["new_annual_use_status"]
                r["parent_record_ids"] = [override["parent_input_record_id"]]
    # French 2026 edition is the latest available; keep its superseded versions auditable.
    for r in observations:
        if r["issuer_country"] == "FR" and r.get("visa_scope") == "all_types_not_short_stay":
            r["use_status"] = "context" if r.get("source_id") == "MANUAL-FR-2025-tables" else "superseded"
    ids = [r["record_id"] for r in observations]
    assert len(ids) == len(set(ids)), "Duplicate evidence IDs"

    statistics = []
    for r in observations:
        if r["layer"] == "consulates_in_russia" and r["use_status"] != "control_total":
            continue  # annual, non-overlapping issuer totals come from the extractor
        if r["use_status"] in {"superseded", "subset", "overlapping_subset", "duplicate", "duplicate_publication", "ambiguous"}:
            continue
        if r["granularity"] in {"consulate", "consulate_total", "purpose", "month", "monthly", "border_post"}:
            continue
        if r["aggregation_role"] == "detail":
            continue
        statistics.append(dict(r))
    for r in inputs["ec_consulates"].get("derived_issuer_aggregates", []):
        statistics.append(normalize_new(r, "consulates_in_russia"))

    # Overall Russia-location totals are computed directly from disjoint detail
    # records. Published controls, where available, remain the preferred display.
    groups = defaultdict(list)
    for r in observations:
        if r["layer"] == "consulates_in_russia" and r["aggregation_role"] == "detail" and r.get("regime") == "schengen" and r["visa_scope"] in ["C_uniform", "LTV"] and r["unit"] == "count":
            groups[r["year"], r["visa_scope"], r["metric_normalized"]].append(r)
    controls = {(r["year"],r["visa_scope"],r["metric_normalized"]) for r in statistics if r["use_status"] == "control_total"}
    for key, rr in groups.items():
        y, scope, metric = key
        value = sum(r["value"] for r in rr) if all(r["value"] is not None for r in rr) else None
        s = dict(rr[0])
        s.update(record_id=f"ec-all-derived-{y}-{scope}-{metric}", issuer_country="SCHENGEN",
                 value=value, granularity="all_issuers_total", consulate=None,
                 aggregation_role="derived_total", is_derived=True,
                 use_status="reconciliation_alternative" if key in controls else "preferred",
                 source_cell=None, source_locator="See input_record_ids for exact cells",
                 metric_original="SUM of non-overlapping consulate cells",
                 input_record_ids=[r["record_id"] for r in rr],
                 formula="SUM(inputs); NULL if any input is missing",
                 observation_status="observed" if value is not None else "missing_inputs",
                 flags=sorted(set(f for r in rr for f in r["flags"])) + ["derived_all_issuers"],
                 original_record_id=None, original_row_json=None)
        statistics.append(s)

    # Source inventory is keyed by content AND URL: one saved extraction can attest
    # several URLs. Missing/metadata-only evidence remains explicitly visible.
    sources = {}
    def add_source(s):
        key = (s.get("source_file") or "", s.get("source_url") or "")
        if not any(key):
            return
        sources.setdefault(key, dict(s))
    for r in read_csv(DATA / "all_sources_audit.csv"):
        add_source({**r, "inventory_stage": "initial_audit"})
    for path in [ROOT / "data/eu_data/expansion_manifest.json", DATA / "remaining12_round2/collection.metadata.json"]:
        doc = json.loads(path.read_text())
        for s in doc.get("sources", []):
            add_source({**s, "inventory_stage": path.stem})
    for r in observations:
        add_source({k: r.get(k) for k in ["source_id", "issuer_country", "source_file", "source_url", "source_sha256"]})
    reference_counts = Counter((r.get("source_file") or "", r.get("source_url") or "") for r in observations)
    source_rows = []
    for i, (key, s) in enumerate(sorted(sources.items()), 1):
        path = ROOT / key[0] if key[0] else None
        actual = sha(path) if path and path.is_file() else None
        expected = s.get("source_sha256") or s.get("sha256")
        if actual and expected:
            assert actual == expected, f"Source changed: {key[0]}"
        source_rows.append({"inventory_id": f"source_{i:04d}", "source_id": s.get("source_id"),
            "issuer_country": s.get("issuer_country"), "source_file": key[0], "source_url": key[1],
            "source_sha256": actual or expected, "local_file_exists": bool(actual),
            "observation_count": reference_counts[key],
            "statistical_role": "numeric_evidence" if reference_counts[key] else s.get("source_role", s.get("analysis_status", "research_or_metadata")),
            "inventory_stage": s.get("inventory_stage"),
            "notes_ru": s.get("findings_ru", s.get("notes_ru", s.get("limitations_ru", "")))})

    # Every original record and earlier selected row must survive unchanged in evidence.
    assert len([r for r in observations if (r.get("original_record_id") or "").startswith("obs_")]) == 751
    assert {r["input_record_id"] for r in cleaned} <= set(ids)
    by_id = {r["record_id"]: r for r in observations}
    for r in statistics:
        for rid in r.get("input_record_ids") or []:
            assert rid in by_id, (r["record_id"], rid)
    meta = {"created_at": datetime.now(timezone.utc).isoformat(),
        "policy": "comprehensive-evidence-v1", "out_dir": str(OUT.relative_to(ROOT)),
        "baseline_sha256": sha(DATA / "analysis_ready_observations_expanded.csv"),
        "layers": {"citizenship_short_stay": "Гражданство РФ; исходный отбор, неодинаковый охват",
                   "consulates_in_russia": "Все гражданства; консульства в России",
                   "border_all_nationalities": "Все гражданства; пограничные пункты стран выдачи",
                   "national_other": "Другие категории, подмножества и версии национальных источников"},
        "counts": {"observations": len(observations), "statistics": len(statistics), "sources": len(source_rows),
                   "by_layer": dict(Counter(r["layer"] for r in observations)),
                   "by_use_status": dict(Counter(r["use_status"] for r in observations))},
        "extractor_metadata": {k: {a: b for a, b in v.items() if a not in ["observations", "missing_observations", "derived_issuer_aggregates"]} for k, v in inputs.items()},
        "limits": ["Population layers must never be added to one another.",
                   "Country totals, consulate details, categories and historical editions overlap; filter use_status and visa_scope.",
                   "Not issued includes discontinued examinations and is not identical to refusals.",
                   "An absent observation is not a zero. A zero must have a source cell."]}
    serial = lambda rows: [{k: compact(v) if isinstance(v, (dict, list)) else v for k, v in r.items()} for r in rows]
    payload = {"metadata": meta, "tables": [
        {"stem": "comprehensive_observations", "fields": FIELDS, "rows": serial(observations)},
        {"stem": "comprehensive_country_statistics", "fields": FIELDS, "rows": serial(statistics)},
        {"stem": "comprehensive_sources", "fields": list(source_rows[0]), "rows": source_rows}]}
    (OUT / "export_payload.json").write_text(json.dumps(payload, ensure_ascii=False) + "\n")
    print(json.dumps(meta["counts"]))


if __name__ == "__main__":
    main()
