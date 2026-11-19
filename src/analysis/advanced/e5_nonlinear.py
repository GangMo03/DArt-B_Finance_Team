#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E5. 비선형 (탐색적) — 재무위험과 반응의 관계가 직선인가 (H4).

이 스크립트가 답하는 질문: **부채비율과 공시 반응의 관계를 직선으로 봐도 되나,
아니면 어느 수준을 넘으면 꺾이나?**

**탐색적이다.** ADR-020 6절이 매듭 위치까지 수치로 못 박아 뒀고, 결과가 어떻게 나오든
**추정된 임계점을 위험 기준·판정선으로 쓰지 않는다.** 기업 50개 표본에서 스플라인 굴곡은
몇몇 기업에 끌려다닌다.

    선형     Y ~ log_debt + 가족더미 + 통제 + 연도FE
    2차항    Y ~ log_debt + log_debt² + …
    RCS      Y ~ rcs1 + rcs2 + rcs3 + …        매듭 4개(5/35/65/95 백분위, 학습기간)

선택 기준도 사전 고정: **스플라인 비선형 항의 공동 Wald 검정(이중군집)** 과 adj-R².
AIC는 군집 SE와 정합하지 않으므로 참고로만 적는다.

쓰는 법
    python src/analysis/advanced/e5_nonlinear.py

근거: ADR-020 6절(사전계획) · ADR-018(재무위험)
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
from event_study import cross_section_regression  # noqa: E402

CLUSTER = ["corp_code", "event_date"]


