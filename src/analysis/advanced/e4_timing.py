#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E4. 반응 시점 — 반응이 언제 몰리나 (H3).

이 스크립트가 답하는 질문: **공시 반응은 당일·다음날에 끝나나, 아니면 뒤에 더 오나?
그 시점이 공시 가족과 재무위험 수준에 따라 다르나?**

**증분 구간으로만 답한다.** 서로 겹치지 않는 (0,+1) / (+2,+5) / (+6,+10) / (+11,+20)으로
나눠 각각 검정한다. 누적 CAR(+2,+20) 하나로 "늦게 반응한다"고 말하지 않는다 — 앞 구간의
반응이 뒤 구간까지 끌려 들어가 지연 반응처럼 보이기 때문이다(ADR-020 2-3).

판정 어휘는 사전에 세 가지로 고정했다(ADR-020 5절, ADR-017과 같은 어휘).
    즉시 반응 후 종결  (0,+1)만 유의
    지연·추세(drift)   뒤 구간이 **같은 부호**로 유의
    되돌림(reversal)   뒤 구간이 **반대 부호**로 유의
    구분 불가          보정 후 어느 구간도 유의하지 않음  ← 비유의를 "반응 없음"으로 바꿔 쓰지 않는다

유의 판정은 **공시일 군집 보정 p에 BH FDR을 적용한 값**이 주다. 보정 전 p는 "보정하면
무엇이 사라지는가"를 보이기 위해 나란히 싣되, 결론에 쓰지 않는다.

쓰는 법
    python src/analysis/advanced/e4_timing.py

