# -*- coding: utf-8 -*-
"""⑩ 유형별 지속기간 — "반응이 끝난 날"과 drift 여부를 유형마다 한 점으로.

읽는 법
  - 가로 위치 = **반응의 90%가 나타난 날**(`car90_day`). 20일에 붙어 있으면
    "주 창 안에서 끝나지 않았다"는 뜻이다 — 관측 지평이 20일이라 **더 걸릴 수도 있다**
  - 점 모양 = CAR(+2,+20) 판정: ● 추가 움직임 없음 / ▲ drift(추세 지속) / ▼ reversal(되돌림)
  - 괄호 안 n은 그 유형의 단독 사건 수다. **n이 작은 유형은 판정을 믿지 않는다**

판정 기준은 ADR-017에 사전 고정돼 있다 — 결과를 보고 바꾸지 않는다.
공시 리포트 화면은 **전체 공시 기준** 한 줄만 쓰고, 유형 단위는 "자세히 보기"에 둔다
(하위유형·사건 가족 단위는 집계가 없어 "집계 없음"이다).

실행: python src/analysis/figures/fig10_duration.py [--data 폴더]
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

MARK = {"추가 움직임 없음": ("o", "추가 움직임 없음"),
        "drift(추세 지속)": ("^", "drift(추세 지속)"),
        "reversal(되돌림)": ("v", "reversal(되돌림)")}
MIN_N = 30


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="⑩ 유형별 지속기간")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    a = ap.parse_args(argv)
    root = S.data_root(a.data)
    ad = root / a.analysis
    d = pd.read_csv(ad / "duration_by_category.csv", encoding="utf-8-sig")
    whole = json.loads((ad / "duration.json").read_text(encoding="utf-8"))
    d = d.sort_values("car90_day", kind="stable")
    S.use_style()

    fig, ax = plt.subplots(figsize=(7.4, 0.42 * len(d) + 2.4))
    y = np.arange(len(d))
    for yi, r in zip(y, d.itertuples()):
        m, _ = MARK.get(r.verdict_2_20, ("o", r.verdict_2_20))
        small = r.n < MIN_N
        ax.hlines(yi, 0, r.car90_day, color=S.PALE, linewidth=5, zorder=0)
        ax.plot(r.car90_day, yi, m, color=S.FAINT if small else S.INK, markersize=8,
                markeredgecolor=S.INK, markeredgewidth=0.9, zorder=3)
        ax.text(r.car90_day + 0.45, yi, f"{int(r.car90_day)}일", va="center",
                fontsize=8.5, color=S.INK)
        if small:
            ax.text(0.3, yi, "표본 부족", va="center", fontsize=7.5, color=S.MID)
    ax.set_yticks(y, [f"{r.category}  (n={r.n:,})" for r in d.itertuples()], fontsize=9)
    ax.invert_yaxis()
    ax.set_xlim(0, 24)
    ax.set_xlabel("반응의 90%가 나타난 날 (공시일 = 0, 거래일)")
    ax.set_title("유형별 반응 지속 — 언제 끝났고, 그 뒤에 더 갔는가", pad=12)

    w90 = (whole.get("car_path") or {}).get("car90_day")
    if w90:
        ax.axvline(float(w90), color=S.MID, linestyle="--", linewidth=1.1)
        ax.text(float(w90) + 0.25, len(d) - 0.55, f"전체 공시 기준 {int(float(w90))}일",
                fontsize=8, color=S.MID, ha="left", va="bottom",
                bbox=dict(facecolor="white", edgecolor="none", pad=1.5))

    handles = [plt.Line2D([], [], marker=m, color=S.INK, linestyle="none",
                          markersize=7, label=lab) for m, lab in MARK.values()]
    ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.012, -0.10),
              ncol=3, fontsize=8, title="CAR(+2,+20) 판정", title_fontsize=8)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.text(0.005, 0.012,
             f"관측 지평이 20거래일이라 20일에 붙은 유형은 **더 걸릴 수도 있다** — "
             f"끝났다는 뜻이 아니다. 판정 기준은 ADR-017에 사전 고정. "
             f"회색 표식 = 단독 사건 {MIN_N}건 미만.",
             fontsize=7.5, color=S.MID, va="bottom")

    S.save(fig, "10_유형별_지속기간", title="⑩ 유형별 지속기간",
           inputs=[f"{a.analysis}/duration_by_category.csv", f"{a.analysis}/duration.json"],
           n={str(r.category): int(r.n) for r in d.itertuples()},
           reading="공급계약은 10일 안에 반응이 거의 끝나고, 정기보고서·배당은 20일까지 끌린다. 타법인주식만 되돌림 판정이다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
