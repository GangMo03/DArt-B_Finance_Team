#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""F3. 세부조건을 넣고 다시 검정한다 (H1' · H2' · H3').

이 스크립트가 답하는 질문: **대분류로는 안 보이던 차이가, 공시 안의 세부 조건을 넣으면 보이는가?**

사전 고정(ADR-021): 주 검정 **5개만** BH 족에 넣고, 종속 창은 **CAR(0,+1) 하나**로 묶는다.

    1  H1' DP 계수                     자본조달(모회사 자체) 표본
    2  H1' DP x log_debt 교차항          "
    3  H2' 소각포함 계수                 주주환원 표본
    4  H3'-(1) |CAR| 회귀의 TONE 계수     전체
    5  H3'-(2) 분위수회귀 t=0.10의 log_debt 계수   전체

**ADR-021이 F3으로 미뤄 둔 것 하나를 여기서 고정한다**: 한 사건에 같은 가족 공시가
여러 건이면 **DP는 평균, 소각포함·리픽싱은 OR(하나라도 참이면 참), TONE은 평균**으로
집계한다. 최댓값 집계는 강건성으로 함께 본다.

쓰는 법
    python src/analysis/advanced/f3_retest.py

근거: ADR-021 · ADR-016(사건 단위) · ADR-020(군집·부트스트랩 설정)
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import common as C  # noqa: E402
from event_study import assign_event_dates, cross_section_regression  # noqa: E402


CLUSTER = ["corp_code", "event_date"]
MIN_N, MIN_FIRMS = 40, 10          # ADR-021 4절
TAU = 0.10


def attach_terms(d: pd.DataFrame, root: Path, how: str = "mean") -> pd.DataFrame:
    """공시 단위 `filing_terms.csv`를 **사건 단위**로 집계해 붙인다.

    사건은 `corp_code × 사건일`이므로(ADR-016), 공시를 사건일로 변환한 뒤 묶는다.
    `rcept_no`로 바로 붙이면 같은 날 묶인 공시의 세부 조건을 통째로 놓친다.
    """
    ft = pd.read_csv(root / "meta" / "filing_terms.csv", dtype={"rcept_no": str})
    fs = pd.read_csv(root / "meta" / "filings_selected.csv", dtype=str)
    ft = ft.merge(fs[["rcept_no", "corp_code", "rcept_dt"]], on="rcept_no", how="left")
    # 공시일 → 사건일 (거래일이 아니면 다음 거래일) — car_table과 **같은 함수**를 쓴다.
    # 거래일 달력만 있으면 되므로 주가 패널 전체를 읽지 않는다.
    cal = pd.DatetimeIndex(
        pd.read_csv(root / "market" / "calendar.csv")["date"].astype(str)).sort_values()
    ev = ft.copy()
    ev = assign_event_dates(ev, cal, lag=0)
    ev = ev[ev["event_pos"] >= 0].copy()
    ev["event_date"] = pd.to_datetime(ev["event_date"])
    ev["corp_code"] = ev["corp_code"].astype(str)

    agg_mean = {"DP": how, "TONE": how, "TONE_불확실": how, "TONE_부정": how,
                "할인율": how, "DP_결측항수": "mean"}
    agg_any = {"소각포함": "max", "리픽싱": "max"}
    g = ev.groupby(["corp_code", "event_date"])
    out = g.agg({**{k: v for k, v in agg_mean.items() if k in ev},
                 **{k: v for k, v in agg_any.items() if k in ev}}).reset_index()
    # 범주형은 사건 내 최빈값
    for col in ("자금조달목적_최대", "증자방식", "취득처분구분"):
        if col in ev:
            m = g[col].agg(lambda s: s.dropna().replace("", np.nan).dropna().mode().iloc[0]
                           if s.dropna().replace("", np.nan).dropna().size else "")
            out = out.merge(m.rename(col).reset_index(), on=["corp_code", "event_date"], how="left")
    out["세부조건_공시수"] = g.size().values
    n0 = len(d)
    d = d.merge(out, on=["corp_code", "event_date"], how="left")
    assert len(d) == n0, "세부조건 조인에서 행이 늘었다"
    for c in ("소각포함", "리픽싱"):
        if c in d:
            d[c] = d[c].fillna(0).astype(float)
    return d