def joint_wald(fit, terms: list[str]) -> dict:
    """여러 계수가 **동시에 0인가**를 검정한다. 비선형 항 전체의 공동 유의성."""
    names = list(fit.params.index)
    have = [t for t in terms if t in names]
    if not have:
        return {}
    R = np.zeros((len(have), len(names)))
    for i, t in enumerate(have):
        R[i, names.index(t)] = 1.0
    ft = fit.f_test(R)
    return {"terms": have, "stat": float(np.squeeze(ft.statistic)),
            "p": float(np.squeeze(ft.pvalue)), "df": len(have)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="E5 비선형 (탐색적)")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    ap.add_argument("--no-figure", action="store_true")
    a = ap.parse_args(argv)

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    print(f"데이터: {root}\n산출:   {out}\n")
    print("  ⚠ **탐색적 분석이다.** 임계점을 위험 기준으로 쓰지 않는다 (ADR-020 6절)\n")
    d = C.load_panel(root, a.analysis)

    # RCS 기저 — 매듭은 ADR-020에서 수치로 사전 고정
    basis = C.rcs_basis(d[C.RISK], C.RCS_KNOTS)
    rcs_cols = list(basis.columns)
    d = pd.concat([d, basis], axis=1)
    print(f"  RCS 매듭(log_debt 스케일): {', '.join(f'{k:.4f}' for k in C.RCS_KNOTS)}")
    print(f"  → 기저 항 {len(rcs_cols)}개: {', '.join(rcs_cols)} "
          f"(rcs1=선형, 나머지 {len(rcs_cols) - 1}개가 비선형)")

    d, gcols, _, groups = C.family_dummies(d)

    specs = {
        "선형":  gcols + [C.RISK] + C.CONTROLS,
        "2차항": gcols + [C.RISK, "log_debt_sq"] + C.CONTROLS,
        "RCS":  gcols + rcs_cols + C.CONTROLS,
    }
    nonlin_terms = {"선형": [], "2차항": ["log_debt_sq"], "RCS": rcs_cols[1:]}

    rows, fits = [], {}
    for y in C.ALL_Y:
        print("\n" + "=" * 78)
        print(f"종속변수 {y}")
        print("=" * 78)
        for name, x in specs.items():
            try:
                r = cross_section_regression(d, y=y, x=x, fe=("year",), cluster=CLUSTER)
            except Exception as ex:
                print(f"  [{name}] 실패: {type(ex).__name__}: {ex}")
                continue
            fit = r.attrs["fit"]
            fits[(y, name)] = (r, fit)
            w = joint_wald(fit, nonlin_terms[name]) if nonlin_terms[name] else {}
            neg = C.psd_check(r)
            rows.append({
                "y": y, "모형": name, "N": r.attrs["N"],
                "기업수": r.attrs["n_clusters"].get("corp_code"),
                "R2": r.attrs["r2"], "R2_adj": r.attrs["r2_adj"],
                "AIC_참고": float(fit.aic),
                "비선형항_Wald_F": w.get("stat", np.nan),
                "비선형항_Wald_p": w.get("p", np.nan),
                "비선형항_df": w.get("df", 0),
                "음의분산항": len(neg),
            })
            msg = (f"  [{name:<4}] R²={r.attrs['r2']:.4f} adj={r.attrs['r2_adj']:.4f}  "
                   f"AIC={fit.aic:,.0f}")
            if w:
                msg += f"  비선형항 공동 Wald F={w['stat']:.2f} (df={w['df']}) **p={w['p']:.3g}**"
            print(msg)

    res = pd.DataFrame(rows)
    res.to_csv(out / "e5_nonlinear.csv", index=False, encoding="utf-8-sig")

    print("\n" + "=" * 78)
    print("판정 — 비선형 항이 공동으로 유의한가 (사전 고정 기준)")
    print("=" * 78)
    verdict = {}
    for y in C.ALL_Y:
        sub = res[res["y"] == y].set_index("모형")
        rcs_p = sub.loc["RCS", "비선형항_Wald_p"] if "RCS" in sub.index else np.nan
        sq_p = sub.loc["2차항", "비선형항_Wald_p"] if "2차항" in sub.index else np.nan
        lin_adj = sub.loc["선형", "R2_adj"] if "선형" in sub.index else np.nan
        rcs_adj = sub.loc["RCS", "R2_adj"] if "RCS" in sub.index else np.nan
        sig = bool(rcs_p == rcs_p and rcs_p < 0.05)
        verdict[y] = {"RCS_비선형_p": float(rcs_p) if rcs_p == rcs_p else None,
                      "2차항_p": float(sq_p) if sq_p == sq_p else None,
                      "adj_R2_선형": float(lin_adj), "adj_R2_RCS": float(rcs_adj),
                      "adj_R2_증가": float(rcs_adj - lin_adj),
                      "비선형_유의": sig}
        print(f"  {y:<12} RCS 비선형항 p={rcs_p:.3g}  2차항 p={sq_p:.3g}  "
              f"adj-R² {lin_adj:.4f}→{rcs_adj:.4f} ({rcs_adj - lin_adj:+.4f})  "
              f"{'**비선형 유의**' if sig else '직선으로 충분'}")

    n_sig = sum(v["비선형_유의"] for v in verdict.values())
    print(f"\n  4개 창 중 비선형이 5% 유의한 창: **{n_sig}개**")
    if n_sig == 0:
        print("  → H4 기각 방향: 이 표본에서 재무위험–반응 관계를 직선보다 복잡하게 볼 근거가 없다.")
    else:
        print("  → **탐색적 신호**다. 임계점을 위험 기준으로 쓰지 않는다 (ADR-020 6절).")
        print("     이 창들은 다중검정 보정 대상이기도 하다 — E3 결과와 함께 읽는다.")

    # 적합 곡선 (주 창) — 그림용 좌표를 CSV로도 남긴다
    curve = None
    if (C.MAIN_Y, "RCS") in fits:
        r, fit = fits[(C.MAIN_Y, "RCS")]
        grid = np.linspace(d[C.RISK].quantile(0.02), d[C.RISK].quantile(0.98), 120)
        gb = C.rcs_basis(pd.Series(grid), C.RCS_KNOTS)
        # 비교 기준: 가족·통제·연도를 표본 평균에 고정하고 log_debt만 움직인다
        coefs = fit.params
        yhat = sum(coefs.get(c, 0.0) * gb[c].to_numpy() for c in rcs_cols)
        yhat = yhat - yhat[np.argmin(np.abs(grid - np.log1p(C.DEBT_Q1)))]   # Q1 기준 0
        rl, fl = fits[(C.MAIN_Y, "선형")]
        ylin = fl.params.get(C.RISK, 0.0) * grid
        ylin = ylin - ylin[np.argmin(np.abs(grid - np.log1p(C.DEBT_Q1)))]
        curve = pd.DataFrame({"log_debt": grid, "debt_ratio": np.expm1(grid),
                              "RCS_상대CAR": yhat, "선형_상대CAR": ylin})
        curve.to_csv(out / "e5_curve_CAR_0_1.csv", index=False, encoding="utf-8-sig")

    if not a.no_figure and curve is not None:
        try:
            make_figure(curve, d, verdict)
        except Exception as ex:
            print(f"  ⚠ 그림 생성 실패: {type(ex).__name__}: {ex}")

    json.dump({"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
               "상태": "탐색적 — 임계점을 위험 기준으로 쓰지 않는다",
               "매듭_log_debt": list(C.RCS_KNOTS),
               "매듭_부채비율": [float(np.expm1(k)) for k in C.RCS_KNOTS],
               "판정": verdict, "비선형_유의_창수": int(n_sig),
               "근거": "ADR-020 6절 ADR-018"},
              open(out / "e5_nonlinear.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2,
              default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))

    print("\n저장:")
    for f in sorted(out.glob("e5_*")):
        print(f"  {f.stat().st_size:>10,}B  {f.name}")
    return 0


