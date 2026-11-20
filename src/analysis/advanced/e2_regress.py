#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E2. 결정요인 회귀 확장 — 재무위험이 공시 반응을 바꾸는가 (H1·H2).

이 스크립트가 답하는 질문
  - **H1**: 재무위험이 높을수록 **자본조달** 공시의 반응이 더 부정적인가?
  - **H2**: **주주환원** 공시의 반응은 재무위험이 높은 기업에서 다른가?
  - 그 관계가 **반응 시점**(증분 구간)에 따라 달라지나?

사전 고정 설계는 ADR-020이고, **결과를 보고 바꾸지 않는다.**

    모형 (a) 기본      Y ~ 가족더미 + log_debt + 통제 + 연도FE
    모형 (b) 상호작용   (a) + 가족더미 × log_debt          ← H1·H2의 주 검정
    모형 (c) 기업FE     (a) + 기업 고정효과                 ← PSM 대신 주 강건성
    종속 Y = CAR(0,+1) 주 / CAR(+2,+5) · (+6,+10) · (+11,+20) 증분 / CAR(−1,+1) 부록
    표준오차 = **기업 × 공시일 이중 군집**(주) + 기업 단일 + 공시일 단일

**가족별 기울기는 교차항 계수가 아니라 선형결합이다.** 기준 범주가 지분변동이므로
자본조달의 기울기는 `log_debt + GxR_자본조달`이다. 교차항 하나만 보고 "자본조달의 반응이
부채비율에 이렇게 반응한다"고 말하면 틀린다 — 그래서 `fit.t_test()`로 선형결합을 검정한다.

쓰는 법
    python src/analysis/advanced/e2_regress.py
    python src/analysis/advanced/e2_regress.py --analysis analysis   # 시장모형 산출물로

근거: ADR-020(사전계획) · ADR-002(회귀 구현) · ADR-016(군집) · ADR-018(재무위험)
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

import common as C  # noqa: E402
from event_study import cross_section_regression  # noqa: E402

CLUSTERS = {"이중(기업×공시일)": ["corp_code", "event_date"],
            "기업": "corp_code",
            "공시일": "event_date"}
MAIN_CLUSTER = "이중(기업×공시일)"
FOCAL = ("자본조달", "주주환원")          # H1, H2


def linear_combo(fit, terms: list[str]) -> dict:
    """계수들의 **합**을 검정한다. 예: log_debt + GxR_자본조달 = 자본조달 가족의 기울기.

    statsmodels의 `t_test`에 제약벡터를 넘긴다. 군집 공분산이 이미 fit에 들어 있으므로
    검정도 군집 보정된 값으로 나온다."""
    names = list(fit.params.index)
    have = [t for t in terms if t in names]
    if not have:
        return {}
    R = np.zeros(len(names))
    for t in have:
        R[names.index(t)] = 1.0
    tt = fit.t_test(R)
    coef = float(np.squeeze(tt.effect))
    se = float(np.squeeze(tt.sd))
    ci = np.squeeze(tt.conf_int())
    return {"terms": "+".join(have), "coef": coef, "se": se,
            "t": float(np.squeeze(tt.tvalue)), "p": float(np.squeeze(tt.pvalue)),
            "ci_low": float(ci[0]), "ci_high": float(ci[1]),
            "누락항": [t for t in terms if t not in names]}


