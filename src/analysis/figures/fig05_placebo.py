# -*- coding: utf-8 -*-
"""⑤ 플라시보 — **가짜 사건일** CAR(0,+1) 분포를 모형별로 겹쳐 본다 (ADR-015 결과 재사용).

무엇을 보이려는 그림인가: 정상수익률 모형이 **공시가 없는 날에도** 0이 아닌 값을
만들어 내는지 본다. 만들어 내면 그 모형의 "유의성"은 공시 때문이 아니다.

ADR-015의 판정이 이것이다 — 시장모형(알파 추정)은 가짜 사건일에서 **t −2.52,
p 0.012**로 편향이 잡혔고, 시장조정모형(`AR = R − Rm`)은 잡히지 않았다. 그래서
시장조정모형을 주 결과로 쓴다.

`placebo.csv`에는 모형별 요약(N·평균·t·p)만 있고 개별 값은 없다. 그래서
**분포 그림이 아니라 요약 비교 그림**으로 그린다 — 가진 것만 그린다(지어내지 않는다).
개별 플라시보 CAR이 저장되면 히스토그램으로 바꾼다.

실행: python src/analysis/figures/fig05_placebo.py [--data 폴더]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import style as S

MODEL_LABEL = {"market_adj": "시장조정모형\nAR = R − Rm  (주 결과)",
               "market": "시장모형\n알파·베타 추정",
               "market_beta": "알파0 시장모형\n베타만 추정"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="⑤ 플라시보 비교")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    a = ap.parse_args(argv)
    root = S.data_root(a.data)
    p = pd.read_csv(root / a.analysis / "placebo.csv", encoding="utf-8-sig")
    p["label"] = p["model"].map(MODEL_LABEL).fillna(p["model"])
    p = p.sort_values("model", key=lambda s: s.map({"market_adj": 0, "market_beta": 1, "market": 2}))
    S.use_style()

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.0, 3.9),
                                   gridspec_kw={"width_ratios": [1.15, 1]})
    y = np.arange(len(p))

    # 왼쪽 — 가짜 사건일 평균 CAR(0,+1)과 ±2 표준오차
    se = (p["mean"] / p["t"]).abs().to_numpy()
    ax1.axvline(0, color=S.INK, linewidth=1.0)
    ax1.errorbar(p["mean"] * 100, y, xerr=2 * se * 100, fmt="o", color=S.INK,
                 ecolor=S.MID, elinewidth=1.3, capsize=4, markersize=6)
    ax1.set_yticks(y, p["label"], fontsize=8.5)
    ax1.invert_yaxis()
    ax1.set_xlabel("가짜 사건일 평균 CAR(0,+1) (%)  ·  수염 = ±2 표준오차")
    ax1.set_title("공시가 없는 날에도 값이 생기는가", fontsize=11)
    for yi, (m, t, pv, n) in enumerate(zip(p["mean"], p["t"], p["p"], p["N"])):
        ax1.annotate(f"t {t:+.2f} / p {pv:.3f} / n {int(n):,}",
                     (m * 100, yi), textcoords="offset points", xytext=(0, 13),
                     ha="center", fontsize=7.5, color=S.MID)

    # 오른쪽 — |t| 막대. 2를 넘으면 편향이 잡힌 것이다
    bars = ax2.barh(y, p["t"].abs(), color=[S.INK if abs(t) >= 2 else S.FAINT for t in p["t"]],
                    height=0.5)
    ax2.axvline(1.96, color=S.MID, linestyle="--", linewidth=1.0)
    ax2.text(1.96, -0.65, "|t| = 1.96 (5%)", fontsize=7.5, color=S.MID, ha="center")
    ax2.set_yticks(y, ["" for _ in y])
    ax2.invert_yaxis()
    ax2.set_xlabel("가짜 사건일 검정의 |t|")
    ax2.set_title("진한 막대 = 편향이 잡힌 모형", fontsize=11)
    for b, t in zip(bars, p["t"].abs()):
        ax2.text(b.get_width() + 0.06, b.get_y() + b.get_height() / 2, f"{t:.2f}",
                 va="center", fontsize=8.5, color=S.INK)

    fig.suptitle("플라시보 검정 — 모형이 만들어 내는 가짜 반응", y=1.0,
                 fontsize=12, fontweight="bold", color=S.INK)
    fig.tight_layout(rect=(0, 0.10, 1, 0.95))
    fig.text(0.005, 0.015,
             "가짜 사건일은 같은 기업·같은 기간에서 실제 공시일 ±20거래일을 피해 뽑는다. "
             "평균이 0에서 유의하게 벗어나면 그 모형의 유의성은 공시 때문이 아니다 (ADR-015).",
             fontsize=7.5, color=S.MID, va="bottom")

    S.save(fig, "05_플라시보_모형비교", title="⑤ 플라시보 분포 — 모형 비교",
           inputs=[f"{a.analysis}/placebo.csv"],
           n={str(r.model): int(r.N) for r in p.itertuples()},
           note="가짜 사건일 CAR(0,+1)",
           reading="시장모형은 공시 없는 날에도 음(−)의 가짜 반응을 만들고, 시장조정모형은 만들지 않는다 — 그래서 주 결과를 시장조정모형으로 둔다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
