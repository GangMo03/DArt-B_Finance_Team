"""Load R9 review records backed by a verified original excerpt."""
from __future__ import annotations

import gzip
import json
import re
from functools import lru_cache
from pathlib import Path


RELATIVE_PATH = Path("opendart_agent33_review/review_agent_input.jsonl.gz")
SCHEMA_FILE = Path(__file__).resolve().parents[2] / "research/opendart_agent33/data/parser_schema.json"


@lru_cache(maxsize=2)
def _read(path: Path, version: tuple) -> tuple[dict, dict]:
    labels = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))["labels"]
    records = {}
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        for line in handle:
            record = json.loads(line)
            receipt = record["rcept_no"]
            if not re.fullmatch(r"[0-9]{14}", receipt) or receipt in records:
                raise ValueError("33개 유형 검토 자료의 접수번호 오류")
            records[receipt] = record
    return records, labels


def case(root: Path, filing) -> dict | None:
    path = root / RELATIVE_PATH
    try:
        info = path.stat()
        records, labels = _read(path, (info.st_mtime_ns, info.st_size))
    except (OSError, EOFError, ValueError, TypeError, KeyError):
        return None
    row = records.get(filing.receipt)
    if (row is None or row.get("stock_code") != filing.stock or row.get("corp_code") != filing.corp_code
            or row.get("rcept_date") != filing.date.date().isoformat() or row.get("report_title") != filing.title):
        return None
    result = {"name": filing.name, "title": filing.title, "receipt": filing.receipt,
              "date": filing.date.date().isoformat(), "group": "검토 대기", "quote": "", "items": []}
    label = labels.get(row.get("parser_family"), {})
    quote = row.get("review_quote") or {}
    digest = quote.get("source_sha256", "")
    if (row.get("verification") != "verified" or row.get("label_status") != "assigned"
            or row.get("event_subtype") not in label.get("variants", [])
            or not quote.get("text") or not quote.get("document_member") or not re.fullmatch(r"[0-9a-f]{64}", digest)):
        return result
    result.update(group=label["name"], quote=quote["text"])
    for field in row.get("fields", []):
        source = field.get("evidence") or {}
        display = label.get("fields", {}).get(field.get("field_id"))
        if (display and field.get("value") and field.get("snapshot_role") == "current"
                and source.get("origin") in {"direct_zip", "direct_zip_specialized"}
                and source.get("source_sha256") == digest and source.get("document_member") == quote["document_member"]
                and all(source.get(name) for name in ("table", "row", "column"))):
            qualifiers = field.get("context") or {}
            result["items"].append({"항목": source.get("source_label") or display, "값": str(field["value"]),
                                    "단위": field.get("unit") or "", "보고기간": field.get("report_period") or "",
                                    "대상": field.get("economic_subject") or "", "범위": field.get("economic_scope") or "",
                                    "구분": qualifiers.get("share_class") or "", "표": source["table"],
                                    "행": source["row"], "열": source["column"]})
    return result
