"""Independent conservation, aggregation, population and output checks."""
import argparse
import csv
import hashlib
import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZipFile

from PIL import Image
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/processed/eu/comprehensive"
checks = []


def check(name, passed, details=None):
    checks.append({"name": name, "passed": bool(passed), "details": details})
    if not passed:
        raise AssertionError((name, details))


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def scalar(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def main(published=False):
    meta = json.loads((OUT / "collection.metadata.json").read_text())
    payload = None if published else json.loads((OUT / "export_payload.json").read_text())
    tables = {}
    for i, output in enumerate(meta["outputs"]):
        path = ROOT / output["path"]; rows = read(path); stem = path.stem; tables[stem] = rows
        check("csv_sha_and_shape:" + stem, sha(path) == output["sha256"] and len(rows) == output["rows"] and len(rows[0]) == output["columns"])
        def equal(actual, expected):
            if isinstance(expected, (int, float)) and not isinstance(expected, bool):
                return actual != "" and float(actual) == float(expected)
            return actual == scalar(expected)
        if payload is not None:
            table = payload["tables"][i]
            check("exact_authoring_roundtrip:" + stem, list(rows[0]) == table["fields"] and all(equal(a[k],b.get(k)) for a,b in zip(rows,table["rows"]) for k in table["fields"]))
    obs = tables["comprehensive_observations"]; stat = tables["comprehensive_country_statistics"]
    by_id = {r["record_id"]:r for r in obs}
    check("38626_unique_evidence_records", len(obs) == len(by_id) == 38626)
    check("34410_numeric_4216_explicit_missing", sum(r["value"] != "" for r in obs) == 34410 and sum(r["value"] == "" for r in obs) == 4216)
    clean = read(ROOT / "data/processed/eu/analysis_ready_observations_expanded.csv")
    raw = read(ROOT / "data/processed/eu/all_verified_observations.csv")
    check("original599_sha_unchanged", sha(ROOT / "data/processed/eu/analysis_ready_observations_expanded.csv") == "9568c0433cb9d8ac25355ed74270217f4362470329f56a80347bdb91eada0792")
    check("original751_exact_conservation", all(json.loads(by_id[f"obs_{i:06d}"]["original_row_json"]) == r for i,r in enumerate(raw,1)))
    check("all599_selected_ids_conserved", all(r["input_record_id"] in by_id for r in clean))
    check("all165_exclusions_retained", all(r["input_record_id"] in by_id for r in read(ROOT/"data/processed/eu/analysis_exclusions.csv")))
    check("all10_round2_context_retained", all(r["context_observation_id"] in by_id for r in read(ROOT/"data/processed/eu/remaining12_round2/remaining12_ru_contextual_observations.csv")))
    check("geography_never_marked_RUS_citizenship", all(not r["citizenship"] and r["application_country"] == "RUS" for r in obs if r["layer"] == "consulates_in_russia"))
    check("border_never_marked_RUS_citizenship", all(not r["citizenship"] for r in obs if r["layer"] == "border_all_nationalities"))
    check("ambiguous_population_has_no_confirmed_citizenship", all(not r["citizenship"] for r in obs if r["population_basis"] == "ambiguous_population"))
    check("all_statistic_ids_unique", len(stat) == len({r["record_id"] for r in stat}) == 6652)
    check("no_subsets_or_old_versions_in_statistic_selection", all(r["use_status"] not in {"subset","superseded","duplicate_publication","ambiguous"} for r in stat))
    derived = [r for r in stat if r["is_derived"] == "true"]
    for r in derived:
        rr = [by_id[i] for i in json.loads(r["input_record_ids"])]
        expected = sum(float(i["value"]) for i in rr) if all(i["value"] != "" for i in rr) else None
        actual = float(r["value"]) if r["value"] else None
        check("derived_sum:" + r["record_id"], actual == expected)
    check("32_ES_components_have_parent", len([r for r in obs if r['parent_record_ids'] and json.loads(r['parent_record_ids'])]) == 32)
    fr = [r for r in obs if r["issuer_country"] == "FR" and r["visa_scope"] == "all_types_not_short_stay"]
    check("FR_latest12_and_11_superseded", Counter(r["use_status"] for r in fr) == {"context":12,"superseded":11})
    checked_paths = set(); unavailable_paths = set()
    for r in tables["comprehensive_sources"]:
        if r["local_file_exists"] == "true" and r["source_file"] not in checked_paths:
            if published and not (ROOT/r["source_file"]).is_file():
                unavailable_paths.add(r["source_file"])
                continue
            check("source_sha:" + r["source_file"], sha(ROOT/r["source_file"]) == r["source_sha256"])
            checked_paths.add(r["source_file"])
    for r in obs:
        check("evidence_has_source_and_locator:" + r["record_id"], bool(r["source_url"] and r["source_file"] and r["source_sha256"] and (r["source_cell"] or r["source_page"] or r["source_locator"])))
    plot = json.loads((OUT/"plot_manifest.json").read_text())
    check("plot_metadata_current", plot["collection_metadata_sha256"] == sha(OUT/"collection.metadata.json"))
    refs = {r["record_id"]:r for r in obs+stat}
    for f in plot["figures"]:
        path = ROOT/f["file"]; im = Image.open(path); im.verify()
        check("PNG:" + f["figure_id"], sha(path) == f["png_sha256"])
        for key in ["statistic_ids","geography_statistic_ids","citizenship_observation_ids"]:
            check("plot_ids:"+f["figure_id"]+":"+key, all(i in refs for i in f.get(key,[])))
    check("29_countries_and33_figures",len(plot["figures"]) == 33 and len([f for f in plot["figures"] if f.get("issuer_country")]) == 29)
    check("423_geographic_country_year_pairs",plot["geographic_country_year_pairs"] == 423)
    pdf = ROOT/"output/pdf/eu_visa_trends_2009_2025_report.pdf"; reader = PdfReader(pdf)
    text = "\n".join(p.extract_text() or "" for p in reader.pages)
    check("PDF_pages_nonempty", all(len(p.extract_text() or "") > 100 for p in reader.pages),len(reader.pages))
    check("report_distinguishes_populations", all(s in text for s in ["гражданство", "место подачи", "423", "not issued", "2009-2025"]))
    uris = {a.get_object().get('/A',{}).get('/URI') for p in reader.pages for a in p.get('/Annots',[]) if a.get_object().get('/A',{}).get('/URI')}
    check("statistical_source_URLs_in_PDF", {r['source_url'] for r in stat if r['source_url']} <= uris)
    archive = OUT/"country_trend_charts_2009_2025.zip"
    if not published or archive.is_file():
        with ZipFile(archive) as z:
            check("ZIP_crc_and33_figures", z.testzip() is None and len(z.namelist()) == 34)
            check("ZIP_bytes_current",all(z.read(Path(f["file"]).name)==(ROOT/f["file"]).read_bytes() for f in plot["figures"]))
    summary = {"validated_at":datetime.now(timezone.utc).isoformat(),"status":"pass","visual_review":"pending",
        "scope":"published_snapshot" if published else "full_local_audit",
        "counts":{"checks":len(checks),"passed":sum(r['passed'] for r in checks),"evidence_rows":len(obs),"numeric_rows":34410,
            "explicit_missing_rows":4216,"country_statistic_rows":len(stat),"derived_checked":len(derived),"source_files_checked":len(checked_paths),
            "source_files_unavailable":len(unavailable_paths),
            "PDF_pages":len(reader.pages),"figures":33},"checks":checks,
        "artifacts":{str(p.relative_to(ROOT)):sha(p) for p in [pdf,OUT/'plot_manifest.json',OUT/'collection.metadata.json']}}
    if published:
        summary.pop("checks")
        summary["limits"] = ["Absent original source documents were not revalidated; restore them for the full local audit.",
                             "The private authoring payload is not required for published snapshot verification."]
    (OUT/("published.validation.json" if published else "validation.json")).write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(summary['counts']))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--published", action="store_true", help="Verify the committed snapshot without raw sources or export payload")
    main(published=parser.parse_args().published)
