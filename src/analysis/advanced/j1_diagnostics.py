#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ADR-027 P0. 기존 통계 추론 체계 정밀 진단 (D1~D5).

  D1 이중군집(p 0.002) vs Wild(p 0.583) **괴리 원인**
  D2 TOST **검정력·MDE** — "등가 기각 실패 = 검정력 부족"을 숫자로
  D3 Random Slope **수렴 실패** 원인
  D4 Rolling 50.0%(n=63) **Wilson 구간·Brier·AUC·보정오차**
  D5 Partial Pooling 수축 대신 **LOFO-CV RMSE·예측구간 포함률**

**유의성을 찾으러 가지 않는다.** 기존 추론이 맞는지 보는 것이다.
**2026-07 이후는 열지 않는다**(ADR-026 7절).

쓰는 법
    python src/analysis/advanced/j1_diagnostics.py

근거: ADR-027 · ADR-026 · ADR-024
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import warnings
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats as st  # noqa: E402

import common as C  # noqa: E402
import g2_economic as G2  # noqa: E402
import i1_hierarchical as I1  # noqa: E402
from event_study import _cluster_test, assign_event_dates  # noqa: E402

TRAIN_START, TRAIN_END = pd.Timestamp("2023-01-01"), pd.Timestamp("2025-12-31")
LOCK = pd.Timestamp("2026-06-30")
DELTAS = (0.0025, 0.005, 0.010)     # ADR-027 3-1
POWER = 0.80


def wilson(k: int, n: int, conf: float = 0.95) -> tuple[float, float]:
    """Wilson 95% 구간. 표본이 작을 때 정규근사(Wald)보다 낫다 — n=63이 딱 그 경우다."""
    if n == 0:
        return (np.nan, np.nan)
    z = st.norm.ppf(1 - (1 - conf) / 2)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(c - h, 0.0), min(c + h, 1.0))


