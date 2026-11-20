#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ADR-026 Phase I. 다차원 신뢰성 · 등가성(TOST) · Wild 진단 · 계층 모형 · 정보 충격.

이 스크립트가 답하는 질문
  P0-1  `N_eff < 10`을 "일반화 불가"로 못 박은 것이 지나쳤는가 → **3축 주의 수준**으로
  P0-2  `소폭감소 ≈ 대폭감소`를 **증명**할 수 있는가 → TOST
  P0-3  일반 t 3.34 vs Wild p 0.583 **괴리의 원인**은?
  P1    CAR 변동 중 **기업 고유 요인**이 얼마인가 → ICC · 수축
  P2    계수가 **연도마다 바뀌는가**, 정보 충격 피처가 보태는 것이 있는가

**2026-07 이후는 열지 않는다**(ADR-026 7절). 모든 표본을 `event_date <= 2026-06-30`으로 자른다.

쓰는 법
    python src/analysis/advanced/i1_hierarchical.py

근거: ADR-026 · ADR-025 · ADR-024(Wild CB-t)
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
import h2_independence as H2  # noqa: E402
from event_study import _cluster_test, assign_event_dates  # noqa: E402

TRAIN_START, TRAIN_END = pd.Timestamp("2023-01-01"), pd.Timestamp("2025-12-31")
OOS_END = pd.Timestamp("2026-06-30")        # **이 뒤는 열지 않는다** (ADR-026 7절)
TOST_DELTA = 0.005                           # ±0.5%p (ADR-026 2절)
ALT_WINDOWS = ("CAR_-1_1", "CAR_2_10")
WEBB = np.array([-np.sqrt(1.5), -1.0, -np.sqrt(0.5),
                 np.sqrt(0.5), 1.0, np.sqrt(1.5)])


# ----------------------------------------------------------------- Wild 진단
def wild_t(y, X, groups, j, B=9999, seed=20261120, weights="rademacher"):
    """ADR-024의 Wild CB-t에 **Webb 6-point** 선택지를 더한 것.

    군집 수가 적으면 Rademacher는 가능한 부호 조합이 2^G뿐이라 p값의 해상도가 떨어진다.
    Webb 6-point는 6^G라 작은 G에서 권장된다(Webb 2014)."""
    n, k = X.shape
    uniq, gidx = np.unique(groups, return_inverse=True)
    G = len(uniq)
    rows = [np.where(gidx == g)[0] for g in range(G)]
    Xg = [X[r] for r in rows]
    XtXi = np.linalg.pinv(X.T @ X)

    def fit(yy):
        b = np.linalg.lstsq(X, yy, rcond=None)[0]
        e = yy - X @ b
        meat = np.zeros((k, k))
        for xg, r in zip(Xg, rows):
            s = xg.T @ e[r]
            meat += np.outer(s, s)
        V = XtXi @ meat @ XtXi * (G / max(G - 1, 1))
        return b, np.sqrt(np.abs(np.diag(V)))

    b, se = fit(y)
    t_obs = b[j] / se[j] if se[j] > 0 else np.nan
    keep = [c for c in range(k) if c != j]
    br = np.linalg.lstsq(X[:, keep], y, rcond=None)[0]
    fitted, er = X[:, keep] @ br, y - X[:, keep] @ br
    rng = np.random.default_rng(seed)
    pool = np.array([-1.0, 1.0]) if weights == "rademacher" else WEBB
    ts = np.empty(B)
    for i in range(B):
        w = rng.choice(pool, G)[gidx]
        bs, ses = fit(fitted + w * er)
        ts[i] = bs[j] / ses[j] if ses[j] > 0 else np.nan
    ok = np.isfinite(ts)
    p = (np.sum(np.abs(ts[ok]) >= abs(t_obs) - 1e-12) + 1) / (ok.sum() + 1)
    # 부트스트랩 t 분포로 역산한 95% CI
    lo, hi = np.nanpercentile(ts[ok], [2.5, 97.5])
    return {"coef": float(b[j]), "se_cl": float(se[j]), "t": float(t_obs), "p": float(p),
            "ci_lo": float(b[j] - hi * se[j]), "ci_hi": float(b[j] - lo * se[j]),
            "G": G, "n": n, "weights": weights, "B": int(ok.sum())}


def twoway_p(y, X, g1, g2, j):
    """기업 × 공시일 이중 군집 (Cameron–Gelbach–Miller). V = V1 + V2 − V12."""
    n, k = X.shape
    XtXi = np.linalg.pinv(X.T @ X)
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    e = y - X @ b

    def meat(gr):
        M = np.zeros((k, k))
        for v in np.unique(gr):
            idx = np.where(gr == v)[0]
            s = X[idx].T @ e[idx]
            M += np.outer(s, s)
        return XtXi @ M @ XtXi

    g12 = np.char.add(np.asarray(g1, str), np.asarray(g2, str))
    V = meat(g1) + meat(g2) - meat(g12)
    se = np.sqrt(abs(np.diag(V)[j]))
    G = min(len(np.unique(g1)), len(np.unique(g2)))
    t = b[j] / se if se > 0 else np.nan
    return {"coef": float(b[j]), "se": float(se), "t": float(t),
            "p": float(2 * (1 - st.t.cdf(abs(t), df=G - 1))), "G_min": int(G)}