def cluster_boot_quantreg(d: pd.DataFrame, y: str, x: list[str], tau: float,
                          b: int = C.BOOT_B, seed: int = C.BOOT_SEED) -> pd.DataFrame:
    """분위수 회귀 + **기업 단위 군집 부트스트랩** 표준오차.

    QuantReg의 기본 SE는 i.i.d.를 가정해 같은 기업 공시의 상관을 보정하지 못한다.
    기업을 통째로 재표본해 계수 분포를 직접 만든다(ADR-020 4절과 같은 설정)."""
    import statsmodels.api as sm

    dd = d.dropna(subset=[y] + x).copy()
    X = sm.add_constant(dd[x].astype(float), has_constant="add")
    base = sm.QuantReg(dd[y].astype(float), X).fit(q=tau)
    firms = dd["corp_code"].to_numpy()
    uniq = np.unique(firms)
    idx_by_firm = {f: np.where(firms == f)[0] for f in uniq}
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(b):
        pick = rng.integers(0, len(uniq), len(uniq))
        rows = np.concatenate([idx_by_firm[uniq[j]] for j in pick])
        sub = dd.iloc[rows]
        try:
            Xs = sm.add_constant(sub[x].astype(float), has_constant="add")
            f = sm.QuantReg(sub[y].astype(float), Xs).fit(q=tau)
            draws.append(f.params.reindex(base.params.index).to_numpy())
        except Exception:
            continue
    D = np.array(draws, float)
    se = np.nanstd(D, axis=0, ddof=1)
    lo, hi = np.nanpercentile(D, [2.5, 97.5], axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        t = base.params.to_numpy() / se
    from scipy import stats as st
    p = 2 * (1 - st.t.cdf(np.abs(t), df=len(uniq) - 1))
    return pd.DataFrame({"coef": base.params.to_numpy(), "se_boot": se, "t": t, "p": p,
                         "ci_low": lo, "ci_high": hi},
                        index=base.params.index).assign(
        n=len(dd), 기업수=len(uniq), B=len(D))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="F3 세부조건 재검정")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    ap.add_argument("--agg", choices=("mean", "max"), default="mean")
    ap.add_argument("--b", type=int, default=C.BOOT_B)
    a = ap.parse_args(argv)

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    print(f"데이터: {root}\n산출:   {out}\n")
    d = C.load_panel(root, a.analysis)
    d = attach_terms(d, root, how=a.agg)
    d["abs_CAR"] = d[C.MAIN_Y].abs()
    print(f"  세부조건이 붙은 사건: DP {int(d['DP'].notna().sum()):,} · "
          f"소각포함 {int(d['소각포함'].sum()):,} · TONE {int(d['TONE'].notna().sum()):,}")

    tests, tables = [], {}

    # ---------------- H1' 자본조달 ----------------
    print("\n" + "=" * 78)
    print("[H1'] 자본조달 — 희석·곤경 압력(DP)이 높을수록 반응이 더 부정적인가")
    print("=" * 78)
    cap_all = d[(d["category_group"] == "자본조달") & d["DP"].notna()]
    cap = cap_all[~cap_all["is_subsidiary"]]            # 주 표본 = 모회사 자체 조달
    print(f"  주 표본(자회사 제외) {len(cap)}건 · 기업 {cap['corp_code'].nunique()}곳"
          f"   / 전체 {len(cap_all)}건 · 기업 {cap_all['corp_code'].nunique()}곳")
    for label, sample in (("주(자회사제외)", cap), ("강건성(전체)", cap_all)):
        if len(sample) < 12:
            print(f"  [{label}] 표본 {len(sample)}건 — 회귀를 돌리지 않는다")
            continue
        sample = sample.copy()
        sample["DPxDebt"] = sample["DP"] * sample[C.RISK]
        x = ["DP", "DPxDebt", C.RISK] + C.CONTROLS
        try:
            r = cross_section_regression(sample, y=C.MAIN_Y, x=x, fe=(), cluster=CLUSTER)
        except Exception as ex:
            print(f"  [{label}] 실패: {type(ex).__name__}: {ex}")
            continue
        tables[f"H1'_{label}"] = r
        enough = r.attrs["N"] >= MIN_N and r.attrs["n_clusters"].get("corp_code", 0) >= MIN_FIRMS
        print(f"\n  [{label}] N={r.attrs['N']} 기업={r.attrs['n_clusters'].get('corp_code')} "
              f"R²={r.attrs['r2']:.4f}" + ("" if enough else "  ⚠ **검정력 부족 기준 미달 — 유의성 주장 안 함**"))
        print(r.loc[[c for c in ("DP", "DPxDebt", C.RISK) if c in r.index],
                    ["coef", "se", "t", "p"]].to_string(
            formatters={"coef": "{:+.5f}".format, "se": "{:.5f}".format,
                        "t": "{:+.2f}".format, "p": "{:.3g}".format}))
        if label.startswith("주"):
            for term, name in (("DP", "H1'-DP"), ("DPxDebt", "H1'-DPxlog_debt")):
                if term in r.index:
                    tests.append({"검정": name, "계수": float(r.loc[term, "coef"]),
                                  "se": float(r.loc[term, "se"]), "p": float(r.loc[term, "p"]),
                                  "n": r.attrs["N"],
                                  "기업수": r.attrs["n_clusters"].get("corp_code"),
                                  "검정력충족": bool(enough), "예상부호": "음(−)"})

    # ---------------- H2' 주주환원 ----------------
    print("\n" + "=" * 78)
    print("[H2'] 주주환원 — 소각을 포함한 진성 환원이 더 긍정적인가")
    print("=" * 78)
    pay = d[(d["category_group"] == "주주환원")].copy()
    pay["소각포함"] = pay["소각포함"].fillna(0)
    n1 = int(pay["소각포함"].sum())
    print(f"  표본 {len(pay)}건 · 기업 {pay['corp_code'].nunique()}곳 · "
          f"소각포함 {n1}건 ({n1 / len(pay):.1%})")
    x = ["소각포함", C.RISK] + C.CONTROLS
    r = cross_section_regression(pay, y=C.MAIN_Y, x=x, fe=("year",), cluster=CLUSTER)
    tables["H2'"] = r
    enough = r.attrs["N"] >= MIN_N and n1 >= MIN_FIRMS
    print(f"  N={r.attrs['N']} 기업={r.attrs['n_clusters'].get('corp_code')} "
          f"R²={r.attrs['r2']:.4f}")
    print(r.loc[["소각포함", C.RISK], ["coef", "se", "t", "p"]].to_string(
        formatters={"coef": "{:+.5f}".format, "se": "{:.5f}".format,
                    "t": "{:+.2f}".format, "p": "{:.3g}".format}))
    # 단순 평균 비교도 같이 (해석용)
    g1 = pay[pay["소각포함"] == 1][C.MAIN_Y]
    g0 = pay[pay["소각포함"] == 0][C.MAIN_Y]
    print(f"  단순 평균: 소각포함 {g1.mean():+.3%} (n={len(g1)}) vs "
          f"그 외 {g0.mean():+.3%} (n={len(g0)})  차이 {g1.mean() - g0.mean():+.3%}")
    tests.append({"검정": "H2'-소각포함", "계수": float(r.loc["소각포함", "coef"]),
                  "se": float(r.loc["소각포함", "se"]), "p": float(r.loc["소각포함", "p"]),
                  "n": r.attrs["N"], "기업수": r.attrs["n_clusters"].get("corp_code"),
                  "검정력충족": bool(enough), "예상부호": "양(+)"})

    # ---------------- H3' 꼬리위험 ----------------
    print("\n" + "=" * 78)
    print("[H3'] 꼬리위험 — 평균이 아니라 하방 꼬리가 움직이나")
    print("=" * 78)
    sub = d[d["TONE"].notna()]
    print(f"  TONE이 있는 사건 {len(sub):,}건 · 기업 {sub['corp_code'].nunique()}곳"
          f"  (전체 {len(d):,}건 중 {len(sub) / len(d):.1%})")
    x3 = [C.RISK, "TONE"] + C.CONTROLS
    r3 = cross_section_regression(sub, y="abs_CAR", x=x3, fe=("year",), cluster=CLUSTER)
    tables["H3'-절대CAR"] = r3
    print(f"\n  (1) |CAR(0,+1)| 회귀  N={r3.attrs['N']} "
          f"기업={r3.attrs['n_clusters'].get('corp_code')} R²={r3.attrs['r2']:.4f}")
    print(r3.loc[[C.RISK, "TONE"], ["coef", "se", "t", "p"]].to_string(
        formatters={"coef": "{:+.5f}".format, "se": "{:.5f}".format,
                    "t": "{:+.2f}".format, "p": "{:.3g}".format}))
    tests.append({"검정": "H3'-TONE(|CAR|)", "계수": float(r3.loc["TONE", "coef"]),
                  "se": float(r3.loc["TONE", "se"]), "p": float(r3.loc["TONE", "p"]),
                  "n": r3.attrs["N"], "기업수": r3.attrs["n_clusters"].get("corp_code"),
                  "검정력충족": True, "예상부호": "양(+)"})

    print(f"\n  (2) 분위수 회귀 τ={TAU} (하위 10% 꼬리) — 기업 군집 부트스트랩 B={a.b:,}")
    qx = [C.RISK] + C.CONTROLS
    qr = cluster_boot_quantreg(d, C.MAIN_Y, qx, TAU, b=a.b)
    tables["H3'-분위수"] = qr
    print(f"  N={int(qr['n'].iloc[0]):,} 기업={int(qr['기업수'].iloc[0])} "
          f"유효 부트스트랩 {int(qr['B'].iloc[0]):,}회")
    print(qr.loc[[C.RISK], ["coef", "se_boot", "t", "p", "ci_low", "ci_high"]].to_string(
        formatters={"coef": "{:+.5f}".format, "se_boot": "{:.5f}".format,
                    "t": "{:+.2f}".format, "p": "{:.3g}".format,
                    "ci_low": "{:+.4f}".format, "ci_high": "{:+.4f}".format}))
    tests.append({"검정": f"H3'-분위수τ{TAU}-log_debt", "계수": float(qr.loc[C.RISK, "coef"]),
                  "se": float(qr.loc[C.RISK, "se_boot"]), "p": float(qr.loc[C.RISK, "p"]),
                  "n": int(qr["n"].iloc[0]), "기업수": int(qr["기업수"].iloc[0]),
                  "검정력충족": True, "예상부호": "음(−)"})

    # ---------------- 꼬리 대칭성 진단 (탐색적, 족에 넣지 않는다) ----------------
    #
    # τ=0.10만 유의하면 두 가지로 읽힌다: (a) **하방 꼬리만** 늘어났다(비대칭 위험) 또는
    # (b) 분포 전체가 아래로 밀렸다(단순 위치 이동). 여러 분위를 같이 보면 구분된다.
    # 위치 이동이면 모든 τ에서 계수가 비슷하게 음(−)이고, 꼬리 위험이면 **아래 꼬리에서
    # 더 가파르다**. 사전등록하지 않았으므로 **탐색적**으로만 싣고 BH 족에 넣지 않는다.
    print("\n  (진단, 탐색적) 분위별 log_debt 계수 — 위치 이동인가 꼬리 위험인가")
    diag = []
    for tau in (0.05, 0.10, 0.25, 0.50, 0.75, 0.90):
        q = cluster_boot_quantreg(d, C.MAIN_Y, qx, tau, b=max(a.b // 4, 100))
        diag.append({"tau": tau, "coef": float(q.loc[C.RISK, "coef"]),
                     "se": float(q.loc[C.RISK, "se_boot"]), "p": float(q.loc[C.RISK, "p"]),
                     "ci_low": float(q.loc[C.RISK, "ci_low"]),
                     "ci_high": float(q.loc[C.RISK, "ci_high"])})
    dg = pd.DataFrame(diag)
    dg["Q1→Q3_효과"] = dg["coef"] * (np.log1p(C.DEBT_Q3) - np.log1p(C.DEBT_Q1))
    dg.to_csv(out / "f3_quantile_diagnostic.csv", index=False, encoding="utf-8-sig")
    print(dg.to_string(index=False, formatters={
        "coef": "{:+.5f}".format, "se": "{:.5f}".format, "p": "{:.3g}".format,
        "ci_low": "{:+.4f}".format, "ci_high": "{:+.4f}".format,
        "Q1→Q3_효과": "{:+.3%}".format}))
    lo_c, hi_c = dg.loc[dg.tau == 0.10, "coef"].iloc[0], dg.loc[dg.tau == 0.90, "coef"].iloc[0]
    med_c = dg.loc[dg.tau == 0.50, "coef"].iloc[0]
    print(f"  τ=0.10 {lo_c:+.5f} / τ=0.50 {med_c:+.5f} / τ=0.90 {hi_c:+.5f}")
    print("  → 모든 τ에서 비슷한 음수면 **위치 이동**, 아래 꼬리에서만 크면 **꼬리 위험**이다.")

    # ---------------- BH 보정 (족 = 주 검정 5개) ----------------
    print("\n" + "=" * 78)
    print("BH FDR 보정 — 족은 **주 검정 5개**로 사전 고정 (ADR-021 4절)")
    print("=" * 78)
    T = pd.DataFrame(tests)
    rej5, adj = C.bh_fdr(T["p"].to_numpy(), q=0.05)
    rej10, _ = C.bh_fdr(T["p"].to_numpy(), q=0.10)
    T["p_BH"], T["BH_q05"], T["BH_q10"] = adj, rej5, rej10
    T["부호"] = np.where(T["계수"] < 0, "음(−)", "양(+)")
    T["부호일치"] = T["부호"] == T["예상부호"]
    T["판정"] = np.where(~T["검정력충족"], "검정력 부족",
                       np.where(T["BH_q05"] & T["부호일치"], "지지",
                                np.where(T["BH_q05"], "유의하나 부호 반대", "기각")))
    T.to_csv(out / "f3_primary_tests.csv", index=False, encoding="utf-8-sig")
    print(T[["검정", "계수", "se", "p", "p_BH", "부호", "예상부호", "n", "기업수", "판정"]]
          .to_string(index=False, formatters={"계수": "{:+.5f}".format, "se": "{:.5f}".format,
                                              "p": "{:.3g}".format, "p_BH": "{:.3g}".format}))
    print(f"\n  보정 전 5% 유의 {int((T['p'] < 0.05).sum())}개 → "
          f"BH q=0.05 {int(rej5.sum())}개 / q=0.10 {int(rej10.sum())}개")

    for k, v in tables.items():
        v.to_csv(out / f"f3_reg_{k.replace(chr(39), '').replace('(', '_').replace(')', '')}.csv",
                 encoding="utf-8-sig")
    json.dump({"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
               "집계규칙": f"DP·TONE={a.agg}, 소각포함·리픽싱=OR (ADR-021이 F3으로 미룬 항목)",
               "표본": {"자본조달_주": len(cap), "자본조달_전체": len(cap_all),
                      "주주환원": len(pay), "TONE보유": len(sub)},
               "주검정": T.to_dict("records"),
               "BH": {"q05_생존": int(rej5.sum()), "q10_생존": int(rej10.sum()),
                      "보정전_5%": int((T["p"] < 0.05).sum())},
               "근거": "ADR-021 · ADR-016 · ADR-020"},
              open(out / "f3_retest.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2,
              default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))
    print("\n저장:")
    for f in sorted(out.glob("f3_*")):
        print(f"  {f.stat().st_size:>10,}B  {f.name}")
    return 0


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    raise SystemExit(main())
