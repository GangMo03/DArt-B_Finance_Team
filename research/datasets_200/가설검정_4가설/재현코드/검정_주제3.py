"""
주제 3 가설검정 — 재무비율(재무위험)에 따라 공시 반응이 다른가 (겹침 없는 사건, 0~+1일)

이 스크립트가 답하는 질문
  - 재무위험이 높은 기업은 같은 종류의 공시에 더 크게 움직이나(H13)? 악재에 더 떨어지나(H14)? 호재는(H15)?
  - 재무위험의 역할이 악재·호재에서 다른가(H16)? 어떤 비율이 차이를 만드나(H17, 탐색)?

누수 방지: 재무비율은 max(자기 보고서 원본 공시일, 같은 보고서 95% 공시일) 다음 거래일부터 쓴다.
규칙: 00_사전고정_주제3.md. 사건 표는 주제 1(사건_전체.csv)·주제 2(사건별_시간경로.csv) 결과를 그대로 쓴다.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm

HERE = Path(__file__).resolve().parent
DESK = HERE.parent
OUT = HERE / "결과"
OUT.mkdir(exist_ok=True)
T1 = DESK / "가설검정_주제1_공시영향크기" / "결과" / "사건_전체.csv"
T2 = DESK / "가설검정_주제2_영향지속기간" / "결과" / "사건별_시간경로.csv"
RATIO = DESK / "195개기업_재무비율.xlsx"
LIST = DESK / "공시유형_주가반응분리" / "공시겹침분리_200기업_최종" / "입력" / "공시목록_200.csv"
PANEL = DESK / "KOSPI비금융_시총상위200_20261030"
START, END = "2023-01-01", "2026-08-31"
REPS = 2000
RNG = np.random.default_rng(20261124)
PCTL = ["영업이익률_위험백분위", "매출성장률_위험백분위", "부채/총자산_위험백분위", "유동비율_위험백분위",
        "영업현금흐름/총자산_위험백분위", "현금성자산/총자산_위험백분위"]
LOG = []


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.append(s)


# ---------------------------------------------------------------------------
# 1. 재무비율 + 사용 가능 시점
# ---------------------------------------------------------------------------
def ratios_with_availability(lag_days=0, days=None):
    r = pd.read_excel(RATIO, sheet_name="전체 연도 상세", header=5, dtype=str)
    r["corp_code"] = r["기업코드"].str.strip().str.zfill(8)
    r["year"] = r["분석연도"].astype(int)
    for c in ["재무위험상대점수"] + PCTL:
        r[c] = pd.to_numeric(r[c], errors="coerce")
    r.loc[r["점수상태"].ne("산출"), "재무위험상대점수"] = np.nan

    L = pd.read_csv(LIST, dtype=str)
    L["접수일"] = pd.to_datetime(L["접수일"])
    orig = L[~L["공시 제목"].str.startswith("[")]
    rows = []
    for y in (2023, 2024, 2025, 2026):
        title = f"사업보고서 ({y}.12)" if y < 2026 else "반기보고서 (2026.06)"
        f = orig[orig["공시 제목"].str.strip().eq(title)].groupby("corp_code")["접수일"].min()
        q95 = f.quantile(0.95)
        for cc, d in f.items():
            rows.append({"corp_code": cc, "year": y, "own_date": d, "cohort95": q95})
    A = pd.DataFrame(rows)
    A["avail"] = A[["own_date", "cohort95"]].max(axis=1)
    if lag_days and days is not None:
        pos = np.searchsorted(days.values, A["avail"].values)
        A["avail"] = days[np.minimum(pos + lag_days, len(days) - 1)]
    out = r.merge(A, on=["corp_code", "year"], how="left")
    return out, A


def asof_join(ev, R):
    """사건일보다 엄격히 앞서 사용 가능해진 가장 최근 보고서."""
    R = R.dropna(subset=["avail"]).sort_values("avail")
    ev = ev.sort_values("event_date").copy()
    m = pd.merge_asof(ev, R[["corp_code", "avail", "year", "재무위험상대점수"] + PCTL].rename(columns={"year": "재무연도"}),
                      left_on="event_date", right_on="avail", by="corp_code", direction="backward", allow_exact_matches=False)
    return m


# ---------------------------------------------------------------------------
# 2. 사건 표
# ---------------------------------------------------------------------------
def build(days_lag=0):
    e1 = pd.read_csv(T1, dtype={"stock_code": str}, parse_dates=["event_date"])
    e1 = e1[e1["clean"].astype(str).eq("True") & e1["event_date"].between(START, END)].dropna(subset=["SCAR"])
    e2 = pd.read_csv(T2, dtype={"stock_code": str}, parse_dates=["event_date"])[["stock_code", "t", "cell", "xv_0_1"]]
    ev = e1.merge(e2, on=["stock_code", "t", "cell"], how="left")
    ev["D"] = ev["V"] - ev["Vplac"]
    ev["M"] = ev["sgn"] * ev["SCAR"]
    mo = pd.read_csv(PANEL / "market_of_200.csv", dtype=str)
    ev["corp_code"] = ev["stock_code"].map(dict(zip(mo["stock_code"], mo["corp_code"])))
    uni = pd.read_csv(PANEL / "universe_200.csv", dtype=str)
    ev["ind2"] = ev["stock_code"].map(dict(zip(uni["stock_code"], uni["induty_code"].str[:2])))
    # 사건 전 유동성: log 평균 거래대금 [t0-250, t0-30]
    px = pd.read_csv(PANEL / "prices_krx_200.csv", dtype={"stock_code": str}, parse_dates=["date"])
    px["tv"] = px["close"] * px["volume"]
    days = pd.DatetimeIndex(sorted(px["date"].unique()))
    TV = px.pivot(index="date", columns="stock_code", values="tv").reindex(days)
    TV = TV.where(TV > 0)
    roll = np.log(TV.shift(30).rolling(221, min_periods=120).mean())
    ev["LIQ"] = [roll.iat[int(t), roll.columns.get_loc(s)] if s in roll.columns else np.nan for t, s in zip(ev["t"], ev["stock_code"])]
    ev["year"] = ev["event_date"].dt.year
    R, A = ratios_with_availability(days_lag, days)
    m = asof_join(ev, R)
    m["RISK"] = m["재무위험상대점수"] / 10
    for c in PCTL:
        m[c + "_10"] = m[c] / 10
    return m, A, days


# ---------------------------------------------------------------------------
# 3. 회귀·검정
# ---------------------------------------------------------------------------
def design(d, xcols, ind=False):
    X = [d[xcols].astype(float), d[["LIQ"]].astype(float),
         pd.get_dummies(d["cell"], prefix="c", drop_first=True, dtype=float),
         pd.get_dummies(d["year"], prefix="y", drop_first=True, dtype=float)]
    if ind:
        X.append(pd.get_dummies(d["ind2"], prefix="i", drop_first=True, dtype=float))
    X = pd.concat(X, axis=1)
    X = X.loc[:, X.std() > 0]
    return sm.add_constant(X, has_constant="add")


def ols_np(y, X):
    return np.linalg.lstsq(X, y, rcond=None)[0]


def test(d, y, x="RISK", side="greater", extra=None, ind=False, wins=False, full=True):
    """주 방법(공시일 군집) + 이중 군집 + 날짜 부트스트랩 + 유형×연도 층화 순열."""
    xcols = [x] + (extra or [])
    d = d.dropna(subset=[y, "LIQ"] + xcols).copy()
    if wins:
        lo, hi = d[y].quantile([.01, .99]); d[y] = d[y].clip(lo, hi)
    X = design(d, xcols, ind)
    yv = d[y].to_numpy(float)
    g = pd.factorize(d["event_date"])[0]; f = pd.factorize(d["stock_code"])[0]
    m1 = sm.OLS(yv, X).fit(cov_type="cluster", cov_kwds={"groups": g})
    k = list(X.columns).index(x if not extra else extra[0]) if extra else list(X.columns).index(x)
    tgt = X.columns[k]
    b, t, p2 = float(m1.params[tgt]), float(m1.tvalues[tgt]), float(m1.pvalues[tgt])
    one = lambda t_, p_: (p_ / 2 if t_ > 0 else 1 - p_ / 2) if side == "greater" else p_
    out = {"사건": len(d), "기업": d["stock_code"].nunique(), "공시일": d["event_date"].nunique(), "계수": b,
           "SE": float(m1.bse[tgt]), "t": t, "p": one(t, p2)}
    if not full:
        return out
    m2 = sm.OLS(yv, X).fit(cov_type="cluster", cov_kwds={"groups": np.column_stack([g, f])})
    out["이중군집_p"] = one(float(m2.tvalues[tgt]), float(m2.pvalues[tgt]))
    Xv = X.to_numpy(float)
    # 공시일 부트스트랩
    ud = np.unique(g); rows_by = [np.where(g == u)[0] for u in ud]
    bs = []
    for _ in range(REPS):
        idx = np.concatenate([rows_by[i] for i in RNG.integers(0, len(ud), len(ud))])
        bs.append(ols_np(yv[idx], Xv[idx])[k])
    bs = np.array(bs)
    out["부트_95CI"] = [float(np.quantile(bs, .025)), float(np.quantile(bs, .975))]
    pg = float((np.sum(bs - b >= b) + 1) / (REPS + 1)) if b > 0 else float((np.sum(bs - b <= b) + 1) / (REPS + 1))
    out["부트_p"] = (pg if b > 0 else 1.0) if side == "greater" else min(1.0, 2 * pg)
    # 층화 순열 (상호작용 검정에는 교환가능성이 없어 하지 않는다)
    if not extra:
        strata = (d["cell"].astype(str) + "|" + d["year"].astype(str)).to_numpy()
        blocks = [np.where(strata == s)[0] for s in np.unique(strata)]
        xi = list(X.columns).index(x)
        cnt = 0
        for _ in range(REPS):
            Xp = Xv.copy()
            col = Xp[:, xi].copy()
            for bl in blocks:
                if len(bl) > 1:
                    col[bl] = col[RNG.permutation(bl)]
            Xp[:, xi] = col
            bp = ols_np(yv, Xp)[k]
            cnt += (bp >= b) if side == "greater" else (abs(bp) >= abs(b))
        out["순열_p"] = float((cnt + 1) / (REPS + 1))
    # 진단
    from statsmodels.stats.outliers_influence import variance_inflation_factor as vif
    core = sm.add_constant(pd.concat([d[xcols + ["LIQ"]].astype(float),
                                      pd.get_dummies(d["year"], prefix="y", drop_first=True, dtype=float)], axis=1))
    out["VIF"] = {c: float(vif(core.to_numpy(float), i)) for i, c in enumerate(core.columns) if c != "const"}
    terc = pd.qcut(d[x], 3, labels=["하(안전)", "중", "상(위험)"])
    out["3분위_평균"] = {str(k_): float(v) for k_, v in d.groupby(terc, observed=True)[y].mean().items()}
    return out


def holm(ps):
    names = list(ps); p = np.array([ps[k] for k in names]); o = np.argsort(p); m = len(p)
    adj = np.empty(m); run = 0
    for r, i in enumerate(o):
        run = max(run, (m - r) * p[i]); adj[i] = min(run, 1)
    return dict(zip(names, adj))


def hyps(m, full=True, **kw):
    bad = m[m["exp"].isin(["−", "-"])]
    good = m[m["exp"].eq("+")]
    dirn = m[m["sgn"].notna()].copy()
    dirn["BAD"] = dirn["sgn"].eq(-1).astype(float)
    dirn["RISKxBAD"] = dirn["RISK"] * dirn["BAD"]
    y13 = kw.pop("y13", "xv_0_1")
    R = {"H13": test(m, y13, full=full, **kw),
         "H14": test(bad, "M", full=full, **kw),
         "H15": test(good, "M", side="two", full=full, **kw),
         "H16": test(dirn, "M", x="RISK", side="two", extra=["RISKxBAD"], full=full, **kw)}
    return R


def main():
    m, A, days = build()
    A.to_csv(OUT / "재무비율_사용가능시점.csv", index=False, encoding="utf-8-sig")
    cov = m["RISK"].notna()
    log(f"[사건] 겹침 없는 사건 {len(m):,} · 재무위험 점수 붙음 {cov.sum():,} (기업 {m.loc[cov, 'stock_code'].nunique()}) "
        f"· 첫 사용 가능 사건일 {m.loc[cov, 'event_date'].min().date()}")
    log("[사용 가능 시점]", A.groupby("year").agg(자기공시_중앙=("own_date", "median"), 공시95=("cohort95", "first")).to_dict())
    # 누수 점검: 사건일 > avail 이고, 재무연도 보고서 기간말 < 사건일
    leak = m[cov & ~(m["event_date"] > m["avail"])]
    log(f"[누수 점검] 사용 가능 시점 이전에 붙은 사건 {len(leak)}건")
    M = m[cov].copy()
    M.to_csv(OUT / "사건_재무결합.csv", index=False, encoding="utf-8-sig")

    R = hyps(M)
    R["Holm"] = holm({h: R[h]["p"] for h in ("H13", "H14", "H15", "H16")})
    for h in ("H13", "H14", "H15", "H16"):
        x = R[h]; main_ok = R["Holm"][h] < 0.05
        others = [x.get("이중군집_p"), x.get("부트_p")] + ([x["순열_p"]] if "순열_p" in x else [])
        allok = all(p is not None and p < 0.05 for p in others)
        x["판정"] = "H0 기각" if main_ok else "H0 기각 못 함"
        x["종합"] = "가정 강건" if (main_ok and allok) else "방법 의존" if main_ok else \
            ("모든 방법에서 기각 못 함" if not any(p is not None and p < 0.05 for p in others) else "방법 의존(주 판정은 기각 못 함)")
        x["Holm_p"] = R["Holm"][h]
        log(h, {k: (round(v, 4) if isinstance(v, float) else v) for k, v in x.items() if k not in ("VIF",)})

    # H17 탐색
    rows = []
    for c in PCTL:
        for h, sub, y, side in (("H13형", M, "xv_0_1", "greater"), ("H14형", M[M["exp"].isin(["−", "-"])], "M", "greater")):
            r = test(sub.assign(X=sub[c + "_10"]), y, x="X", side=side, full=False)
            rows.append({"지표": c.replace("_위험백분위", ""), "검정": h, "계수(백분위10점당)": r["계수"], "t": r["t"], "p": r["p"], "사건": r["사건"]})
    H17 = pd.DataFrame(rows)
    p = H17["p"].values; o = np.argsort(p); mm = len(p); q = np.empty(mm)
    q[o] = np.minimum.accumulate((p[o] * mm / np.arange(1, mm + 1))[::-1])[::-1]
    H17["q_BH"] = np.minimum(q, 1)
    H17.to_csv(OUT / "H17_개별지표_탐색.csv", index=False, encoding="utf-8-sig")

    # 강건성
    var = []
    def add(name, sub, **kw):
        r = hyps(sub, full=False, **kw)
        var.append({"변형": name, "사건": r["H13"]["사건"], **{f"{h}_계수": r[h]["계수"] for h in r}, **{f"{h}_p": r[h]["p"] for h in r},
                    "H14_사건": r["H14"]["사건"], "H15_사건": r["H15"]["사건"]})
    add("기본", M)
    add("2026 제외", M[M["event_date"] <= "2025-12-31"])
    m20, _, _ = build(days_lag=20)
    add("사용 시작 +20거래일", m20[m20["RISK"].notna()])
    add("산업 고정효과", M, ind=True)
    add("1/99% 윈저화", M, wins=True)
    add("H13 결과=D(같은 종목 평소 대비)", M, y13="D")
    add("재현 51~200", M[M["rank_200"] > 50])
    add("재현 1~50", M[M["rank_200"] <= 50])
    Mt = M.copy()
    t3 = Mt.groupby("year")["RISK"].transform(lambda s: pd.qcut(s, 3, labels=False))
    Mt = Mt[t3.isin([0, 2])].copy(); Mt["RISK"] = (t3[t3.isin([0, 2])] == 2).astype(float)
    add("상위 1/3 vs 하위 1/3(연도별)", Mt)
    VB = pd.DataFrame(var)
    VB.to_csv(OUT / "강건성.csv", index=False, encoding="utf-8-sig")
    json.dump(R, open(OUT / "주결과.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1,
              default=lambda o: o.item() if isinstance(o, np.generic) else str(o))
    log(VB.round(4).to_string(index=False))
    log(H17.round(4).to_string(index=False))
    open(OUT / "실행로그.txt", "w", encoding="utf-8").write("\n".join(LOG))


if __name__ == "__main__":
    main()