근거: ADR-020(사전계획) · ADR-016(군집 검정·단독 사건) · ADR-017(경로 판정 어휘)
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
sys.path.insert(0, str(HERE.parent / "figures"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import common as C  # noqa: E402
from event_study import _cluster_test, _cs_test  # noqa: E402

WIN_LABEL = {"CAR_0_1": "(0,+1)", "CAR_2_5": "(+2,+5)",
             "CAR_6_10": "(+6,+10)", "CAR_11_20": "(+11,+20)"}


def cell_row(g: pd.DataFrame, y: str) -> dict:
    x = pd.to_numeric(g[y], errors="coerce").to_numpy()
    n, mean, t, p = _cs_test(x)
    _, _, t_cl, p_cl, G = _cluster_test(x, g["event_date"].astype(str).to_numpy())
    return {"n": n, "기업수": int(g["corp_code"].nunique()), "공시일수": G,
            "평균": mean, "중앙값": float(np.nanmedian(x)) if n else np.nan,
            "t_독립": t, "p_독립": p, "t_군집": t_cl, "p_군집": p_cl}


def verdict(sub: pd.DataFrame, sig_col: str) -> str:
    """사전 고정 판정 규칙(ADR-020 5절). `sig_col`이 True인 구간만 본다."""
    s = sub.set_index("y")
    main_sig = bool(s.loc[C.MAIN_Y, sig_col]) if C.MAIN_Y in s.index else False
    main_sign = np.sign(s.loc[C.MAIN_Y, "평균"]) if C.MAIN_Y in s.index else 0.0
    later = [w for w in ("CAR_2_5", "CAR_6_10", "CAR_11_20")
             if w in s.index and bool(s.loc[w, sig_col])]
    if not later:
        return "즉시 반응 후 종결" if main_sig else "구분 불가"
    signs = {np.sign(s.loc[w, "평균"]) for w in later}
    if main_sig and signs == {main_sign}:
        return "지연·추세(drift)"
    if main_sig and main_sign not in signs:
        return "되돌림(reversal)"
    return "지연·추세(drift)" if len(signs) == 1 else "혼재 — 판단 불가"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="E4 반응 시점")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    ap.add_argument("--no-figure", action="store_true")
    a = ap.parse_args(argv)

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    print(f"데이터: {root}\n산출:   {out}\n")
    d = C.load_panel(root, a.analysis)
    solo = d[d["n_merged"] == 1].copy()
    print(f"  단독 사건 {len(solo):,} (ADR-016)")

    # ==================================================================
    # 1. 가족 × 구간
    # ==================================================================
    rows = []
    for fam, g in solo.groupby("category_group", observed=True):
        for y in C.ALL_Y:
            gg = g.dropna(subset=[y])
            if len(gg):
                rows.append({"구분": "가족", "가족": fam, "위험": "전체", "y": y,
                             **cell_row(gg, y)})
    # 가족 × 재무위험 3분위 × 구간
    for (fam, q), g in solo.dropna(subset=["debt_q3"]).groupby(
            ["category_group", "debt_q3"], observed=True):
        for y in C.ALL_Y:
            gg = g.dropna(subset=[y])
            if len(gg):
                rows.append({"구분": "가족×위험", "가족": fam, "위험": str(q), "y": y,
                             **cell_row(gg, y)})
    t = pd.DataFrame(rows)
    t["해석가능"] = t["n"] >= C.MIN_CELL

    # BH 보정 — 족은 **구분(가족 / 가족×위험)마다 따로**, 30건 미만 칸은 족에서 뺀다
    t["p_BH_q"] = np.nan
    t["BH_q05"] = False
    t["BH_q10"] = False
    for part in t["구분"].unique():
        m = (t["구분"] == part) & t["해석가능"]
        idx = t.index[m]
        rej5, adj = C.bh_fdr(t.loc[idx, "p_군집"].to_numpy(), q=0.05)
        rej10, _ = C.bh_fdr(t.loc[idx, "p_군집"].to_numpy(), q=0.10)
        t.loc[idx, "p_BH_q"], t.loc[idx, "BH_q05"], t.loc[idx, "BH_q10"] = adj, rej5, rej10
        print(f"  족({part}): {int(m.sum())}칸 "
              f"(30건 미만 {int(((t['구분'] == part) & ~t['해석가능']).sum())}칸 제외)")
    t["유의_보정전"] = t["p_군집"] < 0.05
    t.to_csv(out / "e4_timing_cells.csv", index=False, encoding="utf-8-sig")

    # ==================================================================
    # 2. 구간별 표 출력
    # ==================================================================
    print("\n" + "=" * 96)
    print("[1/3] 가족별 증분 구간 CAR — 공시일 군집 보정 p / BH 보정 q")
    print("=" * 96)
    fam_t = t[t["구분"] == "가족"]
    fams = (fam_t[fam_t["y"] == C.MAIN_Y].sort_values("n", ascending=False)["가족"].tolist())
    print(f"  {'가족':<11}{'n':>6}{'기업':>5}  " +
          "".join(f"{WIN_LABEL[y]:>22}" for y in C.ALL_Y))
    for fam in fams:
        sub = fam_t[fam_t["가족"] == fam].set_index("y")
        n0 = int(sub.loc[C.MAIN_Y, "n"])
        line = f"  {fam:<11}{n0:>6}{int(sub.loc[C.MAIN_Y, '기업수']):>5}  "
        for y in C.ALL_Y:
            r = sub.loc[y]
            mark = "**" if r["BH_q05"] else ("*" if r["BH_q10"] else ("ᵘ" if r["유의_보정전"] else " "))
            line += f"{r['평균']:>+11.3%}{mark:<2}(p{r['p_군집']:>5.2f}){'':>1}"
        print(line)
    print("  ** BH q=0.05 · * BH q=0.10 · ᵘ 보정 전만 5% 유의 (결론에 쓰지 않는다)")

    # ==================================================================
    # 3. 판정
    # ==================================================================
    print("\n" + "=" * 96)
    print("[2/3] 반응 시점 판정 (사전 고정 어휘, ADR-020 5절)")
    print("=" * 96)
    verd = []
    for part in ("가족", "가족×위험"):
        p = t[t["구분"] == part]
        keys = ["가족"] if part == "가족" else ["가족", "위험"]
        for k, g in p.groupby(keys, observed=True):
            g = g[g["해석가능"]]
            if g["y"].nunique() < len(C.ALL_Y):
                continue
            kk = (k,) if isinstance(k, str) else k
            verd.append({"구분": part, "가족": kk[0], "위험": kk[1] if len(kk) > 1 else "전체",
                         "n_주창": int(g.loc[g["y"] == C.MAIN_Y, "n"].iloc[0]),
                         "기업수": int(g.loc[g["y"] == C.MAIN_Y, "기업수"].iloc[0]),
                         "판정_BH": verdict(g, "BH_q05"),
                         "판정_BH_q10": verdict(g, "BH_q10"),
                         "판정_보정전_참고": verdict(g, "유의_보정전")})
    vd = pd.DataFrame(verd)
    vd.to_csv(out / "e4_timing_verdict.csv", index=False, encoding="utf-8-sig")
    print(vd[vd["구분"] == "가족"].drop(columns="구분").to_string(index=False))
    print("\n  가족 × 재무위험:")
    print(vd[vd["구분"] == "가족×위험"].drop(columns="구분").to_string(index=False))
    vc = vd[vd["구분"] == "가족"]["판정_BH"].value_counts()
    print("\n  가족 판정 분포(BH q=0.05): " + ", ".join(f"{k} {v}개" for k, v in vc.items()))
    print("  '구분 불가'는 **반응이 없다는 뜻이 아니다** — 이 표본·이 검정력으로는 "
          "구간 간 차이를 구분할 수 없다는 뜻이다.")

    # ==================================================================
    # 4. 그림
    # ==================================================================
    if not a.no_figure:
        print("\n" + "=" * 96)
        print("[3/3] 그림")
        print("=" * 96)
        try:
            make_figure(fam_t, t, fams)
        except Exception as ex:
            print(f"  ⚠ 그림 생성 실패: {type(ex).__name__}: {ex}")

    json.dump({"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
               "설정": {"구간": list(C.ALL_Y), "표본": "단독사건(n_merged==1)",
                      "유의판정": "공시일 군집 보정 p + BH FDR q=0.05(주)/0.10(병기)",
                      "최소칸": C.MIN_CELL},
               "족크기": {p: int(((t["구분"] == p) & t["해석가능"]).sum())
                       for p in t["구분"].unique()},
               "BH_q05_생존칸": int(t["BH_q05"].sum()),
               "BH_q10_생존칸": int(t["BH_q10"].sum()),
               "보정전_5%유의칸": int(t["유의_보정전"].sum()),
               "판정분포_가족": vc.to_dict(),
               "근거": "ADR-020(사전계획) ADR-016 ADR-017"},
              open(out / "e4_timing.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2,
              default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))

    print("\n저장:")
    for f in sorted(out.glob("e4_*")):
        print(f"  {f.stat().st_size:>10,}B  {f.name}")
    return 0


def make_figure(fam_t: pd.DataFrame, t: pd.DataFrame, fams: list[str]) -> None:
    """증분 구간 막대 그림 — 위: 가족별, 아래: 재무위험 3분위별. 회색조만(style 규칙)."""
    import style as S
    import matplotlib.pyplot as plt

    S.use_style()
    fig, axes = plt.subplots(2, 1, figsize=(11, 9.2),
                             gridspec_kw={"height_ratios": [1.35, 1]})
    wins = list(C.ALL_Y)
    shades = ["#2F3337", "#6B7280", "#9CA3AF", "#CBD2D9"]   # 구간이 뒤로 갈수록 연해진다

    # --- (위) 가족별
    ax = axes[0]
    xw = 0.19
    for j, y in enumerate(wins):
        vals, errs, marks = [], [], []
        for fam in fams:
            r = fam_t[(fam_t["가족"] == fam) & (fam_t["y"] == y)]
            r = r.iloc[0] if len(r) else None
            vals.append(r["평균"] * 100 if r is not None else np.nan)
            # 군집 보정 t에서 역산한 표준오차 (t = mean/se)
            errs.append(abs(r["평균"] / r["t_군집"]) * 100
                        if r is not None and r["t_군집"] else np.nan)
            marks.append("**" if r is not None and r["BH_q05"] else
                         ("*" if r is not None and r["BH_q10"] else
                          ("ᵘ" if r is not None and r["유의_보정전"] else "")))
        pos = np.arange(len(fams)) + (j - 1.5) * xw
        ax.bar(pos, vals, width=xw, color=shades[j], label=WIN_LABEL[y],
               edgecolor=S.INK, linewidth=0.4)
        ax.errorbar(pos, vals, yerr=errs, fmt="none", ecolor=S.INK,
                    elinewidth=0.7, capsize=1.8)
        for p_, v, m in zip(pos, vals, marks):
            if m:
                ax.text(p_, v + (0.08 if v >= 0 else -0.22), m, ha="center",
                        fontsize=8, color=S.INK)
    ax.axhline(0, color=S.INK, lw=0.8)
    ax.set_xticks(np.arange(len(fams)))
    ax.set_xticklabels([f"{f}\n(n={int(fam_t[(fam_t['가족'] == f) & (fam_t['y'] == C.MAIN_Y)]['n'].iloc[0]):,})"
                        for f in fams], fontsize=8.5)
    ax.set_ylabel("평균 CAR (%)")
    ax.set_title("반응이 몰리는 구간 — 공시 가족별 증분 구간 CAR\n"
                 "구간은 서로 겹치지 않는다. 오차막대 = 공시일 군집 보정 ±1SE",
                 fontsize=11, loc="left")
    ax.legend(ncol=4, fontsize=8.5, frameon=False, loc="upper left")
    ax.grid(axis="y", color=S.PALE, lw=0.6)
    ax.set_axisbelow(True)

    # --- (아래) 재무위험 3분위별 (가족 합산)
    ax2 = axes[1]
    risk_t = []
    for y in wins:
        for q in ("하(낮은위험)", "중", "상(높은위험)"):
            r = t[(t["구분"] == "가족×위험") & (t["위험"] == q) & (t["y"] == y)]
            if len(r):
                n = int(r["n"].sum())
                # 칸 평균의 표본가중 평균 (가족 합산)
                m = float((r["평균"] * r["n"]).sum() / n)
                risk_t.append({"y": y, "위험": q, "평균": m, "n": n})
    rt = pd.DataFrame(risk_t)
    qs = ["하(낮은위험)", "중", "상(높은위험)"]
    for j, y in enumerate(wins):
        vals = [float(rt[(rt["y"] == y) & (rt["위험"] == q)]["평균"].iloc[0]) * 100
                if len(rt[(rt["y"] == y) & (rt["위험"] == q)]) else np.nan for q in qs]
        pos = np.arange(len(qs)) + (j - 1.5) * xw
        ax2.bar(pos, vals, width=xw, color=shades[j], label=WIN_LABEL[y],
                edgecolor=S.INK, linewidth=0.4)
    ax2.axhline(0, color=S.INK, lw=0.8)
    ax2.set_xticks(np.arange(len(qs)))
    ax2.set_xticklabels([f"{q}\n(n={int(rt[(rt['위험'] == q) & (rt['y'] == C.MAIN_Y)]['n'].iloc[0]):,})"
                         for q in qs], fontsize=9)
    ax2.set_ylabel("평균 CAR (%)")
    ax2.set_title("재무위험 3분위별 (가족 합산, 표본가중) — 보정 후 유의한 칸은 없다",
                  fontsize=10.5, loc="left")
    ax2.grid(axis="y", color=S.PALE, lw=0.6)
    ax2.set_axisbelow(True)

    fig.tight_layout(rect=(0, 0.018, 1, 1))
    n_total = int(fam_t[fam_t["y"] == C.MAIN_Y]["n"].sum())
    n_firms = int(fam_t[fam_t["y"] == C.MAIN_Y]["기업수"].max())
    name = "11_반응시점_증분구간"
    S.save(fig, name,
           title="⑪ 반응 시점 — 증분 구간 CAR",
           inputs=["analysis_market_adj/event_panel.csv",
                   "analysis_market_adj/ar_panel.csv.gz",
                   "analysis_market_adj/advanced/e4_timing_cells.csv"],
           n={"단독 사건": n_total, "기업": n_firms, "가족": len(fams),
              "검정 칸": int(((t["구분"] == "가족") & t["해석가능"]).sum())},
           note="BH FDR 보정 후 유의 칸 0개 — 별표는 보정 전 참고용(ᵘ)",
           script="e4_timing.py",
           reading="반응은 (0,+1)에 몰려 있지도, 뒤 구간으로 번지지도 않는다 — "
                   "다중검정을 보정하면 어느 구간도 0과 구분되지 않는다.")
    # style.save는 스크립트 경로를 figures/ 기준으로 적는다 — 실제 위치로 고쳐 둔다
    mp = S.META_DIR / f"{name}.json"
    meta = json.loads(mp.read_text(encoding="utf-8"))
    meta["생성_스크립트"] = "src/analysis/advanced/e4_timing.py"
    mp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
