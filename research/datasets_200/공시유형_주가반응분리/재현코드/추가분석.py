"""추가 분석 (사후 — 2026-11-21 본 실행 결과를 본 뒤 한 분석. 사전 고정 기준을 바꾸지 않는다)

이 스크립트가 답하는 질문:
  A. 표본 크기별 분리 신뢰도 — 사건이 몇 건 이상이어야 가짜 동반 공시(V2)를 제대로 걷어내나?
  B. 민감도 — 상대일 창을 넓히거나(−2~+2), 2026년을 빼거나, 시장모형(베타)으로 바꾸면 핵심 결과가 바뀌나?

쓰는 법: python 추가분석.py <유형표> <공시판정 CSV> <방향판정.csv> <market 폴더> <출력 폴더>
"""
import sys
from pathlib import Path

import os

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import importlib
V = importlib.import_module("겹침분리_v2")

types, filings, direction, mkt, out = sys.argv[1:6]
out = Path(out); out.mkdir(parents=True, exist_ok=True)
V.LOG.clear()
T = V.load_types(types)
f = pd.read_csv(filings, dtype=str)
dr = pd.read_csv(direction, dtype=str).fillna("")
c = V.classify(f, T, dict(zip(dr["rcept_no"], dr["cell"])))
px = pd.read_csv(Path(mkt) / "prices_krx.csv", dtype={"stock_code": str})
ix = pd.read_csv(Path(mkt) / "indices.csv"); cal = pd.read_csv(Path(mkt) / "calendar.csv")
mo = pd.read_csv(Path(mkt) / "market_of.csv", dtype=str)
merge = pd.read_csv(Path(out).parent / "2_변수축소_왈드검정.csv")
mapping = {}
for _, r in merge[merge["합침"]].iterrows():
    for cc in r["구성"].split(";"):
        mapping[cc] = r["묶음"]


def build(ctx):
    ctx["ev"]["var"] = ctx["ev"]["cell"].map(lambda x: mapping.get(x, x))
    return ctx


ctx = build(V.prepare(c, T, px, ix, cal, mo))
ev = ctx["ev"]
E = ev[ev["기간"] & ev["실질"]]
rep = [k for k, g in E.groupby("cell") if len(g) >= V.MIN_REPORT and not k.endswith("_?")]

# ---------------------------------------------------------------- A. 표본 크기별 V2
rng = np.random.default_rng(7)
rows = []
src = [k for k in rep if (E["cell"] == k).sum() >= 80]           # 크기를 바꿔 뽑을 수 있는 셀
for n in (15, 30, 50, 80):
    for rep_i in range(3):
        fakes = []
        for k in src:
            g = E[E["cell"].eq(k)][["t", "j", "stock_code"]].drop_duplicates()
            pick = g.sample(n=min(n, len(g)), random_state=int(rng.integers(1_000_000_000)))
            fakes += V.fake_rows(ctx, pick.to_numpy(), f"FAKE_{k}")
        F2 = V.fit(V.design(ctx, V.add_fake(ev, fakes)))
        for name, g in pd.DataFrame(fakes).groupby("cell"):
            e_, se = V.eff(F2, name)
            k = name[5:]
            true_contam = float(np.nanmean(g["CAR"]))            # 가짜가 떠안는 실제 반응(단순평균)
            rows.append({"n": n, "반복": rep_i, "원 셀": k, "회귀": e_, "SE": se, "t": e_ / se if se else np.nan,
                         "단순평균": true_contam})
    print("A n =", n, "완료", flush=True)
A = pd.DataFrame(rows)
A.to_csv(out / "A_표본크기별_가짜동반.csv", index=False, encoding="utf-8-sig")
As = A.groupby("n").agg(셀수=("원 셀", "nunique"), 시행=("t", "size"),
                        회귀_RMSE=("회귀", lambda x: float(np.sqrt(np.nanmean(x ** 2)))),
                        단순평균_RMSE=("단순평균", lambda x: float(np.sqrt(np.nanmean(x ** 2)))),
                        거짓양성률=("t", lambda x: float((x.abs() > 1.96).mean())),
                        평균SE=("SE", "mean")).reset_index()
