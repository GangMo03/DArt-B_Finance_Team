# -*- coding: utf-8 -*-
"""④ 가족별 CAAR 경로 (−5 ~ +20) — 가족마다 작은 그림 하나, 95% 구간과 함께.

띠는 **평균의 95% 신뢰구간**이다 — 개별 공시가 흩어지는 범위가 아니다. 두 가지를
섞어 말하면 "그래서 다음 공시는 어디쯤 오나"를 틀리게 답하게 된다.
구간은 **공시일 군집 보정** 폭이다(ADR-016) — 같은 날 공시가 몰리면 독립가정 구간은
너무 좁다.

경로는 **−1일을 0으로 맞춰** 그린다(공시 직전 수준 기준). 사건창 (0,+1)을 옅은
세로 띠로 표시한다.

실행: python src/analysis/figures/fig04_caar_paths.py [--data 폴더]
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
sys.path.insert(0, str(HERE.parent))
import style as S
from event_study import caar_band                      # noqa: E402

PRE, POST, BASE = -5, 20, -1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="④ 가족별 CAAR 경로")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    a = ap.parse_args(argv)
    root = S.data_root(a.data)
    ad = root / a.analysis
    panel = pd.read_csv(ad / "event_panel.csv", dtype={"rcept_no": str, "event_id": str},
                        encoding="utf-8-sig")
    ar = pd.read_csv(ad / "ar_panel.csv.gz", dtype={"event_id": str}, encoding="utf-8-sig")
    ar = ar.merge(panel[["event_id", "category_group"]], on="event_id", how="inner")

    groups = list(panel["category_group"].value_counts().index)
    S.use_style()
    ncol = 3
    nrow = int(np.ceil(len(groups) / ncol))
    fig, axes = plt.subplots(nrow, ncol, figsize=(3.3 * ncol, 2.5 * nrow),
                             sharex=True, sharey=True)
    axes = np.atleast_1d(axes).ravel()
    ns = {}
    for ax, grp in zip(axes, groups):
        sub = ar[ar.category_group == grp]
        band = caar_band(sub, start=PRE, end=POST, rebase_at=BASE)
        n = int(band["N"].max())
        ns[grp] = n
        ax.axhline(0, color=S.FAINT, linewidth=0.8)
        ax.axvspan(-0.5, 1.5, color=S.PALE, zorder=0)
        ax.fill_between(band["rel_day"], band["lo_cl"] * 100, band["hi_cl"] * 100,
                        color=S.FAINT, alpha=0.55, linewidth=0, label="평균의 95% 구간")
        ax.plot(band["rel_day"], band["CAAR"] * 100, color=S.INK, label="평균 경로")
        ax.set_title(f"{grp}  (n={n:,})", fontsize=10)
        ax.tick_params(labelsize=8)
    for ax in axes[len(groups):]:
        ax.axis("off")
    for ax in axes[:len(groups)]:
        ax.set_xlabel("공시일부터 거래일", fontsize=8.5)
    for i in range(0, len(groups), ncol):
        axes[i].set_ylabel("시장 대비 누적(%)", fontsize=8.5)
    axes[0].legend(loc="upper left", fontsize=7.5)
    fig.suptitle("가족별 평균 누적 반응 경로 — 공시 전날(−1일)을 0으로 맞춤", y=0.995,
                 fontsize=12, fontweight="bold", color=S.INK)
    fig.tight_layout(rect=(0, 0.055, 1, 0.98))
    fig.text(0.005, 0.012,
             "회색 띠 = **평균의** 95% 구간(공시일 군집 보정, ADR-016) — 개별 공시가 흩어지는 "
             "범위가 아니다. 옅은 세로 띠 = 주 사건창 (0,+1).",
             fontsize=7.5, color=S.MID, va="bottom")

    S.save(fig, "04_가족별_CAAR경로", title="④ 가족별 CAAR 경로 (−5~+20)",
           inputs=[f"{a.analysis}/ar_panel.csv.gz", f"{a.analysis}/event_panel.csv"],
           n=ns, note="−1일 기준 재기준화",
           reading="어느 가족이 공시일에 바로 움직이고 어느 가족이 뒤로 끌리는지를 경로로 비교한다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
