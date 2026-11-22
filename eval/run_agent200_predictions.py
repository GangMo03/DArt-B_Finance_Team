#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""골든셋 50문항을 **200개 기업판 에이전트(`agent200.py`)** 에 넣어 예측 파일을 만든다. 채점은 `score.py`.

이 스크립트가 답하는 질문: 기존 골든셋으로 200개판 에이전트를 평가하면 무엇이 되고 무엇이 안 되는가?

    python eval/run_agent200_predictions.py --out eval/results/agent200_predictions.jsonl \
        --detail eval/results/agent200_detail.jsonl
    python eval/score.py --pred eval/results/agent200_predictions.jsonl --scope all --include-unverified \
        --out eval/results/agent200_골든셋.md --json-out eval/results/agent200_골든셋.json

왜 따로 두나: `run_agent_predictions.py`는 50개판(`answer.py`)과 `parsed/chunks.jsonl`을 전제로 한다.
골든셋 문항의 공시는 50개 기업 공시라 200개 데이터(`data_parsed/`)에 전부 들어 있으므로
**같은 골든셋을 그대로 쓴다.** 예측 형식은 같다(answer·citations·refused·numbers·latency_s).

- `answer`는 `Answer.text`(핵심 진술)만. 화면용 전체는 `--detail`
- `numbers`는 에이전트가 공시 표에서 읽은 값(`stats["observed"]`)을 골든셋 지표 이름(METRIC)으로만 옮긴다
- 골든셋 파일은 읽기만 한다(해시 보호 대상과 무관하게 수정하지 않는다)
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import time
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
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


def numbers_of(r) -> dict:
    """지표|종목코드|공시일 → {value, unit}. 정정 공시는 정정 후(after)·현재(current) 값만 낸다."""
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
    ap = argparse.ArgumentParser(description="골든셋 → agent200 예측")
    ap.add_argument("--golden", default=str(GOLDEN))
    ap.add_argument("--out", required=True)
    ap.add_argument("--detail")
    ap.add_argument("--with-llm", action="store_true", help="설정된 API로 보충 설명을 만들고 detail에 별도 출력")
    a = ap.parse_args(argv)

    import agent200 as A2

    golden = [json.loads(x) for x in Path(a.golden).read_text(encoding="utf-8").splitlines() if x.strip()]
    rows, details = [], []
    for i, g in enumerate(golden, 1):
        t0 = time.time()
        try:
            r = A2.answer(g["question"], use_llm=None if a.with_llm else False)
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
