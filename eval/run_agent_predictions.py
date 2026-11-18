#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""골든셋 질문을 에이전트에 넣어 예측 파일을 만든다. 채점은 `score.py`가 한다.

이 스크립트가 답하는 질문: **에이전트가 골든셋 50문항에 실제로 뭐라고 답하는가?**

    python eval/run_agent_predictions.py                      # 전체
    python eval/run_agent_predictions.py --only fact-001       # 한 문항만
    python eval/run_agent_predictions.py --verified-only       # 검증된 문항만
    python eval/score.py --pred eval/predictions.jsonl --out eval/results/점수.md

예측 한 줄의 형식 (score.py가 보는 키)
    {"id": "...", "answer": "...", "citations": ["14자리 접수번호", ...],
     "refused": true/false, "numbers": {}, "latency_s": 1.23}

주의
  - **`numbers`는 비워 둔다.** 에이전트가 숫자를 구조화해 내놓는 단계가 아직 없다.
    수치 문항은 `score.py`가 manual_review로 보낸다 — 그게 맞는 처리다.
  - 질문마다 범위를 좁혀 색인한다. 오프셋 색인이 있으면 빠르다
    (`python src/agent/retrieve.py --build-offsets`).
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import time
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "agent"))
sys.path.insert(0, str(ROOT / "src" / "analysis"))

GOLDEN = ROOT / "eval" / "golden_set.jsonl"
OUT = ROOT / "eval" / "predictions.jsonl"
RCEPT = re.compile(r"\b\d{14}\b")


def find_data() -> Path:
    import os
    for c in (os.environ.get("DARTB_DATA"), "data/DArtB_공시데이터",
              "/opt/dartb/DArtB_공시데이터"):
        if c and (Path(c) / "parsed" / "chunks.jsonl").exists():
            return Path(c)
    raise SystemExit("parsed/chunks.jsonl을 못 찾았어요. fetch_data.py --set core 로 받아 주세요.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="골든셋 → 에이전트 예측")
    ap.add_argument("--golden", default=str(GOLDEN))
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--data", help="데이터 폴더")
    ap.add_argument("--only", action="append", help="특정 문항만 (여러 번 가능)")
    ap.add_argument("--verified-only", action="store_true", help="verified=true 문항만")
    ap.add_argument("--restart", action="store_true",
                    help="기존 예측 파일을 버리고 처음부터 (기본은 이어서)")
    a = ap.parse_args(argv)

    import answer as A
    from retrieve import read_docs_index

    root = Path(a.data) if a.data else find_data()
    chunks = root / "parsed" / "chunks.jsonl"
    # 주 결과는 시장조정모형이다 — `analysis_market_adj/`를 먼저 쓴다(ADR-015 결정 4).
    # `analysis/`(시장모형)를 읽으면 에이전트가 주 결과와 다른 CAR을 인용한다.
    car = next((root / d / "car_table.csv" for d in ("analysis_market_adj", "analysis")
                if (root / d / "car_table.csv").exists()),
               root / "analysis_market_adj" / "car_table.csv")
    if not car.exists():
        print(f"경고: {car} 가 없습니다 — 이벤트반응 문항은 답하지 못합니다.\n"
              "  python src/analysis/run_event_study.py 를 먼저 돌리세요.", file=sys.stderr)
    meta = read_docs_index(chunks.parent / "docs_index.csv")
    print(f"데이터: {root}\n공시 메타 {len(meta):,}건\n")

    golden = [json.loads(x) for x in Path(a.golden).read_text(encoding="utf-8").splitlines() if x.strip()]
    if a.verified_only:
        golden = [g for g in golden if g.get("verified")]
    if a.only:
        golden = [g for g in golden if g["id"] in set(a.only)]
    print(f"문항 {len(golden)}개\n")

    # **한 문항 끝날 때마다 바로 적는다.** 문항마다 색인을 새로 만들어 전체가 몇 분
    # 걸리는데, 끝에 한 번에 쓰면 중간에 끊겼을 때 전부 잃는다(2026-11-13에 겪었다).
    out_path = Path(a.out)
    if a.restart and out_path.exists():
        out_path.unlink()
    done: dict[str, dict] = {}
    if out_path.exists() and not a.restart:
        for line in out_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                done[r["id"]] = r
        if done:
            print(f"이어서 합니다 — 이미 끝난 {len(done)}문항은 건너뜁니다 "
                  f"(처음부터 하려면 --restart)\n")

    rows = []
    todo = [g for g in golden if g["id"] not in done]
    for i, g in enumerate(todo, 1):
        q = g["question"]
        t0 = time.time()
        try:
            idx = A.scoped_index(q, chunks, meta, verbose=False)
            r = A.answer(q, index=idx, car_path=str(car) if car.exists() else None)
            body, kind = str(r), r.kind
            cites = [h.get("rcept_no", "") for h in (r.evidence or [])]
            cites = [c for c in dict.fromkeys(cites) if RCEPT.fullmatch(str(c))]
        except Exception as e:                      # 한 문항이 터져도 나머지는 받는다
            body, kind, cites = f"[오류] {type(e).__name__}: {e}", "오류", []
        dt = time.time() - t0
        row = {"id": g["id"], "answer": body, "citations": cites,
               "refused": kind == "거절", "numbers": {},
               "latency_s": round(dt, 2), "_kind": kind}
        rows.append(row)
        done[g["id"]] = row
        with open(out_path, "a", encoding="utf-8") as f:   # 즉시 기록
            f.write(json.dumps({k: v for k, v in row.items() if k != "_kind"},
                               ensure_ascii=False) + "\n")
            f.flush()
        print(f"[{i:>2}/{len(todo)}] {g['id']:<10} {g['type']:<6} → {kind:<6} "
              f"근거 {len(cites)}건  {dt:5.1f}초", flush=True)

    rows = [done[g["id"]] for g in golden if g["id"] in done]
    print(f"\n예측 {len(rows)}건 → {a.out}")

    from collections import Counter
    print("\n라우팅 분포:", dict(Counter(r["_kind"] for r in rows)))
    print("근거를 하나도 못 붙인 문항:",
          sum(1 for r in rows if not r["citations"] and not r["refused"]), "건")
    print(f"평균 {sum(r['latency_s'] for r in rows)/max(len(rows),1):.1f}초 / "
          f"최대 {max((r['latency_s'] for r in rows), default=0):.1f}초")
    print(f"\n채점:  python eval/score.py --pred {a.out} --out eval/results/점수_{time.strftime('%Y%m%d')}.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
