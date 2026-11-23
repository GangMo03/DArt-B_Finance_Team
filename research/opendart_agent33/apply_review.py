"""R9 접수번호와 원문 인용문을 대조해 검토 CSV의 파싱 결과를 만든다."""
from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from build_agent import SCHEMA, choose_documents, read_csv, run, write_csv
from dart_xml import index_zips, tag

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src" / "agent"))
from final_data import DATA_DIR, load  # noqa: E402

REVIEW_DIR = "opendart_agent33_review"
RUNTIME_FILE = "review_agent_input.jsonl.gz"
DART = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo="


def comparable(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).split()).replace("ㆍ", "·")


def verify_quote(row: dict, paths: list[Path]) -> tuple[dict | None, str]:
    document, status = choose_documents(paths, row["rcept_no"])
    if not document:
        return None, status
    root, member, digest, _ = document
    if member != row["document_member"]:
        return None, "member_mismatch"
    body = next((node for node in root.iter() if tag(node) == "body"), root)
    text = " ".join(body.itertext())
    quote = row["evidence_quote"].strip()
    # 검토 CSV의 ' | '는 원문 표의 셀 사이에 붙인 표시다.
    quote_text = comparable(re.sub(r"\s+\|\s+", "", quote))
    if not quote_text or quote_text not in comparable(text):
        return None, "quote_mismatch"
    return {"text": quote, "document_member": member, "source_sha256": digest}, "verified"


def apply(review: Path, data_root: Path, zip_roots: list[Path]) -> dict:
    data = load(data_root)
    selected = data.car.set_index("receipt")["parser_family"].to_dict()
    catalog = {row.receipt: row for row in data.catalog.itertuples(index=False)}
    reviews = list(read_csv(review))
    receipts = {r["rcept_no"] for r in reviews}
    if not reviews or len(receipts) != len(reviews):
        raise ValueError("검토 CSV가 비었거나 접수번호가 중복됩니다.")
    labels, accepted, evidence, audit = [], [], {}, []
    indexed = index_zips(zip_roots, receipts)
    for r in reviews:
        rid = r["rcept_no"]
        filing = catalog.get(rid)
        family = r["parser_family"]
        decision = r["decision_status"]
        if (not re.fullmatch(r"[0-9]{14}", rid) or filing is None
                or comparable(r["title"]) != comparable(filing.title)
                or comparable(r["company"]) != comparable(filing.name)
                or r["dart_url"] != DART + rid):
            raise ValueError(f"R9의 공시와 일치하지 않는 검토 행: {rid}")
        if decision == "accepted":
            if (family not in SCHEMA or r["event_subtype"] not in SCHEMA[family]["variants"]
                    or selected.get(rid) != family):
                raise ValueError(f"정의되지 않은 검토 유형 또는 세부 유형: {rid}")
            verified, state = verify_quote(r, indexed.get(rid, []))
            if verified:
                accepted.append(r)
                evidence[rid] = verified
        elif decision == "review" and family == "REVIEW" and rid not in selected:
            state = "review"
        else:
            raise ValueError(f"정의되지 않은 검토 상태: {rid}")
        audit.append({"rcept_no": rid, "decision_status": decision, "verification": state, "parser_family": family})
        correction = filing.title.strip().startswith(("[기재정정]", "[첨부정정]", "[정정]"))
        labels.append(dict(rcept_no=rid, rcept_date=filing.date.date().isoformat(),
                           corp_code=filing.corp_code, stock_code=filing.stock, company=filing.name,
                           report_title=filing.title, parser_family="REVIEW", parser_family_name="검토 대기",
                           event_subtype="", event_direction="", correction_flag=str(correction).lower(),
                           extraction_mode="correction_before_after" if correction else "original",
                           dart_url=DART + rid, original_receipt="", previous_receipt="",
                           correction_link_status="", label_status="review", evidence_source="review_final.csv"))
    output = data_root / REVIEW_DIR
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="review-", dir=output) as path:
        staged = Path(path)
        labels_path, review_path = staged / "review_labels.csv", staged / "verified_review.csv"
        write_csv(labels_path, list(labels[0]), labels)
        write_csv(review_path, list(reviews[0]), accepted)
        stats = run(labels_path, staged, zip_roots=zip_roots, review=review_path)
        write_csv(staged / "review_verification.csv", list(audit[0]), audit)
        reasons = {a["rcept_no"]: a["verification"] for a in audit}
        with (gzip.open(staged / "agent_input.jsonl.gz", "rt", encoding="utf-8") as source,
              gzip.open(staged / RUNTIME_FILE, "wt", encoding="utf-8") as target):
            for line in source:
                row = json.loads(line)
                rid = row["rcept_no"]
                row["verification"] = reasons[rid]
                row["review_quote"] = evidence.get(rid)
                target.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
        stats["review_verification"] = dict(Counter(r["verification"] for r in audit))
        (staged / "summary.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for file in staged.iterdir():
            file.replace(output / file.name)
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--zip-root", type=Path, action="append", required=True)
    parser.add_argument("--data", type=Path, default=DATA_DIR)
    args = parser.parse_args()
    print(json.dumps(apply(args.review, args.data, args.zip_root), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