def fmt_reg(r: pd.DataFrame, name: str) -> str:
    xr = r[r["term_type"] == "x"]
    head = (f"[{name}]  N={r.attrs['N']:,}  기업={r.attrs['n_clusters'].get('corp_code', '-')}  "
            f"군집={r.attrs['n_clusters']}  dof={r.attrs['dof']:.0f}  "
            f"R²={r.attrs['r2']:.4f}  공동유의 p={r.attrs['joint_x']['p']:.3g}")
    body = xr[["coef", "se", "t", "p"]].to_string(
        formatters={"coef": "{:+.5f}".format, "se": "{:.5f}".format,
                    "t": "{:+.2f}".format, "p": "{:.3g}".format})
    warns = "".join(f"\n  ⚠ {w}" for w in r.attrs["warnings"])
    return f"{head}\n{body}{warns}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="E2 결정요인 회귀 확장")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    a = ap.parse_args(argv)

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    print(f"데이터: {root}\n산출:   {out}\n")
    d = C.load_panel(root, a.analysis)

    d, gcols, icols, groups = C.family_dummies(d, interact=C.RISK)
    print(f"  가족 더미 {len(gcols)}개 (기준={C.BASE_GROUP}) + 교차항 {len(icols)}개")
    print(f"  통제: {', '.join(C.CONTROLS)} + 연도FE")

    x_a = gcols + [C.RISK] + C.CONTROLS
    x_b = gcols + [C.RISK] + icols + C.CONTROLS
    models = {
        "a_기본":   dict(x=x_a, fe=("year",)),
        "b_상호작용": dict(x=x_b, fe=("year",)),
        "c_기업FE":  dict(x=x_a, fe=("year", "corp_code")),
    }

    rows, combos, warn_rows = [], [], []
    ys = list(C.ALL_Y) + [C.APPENDIX_Y]

    for y in ys:
        is_appendix = (y == C.APPENDIX_Y)
        print("\n" + "=" * 78)
        print(f"종속변수 {y}" + ("  (부록 — 선행연구 비교용)" if is_appendix else ""))
        print("=" * 78)
        for mname, spec in models.items():
            for cname, cl in CLUSTERS.items():
                try:
                    r = cross_section_regression(d, y=y, cluster=cl, **spec)
                except Exception as ex:
                    print(f"  [{mname}/{cname}] 실패: {type(ex).__name__}: {ex}")
                    continue
                # 이중 군집 공분산은 양정부호가 보장되지 않는다 — 음의 분산을 직접 확인한다
                neg = C.psd_check(r)
                if neg:
                    xneg = [t for t in neg if r.loc[t, "term_type"] == "x"]
                    msg = (f"이중군집 공분산 음의 분산 {len(neg)}항: {', '.join(neg[:4])}"
                           + (f" ← **관심 계수 포함: {', '.join(xneg)}**" if xneg
                              else " (전부 고정효과 잡항 — 관심 계수는 영향 없음)"))
                    warn_rows.append({"y": y, "모형": f"{mname}/{cname}", "경고": msg})
                    print(f"  ⚠ [{mname}/{cname}] {msg}")
                if cname == MAIN_CLUSTER:
                    print("\n" + fmt_reg(r, f"{mname} · {cname}"))
                    r.to_csv(out / f"e2_reg_{y}_{mname}.csv", encoding="utf-8-sig")
                    for w in r.attrs["warnings"]:
                        warn_rows.append({"y": y, "모형": mname, "경고": w})
                # 모든 항을 긴 표로 — 군집 방식 비교가 한 파일에서 된다
                for term, rr in r[r["term_type"] == "x"].iterrows():
                    eff, eff_se = C.q1q3_effect(rr["coef"], rr["se"])
                    rows.append({
                        "y": y, "부록": is_appendix, "모형": mname, "군집": cname,
                        "term": term, "coef": rr["coef"], "se": rr["se"], "t": rr["t"],
                        "p": rr["p"], "ci_low": rr["ci_low"], "ci_high": rr["ci_high"],
                        "Q1→Q3_효과": eff if term == C.RISK or term.startswith("GxR_") else np.nan,
                        "Q1→Q3_se": eff_se if term == C.RISK or term.startswith("GxR_") else np.nan,
                        "N": r.attrs["N"], "기업수": r.attrs["n_clusters"].get("corp_code"),
                        "군집수": json.dumps(r.attrs["n_clusters"], ensure_ascii=False),
                        "dof": r.attrs["dof"], "R2": r.attrs["r2"], "R2_adj": r.attrs["r2_adj"],
                        "joint_p": r.attrs["joint_x"]["p"],
                    })
                # 가족별 기울기(선형결합) — 모형 (b)에서만 의미가 있다
                if mname == "b_상호작용":
                    fit = r.attrs["fit"]
                    for g in groups + [C.BASE_GROUP]:
                        terms = [C.RISK] if g == C.BASE_GROUP else [C.RISK, f"GxR_{g}"]
                        lc = linear_combo(fit, terms)
                        if not lc:
                            continue
                        eff, eff_se = C.q1q3_effect(lc["coef"], lc["se"])
                        n_cell = int(((d["category_group"] == g) & d[y].notna()
                                      & d[C.RISK].notna()).sum())
                        n_firm = int(d.loc[(d["category_group"] == g) & d[y].notna()
                                           & d[C.RISK].notna(), "corp_code"].nunique())
                        combos.append({"y": y, "부록": is_appendix, "군집": cname, "가족": g,
                                       "기준범주": g == C.BASE_GROUP, **lc,
                                       "Q1→Q3_효과": eff, "Q1→Q3_se": eff_se,
                                       "n": n_cell, "기업수": n_firm,
                                       "해석가능": n_cell >= C.MIN_CELL})

    allreg = pd.DataFrame(rows)
    allreg.to_csv(out / "e2_coefficients.csv", index=False, encoding="utf-8-sig")
    allcombo = pd.DataFrame(combos)
    allcombo.to_csv(out / "e2_family_slopes.csv", index=False, encoding="utf-8-sig")
    if warn_rows:
        pd.DataFrame(warn_rows).drop_duplicates().to_csv(
            out / "e2_warnings.csv", index=False, encoding="utf-8-sig")

    # ------------------------------------------------------------------
    # 가설 판정 — 사전에 정한 주 검정만 본다 (ADR-020 10절)
    # ------------------------------------------------------------------
    print("\n" + "=" * 78)
    print("가족별 부채위험 기울기 — 모형(b), 이중 군집, 해석 단위 = 부채비율 Q1→Q3")
    print("=" * 78)
    main_combo = allcombo[(allcombo["군집"] == MAIN_CLUSTER) & (~allcombo["부록"])]
    for y in C.ALL_Y:
        g = main_combo[main_combo["y"] == y].sort_values("Q1→Q3_효과")
        print(f"\n── {y}")
        print(f"    {'가족':<12}{'기울기(Q1→Q3)':>14}{'SE':>10}{'t':>8}{'p':>9}"
              f"{'n':>7}{'기업':>6}")
        for _, r in g.iterrows():
            star = "*" if r["p"] < 0.05 else " "
            mark = "" if r["해석가능"] else "  (표본<30 — 해석 안 함)"
            print(f"    {r['가족']:<12}{r['Q1→Q3_효과']:>+13.3%}{r['Q1→Q3_se']:>10.3%}"
                  f"{r['t']:>+8.2f}{r['p']:>9.3g}{star}{int(r['n']):>6}{int(r['기업수']):>6}{mark}")

    verdict = {}
    for hyp, fam, expect in (("H1", "자본조달", "음(−)"), ("H2", "주주환원", "양방향")):
        sub = main_combo[(main_combo["가족"] == fam) & (main_combo["y"] == C.MAIN_Y)]
        if not len(sub):
            continue
        r = sub.iloc[0]
        inter = allreg[(allreg["y"] == C.MAIN_Y) & (allreg["모형"] == "b_상호작용")
                       & (allreg["군집"] == MAIN_CLUSTER) & (allreg["term"] == f"GxR_{fam}")]
        verdict[hyp] = {
            "가족": fam, "예상": expect,
            "기울기_Q1Q3": float(r["Q1→Q3_효과"]), "se": float(r["Q1→Q3_se"]),
            "t": float(r["t"]), "p": float(r["p"]),
            "교차항_coef": float(inter["coef"].iloc[0]) if len(inter) else None,
            "교차항_p": float(inter["p"].iloc[0]) if len(inter) else None,
            "n": int(r["n"]), "기업수": int(r["기업수"]),
            "부호": "음(−)" if r["Q1→Q3_효과"] < 0 else "양(+)",
            "5%유의": bool(r["p"] < 0.05),
        }

    print("\n" + "=" * 78)
    print("가설 판정 재료 (최종 판정은 E3 부트스트랩·BH 보정까지 보고 한다)")
    print("=" * 78)
    for h, v in verdict.items():
        print(f"  [{h}] {v['가족']} / 예상 {v['예상']}")
        print(f"       Q1→Q3 기울기 {v['기울기_Q1Q3']:+.3%} (SE {v['se']:.3%}, "
              f"t {v['t']:+.2f}, p {v['p']:.3g})  n={v['n']:,} 기업={v['기업수']}")
        print(f"       교차항 계수 {v['교차항_coef']:+.5f} (p {v['교차항_p']:.3g})"
              if v["교차항_coef"] is not None else "")
        print(f"       → 부호 {v['부호']}, 5% 유의 {'예' if v['5%유의'] else '아니오'}")

    # 강건성: 순위 변환 / 원단위 — 주 변환이 결론을 만든 것이 아님을 보인다
    print("\n" + "=" * 78)
    print("강건성 — 재무위험 변환을 바꿔도 결론이 유지되나 (모형 b, 이중군집, CAR(0,+1))")
    print("=" * 78)
    robust = []
    for alt in ("log_debt", "debt_rank", "debt_ratio"):
        dd, gc, ic, gr = C.family_dummies(d, interact=alt)
        try:
            r = cross_section_regression(dd, y=C.MAIN_Y, x=gc + [alt] + ic + C.CONTROLS,
                                         fe=("year",), cluster=CLUSTERS[MAIN_CLUSTER])
        except Exception as ex:
            print(f"  [{alt}] 실패: {ex}")
            continue
        fit = r.attrs["fit"]
        for fam in FOCAL:
            lc = linear_combo(fit, [alt, f"GxR_{fam}"])
            if lc:
                robust.append({"변환": alt, "가족": fam, "coef": lc["coef"], "se": lc["se"],
                               "t": lc["t"], "p": lc["p"], "R2": r.attrs["r2"]})
    rb = pd.DataFrame(robust)
    if len(rb):
        rb.to_csv(out / "e2_robust_transform.csv", index=False, encoding="utf-8-sig")
        print(rb.to_string(index=False, formatters={
            "coef": "{:+.5f}".format, "se": "{:.5f}".format, "t": "{:+.2f}".format,
            "p": "{:.3g}".format, "R2": "{:.4f}".format}))
        print("  (변환마다 계수의 단위가 달라 크기는 비교하지 않는다 — **부호와 유의성만** 본다)")

    json.dump({"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
               "설정": {"주_군집": MAIN_CLUSTER, "위험변수": C.RISK,
                      "기준범주": C.BASE_GROUP, "통제": C.CONTROLS,
                      "Q1→Q3": [C.DEBT_Q1, C.DEBT_Q3]},
               "가설재료": verdict,
               "경고": [w["경고"] for w in warn_rows][:20],
               "근거": "ADR-020(사전계획) ADR-002 ADR-016 ADR-018"},
              open(out / "e2_summary.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2,
              default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))

    print("\n저장:")
    for f in sorted(out.glob("e2_*")):
        print(f"  {f.stat().st_size:>10,}B  {f.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