As["회귀가 더 정확"] = As["회귀_RMSE"] < As["단순평균_RMSE"]
As.to_csv(out / "A_요약.csv", index=False, encoding="utf-8-sig")
print(As.to_string(index=False), flush=True)

# ---------------------------------------------------------------- B. 민감도
base = pd.read_csv(Path(out).parent / "4_유형별_깨끗한효과.csv")
base = base[base["보고방식"].eq("보고")][["셀코드", "추정변수", "사건수", "③효과", "③SE"]].rename(columns={"③효과": "기본", "③SE": "기본SE"})
res = {}


def run_variant(name, ctx_v, lag_lo=None, lag_hi=None):
    a, b = V.WIN
    orig = V.design

    def design_wide(ctx_, ev_=None, row_end=None):
        if lag_lo is None:
            return orig(ctx_, ev_, row_end)
        evx = ctx_["ev"] if ev_ is None else ev_
        AR, days = ctx_["AR"], ctx_["days"]
        lags = list(range(lag_lo, lag_hi + 1))
        t_lo = int(np.searchsorted(days, np.datetime64(V.START)))
        t_hi = int(min(np.searchsorted(days, np.datetime64(V.END), side="right") - 1 + b, len(days) - 1))
        sub = AR[t_lo:t_hi + 1]
        tt, jj = np.nonzero(~np.isnan(sub))
        rowid = -np.ones(sub.shape, dtype=np.int64); rowid[tt, jj] = np.arange(len(tt))
        vars_ = sorted(evx["var"].unique()); cols = [(v, tau) for v in vars_ for tau in lags]
        ci_of = {kc: i for i, kc in enumerate(cols)}; ri, ci = [], []
        for v, t0, j in zip(evx["var"], evx["t"], evx["j"]):
            for tau in lags:
                t = t0 + tau - t_lo
                if 0 <= t < sub.shape[0] and rowid[t, j] >= 0:
                    ri.append(rowid[t, j]); ci.append(ci_of[(v, tau)])
        from scipy import sparse
        X = sparse.csr_matrix((np.ones(len(ri)), (ri, ci)), shape=(len(tt), len(cols)))
        keep = np.asarray(X.sum(axis=0)).ravel() > 0
        cols = [cc for cc, k in zip(cols, keep) if k]
        X = sparse.hstack([X[:, np.where(keep)[0]], sparse.csr_matrix(np.ones((len(tt), 1)))]).tocsr()
        return {"X": X, "y": sub[tt, jj], "cols": cols, "tt": tt + t_lo, "jj": jj, "t_lo": t_lo}

    F = V.fit(design_wide(ctx_v))
    res[name] = {v: V.eff(F, v) for v in base["추정변수"]}
    print("B", name, "완료", flush=True)


run_variant("상대일 −2~+2", ctx, -2, 2)
end0 = V.END
V.END = "2025-12-31"
ctx26 = build(V.prepare(c, T, px, ix, cal, mo))
run_variant("2026 제외", ctx26)
V.END = end0
# 시장모형: 종목별 베타를 이동창 [t−250, t−30] 거래일로 추정(사건 이전 정보만) → AR = R − β·Rm
ctxm = build(V.prepare(c, T, px, ix, cal, mo))
days = ctxm["days"]
p_ = px.copy(); p_["date"] = pd.to_datetime(p_["date"]); p_ = p_.sort_values(["stock_code", "date"])
p_["r"] = p_.groupby("stock_code")["close"].pct_change(); p_.loc[p_["volume"].eq(0), "r"] = np.nan
k = ix[ix["index_code"].eq("KOSPI")].assign(date=lambda x: pd.to_datetime(x["date"])).set_index("date")["close"].sort_index().pct_change()
R = p_.pivot(index="date", columns="stock_code", values="r").reindex(pd.DatetimeIndex(days))[ctxm["codes"]]
rm = pd.Series(k.reindex(pd.DatetimeIndex(days)).to_numpy(), index=R.index)
cov = R.rolling(221, min_periods=60).cov(rm).shift(30)
var = rm.rolling(221, min_periods=60).var().shift(30)
beta = cov.div(var, axis=0).fillna(1.0)
ctxm["AR"] = (R - beta.mul(rm, axis=0)).to_numpy()
run_variant("시장모형(이동창 베타)", ctxm)