def build_panel(root: Path, analysis: str):
    """패널 + econ 라벨 (ADR-026과 같은 경로). 2026-06-30까지만."""
    d = C.load_panel(root, analysis, verbose=False)
    fs = pd.read_csv(root / "meta" / "filings_selected.csv", dtype=str)
    fs = fs[(fs["is_correction"].str.lower() != "true") & (fs["rcept_dt"] <= "20260630")]
    want = {r.rcept_no: r.category for r in fs.itertuples()
            if r.category in ("공급계약", "실적")}
    ex = G2.scan_econ(root, want)
    rows = []
    for r in fs.itertuples():
        e = ex.get(r.rcept_no, {})
        nm = re.sub(r"^\[[^\]]*\]", "", str(r.report_nm))
        pre = "자회사-" if re.search(r"종속회사|자회사", nm) else ""
        econ, imp = None, np.nan
        if r.category == "공급계약":
            해지 = bool(re.search(r"해지|취소", nm))
            econ = f"{pre}공급계약-{'해지' if 해지 else '신규체결'}"
            v = e.get("매출액대비")
            if v is not None:
                imp = -abs(v) if 해지 else v
        elif r.category == "실적":
            lab, _ = G2.earnings_direction(e.get("영업이익_당기"), e.get("영업이익_전기"))
            econ = f"{pre}실적-{lab}"
            rev = e.get("매출액_전기")
            if e.get("영업이익_당기") is not None and e.get("영업이익_전기") is not None and rev:
                imp = (e["영업이익_당기"] - e["영업이익_전기"]) / abs(rev)
        elif r.category == "자기주식":
            for k in ("취득결정", "처분결정", "소각결정"):
                if k in nm:
                    econ = f"{pre}자기주식-{k}"
        if econ:
            rows.append({"corp_code": r.corp_code, "rcept_dt": r.rcept_dt,
                         "econ": econ, "중요도": imp})
    E = pd.DataFrame(rows)
    cal = pd.DatetimeIndex(pd.read_csv(root / "market" / "calendar.csv")["date"].astype(str))
    E = assign_event_dates(E, cal.sort_values(), lag=0)
    E = E[E["event_pos"] >= 0]
    E["event_date"] = pd.to_datetime(E["event_date"])
    E["corp_code"] = E["corp_code"].astype(str)
    agg = E.groupby(["corp_code", "event_date"]).agg(
        econ=("econ", lambda s: s.iloc[0] if s.nunique() == 1 else None),
        중요도=("중요도", "mean")).reset_index()
    d = d.merge(agg, on=["corp_code", "event_date"], how="left")
    solo = d[(d["n_merged"] == 1) & d[C.MAIN_Y].notna() & (d["event_date"] <= LOCK)].copy()
    return d, solo


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ADR-027 P0 진단")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    ap.add_argument("--b", type=int, default=9999)
    a = ap.parse_args(argv)
    warnings.filterwarnings("ignore")

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    repo = HERE.parents[2]
    print(f"데이터: {root}")
    d, solo = build_panel(root, a.analysis)
    tr = solo[(solo["event_date"] >= TRAIN_START) & (solo["event_date"] <= TRAIN_END)].copy()
    ea = tr[tr["econ"].str.startswith("실적-", na=False)].copy()
    ea["dir"] = ea["econ"].str.replace("^실적-", "", regex=True)
    base = ea[ea["dir"].isin(["소폭감소", "대폭감소", "소폭증가", "대폭증가"])].dropna(
        subset=[C.MAIN_Y] + C.CONTROLS).copy()
    base["_dec"] = base["dir"].str.contains("감소").astype(float)
    print(f"  학습 {len(tr):,} · 실적 4집단 {len(base):,}")

    # ================= D1 군집 4종 =================
    print("[D1] 군집 4종 비교")
    d1 = []
    for risk in ("icr_w", "log_debt"):
        g = base.dropna(subset=[risk]).copy()
        g["_r"] = g[risk].astype(float)
        g["_i"] = g["_dec"] * g["_r"]
        X = np.column_stack([np.ones(len(g)), g["_dec"].to_numpy(), g["_r"].to_numpy(),
                             g["_i"].to_numpy()]
                            + [g[c].astype(float).to_numpy() for c in C.CONTROLS])
        y = g[C.MAIN_Y].astype(float).to_numpy()
        fg, dg = g["corp_code"].astype(str).to_numpy(), g["event_date"].astype(str).to_numpy()
        # 단일 군집 2종
        for nm2, gr in (("단일(기업)", fg), ("단일(공시일)", dg)):
            tw = I1.twoway_p(y, X, gr, gr, 3)   # 같은 키 두 번 = 단일 군집
            d1.append({"항": f"감소더미×{risk}", "방법": nm2, "coef": tw["coef"],
                       "se": tw["se"], "t": tw["t"], "p": tw["p"], "군집수": tw["G_min"]})
        tw = I1.twoway_p(y, X, fg, dg, 3)
        d1.append({"항": f"감소더미×{risk}", "방법": "이중(기업×공시일)", "coef": tw["coef"],
                   "se": tw["se"], "t": tw["t"], "p": tw["p"], "군집수": tw["G_min"]})
        w = I1.wild_t(y, X, fg, 3, B=a.b)
        d1.append({"항": f"감소더미×{risk}", "방법": "Wild(기업, Rademacher)",
                   "coef": w["coef"], "se": w["se_cl"], "t": w["t"], "p": w["p"],
                   "군집수": w["G"]})
    D1 = pd.DataFrame(d1)
    D1.to_csv(out / "j1_cluster_compare.csv", index=False, encoding="utf-8-sig")

    # 괴리 진단 수치
    g = base.dropna(subset=["icr_w"])
    per_day = g.groupby("event_date").size()
    # 공시일 공통충격: 같은 날 사건들의 CAR 평균의 분산 vs 전체 분산
    day_mean = g.groupby("event_date")[C.MAIN_Y].mean()
    diag = {"사건수": len(g), "기업군집수": int(g["corp_code"].nunique()),
            "공시일군집수": int(g["event_date"].nunique()),
            "날짜당_평균사건": float(per_day.mean()),
            "날짜당_최대사건": int(per_day.max()),
            "단독날짜_비율": float((per_day == 1).mean()),
            "일평균CAR_분산": float(day_mean.var(ddof=1)),
            "전체CAR_분산": float(g[C.MAIN_Y].var(ddof=1)),
            "공통충격_비중": float(day_mean.var(ddof=1) / g[C.MAIN_Y].var(ddof=1)),
            "이중군집_자유도": "min(G_firm, G_day) − 1 = 기업 수 − 1",
            "Wild_귀무부과": "예 (restricted 잔차)"}

    # ================= D2 TOST 검정력·MDE =================
    print("[D2] TOST 검정력·MDE")
    dec2 = ea[ea["dir"].isin(["소폭감소", "대폭감소"])].dropna(subset=[C.MAIN_Y])
    m1 = dec2.loc[dec2["dir"] == "대폭감소", C.MAIN_Y].mean()
    m0 = dec2.loc[dec2["dir"] == "소폭감소", C.MAIN_Y].mean()
    contrib = np.where(dec2["dir"] == "대폭감소", dec2[C.MAIN_Y] - m0, m1 - dec2[C.MAIN_Y])
    firms = dec2["corp_code"].astype(str).to_numpy()
    n, mean, t, p, G = _cluster_test(np.asarray(contrib, float), firms)
    se = abs(mean / t) if t and np.isfinite(t) and t != 0 else np.nan
    d2 = []
    for dl in DELTAS:
        r = I1.tost(np.asarray(contrib, float), firms, dl)
        df = G - 1
        # 검정력: 참 차이가 0일 때 TOST가 등가를 선언할 확률
        tc = st.t.ppf(0.95, df)
        ncp = dl / se
        power = max(st.t.cdf(ncp - tc, df) - st.t.cdf(-ncp + tc, df), 0.0)
        # MDE: 80% 검정력을 주는 허용범위
        d2.append({"허용범위(%p)": dl * 100, "평균차(%p)": mean * 100, "se(%p)": se * 100,
                   "p_lower": r["p_lower"], "p_upper": r["p_upper"], "등가": r["등가"],
                   "검정력": power,
                   "90%구간": f"[{mean - st.t.ppf(0.95, df) * se:+.5f}, "
                             f"{mean + st.t.ppf(0.95, df) * se:+.5f}]",
                   "95%구간": f"[{r['ci_lo']:+.5f}, {r['ci_hi']:+.5f}]"})
    # 80% 검정력에 필요한 허용범위 (MDE)
    tc = st.t.ppf(0.95, G - 1)
    need = None
    for cand in np.arange(0.0005, 0.05, 0.0005):
        ncp = cand / se
        pw = max(st.t.cdf(ncp - tc, G - 1) - st.t.cdf(-ncp + tc, G - 1), 0.0)
        if pw >= POWER:
            need = cand
            break
    D2 = pd.DataFrame(d2)
    D2.to_csv(out / "j1_tost_power.csv", index=False, encoding="utf-8-sig")
    tost_mde = {"n": n, "기업수": G, "se(%p)": se * 100,
                "80%검정력_필요_허용범위(%p)": (need * 100) if need else None}

    # ================= D3 Random Slope 수렴 =================
    print("[D3] Random Slope 수렴 진단")
    import statsmodels.formula.api as smf
    mix = tr.dropna(subset=[C.MAIN_Y, "log_debt"] + C.CONTROLS).copy()
    mix["y"] = mix[C.MAIN_Y] * 100
    mix["dec"] = mix["econ"].str.contains("실적-.*감소", regex=True, na=False).astype(float)
    mix["imp"] = mix["중요도"].fillna(0.0)
    for c in ("log_debt", "log_assets", "roa_ytd", "sigma_pre", "CAR_-5_-1", "imp"):
        s = mix[c].astype(float)
        mix[f"z_{c}"] = (s - s.mean()) / (s.std(ddof=0) or 1.0)   # D3: 표준화
    f0 = ("y ~ dec + z_imp + z_log_debt + z_log_assets + z_roa_ytd + z_sigma_pre "
          "+ z_CAR_-5_-1").replace("z_CAR_-5_-1", "z_CAR_m5_m1")
    mix["z_CAR_m5_m1"] = mix["z_CAR_-5_-1"]
    d3 = []
    m_null = smf.mixedlm(f0, mix, groups=mix["corp_code"]).fit(reml=False)
    for re_f in ("~dec", "~z_imp", "~z_log_debt"):
        for meth in ("lbfgs", "powell", "nm"):
            try:
                m = smf.mixedlm(f0, mix, groups=mix["corp_code"],
                                re_formula=re_f).fit(reml=False, method=meth)
                lr = 2 * (m.llf - m_null.llf)
                cre = np.asarray(m.cov_re)
                sing = bool(np.min(np.linalg.eigvalsh(cre)) < 1e-8)
                d3.append({"랜덤기울기": re_f, "최적화": meth, "수렴": bool(m.converged),
                           "LR": float(lr), "특이적합": sing,
                           "p": float(1 - st.chi2.cdf(lr, 2)) if lr > 0 else None})
            except Exception as ex:
                d3.append({"랜덤기울기": re_f, "최적화": meth, "수렴": False,
                           "LR": np.nan, "특이적합": None, "p": None,
                           "오류": type(ex).__name__})
    D3 = pd.DataFrame(d3)
    D3.to_csv(out / "j1_randomslope.csv", index=False, encoding="utf-8-sig")

    # ================= D4 Rolling 재평가 =================
    print("[D4] Rolling 재평가 (Wilson·Brier·AUC·보정)")
    from sklearn.metrics import (average_precision_score, brier_score_loss, log_loss,
                                 roc_auc_score)
    d4 = []
    for tr0, tr1, te0, te1, lab in (
            ("2023-01-01", "2024-12-31", "2025-01-01", "2025-12-31", "23~24 → 25"),
            ("2024-01-01", "2025-12-31", "2026-01-01", "2026-06-30", "24~25 → 26H1")):
        A = solo[(solo["event_date"] >= tr0) & (solo["event_date"] <= tr1)
                 & solo["econ"].str.startswith("실적-", na=False)]
        B = solo[(solo["event_date"] >= te0) & (solo["event_date"] <= te1)
                 & solo["econ"].str.startswith("실적-", na=False)]
        if not len(A) or not len(B):
            continue
        # 학습: 하위유형별 양(+) 비율을 확률로 (상수 예측기)
        prob_map = A.groupby("econ")[C.MAIN_Y].apply(lambda s: float((s > 0).mean()))
        gl = float((A[C.MAIN_Y] > 0).mean())
        pb = B["econ"].map(prob_map).fillna(gl).to_numpy()
        yb = (B[C.MAIN_Y] > 0).astype(int).to_numpy()
        pred = (pb > 0.5).astype(int)
        k = int((pred == yb).sum())
        lo, hi = wilson(k, len(yb))
        maj = max(yb.mean(), 1 - yb.mean())
        pbc = np.clip(pb, 1e-6, 1 - 1e-6)
        row = {"구간": lab, "학습n": len(A), "평가n": len(yb), "적중률": k / len(yb),
               "Wilson_lo": lo, "Wilson_hi": hi, "다수부호기준선": float(maj),
               "Brier": float(brier_score_loss(yb, pb)),
               "LogLoss": float(log_loss(yb, pbc, labels=[0, 1])),
               "보정오차": float(abs(pb.mean() - yb.mean()))}
        try:
            row["ROC_AUC"] = float(roc_auc_score(yb, pb))
            row["PR_AUC"] = float(average_precision_score(yb, pb))
        except ValueError:
            row["ROC_AUC"] = row["PR_AUC"] = np.nan
        d4.append(row)
    D4 = pd.DataFrame(d4)
    D4.to_csv(out / "j1_rolling.csv", index=False, encoding="utf-8-sig")

    # ================= D5 LOFO-CV =================
    print("[D5] Leave-One-Firm-Out CV")
    mx = mix.copy()
    firms_u = mx["corp_code"].unique()
    errs_pp, errs_np, errs_cp, cover = [], [], [], []
    for f in firms_u:
        trn, tst = mx[mx["corp_code"] != f], mx[mx["corp_code"] == f]
        if len(tst) < 2 or len(trn) < 50:
            continue
        try:
            m = smf.mixedlm(f0, trn, groups=trn["corp_code"]).fit(reml=True)
            # 처음 보는 기업이므로 랜덤효과 0 (= 고정효과 예측)
            pp = m.predict(tst)
        except Exception:
            continue
        yv = tst["y"].to_numpy()
        errs_pp.append(np.mean((yv - pp.to_numpy()) ** 2))
        errs_np.append(np.mean((yv - trn["y"].mean()) ** 2))   # 전체 평균
        errs_cp.append(np.mean((yv - 0.0) ** 2))               # 0 예측
        sd = float(np.sqrt(m.scale))
        lo, hi = pp - 1.96 * sd, pp + 1.96 * sd
        cover.append(float(((yv >= lo) & (yv <= hi)).mean()))
    d5 = {"기업수": len(errs_pp),
          "PartialPooling_RMSE": float(np.sqrt(np.mean(errs_pp))) if errs_pp else None,
          "CompletePooling_RMSE": float(np.sqrt(np.mean(errs_np))) if errs_np else None,
          "0예측_RMSE": float(np.sqrt(np.mean(errs_cp))) if errs_cp else None,
          "95%예측구간_실제포함률": float(np.mean(cover)) if cover else None}

    # ================= 저장 =================
    res = {"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
           "표본": {"학습": len(tr), "실적4집단": len(base), "상한": str(LOCK.date())},
           "D1_군집비교": D1.to_dict("records"), "D1_진단": diag,
           "D2_TOST": D2.to_dict("records"), "D2_MDE": tost_mde,
           "D3_randomslope": D3.to_dict("records"),
           "D4_rolling": D4.to_dict("records"), "D5_LOFO": d5,
           "근거": "ADR-027 · ADR-026 · ADR-024"}
    json.dump(res, open(out / "j1_diagnostics.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2,
              default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))

    print("\n[D1]"); print(D1.to_string(index=False, formatters={
        "coef": "{:+.5f}".format, "se": "{:.5f}".format, "t": "{:+.2f}".format,
        "p": "{:.4f}".format}))
    print("\n진단:", json.dumps({k: (round(v, 4) if isinstance(v, float) else v)
                               for k, v in diag.items()}, ensure_ascii=False))
    print("\n[D2]"); print(D2.to_string(index=False, formatters={
        "허용범위(%p)": "{:.2f}".format, "평균차(%p)": "{:+.3f}".format,
        "se(%p)": "{:.3f}".format, "p_lower": "{:.3f}".format,
        "p_upper": "{:.3f}".format, "검정력": "{:.1%}".format}))
    print(" MDE:", tost_mde)
    print("\n[D3]"); print(D3.to_string(index=False))
    print("\n[D4]"); print(D4.to_string(index=False, formatters={
        "적중률": "{:.1%}".format, "Wilson_lo": "{:.1%}".format,
        "Wilson_hi": "{:.1%}".format, "다수부호기준선": "{:.1%}".format,
        "Brier": "{:.4f}".format, "LogLoss": "{:.4f}".format,
        "보정오차": "{:.4f}".format}))
    print("\n[D5]", json.dumps(d5, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    raise SystemExit(main())
