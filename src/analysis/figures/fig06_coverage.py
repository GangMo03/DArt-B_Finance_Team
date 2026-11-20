# -*- coding: utf-8 -*-
"""⑥ 2026 커버리지 — 조건별 예상 범위가 전체 기준선보다 나은가 (ADR-018 결과 재사용).

보는 것 두 가지를 **같이** 봐야 한다.
  1. **커버리지** — 2026년 실제 공시 반응이 예상 범위 안에 들어온 비율. 명목은 80%
  2. **범위 폭** — 범위를 넓히면 커버리지는 저절로 올라간다. 폭을 같이 보지 않으면
     "범위를 넓혀서 맞혔다"를 "잘 맞혔다"로 읽게 된다

검증 기간(2026-01~08) 변동성이 학습 기간보다 커서 커버리지가 명목치보다 낮게 나오는
것이 정상이다(ADR-014). 해석할 숫자는 **AR 변동성 배수**이고 시장 배수는 배경이다.

실행: python src/analysis/figures/fig06_coverage.py [--data 폴더]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import style as S

NOMINAL = 0.8
LEVELS = [("기준선", "전체 기준선 하나"), ("유형묶음", "사건 가족별"), ("유형×분위", "가족 × 빚 부담")]


def load(ad: Path, y: str, scale: str) -> dict:
    """커버리지 파일 하나 → 전체 커버리지·중앙 범위 폭·표본 수."""
    out = {}
    for key, _ in LEVELS:
        f = ad / f"coverage_{y}_{key}_{scale}.csv"
        if not f.exists():
            continue
        d = pd.read_csv(f, encoding="utf-8-sig")
        n = pd.to_numeric(d["n_test"], errors="coerce")
        cov = pd.to_numeric(d["coverage"], errors="coerce")
        ok = n.notna() & cov.notna()
        if not ok.any():
            continue
        out[key] = {"coverage": float((cov[ok] * n[ok]).sum() / n[ok].sum()),
                    "n": int(n[ok].sum()), "width": np.nan, "cells": int(ok.sum())}
    return out


def widths(ad: Path) -> dict:
    """범위 폭은 **`run_conditional.py`가 이미 잰 값**을 읽는다 — 다시 재지 않는다.

    `coverage_*_기준선_*.csv`에는 칸이 하나뿐이라 분위 폭 열이 비어 있다. 정본은
    `conditional.json`의 `범위폭`이고, 거기 있는 값은 **표준화 범위를 원단위로 돌린
    폭의 중앙값**이다 (같은 검증 표본 기준).
    """
    p = ad / "conditional.json"
    if not p.exists():
        return {}
    j = json.loads(p.read_text(encoding="utf-8")).get("범위폭") or {}
    return {k: float(v.get("범위폭_중앙_원단위", np.nan)) for k, v in j.items()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="⑥ 2026 커버리지")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    ap.add_argument("--y", default="CAR_0_1")
    a = ap.parse_args(argv)
    ad = S.data_root(a.data) / a.analysis
    std = load(ad, a.y, "표준화")
    raw = load(ad, a.y, "원단위")
    keys = [k for k, _ in LEVELS if k in std or k in raw]
    label = {k: lab for k, lab in LEVELS}
    S.use_style()

    wid = widths(ad)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.2, 4.0))
    x = np.arange(len(keys))
    w = 0.36
    for i, (src, name, color) in enumerate(((std, "표준화 (σ 기준)", S.INK),
                                            (raw, "원단위", S.FAINT))):
        vals = [src.get(k, {}).get("coverage", np.nan) for k in keys]
        bars = ax1.bar(x + (i - 0.5) * w, vals, width=w, color=color,
                       edgecolor=S.INK, linewidth=0.8, label=name)
        for b, v in zip(bars, vals):
            if v == v:
                ax1.text(b.get_x() + b.get_width() / 2, b.get_height(), f"{v * 100:.1f}%",
                         ha="center", va="bottom", fontsize=8, color=S.INK)
    wvals = [wid.get(k, np.nan) for k in keys]
    bars = ax2.bar(x, wvals, width=0.46, color=S.INK, edgecolor=S.INK, linewidth=0.8)
    for b, v in zip(bars, wvals):
        if v == v:
            ax2.text(b.get_x() + b.get_width() / 2, b.get_height(), f"{v * 100:.2f}%p",
                     ha="center", va="bottom", fontsize=8.5, color=S.INK)
    for ax, ylab, title in ((ax1, "커버리지", "예상 범위 안에 들어온 비율"),
                            (ax2, "범위 폭 (중앙값, 원단위)", "범위가 얼마나 넓은가")):
        ax.set_xticks(x, [f"{label[k]}\n(칸 {std.get(k, raw.get(k, {})).get('cells', 0)}개)"
                          for k in keys], fontsize=8.5)
        ax.set_ylabel(ylab)
        ax.set_title(title, fontsize=11)
    ax1.axhline(NOMINAL, color=S.MID, linestyle="--", linewidth=1.1)
    ax1.text(len(keys) - 0.5, NOMINAL + 0.012, "명목 80%", fontsize=8, color=S.MID, ha="right")
    ax1.set_ylim(0, 1.0)
    ax1.legend(loc="lower left", fontsize=8)

    n_test = max([v.get("n", 0) for v in list(std.values()) + list(raw.values())] or [0])
    fig.suptitle(f"2026년 홀드아웃 커버리지 — 조건을 나눌수록 나아지는가  ({a.y})",
                 y=0.99, fontsize=12, fontweight="bold", color=S.INK)
    fig.tight_layout(rect=(0, 0.12, 1, 0.95))
    fig.text(0.005, 0.015,
             "커버리지만 보면 안 된다 — 범위를 넓히면 커버리지는 저절로 오른다. "
             "검증 기간(2026-01~08) 변동성이 학습 기간보다 커서 명목치보다 낮게 나오는 것이 "
             "정상이다(ADR-014). 학습 2023-01~2025-12 / 검증 2026-01~2026-08.",
             fontsize=7.5, color=S.MID, va="bottom", linespacing=1.5)

    S.save(fig, "06_커버리지_2026", title="⑥ 2026 커버리지",
           inputs=[f"{a.analysis}/coverage_{a.y}_*.csv", f"{a.analysis}/conditional.json"],
           n={"검증 사건": n_test},
           reading="조건을 가족·빚 부담으로 나눠도 커버리지가 크게 좋아지지 않고 범위만 넓어지면, 조건부 범위의 값은 커버리지가 아니라 해석에 있다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
