# -*- coding: utf-8 -*-
"""③ 히트맵 — 사건 가족 × 부채비율 3분위, 값은 **CAR(+2,+20) 중앙값**.

읽는 법: 칸의 농도는 **크기**(절댓값)이고, 부호는 **칸에 적힌 숫자**가 말한다.
빨강·파랑을 쓰지 않는 이유는 `style.py` 머리말에 있다 — 한국 시장에서 색이
"좋다/나쁘다"로 읽히면 심사위원이 그림을 보기 전에 결론을 받는다.

- `n < 30`인 칸은 **회색으로 덮고 값을 적지 않는다** (ADR-018의 min_cell=30)
- 별표는 **공시일 군집 보정 p**로 찍는다 (ADR-016). 독립가정 p로 찍지 않는다
- CAR(+2,+20)은 `car_table.csv`에 없는 창이라 `ar_panel.csv.gz`에서 누적한다
  (`event_study._cum_wide` — 이 파일이 계산하지 않는다, 철칙 2)

실행: python src/analysis/figures/fig03_heatmap.py [--data 폴더]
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
from event_study import _cluster_test, _cum_wide      # noqa: E402

MIN_N = 30
Q_ORDER = ["하(낮은위험)", "중", "상(높은위험)"]
Q_LABEL = {"하(낮은위험)": "빚 부담 낮음", "중": "중간", "상(높은위험)": "빚 부담 높음"}


def cells(root: Path, analysis: str, start: int = 2, end: int = 20) -> pd.DataFrame:
    a = root / analysis
    panel = pd.read_csv(a / "event_panel.csv", dtype={"rcept_no": str, "event_id": str},
                        encoding="utf-8-sig")
    ar = pd.read_csv(a / "ar_panel.csv.gz", dtype={"rcept_no": str}, encoding="utf-8-sig")
    _, cum = _cum_wide(ar, start, end)                 # rcept_no × 상대일 누적 AR
    car = cum[end].rename("car")                       # 구간 끝 = CAR(start, end)
    panel = panel.merge(car, left_on="rcept_no", right_index=True, how="inner")
    panel = panel.dropna(subset=["car", "category_group", "debt_q3"])
    rows = []
    for (grp, q), g in panel.groupby(["category_group", "debt_q3"]):
        x = g["car"].to_numpy(float)
        _, _, _, p_cl, _ = _cluster_test(x, g["event_date"].to_numpy())
        rows.append({"category_group": grp, "debt_q3": q, "n": len(g),
                     "median": float(np.median(x)), "mean": float(x.mean()), "p_cl": p_cl})
    return pd.DataFrame(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="③ 가족 × 부채비율 3분위 히트맵")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    a = ap.parse_args(argv)
    root = S.data_root(a.data)
    df = cells(root, a.analysis)
    S.use_style()

    groups = [g for g in df.groupby("category_group")["n"].sum()
              .sort_values(ascending=False).index]
    M = np.full((len(groups), 3), np.nan)
    for i, g in enumerate(groups):
        for j, q in enumerate(Q_ORDER):
            r = df[(df.category_group == g) & (df.debt_q3 == q)]
            if len(r):
                M[i, j] = r["median"].iloc[0]
    usable = df[df.n >= MIN_N]
    vmax = float(np.nanmax(np.abs(M))) if np.isfinite(M).any() else 0.05

    fig, ax = plt.subplots(figsize=(6.6, 0.62 * len(groups) + 2.2))
    ax.imshow(np.abs(M), cmap=S.GREYS, vmin=0, vmax=vmax, aspect="auto", alpha=0.9)
    ax.set_xticks(range(3), [Q_LABEL[q] for q in Q_ORDER])
    ax.set_yticks(range(len(groups)), groups)
    ax.set_title("공시 뒤 2~20거래일 누적 반응의 중앙값\n(가족 × 빚 부담 3분위)", pad=12)
    ax.grid(False)

    for i, g in enumerate(groups):
        for j, q in enumerate(Q_ORDER):
            r = df[(df.category_group == g) & (df.debt_q3 == q)]
            if not len(r):
                ax.text(j, i, "—", ha="center", va="center", color=S.MID, fontsize=9)
                continue
            n, med, p = int(r.n.iloc[0]), float(r["median"].iloc[0]), float(r.p_cl.iloc[0])
            if n < MIN_N:
                ax.add_patch(plt.Rectangle((j - .5, i - .5), 1, 1, facecolor=S.PALE,
                                           edgecolor="white", hatch="//", linewidth=0))
                ax.text(j, i, f"n={n}\n표본 부족", ha="center", va="center",
                        color=S.MID, fontsize=7.5, linespacing=1.3)
                continue
            dark = abs(med) > vmax * 0.55
            ax.text(j, i, f"{med * 100:+.2f}%{S.sig_mark(p)}\nn={n:,}", ha="center",
                    va="center", fontsize=8.5, linespacing=1.35,
                    color="white" if dark else S.INK,
                    fontweight="bold" if S.sig_mark(p) else "normal")

    ax.set_xlabel("빚 부담 3분위 — 학습 기간(2023-01~2025-12) 분포로 자른다 (ADR-018)")
    fig.text(0.01, -0.012,
             "농도 = 크기(절댓값) · 부호는 숫자로 · 빗금 = 비교 집단 30건 미만(판정 안 함)\n"
             "별표 = 공시일 군집 보정 p (*** 1% ** 5% * 10%) — 독립가정 p가 아니다 (ADR-016)",
             fontsize=7.5, color=S.MID, va="top", linespacing=1.5)

    S.save(fig, "03_히트맵_가족x부채분위", title="③ 가족 × 부채비율 3분위 히트맵",
           inputs=[f"{a.analysis}/event_panel.csv", f"{a.analysis}/ar_panel.csv.gz"],
           n={"칸": len(df), "30건 이상 칸": len(usable), "사건": int(df.n.sum())},
           note="CAR(+2,+20) 중앙값",
           reading="빚 부담이 높은 칸에서 공시 뒤 추가 움직임이 더 큰지 — 칸마다 n과 군집 보정 유의를 함께 본다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
