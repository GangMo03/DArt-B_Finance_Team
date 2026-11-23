#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""화면과 같은 공시그널 에이전트로 골든셋 예측 파일을 만든다. 채점은 `score.py`.

    python src/pipeline/fetch_final_data.py
    python eval/run_agent200_predictions.py --out eval/predictions.jsonl
    python eval/score.py --pred eval/predictions.jsonl --scope verified

`--agent adr031`을 지정하면 이전 연구 평가를 재현한다. 수치는 답변에서 확인한 값과
근거 접수번호를 사용한다. 골든셋 정답은 수치 변환에 사용하지 않는다.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "agent"))
sys.path.insert(0, str(ROOT / "src" / "analysis"))

GOLDEN = ROOT / "eval" / "golden_set.jsonl"

# data_parsed `field_id` → 골든셋 수치 지표 이름. **이름만 옮긴다** — 값은 에이전트가 공시 표에서 읽은 것
# (`Answer.stats["observed"]`)이고 골든셋 정답은 읽지 않는다.
# 예정발행가는 공시 단계로 이름을 가른다: 원공시(일반)면 `issue_price_planned`, 정정 공시면 직전 예정가
# `issue_price_prior`. 채점기는 정의되지 않은 키가 하나라도 있으면 오답이라 한 값에 이름 하나만 낸다.
METRIC = {
    "contract_amount": "contract_amount",
    "revenue_ratio_pct": "revenue_ratio_pct",
    "offer_price": "offer_price",
    "issue_shares": "issue_shares",
    "issue_price_confirmed": "issue_price_final",
    "purpose_facilities_krw": "facility_funds",
    "purpose_securities_krw": "securities_acquisition_funds",
}
# data_parsed 단위 → 골든셋 단위 표기 (채점기는 단위 문자열이 같아야 한다)
UNIT = {"KRW": "원", "KRW/share": "원/주", "shares": "주", "%": "%", "pct": "%"}


def parsed_numbers_of(answer, case: dict) -> dict:
    """답변 수치에서 공시일·종목·단위가 확인된 채점 키를 만든다."""
    filings = {row["rcept_no"]: row for row in answer.evidence}
    grouped: dict[str, set[tuple[int | float, str]]] = {}
    for entry in answer.values:
        filing = filings.get(entry.get("rcept_no"))
        if not filing or not filing.get("stock_code") or entry.get("종속") or entry["항목"] == "해지금액":
            continue
        fid, role = entry["field_id"], entry["role"]
        metric = METRIC.get(fid) if role in {"current", "after"} else None
        if fid == "issue_price_estimated":
            stage = case.get("stage") or ""
            if role == "before" and "정정" in stage:
                metric = "issue_price_prior"
            elif role in {"current", "after"} and stage in {"일반", "최초 제출"}:
                metric = "issue_price_planned"
        unit = UNIT.get(entry["unit"])
        if metric and unit:
            key = f"{metric}|{filing['stock_code']}|{filing['rcept_dt']}"
            grouped.setdefault(key, set()).add((entry["값"], unit))
    # 같은 키에 다른 맥락의 숫자가 충돌하면 어느 쪽도 확정해 내보내지 않는다.
    out = {}
    for key, values in grouped.items():
        if len(values) == 1:
            value, unit = next(iter(values))
            out[key] = {"value": value, "unit": unit}
    return out


def numbers_of(r) -> dict:
    """지표|종목코드|공시일 → {value, unit}."""
    result = (r.stats or {}).get("final_result") or {}
    if result.get("kind") == "parsed":
        return parsed_numbers_of(r, result["case"])
    out = {}
    for o in (r.stats or {}).get("observed", []) or []:
        if o.get("role") not in ("current", "after") or not o.get("stock_code"):
            continue
        m = METRIC.get(o["field_id"])
        if o["field_id"] == "issue_price_estimated":
            m = "issue_price_planned" if o.get("stage") == "일반" else "issue_price_prior"
        if m:
            out.setdefault(f"{m}|{o['stock_code']}|{o['date']}",
                           {"value": o["value"], "unit": UNIT.get(o.get("unit", ""), o.get("unit", ""))})
    return out


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="골든셋 → 공시그널 예측")
    ap.add_argument("--golden", default=str(GOLDEN))
    ap.add_argument("--out", required=True)
    ap.add_argument("--detail")
    ap.add_argument("--agent", choices=("gongsignal", "adr031"), default="gongsignal", help="평가할 에이전트")
    ap.add_argument("--with-llm", action="store_true", help="에이전트에 설정된 API 사용")
    a = ap.parse_args(argv)

    if a.agent == "adr031":
        from agent200 import answer
    else:
        from final_agent import answer, readiness, COMMAND, parsed_source
        if error := readiness():
            ap.error(f"{error} 먼저 `{COMMAND}`를 실행해 주세요.")
        if parsed_source.load() is None:
            ap.error("GitHub의 opendart_11groups/results 파싱 자료가 필요합니다.")

    golden = [json.loads(x) for x in Path(a.golden).read_text(encoding="utf-8").splitlines() if x.strip()]
    rows, details = [], []
    for i, g in enumerate(golden, 1):
        t0 = time.time()
        try:
            r = answer(g["question"], use_llm=None if a.with_llm else False)
            body, kind, cites = r.text, r.kind, r.citations()
            nums = numbers_of(r)
            det = {"route": kind, "stage": r.stage, "full_text": str(r),
                   "explanation": (r.stats or {}).get("plain_explanation")}
        except Exception as e:                       # noqa: BLE001 — 한 문항이 터져도 나머지는 받는다
            body, kind, cites, nums = f"[오류] {type(e).__name__}: {e}", "오류", [], {}
            det = {"route": "오류", "stage": "", "full_text": body}
        dt = time.time() - t0
        rows.append({"id": g["id"], "answer": body, "citations": cites, "refused": kind == "거절",
                     "numbers": nums, "latency_s": round(dt, 2)})
        details.append({"id": g["id"], "type": g["type"], **det})
        print(f"[{i:>2}/{len(golden)}] {g['id']:<9} {g['type']:<5} → {kind:<5} 근거 {len(cites)}건 {dt:5.1f}초",
              flush=True)
    Path(a.out).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    if a.detail:
        Path(a.detail).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in details),
                                  encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