def make_figure(curve: pd.DataFrame, d: pd.DataFrame, verdict: dict) -> None:
    import style as S
    import matplotlib.pyplot as plt

    S.use_style()
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(9.5, 7.4),
                                  gridspec_kw={"height_ratios": [3, 1]}, sharex=True)
    ax.plot(curve["debt_ratio"], curve["RCS_상대CAR"] * 100, color=S.INK, lw=2.0,
            label="제한 3차 스플라인 (매듭 4개)")
    ax.plot(curve["debt_ratio"], curve["선형_상대CAR"] * 100, color=S.MID, lw=1.6,
            ls="--", label="선형")
    for k in C.RCS_KNOTS:
        ax.axvline(float(np.expm1(k)), color=S.FAINT, lw=0.9, ls=":")
    ax.axhline(0, color=S.FAINT, lw=0.8)
    ax.axvline(C.DEBT_Q1, color=S.MID, lw=0.8, alpha=0.5)
    ax.axvline(C.DEBT_Q3, color=S.MID, lw=0.8, alpha=0.5)
    ax.text(C.DEBT_Q1, ax.get_ylim()[1] * 0.92, " Q1", fontsize=8, color=S.MID)
    ax.text(C.DEBT_Q3, ax.get_ylim()[1] * 0.92, " Q3", fontsize=8, color=S.MID)
    # **축 범위 경고**: 곡선의 전 구간 변화폭이 0.4%p 안쪽인데 축을 거기에 맞추면
    # 잡음이 강한 U자처럼 보인다. 개별 사건 CAR의 표준편차를 같이 적어 축척을 밝힌다.
    sd = float(d[C.MAIN_Y].std()) * 100
    span = float((curve["RCS_상대CAR"].max() - curve["RCS_상대CAR"].min()) * 100)
    ax.text(0.985, 0.04,
            f"곡선의 전 구간 변화폭 {span:.2f}%p\n"
            f"개별 사건 CAR(0,+1) 표준편차 {sd:.2f}%p\n"
            f"→ 세로축이 실제 변동의 {span / sd:.0%} 범위만 보여 준다",
            transform=ax.transAxes, fontsize=8, color=S.MID, ha="right", va="bottom",
            bbox=dict(boxstyle="round,pad=0.4", fc="white", ec=S.FAINT, lw=0.7))
    p = verdict.get(C.MAIN_Y, {}).get("RCS_비선형_p")
    ax.set_ylabel("Q1 대비 상대 CAR(0,+1) (%p)")
    ax.set_title("재무위험과 공시 반응 — 직선으로 충분한가\n"
                 f"비선형 항 공동 Wald p = {p:.3g}" if p is not None else "",
                 fontsize=11, loc="left")
    ax.legend(fontsize=8.5, frameon=False, loc="lower left")
    ax.grid(color=S.PALE, lw=0.6)
    ax.set_axisbelow(True)
    S.exploratory(ax)

    ax2.hist(d[C.RISK].dropna().pipe(np.expm1), bins=60,
             range=(float(curve["debt_ratio"].min()), float(curve["debt_ratio"].max())),
             color=S.FAINT, edgecolor=S.MID, linewidth=0.3)
    ax2.set_xlabel("부채비율 (부채총계 / 자본총계, 사건일 as_of)")
    ax2.set_ylabel("사건 수")
    ax2.grid(axis="y", color=S.PALE, lw=0.6)
    ax2.set_axisbelow(True)

    fig.tight_layout(rect=(0, 0.02, 1, 1))
    name = "12_비선형_스플라인"
    S.save(fig, name, title="⑫ 비선형 — 재무위험과 반응 (탐색적)",
           inputs=["analysis_market_adj/event_panel.csv",
                   "analysis_market_adj/advanced/e5_curve_CAR_0_1.csv"],
           n={"사건": int(d[C.RISK].notna().sum()), "기업": int(d["corp_code"].nunique()),
              "매듭": len(C.RCS_KNOTS)},
           note="탐색적 — 임계점을 위험 기준으로 쓰지 않는다 (ADR-020 6절)",
           script="e5_nonlinear.py",
           reading="곡선이 휘어 보이지만 전 구간 변화폭이 개별 사건 CAR 표준편차의 "
                   "10% 미만이고 비선형 항도 비유의하다 — 직선으로 봐도 된다.")
    mp = S.META_DIR / f"{name}.json"
    meta = json.loads(mp.read_text(encoding="utf-8"))
    meta["생성_스크립트"] = "src/analysis/advanced/e5_nonlinear.py"
    mp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
