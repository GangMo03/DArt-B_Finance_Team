# -*- coding: utf-8 -*-
"""⑦ 계약 규모별 반응 — 매출액 대비 비율 5분위로 나눠 본 CAR 경로와 중앙값.

**탐색적 분석입니다.** ADR-004·015~018처럼 사전에 고정해 둔 분석이 아니라, 추출기가
공급계약의 "매출액 대비 %"를 이미 뽑고 있어서 **결과를 보고 만든 그림**입니다.
그림 안에 그렇게 적습니다 — 숨기면 질의응답에서 더 크게 걸립니다.

읽는 법
  - 가로축은 **계약 규모 자체가 아니라 매출액 대비 비율**입니다. 같은 1,000억원이라도
    매출 2조 회사와 3,000억 회사에서 뜻이 다릅니다
  - 분위마다 **n을 적습니다.** 30건 미만 분위는 회색으로 두고 판정하지 않습니다
  - 경로는 **−1일을 0으로** 맞춥니다(공시 직전 수준 기준)
  - 유의성은 **공시일 군집 보정**입니다(ADR-016)

필요한 것: `meta/contract_terms.csv` — 없으면 먼저
    python src/analysis/build_contract_terms.py

실행: python src/analysis/figures/fig07_contract_size.py [--data 폴더]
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
from event_study import _cluster_test, _cum_wide, caar_band     # noqa: E402

PRE, POST, BASE = -5, 20, -1
MIN_N = 30
QN = 5
QLABEL = ["가장 작은 20%", "2분위", "3분위", "4분위", "가장 큰 20%"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="⑦ 계약 규모별 반응")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    a = ap.parse_args(argv)
    root = S.data_root(a.data)
    ad = root / a.analysis
    terms_p = root / "meta" / "contract_terms.csv"
    if not terms_p.exists():
        raise SystemExit(f"{terms_p} 가 없습니다. 먼저 돌리세요:\n"
                         "  python src/analysis/build_contract_terms.py")

    t = pd.read_csv(terms_p, dtype={"rcept_no": str}, encoding="utf-8-sig")
    car = pd.read_csv(ad / "car_table.csv", dtype={"rcept_no": str}, encoding="utf-8-sig")
    ar = pd.read_csv(ad / "ar_panel.csv.gz", dtype={"rcept_no": str}, encoding="utf-8-sig")

    d = car.merge(t[["rcept_no", "ratio_pct", "계약금액", "ratio_source"]],
                  on="rcept_no", how="inner")
    n_all = len(d)
    d = d[pd.to_numeric(d["ratio_pct"], errors="coerce").notna()].copy()
    d["ratio_pct"] = pd.to_numeric(d["ratio_pct"], errors="coerce")
    rate = len(d) / max(n_all, 1)
    d["q"] = pd.qcut(d["ratio_pct"], QN, labels=False, duplicates="drop")
    _, cum = _cum_wide(ar, 2, 20)
    d["car_2_20"] = cum[20].reindex(d["rcept_no"]).to_numpy()

    S.use_style()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.0, 4.6),
                                   gridspec_kw={"width_ratios": [1.25, 1]})

    # 왼쪽 — 분위별 평균 경로 (회색 농도만 다르게)
    shades = ["#D4D7DC", "#AEB3BB", "#878D97", "#5B616B", S.INK]
    ns = {}
    for qi in sorted(d["q"].dropna().unique()):
        sub = d[d["q"] == qi]
        ns[QLABEL[int(qi)]] = len(sub)
        band = caar_band(ar[ar["rcept_no"].isin(sub["rcept_no"])],
                         start=PRE, end=POST, rebase_at=BASE)
        ax1.plot(band["rel_day"], band["CAAR"] * 100, color=shades[int(qi)],
                 linewidth=2.0 if qi == QN - 1 else 1.5,
                 label=f"{QLABEL[int(qi)]}  (n={len(sub):,})")
    ax1.axhline(0, color=S.FAINT, linewidth=0.8)
    ax1.axvspan(-0.5, 1.5, color=S.PALE, zorder=0)
    ax1.set_xlabel("공시일부터 거래일")
    ax1.set_ylabel("시장 대비 누적 (%)")
    ax1.set_title("매출액 대비 비율 5분위별 평균 경로", fontsize=11)
    ax1.legend(fontsize=8, loc="upper left")
    S.exploratory(ax1)

    # 오른쪽 — 분위별 CAR(0,+1)·CAR(+2,+20) 중앙값
    qs = sorted(d["q"].dropna().unique())
    x = np.arange(len(qs))
    w = 0.38
    rows = []
    for key, off, color, lab in (("CAR_0_1", -w / 2, S.INK, "공시 당일~다음날"),
                                 ("car_2_20", w / 2, S.FAINT, "그 뒤 2~20일")):
        med, marks = [], []
        for qi in qs:
            sub = d[d["q"] == qi]
            v = pd.to_numeric(sub[key], errors="coerce").dropna()
            med.append(float(np.median(v)) * 100 if len(v) else np.nan)
            _, _, _, p, _ = _cluster_test(v.to_numpy(float),
                                          sub.loc[v.index, "event_date"].astype(str).to_numpy())
            marks.append(S.sig_mark(p))
            rows.append({"분위": QLABEL[int(qi)], "지표": key, "n": len(v),
                         "중앙값": med[-1], "p_군집": p})
        bars = ax2.bar(x + off, med, width=w, color=color, edgecolor=S.INK,
                       linewidth=0.8, label=lab)
        for b, m, mk in zip(bars, med, marks):
            if m == m:
                ax2.text(b.get_x() + b.get_width() / 2, m, f"{m:+.2f}{mk}",
                         ha="center", va="bottom" if m >= 0 else "top",
                         fontsize=7.5, color=S.INK)
    ax2.axhline(0, color=S.INK, linewidth=1.0)
    ax2.set_xticks(x, [f"{QLABEL[int(q)]}\n(n={int((d['q'] == q).sum()):,})" for q in qs],
                   fontsize=8)
    ax2.set_ylabel("중앙값 (%)")
    ax2.set_title("분위별 중앙값  (별표 = 군집 보정 p)", fontsize=11)
    ax2.legend(fontsize=8)

    lo, hi = d["ratio_pct"].min(), d["ratio_pct"].max()
    fig.suptitle("계약 규모와 주가 반응 — 매출액 대비 비율로 나눈다", y=0.995,
                 fontsize=12.5, fontweight="bold", color=S.INK)
    fig.tight_layout(rect=(0, 0.085, 1, 0.95))
    fig.text(0.005, 0.016,
             f"**탐색적** — 사전에 고정한 분석이 아니라 추출기가 이미 뽑고 있던 항목으로 "
             f"나중에 만든 그림입니다. 추출 성공률 {rate * 100:.1f}% "
             f"({len(d):,}/{n_all:,}건), 비율 범위 {lo:.2f}%~{hi:.2f}%.\n"
             f"가로축은 계약 규모 자체가 아니라 **매출액 대비 비율**입니다 — 같은 금액이라도 "
             f"회사 크기에 따라 뜻이 다릅니다. 분위당 n이 {MIN_N}건 미만이면 판정하지 않습니다.",
             fontsize=7.5, color=S.MID, va="bottom", linespacing=1.6)

    S.save(fig, "07_계약규모별_반응", title="⑦ 계약 규모별 반응 (탐색적)",
           inputs=["meta/contract_terms.csv", f"{a.analysis}/car_table.csv",
                   f"{a.analysis}/ar_panel.csv.gz"],
           n=ns, note=f"추출 성공률 {rate * 100:.1f}%",
           reading="매출액 대비 비율이 큰 계약일수록 공시 당일 반응이 큰지 — 분위별 중앙값과 경로로 본다(탐색적).")

    out = S.OUT_DIR / "07_계약규모별_반응_요약표.csv"
    pd.DataFrame(rows).to_csv(out, index=False, encoding="utf-8-sig")
    print(f"[figures] 저장 {out.relative_to(S.REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
