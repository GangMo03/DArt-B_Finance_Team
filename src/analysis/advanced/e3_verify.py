#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E3. 신뢰도 검증 — 이 숫자를 얼마나 믿을 수 있나.

이 스크립트가 답하는 질문
  1. **기업을 다시 뽑았다면 가족별 평균 CAR이 얼마나 달라졌을까?** (기업 단위 군집 부트스트랩)
  2. **칸이 32개면 그중 몇 개는 우연히 유의하다.** 다중검정을 보정하면 무엇이 남나? (BH FDR)
  3. **극단값 몇 건이 결론을 만든 것은 아닌가?** (윈저라이즈 / 제외)

사전 고정값(ADR-020 4절): B=2,000 · seed=20261119 · 백분위법 · 족 = 가족 × 4개 창 ·
30건 미만 칸은 족에서 제외 · q=0.05 주(0.10 병기) · 윈저 1%.

**표본은 단독 사건(`n_merged==1`)이 주다** — ADR-016의 상시 규칙("유형별 결과는 단독 사건만")을
그대로 따른다. 같은 날 실적과 배당이 함께 나온 사건을 두 가족에 각각 세면 같은 하루를 두 번
쓰는 것이 된다. 전체 사건 기준도 같은 표에 나란히 싣는다.

쓰는 법
    python src/analysis/advanced/e3_verify.py
    python src/analysis/advanced/e3_verify.py --b 500     # 빠른 확인용 (보고에는 쓰지 않는다)

근거: ADR-020(사전계획) · ADR-016(단독 사건·군집 검정) · ADR-018(최소 칸)
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

import common as C  # noqa: E402
from event_study import _cluster_test, _cs_test  # noqa: E402


