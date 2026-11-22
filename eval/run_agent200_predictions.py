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
- `numbers`는 비운다 — 50개판의 `score_export`가 50개 산출물에 묶여 있다(점검 문서 3절)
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="골든셋 → agent200 예측")
    ap.add_argument("--golden", default=str(GOLDEN))
    ap.add_argument("--out", required=True)
    ap.add_argument("--detail")
    a = ap.parse_args(argv)

    import agent200 as A2

    golden = [json.loads(x) for x in Path(a.golden).read_text(encoding="utf-8").splitlines() if x.strip()]
    rows, details = [], []
    for i, g in enumerate(golden, 1):
        t0 = time.time()
        try:
            r = A2.answer(g["question"])
            body, kind, cites = r.text, r.kind, r.citations()
            det = {"route": kind, "stage": r.stage, "full_text": str(r)}
        except Exception as e:                       # noqa: BLE001 — 한 문항이 터져도 나머지는 받는다
            body, kind, cites = f"[오류] {type(e).__name__}: {e}", "오류", []
            det = {"route": "오류", "stage": "", "full_text": body}
        dt = time.time() - t0
        rows.append({"id": g["id"], "answer": body, "citations": cites, "refused": kind == "거절",
                     "numbers": {}, "latency_s": round(dt, 2)})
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
