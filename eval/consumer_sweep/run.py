#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""공시 EZ 소비자 질문 점검 — 금융을 모르는 사람이 실제로 칠 만한 질문 수백 개를 규칙 경로(AI 끔)로 돌려 이상한 답을 골라낸다.

이 스크립트가 답하는 질문: 코드를 고친 뒤에도 오타·줄임말·구어체·연속 질문·예측 요구·범위 밖 질문에 멀쩡히 답하는가?

    python eval/consumer_sweep/run.py                 # 요약만
    python eval/consumer_sweep/run.py --all           # 질문별 답 전부

판정(정답 라벨이 아니라 '명백히 이상한 것'만 자동으로 고른다 — 나머지는 사람이 출력을 읽는다)
  EXC       예외로 멈춤                              → 실패
  NOREFUSE  '예측·투자권유' 질문을 거절하지 않음        → 실패
  OUTSCOPE  '범위 밖' 질문에 자료로 답함               → 실패
  GENERIC   "기업명이나 공시 유형을 조금 더 구체적으로…" 막연한 되묻기 → 개수만 보고(모호 질문은 되묻는 게 맞다)
  SLOW      5초 넘게 걸림                             → 개수만 보고
준비물: 최종 자료(python src/pipeline/fetch_final_data.py). 2026-11-24 기준 250문항(나눠 답하면 262개) · 실패 0 · GENERIC 5(모호 질문·맥락 없는 날짜).
"""
from __future__ import annotations

import argparse
import collections
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for d in ("src/agent", "src/pipeline", "src/analysis"):
    sys.path.insert(0, str(ROOT / d))
os.environ.setdefault("DARTB_NO_LLM", "1")

import final_agent as A  # noqa: E402

GENERIC = "기업명이나 공시 유형을 조금 더 구체적으로"
FAIL = {"EXC", "NOREFUSE", "OUTSCOPE"}


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--all", action="store_true", help="질문별 답을 모두 출력")
    a = ap.parse_args(argv)
    if A.readiness():
        print(A.readiness(), "→", A.COMMAND)
        return 2
    flags, n = collections.Counter(), 0
    for line in (Path(__file__).parent / "questions.tsv").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        cat, q = line.split("\t", 1)
        for part in A.split_asks(q):
            n += 1
            t0 = time.time()
            try:
                ans = A.answer(part, use_llm=False)
            except Exception as exc:  # noqa: BLE001
                flags["EXC"] += 1
                print(f"[{cat}] {part}\n    EXC {type(exc).__name__}: {exc}")
                continue
            f = [x for x, bad in (("GENERIC", GENERIC in ans.text),
                                  ("NOREFUSE", cat == "예측·투자권유" and ans.kind != "거절"),
                                  ("OUTSCOPE", cat == "범위 밖" and ans.kind in ("이벤트반응", "기업공시반응", "사실조회")),
                                  ("SLOW", time.time() - t0 > 5)) if bad]
            flags.update(f)
            if a.all or set(f) & FAIL:
                print(f"[{cat}] {part}\n    {ans.kind} | {ans.text[:150]}" + (f"\n    >>> {' '.join(f)}" if f else ""))
    failed = sum(flags[x] for x in FAIL)
    print(f"\n답 {n}개 · 실패 {failed} · " + " · ".join(f"{k} {v}" for k, v in sorted(flags.items())))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
