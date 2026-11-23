"""Assemble the 11 OpenDART filing types into a reproducible agent dataset."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import re
import tempfile
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zipfile import ZipFile

from dart_xml import date_value, index_zips, parse_candidates

ROOT = Path(__file__).resolve().parent
TYPES = json.loads((ROOT / "config" / "types.json").read_text(encoding="utf-8"))
SCHEMA_VERSION = "1.0"
CATALOG_COLUMNS = {
    "rcept_no": "접수번호", "rcept_date": "접수일", "corp_code": "기업고유번호",
    "stock_code": "종목코드", "company": "기업명", "sector": "업종", "report_name": "공시제목",
    "group_code": "최종_그룹코드", "group_name": "최종_그룹명", "label_method": "최종_분류방법",
}
FIELD_COLUMNS = [
    "rcept_no", "group_code", "field_key", "field_id", "snapshot_role", "context", "value", "unit",
    "field_status", "agent_eligible", "field_issue", "report_period", "economic_scope", "economic_subject",
    "label", "raw_value", "raw_unit", "document_member", "table", "row", "column", "source_sha256", "source",
]
FILING_COLUMNS = list(CATALOG_COLUMNS) + [
    "filing_stage", "event_id", "published_time", "source_url", "parse_status", "review_code",
    "evidence_rows", "agent_field_rows", "core_fields", "has_label_review", "performance_variant",
]
GENERIC = {"event_title":"text", "event_content":"text", "event_date":"date"}
ALLOWED_UNITS = {
    "money":{"KRW"}, "money_or_pct":{"KRW","%"}, "pct":{"%"}, "shares":{"shares"},
    "price":{"KRW/share"}, "date":{"date"}, "text":{""},
    "operating":{"KRW","USD","%","vehicles","tonne","Gcal","MWh","people"},
}
ACCEPTED_ROLES = {"current", "after"}


@contextmanager
def open_rows(path):
    if path.suffix.lower() == ".zip":
        with ZipFile(path) as z:
            members = [n for n in z.namelist() if n.lower().endswith(".csv")]
            if len(members) != 1:
                raise ValueError(f"Expected one CSV in {path.name}")
            with io.TextIOWrapper(z.open(members[0]), encoding="utf-8-sig", newline="") as stream:
                yield csv.DictReader(stream)
    else:
        opener = gzip.open if path.suffix.lower() == ".gz" else open
        with opener(path, "rt", encoding="utf-8-sig", newline="") as stream:
            yield csv.DictReader(stream)


@contextmanager
def atomic_text(path, bom=False):
    tmp = path.with_name(path.name + ".tmp")
    opener = gzip.open if path.suffix == ".gz" else open
    try:
        with opener(tmp, "wt", encoding="utf-8-sig" if bom else "utf-8", newline="") as stream:
            yield stream
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def dump_csv(path, cols, rows):
    with atomic_text(path, bom=True) as stream:
        writer = csv.DictWriter(stream, fieldnames=cols, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def load_catalog(path):
    catalog = {}
    with open_rows(path) as rows:
        translated = "접수번호" in (rows.fieldnames or ())
        mapping = CATALOG_COLUMNS if translated else {c:c for c in CATALOG_COLUMNS}
        if not set(mapping.values()) <= set(rows.fieldnames or ()):
            raise ValueError("Catalog columns do not match the Qwen CSV or data/labels.csv")
        for row in rows:
            filing = {new:row[old] for new,old in mapping.items()}
            code = filing["group_code"]
            if code not in TYPES:
                continue
            rid = filing["rcept_no"]
            if not re.fullmatch(r"\d{14}", rid) or rid in catalog:
                raise ValueError(f"Invalid or duplicate selected receipt: {rid}")
            day = date_value(filing["rcept_date"])
            if not day:
                raise ValueError(f"Invalid receipt date: {rid}")
            if filing["group_name"] != TYPES[code]["name"]:
                raise ValueError(f"Unexpected name for {code} on {rid}")
            filing.update(rcept_date=day, source_url=f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rid}")
            catalog[rid] = filing
    if not catalog:
        raise ValueError("The label catalog has no target H codes")
    return dict(sorted(catalog.items()))


def index_metadata(path, catalog):
    result = {}
    if path is not None:
        with open_rows(path) as rows:
            for row in rows:
                receipt = row.get("rcept_no")
                if receipt and receipt in catalog:
                    result[receipt] = row
    return result


def clean_source(value):
    return Path((value or "").replace("\\", "/")).name


def normalize_field(row, filing):
    result = {col: row.get(col, "") for col in FIELD_COLUMNS}
    result.update(rcept_no=filing["rcept_no"], group_code=filing["group_code"], document_member=clean_source(result["document_member"]))
    context = row.get("context") or {}
    if isinstance(context, str):
        try:
            context = json.loads(context)
        except json.JSONDecodeError:
            context = None
    invalid_context = not isinstance(context, dict)
    result["context"] = {} if invalid_context else context
    result["field_status"] = row.get("field_status") or row.get("value_status") or "not_disclosed"
    result["field_issue"] = "context_invalid" if invalid_context else ""
    result["source"] = result["source"] or "saved_body_evidence"
    code, field = filing["group_code"], result["field_id"]
    label = re.sub(r"[\s'\-]|^\d+\.", "", result["label"])
    if code == "H02" and field == "sales" and label.startswith("매출액(단위"):
        result["context"]["table_section"] = "supplementary_disclosure"
    if code == "H08" and field == "asset_or_project" and label == "투자구분":
        result["field_id"] = "project_type"
    if code == "H07" and field == "issuer_name" and label.endswith(":"):
        result["field_issue"] = "filer_header_not_target"
    if code == "H07" and field == "counterparty" and re.sub(r"[\s:]", "", result["value"]) in {
        "회사명(성명)", "회사명", "자본금(원)", "주요사업", "본점소재지(주소)", "회사와의관계",
    }:
        result["field_issue"] = "counterparty_label_not_value"
    return result


def read_evidence(paths, catalog):
    evidence = defaultdict(list)
    for path in paths:
        with open_rows(path) as rows:
            if not {"rcept_no", "field_id", "value", "unit"} <= set(rows.fieldnames or ()):
                raise ValueError(f"Evidence columns do not match the expected schema: {path.name}")
            for row in rows:
                filing = catalog.get(row["rcept_no"])
                if filing:
                    evidence[filing["rcept_no"]].append(normalize_field(row, filing))
    return evidence


def json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def identity(row):
    return (
        row["field_id"], row["snapshot_role"], json_text(row["context"]), row["report_period"],
        row["economic_scope"], row["economic_subject"],
    )


def valid_candidate(row, kind):
    if row["field_issue"]:
        return row["field_issue"]
    if kind is None:
        return "field_not_in_type_schema"
    if row["field_status"] != "observed" or row["value"] == "":
        return row["field_status"] if row["field_status"] != "observed" else "blank"
    if row["snapshot_role"] not in ACCEPTED_ROLES and not (
        row["group_code"] == "H22" and row["field_id"] == "controller_before" and row["snapshot_role"] == "before"
    ):
        return "historical_snapshot"
    if row["unit"] not in ALLOWED_UNITS[kind]:
        return "unit_invalid"
    if row["unit"] == "date" and date_value(row["value"]) != row["value"]:
        return "date_invalid"
    if row["unit"] in {"KRW","%","shares","KRW/share","USD","vehicles","tonne","Gcal","MWh","people"}:
        try:
            d = Decimal(row["value"])
            if not d.is_finite() or (row["unit"] == "shares" and d != d.to_integral_value()):
                return "numeric_value_invalid"
        except InvalidOperation:
            return "numeric_value_invalid"
    return ""


def qc(rows, type_spec):
    annotate_controllers(rows)
    pairs = defaultdict(list)
    deduped = {}
    for row in rows:
        shape = (*identity(row), row["unit"], row["value"], row["field_status"], row["document_member"], row["table"], row["row"], row["column"], row["source_sha256"])
        if shape in deduped:
            continue
        deduped[shape] = row
        row["field_key"] = hashlib.sha256(json_text([row["rcept_no"], *shape]).encode()).hexdigest()[:24]
        kind = type_spec["fields"].get(row["field_id"], GENERIC.get(row["field_id"]))
        row["field_issue"] = valid_candidate(row, kind)
        row["agent_eligible"] = False
        if not row["field_issue"]:
            pairs[identity(row)].append(row)
    for pair in pairs.values():
        if len({(r["value"], r["unit"]) for r in pair}) != 1:
            for row in pair:
                row["field_issue"] = "conflicting_values"
        else:
            pair[0]["agent_eligible"] = True
            for row in pair[1:]:
                row["field_issue"] = "equivalent_observation"
    return list(deduped.values())


def annotate_controllers(rows):
    if not rows or rows[0]["group_code"] != "H22":
        return
    anchors = defaultdict(dict)
    for r in rows:
        if r["field_id"] in {"controller_before", "controller_after"} and r["row"].isdigit():
            anchors[r["source_sha256"], r["table"]][r["field_id"]] = int(r["row"])
    for row in rows:
        if row["field_id"] not in {"holdings", "holding_pct"} or "controller_phase" in row["context"] or not row["row"].isdigit():
            continue
        a = anchors[row["source_sha256"], row["table"]]
        if {"controller_before", "controller_after"} <= a.keys():
            before, after = a["controller_before"], a["controller_after"]
            line = int(row["row"])
            if before < line <= after + 2 and before < after:
                row["context"]["controller_phase"] = "before" if line < after else "after"


def core_fields(rows, code, spec):
    out = set()
    for r in rows:
        if not r["agent_eligible"] or r["field_id"] not in spec["core"]:
            continue
        if code == "H01" and r["field_id"] == "operating_indicator":
            if r["context"].get("comparison") == "current" and r["unit"] != "%":
                out.add(r["field_id"])
            continue
        if code in {"H01","H02"} and (r["context"].get("comparison") != "current"
                                       or r["unit"] != "KRW" or r["context"].get("table_section")):
            continue
        out.add(r["field_id"])
    return sorted(out)


def orig_stage(title):
    m = re.match(r"^\[([^]]*정정[^]]*)\]", title)
    return m[1] if m else "일반"


def filing_result(filing, rows, meta, raw_reason):
    code = filing["group_code"]
    core = core_fields(rows, code, TYPES[code])
    eligible = [r for r in rows if r["agent_eligible"]]
    label_review = bool(not core and any(r["field_id"] in GENERIC for r in eligible))
    if core:
        status, reason = "structured", ""
    elif eligible:
        status, reason = "partial", "generic_form_review_label" if label_review else "core_fields_missing"
    elif rows:
        status, reason = "no_usable_fields", "source_values_missing_or_unresolved"
    else:
        status, reason = "no_evidence", raw_reason or "source_not_supplied"
    if any(r["field_issue"] == "conflicting_values" for r in rows):
        reason = "|".join(filter(None, (reason, "conflicting_field_values")))
    if any(r["field_status"] == "unit_conflict" for r in rows):
        reason = "|".join(filter(None, (reason, "reported_unit_conflict")))
    if status == "no_evidence" and (code == "H18" and "매매거래정지" in filing["report_name"] or
                                    code == "H12" and "해외증권시장주권등상장" in filing["report_name"]):
        label_review = True
        reason = "|".join(filter(None, (reason, "related_form_check_label")))
    variant = ""
    if code == "H01":
        metric_kind = "operating_indicator" in core
        other_amount = bool(set(core) - {"operating_indicator"})
        variant = "mixed" if metric_kind and other_amount else "operating_kpi" if metric_kind else "financial" if other_amount else "unresolved"
    return dict(filing, filing_stage=meta.get("stage") or orig_stage(filing["report_name"]),
                event_id=meta.get("event_id") or "", published_time=meta.get("published_time") or "",
                parse_status=status, review_code=reason, evidence_rows=len(rows), agent_field_rows=len(eligible),
                core_fields="|".join(core), has_label_review=label_review, performance_variant=variant)


def make_agent_record(filing, rows):
    fields = []
    for r in rows:
        if not r["agent_eligible"]:
            continue
        evidence = {key: r[key] for key in ("field_key", "document_member", "table", "row", "column", "source", "source_sha256") if r[key]}
        fields.append(dict(field_id=r["field_id"], value=r["value"], unit=r["unit"] or None,
                           context=r["context"], snapshot_role=r["snapshot_role"], report_period=r["report_period"] or None,
                           economic_scope=r["economic_scope"] or None, economic_subject=r["economic_subject"] or None,
                           field_class="general_context" if r["field_id"] in GENERIC else "type_specific", evidence=evidence))
    return dict(schema_version=SCHEMA_VERSION, **filing, fields=fields)


def serialize_field(row):
    return dict(row, context=json_text(row["context"]))


def review_feature(row, fields):
    """Illustrative feature table for H04. Use reported and computed ratios separately."""
    applicable = [f for f in fields if f["agent_eligible"]]
    def unique(field):
        matches = [r for r in applicable if r["field_id"] == field]
        return matches[0] if len(matches) == 1 else None

    amount, sales, ratio = map(unique, ("contract_amount", "recent_sales_krw", "revenue_ratio_pct"))
    start, end = map(unique, ("contract_start", "contract_end"))
    size_pct = ""
    duration_days = ""
    if amount and sales and amount["economic_scope"] == sales["economic_scope"] and Decimal(sales["value"]) > 0:
        size_pct = str(round(100 * Decimal(amount["value"]) / Decimal(sales["value"]), 6))
    if start and end and start["economic_scope"] == end["economic_scope"]:
        delta = (date.fromisoformat(end["value"]) - date.fromisoformat(start["value"])).days
        if delta >= 0:
            duration_days = delta
    return dict(rcept_no=row["rcept_no"], parse_status=row["parse_status"], contract_amount_krw=amount["value"] if amount else "",
                recent_sales_krw=sales["value"] if sales else "", reported_sales_ratio_pct=ratio["value"] if ratio else "",
                calculated_sales_ratio_pct=size_pct, contract_start=start["value"] if start else "",
                contract_end=end["value"] if end else "", elapsed_calendar_days=duration_days,
                is_termination="해지" in row["report_name"] or any("해지금액" in r["label"] for r in applicable if r["field_id"] == "contract_amount"))


def assemble(catalog_path, evidence_paths, raw_dirs, filing_index, out, retry_partial=False):
    catalog = load_catalog(catalog_path)
    evidence = read_evidence(evidence_paths, catalog)
    meta = index_metadata(filing_index, catalog)
    wanted = set(catalog) if retry_partial else set(catalog) - set(evidence)
    zip_index = index_zips(raw_dirs, wanted) if raw_dirs else {}
    results = []
    coverage = Counter()
    source_mode = Counter()
    rollup = defaultdict(Counter)
    original_zip_attempts = 0
    h04 = []
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".parse-", dir=out) as staging:
        stage = Path(staging)
        with atomic_text(stage / "fields.csv.gz", bom=True) as fs, atomic_text(stage / "agent_input.jsonl.gz") as js:
            fw = csv.DictWriter(fs, fieldnames=FIELD_COLUMNS, extrasaction="ignore")
            fw.writeheader()
            for receipt, filing in catalog.items():
                code = filing["group_code"]
                spec = TYPES[code]
                saved = evidence.get(receipt, [])
                fields = qc(saved, spec)
                needs_raw = not saved or (retry_partial and not core_fields(fields, code, spec))
                reason = ""
                from_raw = False
                if needs_raw and raw_dirs:
                    original_zip_attempts += bool(zip_index.get(receipt))
                    raw, reason = parse_candidates(zip_index.get(receipt, []), filing, spec)
                    if raw:
                        parsed = qc([normalize_field(r, filing) for r in raw], spec)
                        if not saved or core_fields(parsed, code, spec):
                            fields = parsed
                            from_raw = True
                result = filing_result(filing, fields, meta.get(receipt, {}), reason)
                results.append(result)
                source_mode["direct_zip_this_pipeline" if from_raw else "prior_evidence" if saved else "no_evidence"] += 1
                rollup[code]["total"] += 1
                rollup[code][result["parse_status"]] += 1
                rollup[code]["review_queue"] += bool(result["review_code"])
                rollup[code]["type_review"] += result["has_label_review"]
                rollup[code]["read_from_zip_this_pipeline"] += from_raw
                for field_id in {r["field_id"] for r in fields if r["agent_eligible"]}:
                    coverage[code, field_id] += 1
                if code == "H04":
                    h04.append(review_feature(result, fields))
                fw.writerows(serialize_field(r) for r in fields)
                js.write(json_text(make_agent_record(result, fields)) + "\n")

        cols = ["group_code","group_name","total","structured","partial","no_usable_fields","no_evidence",
                "type_review","review_queue","read_from_zip_this_pipeline"]
        def summarise(code, counts):
            return dict(group_code=code, group_name=TYPES.get(code, {}).get("name", "합계"),
                        **{col:counts[col] for col in cols[2:]})
        total = sum(rollup.values(), Counter())
        dump_csv(stage/"summary.csv", cols, [summarise(c,rollup[c]) for c in TYPES] + [summarise("ALL",total)])
        dump_csv(stage/"filings.csv", FILING_COLUMNS, results)
        dump_csv(stage/"review.csv", FILING_COLUMNS, [r for r in results if r["review_code"]])
        dump_csv(stage/"field_coverage.csv", ["group_code","field_id","observed_receipts","total_receipts"], (
            dict(group_code=c, field_id=f, observed_receipts=coverage[c,f], total_receipts=rollup[c]["total"])
            for c in TYPES for f in [*TYPES[c]["fields"], *GENERIC]
        ))
        if h04:
            dump_csv(stage/"h04_contract_features.csv", list(h04[0]), h04)
        with catalog_path.open("rb") as original:
            catalog_hash = hashlib.file_digest(original,"sha256").hexdigest()
        report = {"schema_version":SCHEMA_VERSION, "catalog_sha256":catalog_hash, "raw_zip_attempts":original_zip_attempts,
                  "records":len(results), "source_receipts":dict(source_mode), "result_totals":dict(total),
                  "agent_rows_with_fields":sum(r["agent_field_rows"]>0 for r in results)}
        (stage/"run_summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        for path in stage.iterdir():
            os.replace(path, out/path.name)
    return report


def cli():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--catalog", type=Path, default=ROOT/"data"/"labels.csv")
    arg.add_argument("--evidence", type=Path, action="append", default=[])
    arg.add_argument("--raw-zip-dir", type=Path, action="append", default=[])
    arg.add_argument("--filing-index", type=Path)
    arg.add_argument("--out", type=Path, default=ROOT/"results_local")
    arg.add_argument("--retry-partial", action="store_true")
    opts = arg.parse_args()
    if not opts.evidence and not opts.raw_zip_dir:
        arg.error("Supply --evidence and/or --raw-zip-dir")
    print(json.dumps(assemble(opts.catalog, opts.evidence, opts.raw_zip_dir, opts.filing_index, opts.out, opts.retry_partial),ensure_ascii=False,indent=2))


if __name__ == "__main__":
    cli()
