#!/usr/bin/env python3
"""공시그널이 읽는 최종 공시·CAR·파싱 배포본을 대조한다."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from fetch_final_data import CLASSIFIED_WORKBOOK, DATA_DIR, FULL_REPORT, WORKBOOK

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
import final_data
import parsed_evidence


def evidence_counts(records: dict, path: Path) -> tuple[int, int]:
    accepted = {}
    for receipt, record in records.items():
        fields = record["fields"]
        if len(fields) != record["agent_field_rows"]:
            raise ValueError(f"{receipt}: 파싱 항목 수가 메타데이터와 다릅니다.")
        for field in fields:
            key = (receipt, field["evidence"]["field_key"])
            if key in accepted:
                raise ValueError(f"{receipt}: 파싱 항목의 근거 키가 중복됩니다.")
            accepted[key] = (field["field_id"], str(field["value"]), field["unit"] or "", field["snapshot_role"])
    found = set()
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as handle:
        for source in csv.DictReader(handle):
            key = (source["rcept_no"], source["field_key"])
            if key not in accepted:
                continue
            expected = (source["field_id"], source["value"], source["unit"], source["snapshot_role"])
            if (key in found or source["agent_eligible"].lower() != "true"
                    or source["field_status"] != "observed" or accepted[key] != expected):
                raise ValueError(f"{key[0]}: 파싱값과 근거 표의 항목·값·단위·역할을 대조할 수 없습니다.")
            found.add(key)
    missing = len(accepted) - len(found)
    if missing:
        raise ValueError(f"원문 근거 표와 연결되지 않은 파싱 항목이 {missing:,}건입니다.")
    return len(accepted), sum(bool(record["fields"]) for record in records.values())


def check() -> dict:
    data = final_data.load()
    parsed = parsed_evidence.load()
    if parsed is None or not parsed.records:
        raise ValueError("GitHub 11개 유형의 파싱 자료를 읽을 수 없습니다.")

    car_receipts = set(data.car["receipt"])
    matched = set()
    for filing in data.catalog.itertuples():
        record = parsed.records.get(filing.receipt)
        if record is None:
            continue
        if not parsed_evidence.matches(record, filing):
            raise ValueError(f"{filing.receipt}: 파싱 공시의 기업·종목·접수일을 확인해 주세요.")
        matched.add(filing.receipt)
    if len(matched) != len(parsed.records):
        raise ValueError(f"전체 공시 목록과 연결되지 않은 파싱 공시 {len(parsed.records) - len(matched):,}건이 있습니다.")

    package = parsed_evidence.RESULTS
    evidence_table = package / "fields.csv.gz"
    count, populated = evidence_counts(parsed.records, evidence_table)
    files = [DATA_DIR / FULL_REPORT, DATA_DIR / CLASSIFIED_WORKBOOK, DATA_DIR / WORKBOOK, package / "agent_input.jsonl.gz",
             evidence_table, package / "h04_contract_features.csv", parsed_evidence.PACKAGE / "config/types.json"]
    hashes = {}
    for path in files:
        with path.open("rb") as handle:
            hashes[path.name] = hashlib.file_digest(handle, "sha256").hexdigest()

    default = f"same_{final_data.DEFAULT_WINDOW}"
    valid = data.car[data.car[default].notna()]
    return {
        "as_of": final_data.AS_OF,
        "catalog_filings": len(data.catalog),
        "stocks": int(data.catalog["stock"].nunique()),
        "selected_filings": len(data.car),
        "selected_types": int(data.car["parser_family"].nunique()),
        "default_car_window": final_data.DEFAULT_WINDOW,
        "valid_default_car": len(valid),
        "valid_default_car_by_year": {int(k): int(v) for k, v in valid["date"].dt.year.value_counts().sort_index().items()},
        "valid_default_car_unique_stock_days": len(valid[["stock", "same_day"]].drop_duplicates()),
        "parsed_filings": len(matched),
        "parsed_filings_outside_car": len(matched - car_receipts),
        "parsed_filings_with_fields": populated,
        "parsed_status_counts": dict(Counter(row["parse_status"] for row in parsed.records.values())),
        "parsed_groups": len({row["group_code"] for row in parsed.records.values()}),
        "parsed_filings_with_default_car": int(valid["receipt"].isin(matched).sum()),
        "eligible_fields_with_evidence": count,
        "sha256": hashes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        data = check()
    except (OSError, EOFError, KeyError, ValueError) as exc:
        print(f"공시그널 데이터 점검 실패. {exc}", file=sys.stderr)
        return 1
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