def cell_stats(d: pd.DataFrame, y: str, b: int, seed: int) -> dict:
    """한 칸(가족 × 창)의 평균·중앙값과 검정·부트스트랩 구간 전부."""
    x = pd.to_numeric(d[y], errors="coerce").to_numpy()
    n, mean, t, p = _cs_test(x)
    _, _, t_cl, p_cl, G = _cluster_test(x, d["event_date"].astype(str).to_numpy())
    cb_mean = C.cluster_bootstrap_ci(d, y, "mean", b=b, seed=seed)
    cb_med = C.cluster_bootstrap_ci(d, y, "median", b=b, seed=seed)
    ib_mean = C.iid_bootstrap_ci(d, y, "mean", b=b, seed=seed)
    ib_med = C.iid_bootstrap_ci(d, y, "median", b=b, seed=seed)
    # 비모수: 중앙값 0 검정 (독립 가정 — 참고용)
    xx = x[~np.isnan(x)]
    try:
        w_stat, w_p = stats.wilcoxon(xx) if len(xx) > 10 else (np.nan, np.nan)
    except ValueError:
        w_stat, w_p = np.nan, np.nan
    return {
        "n": n, "기업수": int(d["corp_code"].nunique()), "공시일수": G,
        "평균": mean, "중앙값": float(np.nanmedian(x)) if n else np.nan,
        "t_독립": t, "p_독립": p, "t_군집": t_cl, "p_군집": p_cl,
        "평균_군집BS_lo": cb_mean["lo"], "평균_군집BS_hi": cb_mean["hi"],
        "평균_군집BS_폭": cb_mean["width"], "평균_군집BS_se": cb_mean["se_boot"],
        "평균_iidBS_lo": ib_mean["lo"], "평균_iidBS_hi": ib_mean["hi"],
        "평균_iidBS_폭": ib_mean["width"],
        "폭비_군집over iid": (cb_mean["width"] / ib_mean["width"]
                          if ib_mean["width"] and ib_mean["width"] > 0 else np.nan),
        "중앙값_군집BS_lo": cb_med["lo"], "중앙값_군집BS_hi": cb_med["hi"],
        "중앙값_iidBS_lo": ib_med["lo"], "중앙값_iidBS_hi": ib_med["hi"],
        "평균_군집BS_0포함": bool(cb_mean["lo"] <= 0 <= cb_mean["hi"]),
        "중앙값_군집BS_0포함": bool(cb_med["lo"] <= 0 <= cb_med["hi"]),
        "p_wilcoxon_참고용": float(w_p) if w_p == w_p else np.nan,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="E3 신뢰도 검증")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    ap.add_argument("--b", type=int, default=C.BOOT_B)
    a = ap.parse_args(argv)

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    print(f"데이터: {root}\n산출:   {out}")
    print(f"부트스트랩 B={a.b:,} seed={C.BOOT_SEED} (사전 고정: B={C.BOOT_B:,})\n")
    if a.b != C.BOOT_B:
        print("  ⚠ B가 사전 고정값과 다르다 — 이 결과는 확인용이고 보고에는 쓰지 않는다\n")
    d = C.load_panel(root, a.analysis)

    solo = d[d["n_merged"] == 1].copy()
    print(f"  단독 사건 {len(solo):,} / 전체 {len(d):,} (ADR-016: 유형별 결과는 단독 사건만)")

    # ==================================================================
    # 1. 가족 × 창 — 부트스트랩 구간과 BH 보정
    # ==================================================================
    print("\n" + "=" * 92)
    print("[1/3] 가족 × 창 — 기업 단위 군집 부트스트랩 + BH FDR 보정")
    print("=" * 92)

    rows = []
    for sample_name, sample in (("단독사건", solo), ("전체사건", d)):
        for y in C.ALL_Y:
            for fam, g in sample.groupby("category_group", observed=True):
                gg = g.dropna(subset=[y])
                if not len(gg):
                    continue
                rows.append({"표본": sample_name, "y": y, "가족": fam,
                             **cell_stats(gg, y, a.b, C.BOOT_SEED)})
    cells = pd.DataFrame(rows)
    cells["해석가능"] = cells["n"] >= C.MIN_CELL

    # BH — 족은 **표본·보정기준마다 따로**. 30건 미만 칸은 족에서 뺀다(ADR-020 4절)
    cells["p_BH_q"] = np.nan
    cells["BH_기각_q05"] = False
    cells["BH_기각_q10"] = False
    for sample_name in cells["표본"].unique():
        m = (cells["표본"] == sample_name) & cells["해석가능"]
        idx = cells.index[m]
        rej5, adj = C.bh_fdr(cells.loc[idx, "p_군집"].to_numpy(), q=0.05)
        rej10, _ = C.bh_fdr(cells.loc[idx, "p_군집"].to_numpy(), q=0.10)
        cells.loc[idx, "p_BH_q"] = adj
        cells.loc[idx, "BH_기각_q05"] = rej5
        cells.loc[idx, "BH_기각_q10"] = rej10
        n_fam = int(m.sum())
        print(f"\n  족 크기({sample_name}): {n_fam}개 칸 "
              f"(가족 {cells.loc[m, '가족'].nunique()} × 창 {cells.loc[m, 'y'].nunique()}, "
              f"30건 미만 {int(((cells['표본'] == sample_name) & ~cells['해석가능']).sum())}칸 제외)")
    cells.to_csv(out / "e3_cells.csv", index=False, encoding="utf-8-sig")

    main_cells = cells[(cells["표본"] == "단독사건") & cells["해석가능"]]
    print("\n  단독 사건 · 공시일 군집 보정 p와 BH 보정 결과")
    print(f"  {'창':<11}{'가족':<11}{'평균':>9}{'n':>6}{'기업':>5}{'p_군집':>9}"
          f"{'BH q':>9}  {'군집BS 95% 구간':>22}  {'폭비':>6}")
    for y in C.ALL_Y:
        for _, r in main_cells[main_cells["y"] == y].sort_values("p_군집").iterrows():
            mark = "**" if r["BH_기각_q05"] else ("*" if r["BH_기각_q10"] else "  ")
            print(f"  {y:<11}{r['가족']:<11}{r['평균']:>+8.3%}{int(r['n']):>6}"
                  f"{int(r['기업수']):>5}{r['p_군집']:>9.3g}{r['p_BH_q']:>9.3g}{mark}"
                  f"  [{r['평균_군집BS_lo']:+.3%}, {r['평균_군집BS_hi']:+.3%}]"
                  f"{r['폭비_군집over iid']:>7.2f}")
    print("  ** = BH q=0.05 기각, * = q=0.10만 기각, 폭비 = 군집BS 폭 ÷ iidBS 폭")

    kept5 = main_cells[main_cells["BH_기각_q05"]]
    kept10 = main_cells[main_cells["BH_기각_q10"]]
    raw5 = main_cells[main_cells["p_군집"] < 0.05]
    print(f"\n  보정 전 5% 유의 {len(raw5)}칸 → BH q=0.05 {len(kept5)}칸 / q=0.10 {len(kept10)}칸")
    if len(raw5):
        lost = set(zip(raw5["y"], raw5["가족"])) - set(zip(kept5["y"], kept5["가족"]))
        if lost:
            print("  보정에서 떨어진 칸: " + ", ".join(f"{y}×{f}" for y, f in sorted(lost)))
    wr = main_cells["폭비_군집over iid"]
    print(f"\n  구간 폭 비(군집/iid): 중앙값 {wr.median():.2f}배, "
          f"최소 {wr.min():.2f} ~ 최대 {wr.max():.2f}")
    print("  → 1보다 크면 기업 상관을 무시한 iid 구간이 그만큼 좁게(낙관적으로) 나왔다는 뜻이다.")

    # ==================================================================
    # 2. 극단값 민감도
    # ==================================================================
    print("\n" + "=" * 92)
    print("[2/3] 극단값 민감도 — 상하위 1% 윈저라이즈 / 제외")
    print("=" * 92)
    sens = []
    for y in C.ALL_Y:
        base = solo.dropna(subset=[y])
        lo, hi = base[y].quantile(C.WINSOR), base[y].quantile(1 - C.WINSOR)
        for fam, g in base.groupby("category_group", observed=True):
            if len(g) < C.MIN_CELL:
                continue
            variants = {
                "원본": g[y],
                "윈저1%": g[y].clip(lo, hi),
                "제외1%": g.loc[(g[y] >= lo) & (g[y] <= hi), y],
            }
            row = {"y": y, "가족": fam}
            for vname, v in variants.items():
                dd = g.loc[v.index].assign(**{f"_{vname}": v})
                _, _, tc, pc, _ = _cluster_test(v.to_numpy(),
                                                dd["event_date"].astype(str).to_numpy())
                row[f"{vname}_n"] = int(v.notna().sum())
                row[f"{vname}_평균"] = float(v.mean())
                row[f"{vname}_p군집"] = pc
            row["부호유지"] = (np.sign(row["원본_평균"]) == np.sign(row["윈저1%_평균"])
                           == np.sign(row["제외1%_평균"]))
            row["유의유지"] = ((row["원본_p군집"] < 0.05) == (row["윈저1%_p군집"] < 0.05)
                           == (row["제외1%_p군집"] < 0.05))
            sens.append(row)
    sensd = pd.DataFrame(sens)
    sensd.to_csv(out / "e3_outlier_sensitivity.csv", index=False, encoding="utf-8-sig")
    flip = sensd[~sensd["부호유지"] | ~sensd["유의유지"]]
    print(f"  검사한 칸 {len(sensd)}개 중 **부호 또는 유의성이 바뀐 칸 {len(flip)}개**")
    if len(flip):
        print(f"\n  {'창':<11}{'가족':<11}{'원본':>10}{'윈저':>10}{'제외':>10}"
              f"{'p원본':>9}{'p윈저':>9}{'p제외':>9}")
        for _, r in flip.iterrows():
            print(f"  {r['y']:<11}{r['가족']:<11}{r['원본_평균']:>+9.3%}{r['윈저1%_평균']:>+10.3%}"
                  f"{r['제외1%_평균']:>+10.3%}{r['원본_p군집']:>9.3g}{r['윈저1%_p군집']:>9.3g}"
                  f"{r['제외1%_p군집']:>9.3g}")
    else:
        print("  → 전 칸에서 부호와 5% 유의 여부가 유지된다. 극단값이 결론을 만든 것은 아니다.")

    # ==================================================================
    # 3. 비모수 검정 (부록 — 독립 가정, 참고용)
    # ==================================================================
    print("\n" + "=" * 92)
    print("[3/3] 비모수 검정 — **독립 가정, 참고용**. 주 검정은 공시일 군집 보정 t다")
    print("=" * 92)
    np_rows = []
    for y in C.ALL_Y:
        base = solo.dropna(subset=[y])
        fams = [f for f, g in base.groupby("category_group", observed=True)
                if len(g) >= C.MIN_CELL]
        # Kruskal–Wallis: 가족 간 분포가 같은가
        samples = [base.loc[base["category_group"] == f, y].to_numpy() for f in fams]
        kw = stats.kruskal(*samples) if len(samples) > 2 else None
        # Mann-Whitney: 재무위험 상 vs 하
        hi = base[base["debt_q3"].astype(str).str.startswith("상")][y].dropna()
        lo_ = base[base["debt_q3"].astype(str).str.startswith("하")][y].dropna()
        mw = stats.mannwhitneyu(hi, lo_, alternative="two-sided") if len(hi) > 10 and len(lo_) > 10 else None
        np_rows.append({
            "y": y, "가족수": len(fams),
            "KW_H": float(kw.statistic) if kw else np.nan,
            "KW_p_참고용": float(kw.pvalue) if kw else np.nan,
            "MW_상n": len(hi), "MW_하n": len(lo_),
            "MW_p_참고용": float(mw.pvalue) if mw else np.nan,
            "상_중앙값": float(hi.median()) if len(hi) else np.nan,
            "하_중앙값": float(lo_.median()) if len(lo_) else np.nan,
        })
    npd = pd.DataFrame(np_rows)
    npd.to_csv(out / "e3_nonparametric_appendix.csv", index=False, encoding="utf-8-sig")
    print(npd.to_string(index=False, formatters={
        "KW_H": "{:.2f}".format, "KW_p_참고용": "{:.3g}".format,
        "MW_p_참고용": "{:.3g}".format, "상_중앙값": "{:+.3%}".format,
        "하_중앙값": "{:+.3%}".format}))
    print("\n  이 표의 p값은 **같은 기업·같은 날 상관을 보정하지 못한다.** 부록에만 싣고,")
    print("  본문의 유의성 주장에는 쓰지 않는다 (ADR-016·ADR-020).")

    json.dump({"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
               "설정": {"B": a.b, "seed": C.BOOT_SEED, "q_주": 0.05, "q_병기": 0.10,
                      "표본": "단독사건(n_merged==1) 주 / 전체사건 병기",
                      "최소칸": C.MIN_CELL, "윈저": C.WINSOR},
               "족크기_단독사건": int(len(main_cells)),
               "보정전_5%유의": int(len(raw5)),
               "BH_q05_생존": int(len(kept5)), "BH_q10_생존": int(len(kept10)),
               "생존칸_q05": [{"y": r["y"], "가족": r["가족"], "평균": r["평균"],
                            "p_군집": r["p_군집"], "p_BH": r["p_BH_q"],
                            "군집BS": [r["평균_군집BS_lo"], r["평균_군집BS_hi"]],
                            "n": int(r["n"]), "기업수": int(r["기업수"])}
                           for _, r in kept5.iterrows()],
               "구간폭비_중앙값": float(wr.median()),
               "극단값_부호또는유의_변동칸": int(len(flip)),
               "근거": "ADR-020(사전계획) ADR-016(단독사건·군집) ADR-018(최소칸)"},
              open(out / "e3_verify.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2,
              default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))

    print("\n저장:")
    for f in sorted(out.glob("e3_*")):
        print(f"  {f.stat().st_size:>10,}B  {f.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
