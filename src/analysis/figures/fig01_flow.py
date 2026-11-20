# -*- coding: utf-8 -*-
"""① 분석 흐름도 — 수집부터 에이전트까지, 단계마다 **실제 건수**를 적는다.

왜 이 그림이 첫 장인가: 심사위원이 가장 먼저 묻는 것이 "표본이 어떻게 줄었습니까"다.
줄어든 자리마다 **왜 줄었는지**를 한 줄로 적어 두면 질의응답이 짧아진다.

**건수는 산출물에서 읽는다.** 손으로 적지 않는다 — 재집계하면 그림이 같이 바뀐다.
  공시 수집      meta/filings_all.csv
  선별 공시      meta/filings_selected.csv
  파싱 완료      parsed/docs_index.csv
  사건(묶기 후)  analysis_market_adj/car_table.csv
  재무 붙은 사건 analysis_market_adj/event_panel.csv (debt_ratio 결측 제외)

실행: python src/analysis/figures/fig01_flow.py [--data 폴더]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
import matplotlib.pyplot as plt

sys.path.insert(0, str(Path(__file__).resolve().parent))
import style as S


def counts(root: Path, analysis: str) -> dict:
    a = root / analysis
    out = {}
    out["공시 수집"] = len(pd.read_csv(root / "meta" / "filings_all.csv", dtype=str,
                                      encoding="utf-8-sig"))
    out["선별 공시"] = len(pd.read_csv(root / "meta" / "filings_selected.csv", dtype=str,
                                      encoding="utf-8-sig"))
    idx = pd.read_csv(a.parent / "parsed" / "docs_index.csv", dtype=str, encoding="utf-8-sig")
    out["파싱 완료"] = len(idx)
    car = pd.read_csv(a / "car_table.csv", dtype={"rcept_no": str}, encoding="utf-8-sig")
    out["사건"] = len(car)
    out["주 창 계산"] = int(car["CAR_0_1"].notna().sum())
    out["장기 창 가능"] = int((car["obs_max_rel_day"] >= 60).sum())
    p = pd.read_csv(a / "event_panel.csv", dtype={"rcept_no": str}, encoding="utf-8-sig")
    out["재무 붙은 사건"] = int(p["debt_ratio"].notna().sum())
    return out


STEPS = [
    ("수집", "공시 수집", "DART 공시 전수\n2023-01 ~ 2026-10"),
    ("파싱·검증", "파싱 완료", "원문 XML → 섹션·표·청크\n재무 수치를 API와 대조"),
    ("사건 정의", "사건", "기업 × 공시일로 묶기(ADR-016)\n자회사 공시 분리 · 후속 공시 표시"),
    ("이벤트 스터디", "주 창 계산", "시장조정모형 AR(ADR-015)\nCAR(0,+1) 주 결과"),
    ("조건별·커버리지", "재무 붙은 사건", "부채비율 × 유형 회귀(ADR-018)\n2026 홀드아웃 커버리지"),
    ("에이전트", None, "근거 공시와 함께 답한다\n예측하지 않는다(철칙 4)"),
]
# **상자 사이에 실제로 몇 단계가 들어 있는지**를 적는다. '선별 공시'는 상자가 없는
# 중간 단계라, 합쳐 쓰지 않으면 28,899 → 7,679가 한 번에 줄어든 것처럼 보인다.
DROPS = [
    ("공시 수집", "파싱 완료", "분석 대상 유형만 선별({선별 공시:,}건) → 원문 ZIP 수신분"),
    ("파싱 완료", "사건", "같은 기업·같은 날 공시를 한 사건으로"),
    ("사건", "주 창 계산", "추정 기간 부족 사건 제외"),
    ("주 창 계산", "재무 붙은 사건", "사건 시점 재무 결측 제외"),
]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="① 분석 흐름도")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    a = ap.parse_args(argv)
    root = S.data_root(a.data)
    c = counts(root, a.analysis)
    S.use_style()

    fig, ax = plt.subplots(figsize=(7.2, 9.0))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, len(STEPS) * 2 + 0.6)
    ax.axis("off")
    ax.set_title("공시 이벤트 분석 흐름 — 단계마다 남는 건수", pad=14)

    ys = [len(STEPS) * 2 - 0.6 - i * 2 for i in range(len(STEPS))]
    for (label, key, why), y in zip(STEPS, ys):
        box = FancyBboxPatch((0.4, y - 0.62), 9.2, 1.24, boxstyle="round,pad=0.08",
                             linewidth=1.2, edgecolor=S.INK, facecolor="white")
        ax.add_patch(box)
        ax.text(0.75, y + 0.30, label, fontsize=11, fontweight="bold", color=S.INK,
                va="center")
        ax.text(0.75, y - 0.26, why, fontsize=8.5, color=S.MID, va="center", linespacing=1.4)
        if key:
            ax.text(9.25, y, f"{c[key]:,}건", fontsize=13, fontweight="bold",
                    color=S.INK, ha="right", va="center")

    drop_of = {src: (dst, why) for src, dst, why in DROPS}
    for i, ((label, key, _), y) in enumerate(zip(STEPS, ys)):
        if i + 1 >= len(ys):
            break
        y2 = ys[i + 1]
        ax.add_patch(FancyArrowPatch((5.0, y - 0.66), (5.0, y2 + 0.66),
                                     arrowstyle="-|>", mutation_scale=12,
                                     color=S.MID, linewidth=1.0, shrinkA=0, shrinkB=0))
        src = key
        if src in drop_of:
            dst, why = drop_of[src]
            lost = c[src] - c[dst]
            why = why.format(**c)
            # 줄어든 것이 없으면 화살표에 '-0'을 적지 않는다 — 없는 손실처럼 읽힌다
            label = f"-{lost:,}  {why}" if lost else f"전부 통과 — {why}"
            ax.text(5.25, (y + y2) / 2, label, fontsize=8, color=S.MID, va="center")

    ax.text(0.4, 0.30, "장기 창(0,+60)·BHAR을 쓸 수 있는 사건은 "
            f"{c['장기 창 가능']:,}건이다 — 2026-07 이후 공시는 사후 60거래일이 없다(ADR-003).",
            fontsize=8, color=S.MID, va="bottom")

    S.save(fig, "01_분석흐름도", title="① 분석 흐름도",
           inputs=["meta/filings_all.csv", "meta/filings_selected.csv",
                   "parsed/docs_index.csv", f"{a.analysis}/car_table.csv",
                   f"{a.analysis}/event_panel.csv"],
           n=c,
           reading="공시 전수에서 사건·재무까지 단계마다 얼마가 왜 빠졌는지 한 장으로 보인다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
