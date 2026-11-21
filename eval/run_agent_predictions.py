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
  - **`answer`는 에이전트의 핵심 진술(`Answer.text`)만 담는다.** 예전에는 `str(r)`(수치 블록·
    근거·과거 통계까지 이어 붙인 화면용 문자열)을 넣어 채점기의 완전 진술 비교와 입력 형식이
    맞지 않았다. 화면용 전체는 `--detail`로 따로 저장한다(채점기는 모르는 필드를 거부한다).
  - **`numbers`는 에이전트가 공시 표에서 읽어 낸 값만 담는다** (`src/agent/score_export.py`).
    지표·종목코드·기간이 모두 검증된 값만 넘기고, 골든셋의 정답은 읽지 않는다.
  - **`citations`는 DART 접수번호 그대로다.** 골든셋 `must_cite`는 KIND 문서번호라서, 대응이
    검증된 기록이 없으면 채점기가 수동 검토로 보낸다. 번호를 바꿔 끼우지 않는다.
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
    ap.add_argument("--detail", help="화면용 전체 답변·route·stage를 저장할 jsonl (선택)")
    ap.add_argument("--restart", action="store_true",
                    help="기존 예측 파일을 버리고 처음부터 (기본은 이어서)")
    a = ap.parse_args(argv)

    import answer as A
    import score_export as SE
    from retrieve import read_docs_index

    root = Path(a.data) if a.data else find_data()
    chunks = root / "parsed" / "chunks.jsonl"
    # 주 결과는 시장조정모형이다 — `analysis_market_adj/`를 먼저 쓴다(ADR-015 결정 4).
    # 경로 해석은 `tools.car_table_path()` 한 곳에서 한다. 진입점마다 따로 적으면
    # 같은 질문에 다른 CAR을 답한다.
    import tools as T
    car = T.car_table_path(root) or (root / "analysis_market_adj" / "car_table.csv")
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
    if a.restart and a.detail and Path(a.detail).exists():
        Path(a.detail).unlink()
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
            body, kind = r.text, r.kind              # 핵심 진술만 (채점 대상)
            cites = r.citations()
            numbers = SE.numbers_for_scoring(r, q)
            full = {"route": kind, "stage": r.stage, "full_text": str(r),
                    "values": r.values, "fields": r.fields}
        except Exception as e:                      # 한 문항이 터져도 나머지는 받는다
            body, kind, cites = f"[오류] {type(e).__name__}: {e}", "오류", []
            numbers, full = {}, {"route": "오류", "stage": "", "full_text": body}
        dt = time.time() - t0
        row = {"id": g["id"], "answer": body, "citations": cites,
               "refused": kind == "거절", "numbers": numbers,
               "latency_s": round(dt, 2), "_kind": kind}
        rows.append(row)
        done[g["id"]] = row
        with open(out_path, "a", encoding="utf-8") as f:   # 즉시 기록
            f.write(json.dumps({k: v for k, v in row.items() if k != "_kind"},
                               ensure_ascii=False) + "\n")
            f.flush()
        if a.detail:
            with open(a.detail, "a", encoding="utf-8") as f:
                f.write(json.dumps({"id": g["id"], **full}, ensure_ascii=False) + "\n")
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