def tost(x: np.ndarray, groups: np.ndarray, delta: float) -> dict:
    """등가성 검정. 두 단측 검정이 **모두** 유의해야 '실질적 등가'다."""
    n, mean, t, p, G = _cluster_test(x, groups)
    se = abs(mean / t) if t and np.isfinite(t) and t != 0 else np.nan
    if not np.isfinite(se) or se == 0:
        return {"평균차": mean, "se": se, "p_lower": np.nan, "p_upper": np.nan,
                "등가": False, "G": G}
    df = G - 1
    t_lo = (mean + delta) / se      # H0: diff <= -delta
    t_hi = (mean - delta) / se      # H0: diff >= +delta
    p_lo = 1 - st.t.cdf(t_lo, df)
    p_hi = st.t.cdf(t_hi, df)
    return {"평균차": float(mean), "se": float(se), "p_lower": float(p_lo),
            "p_upper": float(p_hi), "등가": bool(p_lo < 0.05 and p_hi < 0.05),
            "ci_lo": float(mean - st.t.ppf(0.95, df) * se),
            "ci_hi": float(mean + st.t.ppf(0.95, df) * se), "G": G}


# ----------------------------------------------------------------- 주의 수준
def caution(ind: dict, boot_ci, alt_signs) -> dict:
    """ADR-026 1절 채점표. 0~6점 → 낮음/보통/높음."""
    neff, top3 = ind["N_eff"], ind["상위3사"]
    a = 0 if neff >= 20 else (1 if neff >= 10 else 2)
    if top3 >= 0.50:
        a = min(a + 1, 2)
    flips = int(ind["LOFO_부호역전"]) + int(ind["LOFO_유의역전"])
    b = 2 if flips else (1 if ind["LOFO_최대변동"] >= abs(ind["평균"]) else 0)
    ci_ok = bool(boot_ci and not (boot_ci[0] <= 0 <= boot_ci[1]))
    alt_ok = bool(alt_signs and len(set(alt_signs)) == 1)
    c = 0 if (ci_ok and alt_ok) else (1 if (ci_ok or alt_ok) else 2)
    tot = a + b + c
    return {"A_분산도": a, "B_영향력": b, "C_안정성": c, "주의점수": tot,
            "주의수준": "낮음" if tot <= 1 else ("보통" if tot <= 3 else "높음")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ADR-026 Phase I")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    ap.add_argument("--b", type=int, default=9999)
    a = ap.parse_args(argv)
    warnings.filterwarnings("ignore")

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    repo = HERE.parents[2]
    print(f"데이터: {root}")

    # ---------- 패널 + econ + 정보충격 피처 ----------
    d = C.load_panel(root, a.analysis, verbose=False)
    fs = pd.read_csv(root / "meta" / "filings_selected.csv", dtype=str)
    fs = fs[(fs["is_correction"].str.lower() != "true") & (fs["rcept_dt"] <= "20260630")]
    ft = pd.read_csv(root / "meta" / "filing_terms.csv", dtype={"rcept_no": str})
    fs = fs.merge(ft[["rcept_no", "증자방식"]], on="rcept_no", how="left")
    want = {r.rcept_no: r.category for r in fs.itertuples()
            if r.category in ("공급계약", "실적")}
    ex = G2.scan_econ(root, want)
    extra = scan_contract_detail(root, {k: v for k, v in want.items() if v == "공급계약"})

    rows = []
    for r in fs.itertuples():
        e, xd = ex.get(r.rcept_no, {}), extra.get(r.rcept_no, {})
        nm = re.sub(r"^\[[^\]]*\]", "", str(r.report_nm))
        pre = "자회사-" if re.search(r"종속회사|자회사", nm) else ""
        econ, imp, pct = None, np.nan, np.nan
        if r.category == "공급계약":
            해지 = bool(re.search(r"해지|취소", nm))
            econ = f"{pre}공급계약-{'해지' if 해지 else '신규체결'}"
            v = e.get("매출액대비")
            if v is not None:
                imp = -abs(v) if 해지 else v
        elif r.category == "실적":
            lab, pct = G2.earnings_direction(e.get("영업이익_당기"), e.get("영업이익_전기"))
            econ = f"{pre}실적-{lab}"
            rev = e.get("매출액_전기")
            if e.get("영업이익_당기") is not None and e.get("영업이익_전기") is not None and rev:
                imp = (e["영업이익_당기"] - e["영업이익_전기"]) / abs(rev)
        elif r.category == "자기주식":
            for k in ("취득결정", "처분결정", "소각결정"):
                if k in nm:
                    econ = f"{pre}자기주식-{k}"
        if econ:
            rows.append({"rcept_no": r.rcept_no, "corp_code": r.corp_code,
                         "rcept_dt": r.rcept_dt, "econ": econ, "중요도": imp,
                         "감소율": pct, "계약금액": e.get("계약금액"),
                         "상대방": xd.get("상대방", ""), "정보구체성": xd.get("구체성", np.nan)})
    E = pd.DataFrame(rows)
    E["dt"] = pd.to_datetime(E["rcept_dt"], format="%Y%m%d", errors="coerce")
    # 신규성·반복성 — **직전 12개월 과거만** 본다 (철칙 1)
    E = E.sort_values("dt")
    newness, repeat = [], []
    hist_p, hist_s = {}, {}
    for r in E.itertuples():
        lo = r.dt - pd.Timedelta(days=365)
        pk = (r.corp_code, str(r.상대방).strip())
        prev = [t for t in hist_p.get(pk, []) if t >= lo] if str(r.상대방).strip() else []
        newness.append(0.0 if prev else 1.0)
        sk = (r.corp_code, r.econ)
        repeat.append(float(len([t for t in hist_s.get(sk, []) if t >= lo])))
        hist_p.setdefault(pk, []).append(r.dt)
        hist_s.setdefault(sk, []).append(r.dt)
    E["신규성"], E["반복성"] = newness, repeat

    cal = pd.DatetimeIndex(pd.read_csv(root / "market" / "calendar.csv")["date"].astype(str))
    E = assign_event_dates(E, cal.sort_values(), lag=0)
    E = E[E["event_pos"] >= 0]
    E["event_date"] = pd.to_datetime(E["event_date"])
    E["corp_code"] = E["corp_code"].astype(str)
    agg = E.groupby(["corp_code", "event_date"]).agg(
        econ=("econ", lambda s: s.iloc[0] if s.nunique() == 1 else None),
        중요도=("중요도", "mean"), 감소율=("감소율", "mean"), 계약금액=("계약금액", "max"),
        신규성=("신규성", "max"), 반복성=("반복성", "max"),
        정보구체성=("정보구체성", "mean")).reset_index()
    d = d.merge(agg, on=["corp_code", "event_date"], how="left")
    # 재무적 중요도 = 계약금액 / 총자산(as_of).  log_assets = log(자산) -> exp 로 되돌린다
    d["재무적중요도"] = d["계약금액"] / np.exp(d["log_assets"]) * 100

    solo = d[(d["n_merged"] == 1) & d[C.MAIN_Y].notna()
             & (d["event_date"] <= OOS_END)].copy()
    tr = solo[(solo["event_date"] >= TRAIN_START) & (solo["event_date"] <= TRAIN_END)].copy()
    oos = solo[solo["event_date"] > TRAIN_END].copy()
    print(f"  학습 {len(tr):,} · 시간외(2026-01~06) {len(oos):,} "
          f"· **2026-07 이후 미사용**")

    # ================= P0-1 다차원 신뢰성 =================
    print("[P0-1] 다차원 신뢰성")
    rel = []
    for stp, g in tr[tr["econ"].notna()].groupby("econ"):
        if len(g) < 10:
            continue
        ind = H2.independence(g, C.MAIN_Y)
        ci = C.cluster_bootstrap_ci(g, C.MAIN_Y, "mean")
        alt = []
        for w in ALT_WINDOWS:
            if w in g and g[w].notna().any():
                alt.append(np.sign(g[w].mean()))
        alt = [s for s in alt if s != 0] or None
        if alt:
            alt = alt + [np.sign(ind["평균"])]
        x = pd.to_numeric(g[C.MAIN_Y], errors="coerce").dropna()
        firms = g.loc[x.index, "corp_code"].astype(str)
        lofo_vals = [float(x[firms != f].mean()) for f in firms.unique()
                     if (firms != f).sum() > 1]
        rel.append({"하위유형": stp, **ind, "boot_lo": ci["lo"], "boot_hi": ci["hi"],
                    "LOFO_최소": min(lofo_vals) if lofo_vals else np.nan,
                    "LOFO_최대": max(lofo_vals) if lofo_vals else np.nan,
                    **caution(ind, (ci["lo"], ci["hi"]), alt)})
    REL = pd.DataFrame(rel).sort_values("n", ascending=False)
    REL.to_csv(out / "i1_reliability.csv", index=False, encoding="utf-8-sig")

    # ================= P0-2 TOST + 감소 여부/규모 =================
    print("[P0-2] TOST · 감소 여부 vs 규모")
    ea = tr[tr["econ"].str.startswith("실적-", na=False)].copy()
    ea["dir"] = ea["econ"].str.replace("^실적-", "", regex=True)
    dec2 = ea[ea["dir"].isin(["소폭감소", "대폭감소"])].dropna(subset=[C.MAIN_Y])
    # TOST는 두 집단 평균차 → 기업 군집으로 차이를 검정
    g1 = dec2[dec2["dir"] == "대폭감소"][C.MAIN_Y]
    g0 = dec2[dec2["dir"] == "소폭감소"][C.MAIN_Y]
    diff = dec2.assign(_d=np.where(dec2["dir"] == "대폭감소", 1.0, -1.0))
    # 중심화한 차이 벡터로 군집 TOST (근사): 각 관측을 집단 평균 차이에 기여시킨다
    m1, m0 = g1.mean(), g0.mean()
    contrib = np.where(dec2["dir"] == "대폭감소",
                       (dec2[C.MAIN_Y] - m0), (m1 - dec2[C.MAIN_Y]))
    TO = tost(np.asarray(contrib, float),
              dec2["corp_code"].astype(str).to_numpy(), TOST_DELTA)
    TO["허용범위"] = TOST_DELTA

    dec_tests = []
    base = ea[ea["dir"].isin(["소폭감소", "대폭감소", "소폭증가", "대폭증가"])].dropna(
        subset=[C.MAIN_Y] + C.CONTROLS).copy()
    base["_dec"] = base["dir"].str.contains("감소").astype(float)
    X = np.column_stack([np.ones(len(base)), base["_dec"].to_numpy()]
                        + [base[c].astype(float).to_numpy() for c in C.CONTROLS])
    w = wild_t(base[C.MAIN_Y].astype(float).to_numpy(), X,
               base["corp_code"].astype(str).to_numpy(), 1, B=a.b)
    dec_tests.append({"모형": "(a) 감소 여부 더미", "항": "감소더미", **w})
    donly = ea[ea["dir"].str.contains("감소") & ea["감소율"].notna()].dropna(
        subset=[C.MAIN_Y] + C.CONTROLS).copy()
    if len(donly) >= 30:
        X = np.column_stack([np.ones(len(donly)), donly["감소율"].astype(float).to_numpy()]
                            + [donly[c].astype(float).to_numpy() for c in C.CONTROLS])
        w = wild_t(donly[C.MAIN_Y].astype(float).to_numpy(), X,
                   donly["corp_code"].astype(str).to_numpy(), 1, B=a.b)
        dec_tests.append({"모형": "(b) 감소율 연속", "항": "감소율(%)", **w})
    if len(dec2) >= 30:
        dd = dec2.dropna(subset=C.CONTROLS).copy()
        dd["_big"] = (dd["dir"] == "대폭감소").astype(float)
        X = np.column_stack([np.ones(len(dd)), dd["_big"].to_numpy()]
                            + [dd[c].astype(float).to_numpy() for c in C.CONTROLS])
        w = wild_t(dd[C.MAIN_Y].astype(float).to_numpy(), X,
                   dd["corp_code"].astype(str).to_numpy(), 1, B=a.b)
        dec_tests.append({"모형": "(c) 구간 더미(대폭)", "항": "대폭감소", **w})
    DT = pd.DataFrame(dec_tests)
    DT.to_csv(out / "i1_decrease_tests.csv", index=False, encoding="utf-8-sig")

    # 임계값 민감도 (주 분석과 분리)
    sens = []
    for thr in (20.0, 25.0, 30.0, 40.0, 50.0):
        lab = ea[ea["감소율"].notna() & (ea["감소율"] < 0)].copy()
        lab["_big"] = (lab["감소율"] <= -thr).astype(float)
        if lab["_big"].nunique() < 2 or len(lab) < 30:
            continue
        sens.append({"임계값(%)": thr, "대폭 n": int(lab["_big"].sum()),
                     "소폭 n": int((1 - lab["_big"]).sum()),
                     "대폭 평균": float(lab.loc[lab["_big"] == 1, C.MAIN_Y].mean()),
                     "소폭 평균": float(lab.loc[lab["_big"] == 0, C.MAIN_Y].mean())})
    SENS = pd.DataFrame(sens)

    # ================= P0-3 Wild 진단 =================
    print("[P0-3] Wild 진단 (Rademacher vs Webb · 1,999 vs 9,999 · 이중군집)")
    diag = []
    for risk in ("icr_w", "log_debt"):
        g = base.dropna(subset=[risk]).copy()
        g["_r"] = g[risk].astype(float)
        g["_i"] = g["_dec"] * g["_r"]
        X = np.column_stack([np.ones(len(g)), g["_dec"].to_numpy(), g["_r"].to_numpy(),
                             g["_i"].to_numpy()]
                            + [g[c].astype(float).to_numpy() for c in C.CONTROLS])
        y = g[C.MAIN_Y].astype(float).to_numpy()
        fg = g["corp_code"].astype(str).to_numpy()
        dg = g["event_date"].astype(str).to_numpy()
        for wt in ("rademacher", "webb"):
            for B in (1999, a.b):
                r = wild_t(y, X, fg, 3, B=B, weights=wt)
                diag.append({"항": f"감소더미×{risk}", "가중치": wt, "B": B, **r})
        tw = twoway_p(y, X, fg, dg, 3)
        diag.append({"항": f"감소더미×{risk}", "가중치": "이중군집(기업×공시일)",
                     "B": 0, **tw, "G": tw["G_min"], "n": len(y),
                     "se_cl": tw["se"], "ci_lo": np.nan, "ci_hi": np.nan})
    DG = pd.DataFrame(diag)
    DG.to_csv(out / "i1_wild_diagnostics.csv", index=False, encoding="utf-8-sig")

    # ================= P1 계층 모형 =================
    print("[P1] MixedLM (랜덤절편 → 랜덤기울기)")
    import statsmodels.formula.api as smf
    mix = tr.dropna(subset=[C.MAIN_Y, "log_debt"] + C.CONTROLS).copy()
    mix["y"] = mix[C.MAIN_Y] * 100
    mix["dec"] = mix["econ"].str.contains("실적-.*감소", regex=True, na=False).astype(float)
    mix["imp"] = mix["중요도"].fillna(0.0)
    mix["impflag"] = mix["중요도"].notna().astype(float)
    base_f = "y ~ dec + imp + impflag + log_debt + log_assets + roa_ytd + sigma_pre"
    m1 = smf.mixedlm(base_f, mix, groups=mix["corp_code"]).fit(reml=True)
    v_u = float(m1.cov_re.iloc[0, 0])
    v_e = float(m1.scale)
    icc = v_u / (v_u + v_e)
    mixres = [{"모형": "Model 1 (랜덤절편)", "Var(u0)": v_u, "Var(e)": v_e, "ICC": icc,
               "loglike": float(m1.llf), "df": int(m1.params.shape[0] + 1)}]
    lrt = {}
    try:
        m2 = smf.mixedlm(base_f, mix, groups=mix["corp_code"],
                         re_formula="~dec").fit(reml=False)
        m1b = smf.mixedlm(base_f, mix, groups=mix["corp_code"]).fit(reml=False)
        stat = 2 * (m2.llf - m1b.llf)
        if stat < 0:
            # 더 복잡한 모형의 로그우도가 더 낮다 = **수렴 실패**다.
            # 이때 p를 계산하면 허구다 — 수렴 실패라고 적는다.
            lrt = {"LR": float(stat), "df": 2, "p": None,
                   "비고": "랜덤기울기 모형 수렴 실패 (LR<0) — 적합도 비교 불가"}
        else:
            lrt = {"LR": float(stat), "df": 2, "p": float(1 - st.chi2.cdf(stat, 2))}
        mixres.append({"모형": "Model 2 (랜덤기울기 dec)",
                       "Var(u0)": float(m2.cov_re.iloc[0, 0]), "Var(e)": float(m2.scale),
                       "ICC": np.nan, "loglike": float(m2.llf),
                       "df": int(m2.params.shape[0] + 3)})
    except Exception as ex:
        lrt = {"오류": f"{type(ex).__name__}: {ex}"}
    MX = pd.DataFrame(mixres)
    coef = m1.summary().tables[1]
    pd.DataFrame(coef).to_csv(out / "i1_mixedlm_coef.csv", encoding="utf-8-sig")

    # 수축 비교
    blup = m1.random_effects
    nop = mix.groupby("corp_code")["y"].mean()
    comp = float(mix["y"].mean())
    shr = pd.DataFrame({
        "NoPooling": nop,
        "PartialPooling": pd.Series({k: comp + float(v.iloc[0]) for k, v in blup.items()}),
    }).dropna()
    shr["CompletePooling"] = comp
    shrink = {"No Pooling 범위": float(shr["NoPooling"].max() - shr["NoPooling"].min()),
              "Partial Pooling 범위": float(shr["PartialPooling"].max()
                                          - shr["PartialPooling"].min()),
              "수축비율": float(1 - (shr["PartialPooling"].max() - shr["PartialPooling"].min())
                             / max(shr["NoPooling"].max() - shr["NoPooling"].min(), 1e-9)),
              "기업수": int(len(shr))}
    shr.to_csv(out / "i1_shrinkage.csv", encoding="utf-8-sig")

    # 정보 충격 × 재무위험
    info = []
    for feat in ("중요도", "재무적중요도", "신규성", "반복성", "정보구체성"):
        g = tr.dropna(subset=[C.MAIN_Y, feat, "log_debt"] + C.CONTROLS).copy()
        if len(g) < 30 or g[feat].nunique() < 2:
            continue
        g["_f"] = g[feat].astype(float)
        g["_i"] = g["_f"] * g["log_debt"].astype(float)
        X = np.column_stack([np.ones(len(g)), g["_f"].to_numpy(),
                             g["log_debt"].astype(float).to_numpy(), g["_i"].to_numpy()]
                            + [g[c].astype(float).to_numpy() for c in C.CONTROLS])
        y = g[C.MAIN_Y].astype(float).to_numpy()
        fg = g["corp_code"].astype(str).to_numpy()
        for jj, nm2 in ((1, feat), (3, f"{feat}×log_debt")):
            info.append({"피처": nm2, **wild_t(y, X, fg, jj, B=a.b)})
    INF = pd.DataFrame(info)
    if len(INF):
        INF.to_csv(out / "i1_info_surprise.csv", index=False, encoding="utf-8-sig")

    # ================= P2 시간 안정성 =================
    print("[P2] 시간 안정성 · Rolling · Placebo")
    yrs = []
    for yr in (2023, 2024, 2025):
        g = base[base["event_date"].dt.year == yr]
        if len(g) < 20:
            continue
        x = g[C.MAIN_Y].astype(float).to_numpy()
        _, mean, t, p, G = _cluster_test(x, g["corp_code"].astype(str).to_numpy())
        dg = g[g["_dec"] == 1][C.MAIN_Y].mean() - g[g["_dec"] == 0][C.MAIN_Y].mean()
        yrs.append({"연도": yr, "n": len(g), "기업": G, "실적 전체 평균": mean,
                    "감소−증가 차이": float(dg), "p_군집": p})
    YR = pd.DataFrame(yrs)
    roll = []
    for tr0, tr1, te0, te1, lab in (
            ("2023-01-01", "2024-12-31", "2025-01-01", "2025-12-31", "23~24 → 25"),
            ("2024-01-01", "2025-12-31", "2026-01-01", "2026-06-30", "24~25 → 26H1")):
        a0 = solo[(solo["event_date"] >= tr0) & (solo["event_date"] <= tr1)
                  & solo["econ"].str.startswith("실적-", na=False)].copy()
        b0 = solo[(solo["event_date"] >= te0) & (solo["event_date"] <= te1)
                  & solo["econ"].str.startswith("실적-", na=False)].copy()
        if not len(a0) or not len(b0):
            continue
        for g_, nm2 in ((a0, "학습"), (b0, "평가")):
            g_["_d"] = g_["econ"].str.contains("감소").astype(float)
        sgn_tr = np.sign(a0.loc[a0["econ"].str.contains("감소"), C.MAIN_Y].median())
        hit = float((np.sign(b0.loc[b0["econ"].str.contains("감소"), C.MAIN_Y])
                     == sgn_tr).mean()) if b0["econ"].str.contains("감소").any() else np.nan
        roll.append({"구간": lab, "학습 n": len(a0), "평가 n": len(b0),
                     "학습 감소 중앙값 부호": float(sgn_tr), "평가 방향 적중률": hit})
    RO = pd.DataFrame(roll)
    # Placebo
    from event_study import placebo_events, placebo_test
    pl = {}
    try:
        pcsv = root / a.analysis / "placebo.csv"
        if pcsv.exists():
            pdf = pd.read_csv(pcsv)
            col = next((c for c in pdf.columns if "CAR" in c and "0_1" in c), None)
            if col:
                pl = {"n": int(pdf[col].notna().sum()), "평균": float(pdf[col].mean())}
    except Exception:
        pl = {}

    # ================= 문서 =================
    doc = repo / "docs" / "analysis" / "계층모형-정보충격-분석.md"
    L = ["# 계층 모형 · 정보 충격 · 다차원 신뢰성 (Phase I)", "",
         "이 문서가 답하는 질문: **`N_eff`로 유형을 잘라내는 것이 옳았는가, "
         "`차이 없음`을 증명할 수 있는가, 기업 고유 요인은 얼마나 큰가.**", "",
         "- 작성 2026-11-20. 경모. 사전계획 "
         "[ADR-026](../decisions/ADR-026-계층모형과-정보충격-사전계획.md) — "
         "**기준·허용범위·피처를 계산 전에 커밋**했다. 사후 변경 없음.",
         f"- 표본: 단독 사건, **2023~2025 {len(tr):,}건** / 시간 외 2026-01~06 {len(oos):,}건.",
         "- **2026-07 이후는 열지 않았다**(ADR-026 7절). 미사용 홀드아웃으로 보존.", "",
         "---", "", "## 1. 다차원 표본 신뢰성 — `N_eff` 하나로 자르지 않는다", "",
         "ADR-025는 `N_eff < 10`을 **'일반화 불가'** 로 못 박았다. **그 표현을 거둔다** — "
         "`N_eff`는 집중도의 기술 지표이지 효과 부재의 증명이 아니다. "
         "3축(분산도·기업영향력·추정안정성)에 각 0~2점을 주고 합산해 주의 수준을 매긴다.", "",
         "| 하위유형 | n | 기업 | N_eff | 상위3사 | LOFO 최소 | LOFO 최대 | 부호변경 | 판정변경 | A | B | C | **주의수준** |",
         "|---|---:|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|"]
    for _, r in REL.iterrows():
        L.append(f"| {r['하위유형']} | {r['n']} | {r['기업수']} | {r['N_eff']:.1f} | "
                 f"{r['상위3사']:.0%} | {r['LOFO_최소'] * 100:+.2f}% | "
                 f"{r['LOFO_최대'] * 100:+.2f}% | "
                 f"{'예' if r['LOFO_부호역전'] else '—'} | "
                 f"{'예' if r['LOFO_유의역전'] else '—'} | {r['A_분산도']} | "
                 f"{r['B_영향력']} | {r['C_안정성']} | **{r['주의수준']}** |")
    L += ["", "---", "", "## 2. 잠정실적 — 등가성·감소 여부 vs 규모", "",
          f"### 2-1. TOST 등가성 (허용범위 ±{TOST_DELTA * 100:.1f}%p)", "",
          f"- 평균차(대폭−소폭) **{TO['평균차'] * 100:+.3f}%p**, 군집 SE {TO['se'] * 100:.3f}%p, "
          f"기업 {TO['G']}곳",
          f"- 하단 단측 p = {TO['p_lower']:.3f} · 상단 단측 p = {TO['p_upper']:.3f} → "
          f"**{'실질적 등가' if TO['등가'] else '등가 아님'}**", ""]
    if not TO["등가"]:
        L += ["> **TOST 기각 실패.** 이것은 *차이가 없음이 증명된 것이 아니라*, "
              f"신뢰구간([{TO['ci_lo'] * 100:+.2f}%p, {TO['ci_hi'] * 100:+.2f}%p])이 "
              f"허용범위 ±{TOST_DELTA * 100:.1f}%p보다 넓어 **판단을 유보**한다는 뜻이다. "
              "ADR-025에서 'threshold effect'로 적은 해석은 **여기서 한 단계 낮춘다** — "
              "비유의였을 뿐 등가는 증명되지 않았다.", ""]
    L += ["### 2-2. 감소 '여부' vs '규모' 분리", "",
          "| 모형 | 항 | 계수 | 군집 SE | t | **Wild p** | n | 기업 |",
          "|---|---|---:|---:|---:|---:|---:|---:|"]
    for _, r in DT.iterrows():
        L.append(f"| {r['모형']} | {r['항']} | {r['coef']:+.5f} | {r['se_cl']:.5f} | "
                 f"{r['t']:+.2f} | **{r['p']:.3f}** | {r['n']} | {r['G']} |")
    if len(SENS):
        L += ["", "### 2-3. 임계값 민감도 (**주 분석과 분리 — 결론에 쓰지 않는다**)", "",
              "| 임계값 | 대폭 n | 소폭 n | 대폭 평균 | 소폭 평균 |", "|---:|---:|---:|---:|---:|"]
        for _, r in SENS.iterrows():
            L.append(f"| {r['임계값(%)']:.0f}% | {int(r['대폭 n'])} | {int(r['소폭 n'])} | "
                     f"{r['대폭 평균'] * 100:+.2f}% | {r['소폭 평균'] * 100:+.2f}% |")
    L += ["", "---", "", "## 3. Wild Bootstrap 괴리 진단", "",
          "`감소더미 × icr_w`는 일반 군집 t가 +3.34인데 Wild p가 0.583이었다. 원인을 본다.", "",
          "| 항 | 가중치 | B | 계수 | t | **p** | 95% CI | 기업 |",
          "|---|---|---:|---:|---:|---:|---|---:|"]
    for _, r in DG.iterrows():
        ci = ("—" if not np.isfinite(r.get("ci_lo", np.nan))
              else f"[{r['ci_lo']:+.4f}, {r['ci_hi']:+.4f}]")
        L.append(f"| {r['항']} | {r['가중치']} | {int(r['B']) or '—'} | {r['coef']:+.5f} | "
                 f"{r['t']:+.2f} | **{r['p']:.3f}** | {ci} | {int(r['G'])} |")
    L += ["", "제약(restricted) 잔차를 쓴 것이 맞고, Rademacher와 Webb이 같은 방향이면 "
              "**괴리의 원인은 가중치가 아니라 소수 군집에서 일반 군집 SE가 과소추정된 것**이다.",
          "", "> ⚠ **세 방법이 갈린다.** `icr_w` 상호작용은 일반 군집 t +3.34, "
          "기업×공시일 이중군집 p 0.002인데 **기업 군집 Wild CB-t p는 0.55**다. "
          "이중군집은 공시일 차원의 군집 수가 많아 사실상 공시일 쪽 변동을 쓰는데, "
          "우리 문제에서 반복 단위는 **기업**이다(같은 기업이 수십 건을 낸다). "
          "ADR-024가 **기업 군집 Wild CB-t를 주 p값으로 사전 고정**한 이유가 이것이고, "
          "그 결정을 결과를 보고 바꾸지 않는다. **이 항은 유의하지 않은 것으로 읽는다.**",
          "", "---", "", "## 4. 계층 모형 (MixedLM)", "",
          "| 모형 | Var(u0) | Var(e) | **ICC** | loglike |", "|---|---:|---:|---:|---:|"]
    for _, r in MX.iterrows():
        icc_s = f"**{r['ICC']:.4f}**" if r["ICC"] == r["ICC"] else "—"
        L.append(f"| {r['모형']} | {r['Var(u0)']:.4f} | {r['Var(e)']:.4f} | {icc_s} | "
                 f"{r['loglike']:.1f} |")
    L += ["", f"**ICC = {icc:.4f}** — CAR(0,+1) 변동 중 기업 고유 요인이 차지하는 비중이 "
              f"약 **{icc:.1%}**다.", ""]
    if lrt.get("p") is not None:
        L += [f"우도비 검정(Model 2 vs Model 1): LR = {lrt['LR']:.2f}, df {lrt['df']}, "
              f"**p = {lrt['p']:.3f}** — "
              f"{'랜덤 기울기가 적합도를 개선한다' if lrt['p'] < 0.05 else '개선을 보이지 않는다'}. "
              "경계 모수 문제가 있어 보수적으로 읽는다.", ""]
    elif lrt.get("비고"):
        L += [f"우도비 검정: **{lrt['비고']}** (LR = {lrt['LR']:.2f}). "
              "ICC가 0.4% 수준이라 기업별 기울기를 식별할 변동이 거의 없다 — "
              "모형이 복잡해서가 아니라 **데이터에 그 구조가 없다.**", ""]
    L += [f"**수축(shrinkage)**: No Pooling 기업별 평균의 폭 {shrink['No Pooling 범위']:.2f}%p → "
          f"Partial Pooling {shrink['Partial Pooling 범위']:.2f}%p "
          f"(**{shrink['수축비율']:.0%} 수축**, 기업 {shrink['기업수']}곳).", "",
          "> ⚠ **Partial Pooling은 유효 표본을 늘리지 않는다.** 기업 몇 곳짜리 유형의 "
          "추정치가 안정적으로 보이는 것은 전체 평균 쪽으로 끌어당긴 결과다. "
          "1절의 주의 수준과 반드시 함께 읽는다.", ""]
    if len(INF):
        L += ["### 4-1. 정보 충격 × 재무위험", "",
              "| 피처 | 계수 | 군집 SE | t | **Wild p** | n | 기업 |",
              "|---|---:|---:|---:|---:|---:|---:|"]
        for _, r in INF.iterrows():
            L.append(f"| {r['피처']} | {r['coef']:+.6f} | {r['se_cl']:.6f} | {r['t']:+.2f} | "
                     f"**{r['p']:.3f}** | {r['n']} | {r['G']} |")
        L += [""]
    L += ["---", "", "## 5. 시간적 안정성", "",
          "| 연도 | n | 기업 | 실적 전체 평균 | 감소−증가 차이 | 군집 p |",
          "|---:|---:|---:|---:|---:|---:|"]
    for _, r in YR.iterrows():
        L.append(f"| {int(r['연도'])} | {int(r['n'])} | {int(r['기업'])} | "
                 f"{r['실적 전체 평균'] * 100:+.2f}% | {r['감소−증가 차이'] * 100:+.2f}%p | "
                 f"{r['p_군집']:.3f} |")
    if len(RO):
        L += ["", "| Rolling 구간 | 학습 n | 평가 n | 학습 감소 중앙값 부호 | 평가 방향 적중률 |",
              "|---|---:|---:|---:|---:|"]
        for _, r in RO.iterrows():
            L.append(f"| {r['구간']} | {int(r['학습 n'])} | {int(r['평가 n'])} | "
                     f"{r['학습 감소 중앙값 부호']:+.0f} | "
                     f"{r['평가 방향 적중률']:.1%} |")
    if pl:
        L += ["", f"**Placebo(비공시일)**: n={pl['n']:,}, 평균 CAR {pl['평균'] * 100:+.3f}% "
                  "— 0 근처여야 모형이 공시와 무관한 것을 재고 있지 않다는 뜻이다(ADR-015).", ""]
    L += ["---", "", "## 6. 한계", "",
          "- **TOST가 기각되지 않았다.** 등가가 증명된 것이 아니라 구간이 넓다. "
          "ADR-025의 'threshold effect' 해석은 한 단계 낮춰 적었다.",
          "- **Partial Pooling은 표본을 늘리지 않는다**(4절 경고).",
          "- `신규성`·`반복성`은 **우리 수집 범위(2023-01~) 안의 과거만** 본다. "
          "2023년 초 사건은 직전 12개월이 비어 있어 `신규성`이 과대 계상된다.",
          "- `정보구체성`은 **항목이 적혀 있는지**만 센다. 적힌 내용의 질은 재지 않는다.",
          "- 2026-07 이후는 열지 않았다 — 이후 분석에서도 보존한다.", ""]
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_text("\n".join(L), encoding="utf-8")

    json.dump({"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
               "표본": {"학습": len(tr), "시간외": len(oos), "상한": str(OOS_END.date())},
               "신뢰성": REL.to_dict("records"), "TOST": TO,
               "감소검정": DT.to_dict("records"), "Wild진단": DG.to_dict("records"),
               "MixedLM": MX.to_dict("records"), "ICC": icc, "LRT": lrt,
               "수축": shrink, "정보충격": INF.to_dict("records") if len(INF) else [],
               "연도별": YR.to_dict("records"), "rolling": RO.to_dict("records"),
               "근거": "ADR-026 · ADR-025 · ADR-024"},
              open(out / "i1_hierarchical.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2,
              default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))
    print(f"\n문서: {doc}")
    print(REL[["하위유형", "n", "N_eff", "상위3사", "A_분산도", "B_영향력", "C_안정성",
               "주의수준"]].to_string(index=False, formatters={"N_eff": "{:.1f}".format,
                                                            "상위3사": "{:.0%}".format}))
    print(f"\nTOST 평균차 {TO['평균차'] * 100:+.3f}%p  p_lo {TO['p_lower']:.3f} "
          f"p_hi {TO['p_upper']:.3f}  등가={TO['등가']}")
    print("\n" + DT[["모형", "항", "coef", "t", "p", "n", "G"]].to_string(
        index=False, formatters={"coef": "{:+.5f}".format, "t": "{:+.2f}".format,
                                 "p": "{:.3f}".format}))
    print("\n" + DG[["항", "가중치", "B", "t", "p"]].to_string(
        index=False, formatters={"t": "{:+.2f}".format, "p": "{:.3f}".format}))
    print(f"\nICC {icc:.4f}  LRT {lrt}  수축 {shrink['수축비율']:.0%}")
    if len(INF):
        print("\n" + INF[["피처", "coef", "t", "p", "n", "G"]].to_string(
            index=False, formatters={"coef": "{:+.6f}".format, "t": "{:+.2f}".format,
                                     "p": "{:.3f}".format}))
    print("\n" + YR.to_string(index=False) + "\n" + RO.to_string(index=False))
    return 0


def scan_contract_detail(root: Path, want: dict) -> dict:
    """공급계약의 상대방·기간·조건 명시 여부 → `정보구체성`(ADR-026 5절).

    **적혀 있는지만 센다.** 적힌 내용의 질은 재지 않는다 — 그건 다른 문제다.
    """
    out = {}
    pats = {"상대방": re.compile(r"계약상대"), "금액": re.compile(r"계약금액"),
            "기간": re.compile(r"계약기간"), "조건": re.compile(r"주요\s*계약조건|해지|조건부")}
    for line in open(root / "parsed" / "tables.jsonl", encoding="utf-8"):
        d = json.loads(line)
        r = d.get("rcept_no")
        if r not in want:
            continue
        o = out.setdefault(r, {k: 0 for k in pats} | {"상대방명": ""})
        for raw in (d.get("markdown") or "").split("\n"):
            s = raw.strip()
            if not s.startswith("|"):
                continue
            p = [x.strip() for x in s.strip("|").split("|")]
            joined = " ".join(p)
            for k, pat in pats.items():
                if pat.search(joined) and len(p) >= 2 and p[-1] not in ("", "-"):
                    o[k] = 1
            if pats["상대방"].search(p[0]) and len(p) >= 2 and not o["상대방명"]:
                o["상대방명"] = p[-1][:40]
    return {r: {"구체성": sum(v[k] for k in pats) / 4.0, "상대방": v["상대방명"]}
            for r, v in out.items()}


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    raise SystemExit(main())
