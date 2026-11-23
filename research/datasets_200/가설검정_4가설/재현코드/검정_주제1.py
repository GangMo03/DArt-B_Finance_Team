"""
주제 1 가설검정 — 공시가 주가에 얼마나 영향을 주는가 (겹침 없는 사건)

이 스크립트가 답하는 질문
  - 공시일에 주가·거래량이 평소보다 크게 움직이나(H1, H1-b)?
  - 방향은 공시 내용대로인가(H2)? 종류마다 다른가(H3)? 영향 없을 공시는 작게 움직이나(H3-b)?
  - 악재가 호재보다 큰가(H4)? 같은 종류 안에서도 반응이 흩어지나(H5)?

가설·판정 기준은 실행 전에 00_사전고정_가설과_판정기준.md 에 고정했다. 이 코드는 그 문서를 그대로 구현한다.

실행: python 검정_주제1.py   (입력 경로는 아래 상수. 결과는 같은 폴더의 결과/ 에)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

HERE = Path(__file__).resolve().parent
DESK = HERE.parent
PANEL = DESK / "KOSPI비금융_시총상위200_20261030"
SEP = DESK / "공시유형_주가반응분리"
TYPES = SEP / "공시겹침분리_200기업_최종" / "유형분류"
OUT = HERE / "결과"
OUT.mkdir(exist_ok=True)

START, END = "2023-01-01", "2026-08-31"
EST = (-250, -30)
MIN_EST = 120
STRICT_CTL = {"CTL_PERIODIC", "CTL_SUB", "CTL_OMNI", "CTL_HALT", "CTL_UNMATCHED"}
MIN_N = 30
RNG = np.random.default_rng(20261122)
SIGN = {"+": 1, "−": -1, "-": -1}

LOG = []


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.append(s)


# ---------------------------------------------------------------------------
# 1. 데이터
# ---------------------------------------------------------------------------
def load(index_path: Path | None = None):
    px = pd.read_csv(PANEL / "prices_krx_200.csv", dtype={"stock_code": str})
    px["date"] = pd.to_datetime(px["date"])
    if index_path is None:
        index_path = SEP / "공시겹침분리_200기업_최종" / "market" / "indices.csv"
    ix = pd.read_csv(index_path)
    ix = ix[ix["index_code"] == "KOSPI"].assign(date=lambda d: pd.to_datetime(d["date"])).set_index("date")["close"].sort_index()
    uni = pd.read_csv(PANEL / "universe_200.csv", dtype=str)
    uni["rank_200"] = uni["no"].astype(int)

    days = pd.DatetimeIndex(sorted(px["date"].unique()))
    close = px.pivot(index="date", columns="stock_code", values="close").reindex(days)
    vol = px.pivot(index="date", columns="stock_code", values="volume").reindex(days)
    r = close.pct_change(fill_method=None)
    r[vol.eq(0)] = np.nan                           # 거래정지일 → 결측(ADR-012)
    rm = ix.reindex(days).pct_change(fill_method=None)
    ar = r.sub(rm, axis=0)
    lv = np.log1p(vol.where(vol > 0))              # 거래정지일 거래량도 결측
    codes = list(close.columns)

    cls = pd.read_csv(SEP / "공시별_유형분류_200기업.csv", dtype=str)
    cls["date"] = pd.to_datetime(cls["date"])
    mo = pd.read_csv(PANEL / "market_of_200.csv", dtype=str)
    cls["stock_code"] = cls["corp_code"].map(dict(zip(mo["corp_code"], mo["stock_code"])))
    # [최종200 수정] 유니버스에서 빠진 기업(교체 5개)의 공시는 주가가 없다 → 빼고 건수를 알린다.
    #   겹침은 같은 기업 안에서만 판정하므로 남은 200개 기업의 결과에는 영향이 없다(분리 파이프라인과 같은 처리).
    _miss = cls["stock_code"].isna()
    if _miss.any():
        print(f"[주의] 유니버스 밖 기업 공시 {int(_miss.sum()):,}건(기업 {cls.loc[_miss, 'corp_code'].nunique()}곳) 제외", flush=True)
    cls = cls[~_miss].copy()
    pos = np.searchsorted(days.values, cls["date"].values)      # 공시일 → 그날 또는 다음 거래일
    cls["t"] = np.where(pos < len(days), pos, -1)
    cls = cls[cls["t"] >= 0]

    tt = pd.read_csv(TYPES / "공시유형표_v3_200.csv", dtype=str).fillna("")
    role = dict(zip(tt["셀코드"], tt["역할"]))
    sg = pd.read_csv(TYPES / "예상부호표.csv", dtype=str)
    exp_sign = dict(zip(sg["셀코드"], sg["예상부호"]))
    name = dict(zip(tt["셀코드"], tt["유형명"] + " · " + tt["셀설명"].str[:24]))
    return dict(days=days, ar=ar, r=r, rm=rm, lv=lv, codes=codes, cls=cls, role=role,
                exp_sign=exp_sign, name=name, uni=uni)


# ---------------------------------------------------------------------------
# 2. 사건 만들기 + 겹침 판정 + 사건별 측정치
# ---------------------------------------------------------------------------
def build_events(D):
    cls, days, role = D["cls"], D["days"], D["role"]
    is_analysis = cls["cell"].map(lambda c: role.get(c, "") == "분석" or c.endswith("_?"))
    block_main = is_analysis | cls["cell"].isin(STRICT_CTL)
    ev = (cls[is_analysis & ~cls["cell"].str.endswith("_?")]
          .groupby(["stock_code", "t", "cell"], as_index=False).agg(rcept_nos=("rcept_no", ";".join)))
    ev["event_date"] = days[ev["t"].values]

    # 기업별 공시 위치 (겹침 판정용)
    by_main = {s: g[["t", "cell"]].to_numpy() for s, g in cls[block_main].groupby("stock_code")}
    by_any = {s: g[["t", "cell"]].to_numpy() for s, g in cls.groupby("stock_code")}
    any_t = {s: np.unique(g["t"].to_numpy()) for s, g in cls.groupby("stock_code")}

    def clean(row, src, k):
        a = src.get(row.stock_code)
        if a is None:
            return True
        t = a[:, 0].astype(int); c = a[:, 1]
        near = np.abs(t - row.t) <= k
        self_ = (t == row.t) & (c == row.cell)
        return not (near & ~self_).any()

    ev["clean"] = [clean(r, by_main, 1) for r in ev.itertuples()]
    ev["clean_any"] = [clean(r, by_any, 1) for r in ev.itertuples()]
    ev["clean_w2"] = [clean(r, by_main, 2) for r in ev.itertuples()]

    AR = D["ar"].to_numpy(); R = D["r"].to_numpy(); RM = D["rm"].to_numpy(); LV = D["lv"].to_numpy()
    col = {c: i for i, c in enumerate(D["codes"])}
    n = len(days)
    out = {k: np.full(len(ev), np.nan) for k in
           ("CAR", "sigma", "SCAR", "V", "Vplac", "SCAR2plac", "SAV", "CAR_mm", "SCAR_mm", "V_mm", "Vplac_mm", "n_plac")}
    for i, r in enumerate(ev.itertuples()):
        j = col.get(r.stock_code)
        t0 = int(r.t)
        if j is None or t0 + 1 >= n or t0 + EST[0] < 0:
            continue
        a = AR[:, j]
        car = a[t0] + a[t0 + 1]
        lo, hi = t0 + EST[0], t0 + EST[1]
        est = a[lo:hi + 1]
        ok = ~np.isnan(est)
        if np.isnan(car) or ok.sum() < MIN_EST:
            continue
        sd = est[ok].std(ddof=1)
        out["CAR"][i], out["sigma"][i] = car, sd
        out["SCAR"][i] = car / (sd * np.sqrt(2))
        out["V"][i] = out["SCAR"][i] ** 2
        # 위약 날: 추정 기간 안, [τ-1, τ+2] 에 어떤 공시도 없는 τ, τ·τ+1 둘 다 유효
        ft = any_t.get(r.stock_code, np.array([], int))
        taus = np.arange(lo, hi)                     # τ+1 ≤ hi
        busy = np.zeros(n + 3, bool)
        for d in (-1, 0, 1, 2):
            idx = ft - d
            idx = idx[(idx >= 0) & (idx < n)]
            busy[idx] = True
        taus = taus[~busy[taus]]
        two = a[taus] + a[taus + 1]
        two = two[~np.isnan(two)]
        if len(two) >= 30:
            sc = two / (sd * np.sqrt(2))
            out["Vplac"][i] = np.mean(sc ** 2)
            out["n_plac"][i] = len(two)
        # 거래량
        lv = LV[:, j]; e = lv[lo:hi + 1]; e = e[~np.isnan(e)]
        if len(e) >= MIN_EST and e.std(ddof=1) > 0:
            out["SAV"][i] = np.nanmean((lv[t0:t0 + 2] - e.mean()) / e.std(ddof=1))
        # 시장모형(강건성)
        rr, mm = R[lo:hi + 1, j], RM[lo:hi + 1]
        ok2 = ~np.isnan(rr) & ~np.isnan(mm)
        if ok2.sum() >= MIN_EST:
            X = np.column_stack([np.ones(ok2.sum()), mm[ok2]])
            b = np.linalg.lstsq(X, rr[ok2], rcond=None)[0]
            res = rr[ok2] - X @ b
            sdm = res.std(ddof=2)
            arm = R[t0:t0 + 2, j] - (b[0] + b[1] * RM[t0:t0 + 2])
            if not np.isnan(arm).any():
                out["CAR_mm"][i] = arm.sum()
                out["SCAR_mm"][i] = arm.sum() / (sdm * np.sqrt(2))
                out["V_mm"][i] = out["SCAR_mm"][i] ** 2
                ar_m = R[:, j] - (b[0] + b[1] * RM)
                two_m = ar_m[taus] + ar_m[taus + 1]
                two_m = two_m[~np.isnan(two_m)]
                if len(two_m) >= 30:
                    out["Vplac_mm"][i] = np.mean((two_m / (sdm * np.sqrt(2))) ** 2)
    for k, v in out.items():
        ev[k] = v
    ev["exp"] = ev["cell"].map(D["exp_sign"]).fillna("")
    ev["sgn"] = ev["exp"].map(SIGN)
    rank = dict(zip(D["uni"]["stock_code"], D["uni"]["rank_200"]))
    ev["rank_200"] = ev["stock_code"].map(rank)
    ev["name"] = ev["cell"].map(D["name"])
    return ev


# ---------------------------------------------------------------------------
# 3. 검정 도구
# ---------------------------------------------------------------------------
def cl_mean(y, g, g2=None):
    """평균과 군집 강건 표준오차(공시일 군집; g2 주면 이중 군집). 반환: mean, se, t, p_two"""
    y = np.asarray(y, float); ok = ~np.isnan(y)
    y = y[ok]; g = np.asarray(g)[ok]
    X = np.ones((len(y), 1))
    if g2 is not None:
        g2 = np.asarray(g2)[ok]
        grp = np.column_stack([pd.factorize(g)[0], pd.factorize(g2)[0]])
    else:
        grp = pd.factorize(g)[0]
    m = sm.OLS(y, X).fit(cov_type="cluster", cov_kwds={"groups": grp})
    return float(m.params[0]), float(m.bse[0]), float(m.tvalues[0]), float(m.pvalues[0]), len(y), len(np.unique(g))


def one_sided(t, p2):
    return p2 / 2 if t > 0 else 1 - p2 / 2


def date_wilcoxon(y, dates, alt="greater"):
    s = pd.Series(np.asarray(y, float), index=pd.Index(dates)).dropna()
    m = s.groupby(level=0).mean()
    if len(m) < 10:
        return np.nan, len(m)
    return float(stats.wilcoxon(m, alternative=alt).pvalue), len(m)


def cl_diff(y, grp_dummy, g, g2=None):
    """y = a + b·dummy, b의 군집 t. 반환: b, se, t, p_two"""
    y = np.asarray(y, float); d = np.asarray(grp_dummy, float)
    ok = ~np.isnan(y) & ~np.isnan(d)
    X = sm.add_constant(d[ok])
    gg = pd.factorize(np.asarray(g)[ok])[0]
    if g2 is not None:
        gg = np.column_stack([gg, pd.factorize(np.asarray(g2)[ok])[0]])
    m = sm.OLS(y[ok], X).fit(cov_type="cluster", cov_kwds={"groups": gg})
    return float(m.params[1]), float(m.bse[1]), float(m.tvalues[1]), float(m.pvalues[1])


def winsor(x, p=0.01):
    x = np.asarray(x, float)
    lo, hi = np.nanquantile(x, [p, 1 - p])
    return np.clip(x, lo, hi)


# ---------------------------------------------------------------------------
# 4. 가설 검정 (사건 집합 하나에 대해)
# ---------------------------------------------------------------------------
def run(E, tag, two_way=False, model="mkt", wins=False, detail=False):
    car, scar, V, Vp = ("CAR", "SCAR", "V", "Vplac") if model == "mkt" else ("CAR_mm", "SCAR_mm", "V_mm", "Vplac_mm")
    E = E.dropna(subset=[car, scar, V]).copy()
    if wins:
        for c in (car, scar):
            E[c] = winsor(E[c])
        E[V] = E[scar] ** 2
    g = E["event_date"].values
    g2 = E["stock_code"].values if two_way else None
    R = {"표본": tag, "사건": len(E), "기업": E["stock_code"].nunique(), "공시일(군집)": E["event_date"].nunique()}

    # H1
    D_ = (E[V] - E[Vp]).values
    m, se, t, p2, n, _ = cl_mean(D_, g, g2)
    R.update({"H1_V평균": float(np.nanmean(E[V])), "H1_위약V평균": float(np.nanmean(E[Vp])), "H1_D": m, "H1_se": se, "H1_t": t,
              "H1_p": one_sided(t, p2), "H1_wilcox_p": date_wilcoxon(D_, g)[0], "H1_n": n})
    # H1-b
    if "SAV" in E:
        m, se, t, p2, n, _ = cl_mean(E["SAV"].values, g, g2)
        R.update({"H1b_SAV": m, "H1b_t": t, "H1b_p": one_sided(t, p2), "H1b_wilcox_p": date_wilcoxon(E["SAV"].values, g)[0], "H1b_n": n})
    # H2
    Dd = E[E["sgn"].notna()]
    S = (Dd["sgn"] * Dd[scar]).values
    m, se, t, p2, n, _ = cl_mean(S, Dd["event_date"].values, Dd["stock_code"].values if two_way else None)
    dm = pd.Series(S, index=Dd["event_date"].values).groupby(level=0).mean()
    R.update({"H2_S": m, "H2_t": t, "H2_p": one_sided(t, p2), "H2_wilcox_p": date_wilcoxon(S, Dd["event_date"].values)[0],
              "H2_부호일치_날짜비율": float((dm > 0).mean()),
              "H2_binom_p": float(stats.binomtest(int((dm > 0).sum()), int((dm != 0).sum()), 0.5, alternative="greater").pvalue),
              "H2_n": n, "H2_부호일치_사건비율": float(((Dd["sgn"] * Dd[car]) > 0).mean())})
    # H3
    cnt = E["cell"].value_counts()
    keep = cnt[cnt >= MIN_N].index
    H = E[E["cell"].isin(keep)]
    dmy = pd.get_dummies(H["cell"]).astype(float)
    mod = sm.OLS(H[car].values, dmy.values).fit(cov_type="cluster", cov_kwds={"groups": pd.factorize(H["event_date"].values)[0]})
    k = dmy.shape[1]
    Rm = np.zeros((k - 1, k))
    for i in range(k - 1):
        Rm[i, i], Rm[i, i + 1] = 1, -1
    w = mod.wald_test(Rm, use_f=False, scalar=True)
    kw = stats.kruskal(*[H.loc[H["cell"] == c, car].values for c in keep])
    ss_t = ((H[car] - H[car].mean()) ** 2).sum()
    ss_b = H.groupby("cell")[car].apply(lambda x: len(x) * (x.mean() - H[car].mean()) ** 2).sum()
    R.update({"H3_유형수": int(k), "H3_사건": len(H), "H3_wald_chi2": float(w.statistic), "H3_df": int(k - 1), "H3_p": float(w.pvalue),
              "H3_kw_p": float(kw.pvalue), "H3_eta2": float(ss_b / ss_t)})
    # H3-b
    G = E[E["exp"].isin(["+", "−", "-", "0"])]
    Dg = (G[V] - G[Vp]).values
    b, se, t, p2 = cl_diff(Dg, G["exp"].ne("0").astype(float).values, G["event_date"].values, G["stock_code"].values if two_way else None)
    dir_m = pd.Series(Dg[G["exp"].ne("0").values], index=G["event_date"].values[G["exp"].ne("0").values]).dropna().groupby(level=0).mean()
    zer_m = pd.Series(Dg[G["exp"].eq("0").values], index=G["event_date"].values[G["exp"].eq("0").values]).dropna().groupby(level=0).mean()
    R.update({"H3b_D_방향": float(np.nanmean(Dg[G["exp"].ne("0").values])), "H3b_D_영향없음": float(np.nanmean(Dg[G["exp"].eq("0").values])),
              "H3b_차이": b, "H3b_t": t, "H3b_p": one_sided(t, p2),
              "H3b_mw_p": float(stats.mannwhitneyu(dir_m, zer_m, alternative="greater").pvalue),
              "H3b_n_방향": int(G["exp"].ne("0").sum()), "H3b_n_영향없음": int(G["exp"].eq("0").sum())})
    # H4
    P = E[E["cell"].isin(["EARN_DN", "EARN_UP"])]
    M = (P["sgn"] * P[car]).values
    dn = P["cell"].eq("EARN_DN").astype(float).values
    b, se, t, p2 = cl_diff(M, dn, P["event_date"].values, P["stock_code"].values if two_way else None)
    mdn = pd.Series(M[dn == 1], index=P["event_date"].values[dn == 1]).groupby(level=0).mean()
    mup = pd.Series(M[dn == 0], index=P["event_date"].values[dn == 0]).groupby(level=0).mean()
    R.update({"H4_M_하락": float(np.mean(M[dn == 1])), "H4_M_증가": float(np.mean(M[dn == 0])), "H4_차이": b, "H4_t": t, "H4_p": one_sided(t, p2),
              "H4_mw_p": float(stats.mannwhitneyu(mdn, mup, alternative="greater").pvalue),
              "H4_n_하락": int((dn == 1).sum()), "H4_n_증가": int((dn == 0).sum())})
    Q = E[E["sgn"].notna()]
    Mq = (Q["sgn"] * Q[scar]).values
    b, se, t, p2 = cl_diff(Mq, Q["sgn"].eq(-1).astype(float).values, Q["event_date"].values, Q["stock_code"].values if two_way else None)
    R.update({"H4보조_SCAR_악재": float(np.mean(Mq[Q["sgn"].eq(-1).values])), "H4보조_SCAR_호재": float(np.mean(Mq[Q["sgn"].eq(1).values])),
              "H4보조_차이": b, "H4보조_p": one_sided(t, p2)})
    # H5
    Hh = H.copy()
    Hh["E"] = Hh[scar] - Hh.groupby("cell")[scar].transform("mean")
    Qv = (Hh["E"] ** 2 - Hh[Vp]).values
    m, se, t, p2, n, _ = cl_mean(Qv, Hh["event_date"].values, Hh["stock_code"].values if two_way else None)
    R.update({"H5_잔차제곱": float(np.mean(Hh["E"] ** 2)), "H5_위약V": float(np.nanmean(Hh[Vp])), "H5_차이": m, "H5_t": t, "H5_p": one_sided(t, p2),
              "H5_wilcox_p": date_wilcoxon(Qv, Hh["event_date"].values)[0], "H5_n": n})
    if detail:
        # η² 부트스트랩(공시일 묶음 재표집)
        dates = Hh["event_date"].unique()
        grp = {d: x for d, x in Hh.groupby("event_date")}
        etas = []
        for _ in range(1000):
            s = pd.concat([grp[d] for d in RNG.choice(dates, len(dates))])
            st = ((s[car] - s[car].mean()) ** 2).sum()
            sb = s.groupby("cell")[car].apply(lambda x: len(x) * (x.mean() - s[car].mean()) ** 2).sum()
            etas.append(sb / st)
        R["H3_eta2_CI"] = [float(np.quantile(etas, .025)), float(np.quantile(etas, .975))]
    return R, E, H


def per_type(E, H):
    rows = []
    for c, x in H.groupby("cell"):
        m, se, t, p2, n, nd = cl_mean(x["CAR"].values, x["event_date"].values)
        rows.append({"셀코드": c, "유형": x["name"].iloc[0], "예상부호": x["exp"].iloc[0], "사건": n, "공시일": nd,
                     "평균CAR(%p)": m * 100, "SE(%p)": se * 100, "t": t, "p": p2,
                     "중앙값CAR(%p)": x["CAR"].median() * 100,
                     "P10(%p)": x["CAR"].quantile(.1) * 100, "P90(%p)": x["CAR"].quantile(.9) * 100,
                     "부호일치비율": float(((x["sgn"] * x["CAR"]) > 0).mean()) if x["sgn"].notna().all() else np.nan,
                     "초과움직임D": float(np.nanmean(x["V"] - x["Vplac"])),
                     "왜도": float(stats.skew(x["CAR"])), "첨도": float(stats.kurtosis(x["CAR"]))})
    T = pd.DataFrame(rows)
    p = T["p"].values
    o = np.argsort(p); q = np.empty_like(p); m = len(p)
    q[o] = np.minimum.accumulate((p[o] * m / np.arange(1, m + 1))[::-1])[::-1]
    T["q_BH"] = np.minimum(q, 1)
    T["방향일치"] = np.where(T["예상부호"].isin(["+", "−"]),
                         np.where(np.sign(T["평균CAR(%p)"]) == T["예상부호"].map(SIGN), "일치", "반대"), "—")
    return T.sort_values("사건", ascending=False)


def assumptions(E):
    x = E["CAR"].dropna()
    per_date = E.groupby("event_date").size()
    jb = stats.jarque_bera(x)
    return {"CAR_왜도": float(stats.skew(x)), "CAR_첨도(초과)": float(stats.kurtosis(x)), "CAR_JB_p": float(jb.pvalue),
            "SCAR_표준편차": float(E["SCAR"].std()), "SCAR_첨도(초과)": float(stats.kurtosis(E["SCAR"].dropna())),
            "공시일_수": int(len(per_date)), "공시일당_사건_중앙값": float(per_date.median()), "공시일당_사건_최대": int(per_date.max()),
            "같은날_다른사건있는_비율": float((E["event_date"].map(per_date) > 1).mean()),
            "위약날_수_중앙값": float(E["n_plac"].median()), "추정기간_σ_중앙값(%)": float(E["sigma"].median() * 100)}


def holm(ps):
    names = list(ps); p = np.array([ps[k] for k in names]); o = np.argsort(p); m = len(p)
    adj = np.empty(m); run_max = 0
    for r, i in enumerate(o):
        run_max = max(run_max, (m - r) * p[i]); adj[i] = min(run_max, 1)
    return dict(zip(names, adj))


# ---------------------------------------------------------------------------
def main():
    D = load()
    ev = build_events(D)
    ev.to_csv(OUT / "사건_전체.csv", index=False, encoding="utf-8-sig")
    inper = ev["event_date"].between(START, END)
    log(f"[사건] 전체 {len(ev):,} · 분석기간 {inper.sum():,} · 겹침없음(주) {(inper & ev['clean']).sum():,} "
        f"· 어떤공시도없음 {(inper & ev['clean_any']).sum():,} · ±2창 {(inper & ev['clean_w2']).sum():,}")
    base = ev[inper & ev["clean"]]

    main_r, E, H = run(base, "전체 200", detail=True)
    conf, _, _ = run(base[base["rank_200"] > 50], "확인용 51~200")
    expl, _, _ = run(base[base["rank_200"] <= 50], "참고 1~50")
    T = per_type(E, H)
    A = assumptions(E)

    keys = {"H1": "H1_p", "H1-b": "H1b_p", "H2": "H2_p", "H3": "H3_p", "H3-b": "H3b_p", "H4": "H4_p", "H5": "H5_p"}
    adj = holm({h: main_r[k] for h, k in keys.items()})
    main_r["Holm"] = adj

    variants = [
        ("2026 제외", ev[ev["event_date"].between(START, "2025-12-31") & ev["clean"]], {}),
        ("2022 포함", ev[ev["event_date"].between("2022-01-01", END) & ev["clean"]], {}),
        ("겹침=어떤 공시도 없음", ev[inper & ev["clean_any"]], {}),
        ("겹침창 ±2", ev[inper & ev["clean_w2"]], {}),
        ("1/99% 윈저화", base, {"wins": True}),
        ("시장모형", base, {"model": "mm"}),
        ("이중 군집(날짜·기업)", base, {"two_way": True}),
    ]
    rob = [main_r | {"Holm": None}]
    for name, sub, kw in variants:
        r, _, _ = run(sub, name, **kw)
        rob.append(r)
    rob = [conf, expl] + rob
    RB = pd.DataFrame(rob)

    T.to_csv(OUT / "유형별_결과.csv", index=False, encoding="utf-8-sig")
    RB.to_csv(OUT / "가설별_결과_표본·강건성.csv", index=False, encoding="utf-8-sig")
    json.dump({"주결과": main_r, "확인용": conf, "참고": expl, "가정점검": A}, open(OUT / "주결과.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, default=float)
    log(json.dumps({"주결과": main_r, "가정": A}, ensure_ascii=False, default=float, indent=0)[:4000])
    open(OUT / "실행로그.txt", "w", encoding="utf-8").write("\n".join(LOG))


if __name__ == "__main__":
    main()