# ---------------------------------------------------------------- B2. 변동성·규모·생존편향 대응
from scipy import sparse as _sp


def custom(name, ctx_v, weight=False, firm_fe=False, ev_v=None):
    D = V.design(ctx_v, ev_v)
    X, y = D["X"], D["y"]
    if weight:      # 변동성 가중(WLS): 종목·일의 직전 60거래일(t−61~t−2) AR 표준편차로 나눈다 → 고변동 기간·종목의 잡음 영향을 줄인다
        ARm = pd.DataFrame(ctx_v["AR"])
        sd = ARm.rolling(60, min_periods=20).std().shift(2).to_numpy()
        s_ = sd[D["tt"], D["jj"]]
        s_ = np.where(np.isfinite(s_) & (s_ > 0), s_, np.nanmedian(s_))
        w_ = 1 / s_; w_ = w_ / w_.mean()
        X = _sp.diags(w_) @ X; y = y * w_
    if firm_fe:     # 기업별 기준선: 기업마다 평소 AR 수준(생존편향으로 생긴 상승 추세 등)을 따로 빼 준다
        codes_, _ = pd.factorize(D["jj"])
        G = _sp.csr_matrix((np.ones(len(codes_)), (np.arange(len(codes_)), codes_)))[:, 1:]
        X = _sp.hstack([X, G]).tocsr()
    F = V.fit(dict(D, X=X.tocsr(), y=y))
    res[name] = {v: V.eff(F, v) for v in base["추정변수"]}
    print("B", name, "완료", flush=True)


custom("변동성 가중(WLS)", ctx, weight=True)
custom("기업별 기준선(생존편향 대응)", ctx, firm_fe=True)
# 규모별 분리: 시총 순위 1~50위 vs 51~200위(2026-10-30 기준 기업_200.csv)
_rkp = Path(mkt).parent / "입력" / "기업_200.csv"
rk = pd.read_csv(_rkp, dtype=str, encoding="utf-8-sig") if _rkp.exists() else None
if rk is not None:
    top = set(rk.loc[rk["순위"].astype(int) <= 50, "티커"])
    for name, keep in (("대형 1~50위만", True), ("중소형 51~200위만", False)):
        cx = build(V.prepare(c, T, px, ix, cal, mo))
        mask = np.array([(s_ in top) == keep for s_ in cx["codes"]])
        cx["AR"] = cx["AR"].copy(); cx["AR"][:, ~mask] = np.nan
        evx = cx["ev"][cx["ev"]["stock_code"].isin([s_ for s_, m_ in zip(cx["codes"], mask) if m_])].copy()
        cx["ev"] = evx
        custom(name, cx, ev_v=evx)
V.START = "2023-01-01"
ctx23 = build(V.prepare(c, T, px, ix, cal, mo))
run_variant("2022 제외(팀 표준 기간)", ctx23)
V.START = os.environ.get("ANALYSIS_START", "2023-01-01")

B = base.copy()
for name, d in res.items():
    B[name] = B["추정변수"].map(lambda v: d[v][0])
    B[name + " SE"] = B["추정변수"].map(lambda v: d[v][1])
B.to_csv(out / "B_민감도.csv", index=False, encoding="utf-8-sig")
summ = []
for name in res:
    x, y, s = B["기본"], B[name], np.sqrt(B["기본SE"] ** 2 + B[name + " SE"] ** 2)
    summ.append({"변형": name, "상관": float(x.corr(y)), "부호 같은 셀": int((np.sign(x) == np.sign(y)).sum()),
                 "셀 수": int(y.notna().sum()), "평균|차이|(%p)": float((x - y).abs().mean() * 100),
                 "차이>2SE 셀": int(((x - y).abs() > 2 * s).sum())})
S = pd.DataFrame(summ)
S.to_csv(out / "B_요약.csv", index=False, encoding="utf-8-sig")
print(S.to_string(index=False))
