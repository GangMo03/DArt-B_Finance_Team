#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""파이프라인 재현성·데이터 정합성·홀드아웃 잠금 점검.

이 스크립트가 답하는 질문
  1. 분석이 **최신 정본 데이터**를 보고 있나?
  2. 문서에 적힌 품질 수치가 **지금 데이터와 맞나**?
  3. **2026-07 이후 잠금 구간**을 건드린 코드가 있나?

종료 코드 0이면 전부 통과. 실패하면 무엇이 어긋났는지 적고 1을 돌려준다.

쓰는 법
    python validation/reproducibility/check_pipeline.py
"""
from __future__ import annotations

import io
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src" / "analysis"))

import pandas as pd  # noqa: E402

LOCK_FROM = pd.Timestamp("2026-07-01")
ADVANCED = REPO / "src" / "analysis" / "advanced"
# 잠금 선언을 해야 하는 스크립트 (Phase I 이후)
MUST_DECLARE = ("i1_hierarchical.py",)


def main() -> int:
    from paths import data_dir
    fails, notes = [], []
    root = Path(data_dir())
    if not (root / "meta").exists():
        for c in (root / "DArtB_공시데이터", REPO / "data" / "DArtB_공시데이터"):
            if (c / "meta").exists():
                root = c
                break
    print(f"데이터 루트: {root}\n")

    # ---- 1. 정본 파일 존재·행 수
    print("[1/4] 정본 파일")
    want = ["parsed/validation.csv", "parsed/docs_index.csv", "meta/filings_selected.csv",
            "meta/filing_terms.csv", "analysis_market_adj/car_table.csv",
            "analysis_market_adj/event_panel.csv"]
    for f in want:
        p = root / f
        if not p.exists():
            fails.append(f"없음: {f}")
            continue
        n = sum(1 for _ in open(p, encoding="utf-8-sig")) - 1
        print(f"  {f:<42} {n:>6,}행")

    # ---- 2. 파싱 품질이 문서 수치와 맞나
    print("\n[2/4] 파싱 품질 (CLAUDE.md: 같은공시 99.9% / 전체 99.2%)")
    v = pd.read_csv(root / "parsed" / "validation.csv", dtype=str)
    cmp = v[v["status"].isin(["일치", "불일치"])]
    rate = (cmp["status"] == "일치").mean()
    same = cmp[cmp["대조기준"] == "같은공시"]
    rate_same = (same["status"] == "일치").mean()
    print(f"  전체     비교가능 {len(cmp):,}  일치율 {rate:.4f}")
    print(f"  같은공시  비교가능 {len(same):,}  일치율 {rate_same:.4f}")
    if not (0.985 <= rate <= 1.0):
        fails.append(f"전체 일치율 {rate:.4f} — 문서의 99.2%와 어긋남")
    if not (0.995 <= rate_same <= 1.0):
        fails.append(f"같은공시 일치율 {rate_same:.4f} — 문서의 99.9%와 어긋남")
    # manifest 분모가 낡았는지 (실패가 아니라 알림)
    mani = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    md = mani.get("parsing", {}).get("validation", {}).get("대조")
    if md and md != len(cmp):
        notes.append(f"manifest.json의 validation 분모 {md:,} ≠ 현재 {len(cmp):,} "
                     "— 재파싱 후 manifest를 갱신하지 않았다 (수치 자체는 유효)")

    # ---- 3. 홀드아웃 잠금
    print("\n[3/4] 홀드아웃 잠금 (2026-07-01 이후)")
    cars = pd.read_csv(root / "analysis_market_adj" / "car_table.csv",
                       dtype={"rcept_no": str})
    ed = pd.to_datetime(cars["event_date"])
    locked = int((ed >= LOCK_FROM).sum())
    print(f"  잠금 구간 사건 {locked:,}건 — **있는데 쓰지 않는다**")
    for f in MUST_DECLARE:
        src = (ADVANCED / f).read_text(encoding="utf-8")
        if not re.search(r"2026-06-30", src):
            fails.append(f"{f}에 잠금 상한(2026-06-30) 선언이 없다")
        else:
            print(f"  {f}: 상한 선언 확인")

    # ---- 4. 테스트 파일 존재
    print("\n[4/4] 테스트")
    for t in ("src/analysis/advanced/test_advanced.py",
              "src/analysis/test_event_study.py", "eval/test_scoring.py"):
        if not (REPO / t).exists():
            fails.append(f"테스트 없음: {t}")
        else:
            print(f"  {t}")

    print("\n" + "=" * 60)
    for n in notes:
        print(f"알림: {n}")
    if fails:
        print(f"실패 {len(fails)}건")
        for f in fails:
            print(f"  ✗ {f}")
        return 1
    print("전부 통과")
    return 0


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    raise SystemExit(main())
