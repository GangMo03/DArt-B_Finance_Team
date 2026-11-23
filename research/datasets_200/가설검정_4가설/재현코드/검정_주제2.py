"""
주제 2 가설검정 — 공시의 영향은 언제까지 가는가 (겹침 없는 사건)

이 스크립트가 답하는 질문
  - 첫 이틀(0~+1일) 뒤에도 가격이 공시 방향으로 더 가거나 되돌리나(H6)?
  - 변동성·거래량은 언제까지 높게 남나(H7, H7-b)? 결국 정상으로 돌아오나(H9)?
  - 지속 정도가 종류마다, 호재·악재마다 다른가(H8, H11)? 공시 전부터 움직이나(H12)?

규칙: 00_사전고정_주제2.md. 사건 표·데이터 읽기는 주제 1 코드(검정_주제1.py)를 그대로 쓴다.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

HERE = Path(__file__).resolve().parent
DESK = HERE.parent
OUT = HERE / "결과"
OUT.mkdir(exist_ok=True)


def _imp(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


v1 = _imp("v1", DESK / "가설검정_주제1_공시영향크기" / "검정_주제1.py")
v2 = _imp("v2", DESK / "가설검정_주제1_v2" / "검정_주제1_v2.py")

BUCKETS = [(0, 1), (2, 5), (6, 10), (11, 20), (21, 40), (41, 60)]
WINDOWS = [(-5, -1), (0, 1), (2, 5), (2, 20), (2, 60)]
KMIN, KMAX = -5, 60
NORMAL = 1.1
RNG = np.random.default_rng(20261123)
REPS = 2000
LOG = []


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.append(s)


# ---------------------------------------------------------------------------
# 1. 사건별 시간 경로 측정
# ---------------------------------------------------------------------------
def measure(D, ev):
    days, codes = D["days"], D["codes"]
    n, m = len(days), len(codes)
    ARdf, LVdf = D["ar"], D["lv"]
    SD = ARdf.shift(30).rolling(221, min_periods=v1.MIN_EST).std().to_numpy()
    MU = LVdf.shift(30).rolling(221, min_periods=v1.MIN_EST).mean().to_numpy()
    SDV = LVdf.shift(30).rolling(221, min_periods=v1.MIN_EST).std().to_numpy()
    AR, LV = ARdf.to_numpy(), LVdf.to_numpy()
    col = {c: i for i, c in enumerate(codes)}

    cls, role = D["cls"], D["role"]
    blockm = cls["cell"].map(lambda c: role.get(c, "") == "분석" or c.endswith("_?")) | cls["cell"].isin(v1.STRICT_CTL)
    blk = cls[blockm]
    B = np.zeros((n, m), bool)                              # 날 τ·종목 j에 ±1일 안 공시가 있음
    for s, g in blk.groupby("stock_code"):
        j = col.get(s)
        if j is None:
            continue
        for d in (-1, 0, 1):
            t = g["t"].to_numpy() + d
            t = t[(t >= 0) & (t < n)]
            B[t, j] = True
    by = {s: g[["t", "cell"]].to_numpy() for s, g in blk.groupby("stock_code")}

    ks = np.arange(KMIN, KMAX + 1)
    rows, cal = [], {w: {} for w in WINDOWS if w[0] >= 2}
    for r in ev.itertuples():
        i = col.get(r.stock_code)
        t0 = int(r.t)
        if i is None or not np.isfinite(SD[t0, i]) or SD[t0, i] <= 0:
            continue
        tau = t0 + ks
        inr = (tau >= 0) & (tau < n)
        a = np.full(len(ks), np.nan); a[inr] = AR[tau[inr], i]
        sig = SD[t0, i]
        ze = a ** 2 / sig ** 2
        # 오염일: 이 사건 말고 다른 공시가 ±1일 안
        oth = by.get(r.stock_code)
        cont = np.zeros(len(ks), bool)
        if oth is not None:
            ot = oth[:, 0].astype(int); oc = oth[:, 1]
            ot = ot[~((ot == t0) & (oc == r.cell))]
            for d in (-1, 0, 1):
                cont |= np.isin(tau, ot + d)
        # 벤치마크(같은 날, ±1일 안 공시 없는 다른 종목)
        tt = tau[inr]
        sdj = SD[t0, :]
        Zall = AR[tt, :] ** 2 / sdj ** 2
        okb = ~B[tt, :] & np.isfinite(Zall)
        okb[:, i] = False
        bench = np.full(len(ks), np.nan)
        bench[inr] = np.where(okb.sum(1) >= 20, np.nansum(np.where(okb, Zall, 0), 1) / np.maximum(okb.sum(1), 1), np.nan)
        # 거래량
        sv = np.full(len(ks), np.nan)
        if np.isfinite(SDV[t0, i]) and SDV[t0, i] > 0:
            sv[inr] = (LV[tt, i] - MU[t0, i]) / SDV[t0, i]
        Vall = (LV[tt, :] - MU[t0, :]) / SDV[t0, :]
        okv = ~B[tt, :] & np.isfinite(Vall)
        okv[:, i] = False
        bv = np.full(len(ks), np.nan)
        bv[inr] = np.where(okv.sum(1) >= 20, np.nansum(np.where(okv, Vall, 0), 1) / np.maximum(okv.sum(1), 1), np.nan)

        rec = {"stock_code": r.stock_code, "t": t0, "cell": r.cell, "event_date": r.event_date, "sgn": r.sgn,
               "exp": r.exp, "rank_200": r.rank_200, "clean_any": r.clean_any, "sigma": sig}
        use = np.isfinite(a) & ~cont & np.isfinite(bench)
        use_raw = np.isfinite(a) & np.isfinite(bench)
        for lo, hi in BUCKETS:
            sel = (ks >= lo) & (ks <= hi)
            full = (t0 + hi) < n
            tag = f"{lo}_{hi}"
            u = sel & use; ur = sel & use_raw
            if full and u.sum() >= max(1, (hi - lo + 1) / 2):
                rec[f"xv_{tag}"] = float(np.mean(ze[u] - bench[u]))
                rec[f"ze_{tag}"] = float(np.sum(ze[u])); rec[f"bz_{tag}"] = float(np.sum(bench[u]))
                rec[f"xv1_{tag}"] = float(np.mean(ze[u] - 1))
                uv = u & np.isfinite(sv) & np.isfinite(bv)
                rec[f"xq_{tag}"] = float(np.mean(sv[uv] - bv[uv])) if uv.any() else np.nan
            if full and ur.sum() >= max(1, (hi - lo + 1) / 2):
                rec[f"xvraw_{tag}"] = float(np.mean(ze[ur] - bench[ur]))
            rec[f"cont_{tag}"] = bool(cont[sel].any())
        if all(f"xv_{lo}_{hi}" in rec for lo, hi in [(2, 5), (6, 10)]):
            rec["xv_2_10"] = (rec["xv_2_5"] * 4 + rec["xv_6_10"] * 5) / 9
        for lo, hi in WINDOWS:
            sel = (ks >= lo) & (ks <= hi)
            tag = f"{lo}_{hi}"
            if (t0 + hi) >= n or (t0 + lo) < 0:
                continue
            u = sel & np.isfinite(a) & ~cont
            ur = sel & np.isfinite(a)
            L = hi - lo + 1
            if u.sum() >= L / 2:
                rec[f"scar_{tag}"] = float(np.sum(a[u]) / (sig * np.sqrt(u.sum())))
                rec[f"car_{tag}"] = float(np.sum(a[u]))
            if ur.sum() >= L / 2:
                rec[f"scarraw_{tag}"] = float(np.sum(a[ur]) / (sig * np.sqrt(ur.sum())))
            rec[f"wclean_{tag}"] = bool(not cont[sel].any())
            if lo >= 2 and np.isfinite(r.sgn) and u.sum() >= L / 2:
                for tk, v in zip(tau[u], a[u] / sig * r.sgn):
                    s_, c_ = cal[(lo, hi)].get(int(tk), (0.0, 0))
                    cal[(lo, hi)][int(tk)] = (s_ + float(v), c_ + 1)
        # 누적 경로(기술용): 부호 맞춘 일별 표준화 AR, 오염일 제외
        if np.isfinite(r.sgn):
            path = np.where(np.isfinite(a) & ~cont, a / sig * r.sgn, np.nan)
            for k, v in zip(ks, path):
                rec[f"p_{k}"] = v
        rows.append(rec)
    P = pd.DataFrame(rows)
    P["event_date"] = pd.to_datetime(P["event_date"])
    return P, cal


# ---------------------------------------------------------------------------
# 2. 검정 도구
# ---------------------------------------------------------------------------
def hac_series(m, lags):
    X = np.ones((len(m), 1))
    f = sm.OLS(np.asarray(m, float), X).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    return float(f.params[0]), float(f.tvalues[0]), float(f.pvalues[0])


def mean_tests(y, E, two_sided, two_way=False, returns=True):
    """주 방법(군집 t) + 포트폴리오 HAC + 날짜 부트스트랩 (+ 수익률 계열이면 날짜 Wilcoxon)."""
    y = np.asarray(y, float)
    ok = np.isfinite(y)
    g = E["event_date"].values[ok]; f = E["stock_code"].values[ok]; yy = y[ok]
    mu, se, t, p2, n, nd = v1.cl_mean(yy, g, f if two_way else None)
    out = {"평균": mu, "SE": se, "t": t, "p": p2 if two_sided else v1.one_sided(t, p2), "사건": n, "공시일": nd}
    s = pd.Series(yy, index=pd.DatetimeIndex(g)).groupby(level=0).mean().sort_index()
    _, ht, hp2 = hac_series(s.values, 5)
    out["포트폴리오_HAC_p"] = hp2 if two_sided else v1.one_sided(ht, hp2)
    obs, draws = boot_draws(yy, g)
    out["부트_95CI"] = [float(np.quantile(draws, .025)), float(np.quantile(draws, .975))]
    pg = float((np.sum(draws - obs >= obs) + 1) / (len(draws) + 1))      # H1: 평균 > 0
    pl = float((np.sum(draws - obs <= obs) + 1) / (len(draws) + 1))      # H1: 평균 < 0
    out["부트_p"] = min(1.0, 2 * min(pg, pl)) if two_sided else pg
    out["부트_CI가0포함"] = bool(out["부트_95CI"][0] <= 0 <= out["부트_95CI"][1])
    if returns:
        alt = "two-sided" if two_sided else "greater"
        out["Wilcoxon_p"] = float(stats.wilcoxon(s.values, alternative=alt).pvalue)
    return out


def boot_draws(y, g, reps=REPS):
    """공시일 묶음 부트스트랩: 날짜 복원추출 → 사건 가중 평균의 분포."""
    df = pd.DataFrame({"y": y, "d": pd.DatetimeIndex(g)})
    a = df.groupby("d")["y"].agg(["sum", "count"])
    S, C = a["sum"].to_numpy(), a["count"].to_numpy()
    idx = RNG.integers(0, len(S), size=(reps, len(S)))
    return float(S.sum() / C.sum()), S[idx].sum(1) / C[idx].sum(1)


def boot_ratio(E, tag, reps=REPS):
    d = E[["event_date", f"ze_{tag}", f"bz_{tag}"]].dropna()
    agg = d.groupby("event_date")[[f"ze_{tag}", f"bz_{tag}"]].sum()
    Z, Bz = agg.iloc[:, 0].to_numpy(), agg.iloc[:, 1].to_numpy()
    obs = Z.sum() / Bz.sum()
    idx = RNG.integers(0, len(Z), size=(reps, len(Z)))
    br = Z[idx].sum(1) / Bz[idx].sum(1)
    return {"R": float(obs), "단측95상한": float(np.quantile(br, .95)), "95CI": [float(np.quantile(br, .025)), float(np.quantile(br, .975))],
            "p(H0:R≥1.1)": float((np.sum(br >= NORMAL) + 1) / (reps + 1)), "사건": int(len(d)), "정상(상한<1.1)": bool(np.quantile(br, .95) < NORMAL)}


def calendar_test(cal_w, lags=10):
    if not cal_w:
        return {}
    k = sorted(cal_w)
    s = np.array([cal_w[x][0] / cal_w[x][1] for x in k])
    mu, t, p2 = hac_series(s, lags)
    return {"달력일수": len(s), "평균(표준화AR/일)": mu, "HAC_t": t, "HAC_p(양측)": p2}


def group_wald(E, col):
    cnt = E["cell"].value_counts()
    keep = cnt[cnt >= v1.MIN_N].index
    H = E[E["cell"].isin(keep)].dropna(subset=[col])
    if H["cell"].nunique() < 2:
        return {"유형수": int(H["cell"].nunique()), "사건": len(H), "Wald_chi2": np.nan, "df": 0, "p": np.nan,
                "순열_p": np.nan, "Levene_p": np.nan, "비고": "30건 이상 유형이 2개 미만 — 계산 불가"}, H
    dmy = pd.get_dummies(H["cell"]).astype(float)
    mod = sm.OLS(H[col].values, dmy.values).fit(cov_type="cluster", cov_kwds={"groups": pd.factorize(H["event_date"].values)[0]})
    k = dmy.shape[1]
    Rm = np.zeros((k - 1, k))
    for i in range(k - 1):
        Rm[i, i], Rm[i, i + 1] = 1, -1
    w = mod.wald_test(Rm, use_f=False, scalar=True)
    obs, pp = v2.perm_within_month(H[col].values, H["cell"].values, H["event_date"].values, v2.ssb, REPS)
    lev = stats.levene(*[H.loc[H["cell"] == c, col].values for c in keep], center="median")
    return {"유형수": int(k), "사건": len(H), "Wald_chi2": float(w.statistic), "df": int(k - 1), "p": float(w.pvalue),
            "순열_p": pp, "Levene_p": float(lev.pvalue)}, H


def two_group(E, col, dummy, two_way=False):
    d = E.dropna(subset=[col])
    y = d[col].values; g1 = dummy(d).astype(int).values
    if min((g1 == 1).sum(), (g1 == 0).sum()) < 10:
        return {"차이": np.nan, "p": np.nan, "순열_p": np.nan, "부트_p": np.nan, "n1": int((g1 == 1).sum()), "n0": int((g1 == 0).sum()), "비고": "집단 10건 미만"}
    b, se, t, p2 = v1.cl_diff(y, g1, d["event_date"].values, d["stock_code"].values if two_way else None)
    obs, pp = v2.perm_within_month(y, g1, d["event_date"].values, v2.mean_diff, REPS)
    bt = v2.date_boot_diff(y, g1, d["event_date"].values, REPS)
    return {"집단1평균": float(y[g1 == 1].mean()), "집단0평균": float(y[g1 == 0].mean()), "차이": b, "t": t,
            "p": v1.one_sided(t, p2), "순열_p": pp, "부트_p": bt["부트_p"], "부트_95CI": bt["부트_95CI"],
            "n1": int((g1 == 1).sum()), "n0": int((g1 == 0).sum())}


# ---------------------------------------------------------------------------
# 3. 가설 묶음 (사건 집합 하나)
# ---------------------------------------------------------------------------
def hypotheses(P, cal=None, vcol="xv", qcol="xq", scol="scar", wins=False, full=True):
    E = P.copy()
    if wins:
        for c in [x for x in E.columns if x.startswith((vcol + "_", qcol + "_", scol + "_"))]:
            E[c] = v1.winsor(E[c])
    R = {}
    Dd = E[E["sgn"].notna()]
    # H6
    R["H6"] = mean_tests(Dd["sgn"] * Dd[f"{scol}_2_20"], Dd, two_sided=True, two_way=True)
    if full:
        R["H6_보조_2_5"] = mean_tests(Dd["sgn"] * Dd[f"{scol}_2_5"], Dd, two_sided=True)
        R["H6_보조_2_60"] = mean_tests(Dd["sgn"] * Dd[f"{scol}_2_60"], Dd, two_sided=True, two_way=True)
        if cal is not None:
            R["H6_달력시간"] = {f"{lo}_{hi}": calendar_test(cal[(lo, hi)]) for lo, hi in cal}
        R["H6_참고_0_1"] = mean_tests(Dd["sgn"] * Dd[f"{scol}_0_1"], Dd, two_sided=True)
    # H7, H7-b
    R["H7"] = mean_tests(E[f"{vcol}_2_5"], E, two_sided=False, returns=False)
    R["H7b"] = mean_tests(E[f"{qcol}_2_5"], E, two_sided=False, returns=False)
    if full:
        R["H7_구간별"] = {f"{lo}_{hi}": mean_tests(E[f"{vcol}_{lo}_{hi}"], E, two_sided=False, returns=False,
                                                two_way=(hi >= 20)) for lo, hi in BUCKETS}
        R["H7b_구간별"] = {f"{lo}_{hi}": mean_tests(E[f"{qcol}_{lo}_{hi}"], E, two_sided=False, returns=False,
                                                 two_way=(hi >= 20)) for lo, hi in BUCKETS}
    # H9
    if vcol == "xv":
        R["H9"] = boot_ratio(E, "21_40")
        if full:
            R["H9_구간별"] = {f"{lo}_{hi}": boot_ratio(E, f"{lo}_{hi}") for lo, hi in BUCKETS}
            ok = [R["H9_구간별"][f"{lo}_{hi}"]["정상(상한<1.1)"] for lo, hi in BUCKETS]
            settle = None
            for i in range(len(BUCKETS)):
                if all(ok[i:]):
                    settle = f"{BUCKETS[i][0]}_{BUCKETS[i][1]}"
                    break
            R["H9_정착구간"] = settle
    # H8
    E["v210"] = E[f"{vcol}_2_5"] * 4 / 9 + E[f"{vcol}_6_10"] * 5 / 9
    R["H8"], H = group_wald(E, "v210")
    # H11
    PE = E[E["cell"].isin(["EARN_DN", "EARN_UP"])]
    R["H11"] = two_group(PE, "v210", lambda d: d["cell"].eq("EARN_DN"))
    if full:
        R["H11_보조_전체악재vs호재"] = two_group(Dd.assign(v210=E.loc[Dd.index, "v210"]), "v210", lambda d: d["sgn"].eq(-1))
        R["H11_보조_드리프트_감소vs증가"] = two_group(PE.assign(m=PE["sgn"] * PE[f"{scol}_2_20"]), "m", lambda d: d["cell"].eq("EARN_DN"))
    # H12
    R["H12"] = mean_tests(Dd["sgn"] * Dd[f"{scol}_-5_-1"], Dd, two_sided=True)
    return R, E, H


def per_type(E, scol="scar"):
    rows = []
    for c, x in E.groupby("cell"):
        if len(x) < v1.MIN_N:
            continue
        r = {"셀코드": c, "예상부호": x["exp"].iloc[0], "사건": len(x)}
        for lo, hi in WINDOWS:
            k = f"{scol}_{lo}_{hi}"
            y = (x["sgn"] * x[k]) if x["sgn"].notna().all() else x[k]
            y = y.dropna()
            if len(y) >= 10:
                mu, se, t, p2, n, _ = v1.cl_mean(y.values, x.loc[y.index, "event_date"].values)
                r[f"S{lo}_{hi}"] = mu; r[f"p{lo}_{hi}"] = p2; r[f"n{lo}_{hi}"] = n
        for lo, hi in BUCKETS:
            z, b = x[f"ze_{lo}_{hi}"].sum(), x[f"bz_{lo}_{hi}"].sum()
            r[f"R{lo}_{hi}"] = float(z / b) if b > 0 else np.nan
        rows.append(r)
    T = pd.DataFrame(rows)
    for lo, hi in WINDOWS:
        col = f"p{lo}_{hi}"
        if col in T:
            p = T[col].values; ok = np.isfinite(p); q = np.full(len(p), np.nan)
            if ok.sum():
                pv = p[ok]; o = np.argsort(pv); mm = len(pv)
                qq = np.empty(mm); qq[o] = np.minimum.accumulate((pv[o] * mm / np.arange(1, mm + 1))[::-1])[::-1]
                q[ok] = np.minimum(qq, 1)
            T[f"q{lo}_{hi}"] = q
    return T.sort_values("사건", ascending=False)


def main():
    D = v1.load()
    ev = pd.read_csv(DESK / "가설검정_주제1_공시영향크기" / "결과" / "사건_전체.csv", dtype={"stock_code": str}, parse_dates=["event_date"])
    for c in ("clean", "clean_any", "clean_w2"):
        ev[c] = ev[c].astype(str).eq("True")
    inper = ev["event_date"].between(v1.START, v1.END)
    base = ev[inper & ev["clean"]].dropna(subset=["sigma"])
    P, cal = measure(D, base)
    P.to_csv(OUT / "사건별_시간경로.csv", index=False, encoding="utf-8-sig")
    log(f"[사건] {len(P):,}건 · 기업 {P['stock_code'].nunique()} · 공시일 {P['event_date'].nunique()}")

    R, E, H = hypotheses(P, cal)
    keys = {"H6": R["H6"]["p"], "H7": R["H7"]["p"], "H7-b": R["H7b"]["p"], "H9": R["H9"]["p(H0:R≥1.1)"],
            "H8": R["H8"]["p"], "H11": R["H11"]["p"], "H12": R["H12"]["p"]}
    R["Holm"] = v1.holm(keys)

    # 가정 강건 판정
    def robust(h):
        x = {"H6": R["H6"], "H7": R["H7"], "H7-b": R["H7b"], "H12": R["H12"], "H8": R["H8"], "H11": R["H11"], "H9": R["H9"]}[h]
        ps = []
        if h in ("H6", "H12"):
            ps = [x["포트폴리오_HAC_p"], x["Wilcoxon_p"]]
            ci_ok = not x["부트_CI가0포함"]
            if h == "H6":
                ps.append(R["H6_달력시간"]["2_20"]["HAC_p(양측)"])
            allok = all(p < 0.05 for p in ps) and ci_ok
        elif h in ("H7", "H7-b"):
            ps = [x["포트폴리오_HAC_p"], x["부트_p"]]; allok = all(p < 0.05 for p in ps)
        elif h == "H8":
            ps = [x["순열_p"]]; allok = all(p < 0.05 for p in ps)
        elif h == "H11":
            ps = [x["순열_p"], x["부트_p"]]; allok = all(p < 0.05 for p in ps)
        else:
            allok = True
        main_ok = R["Holm"][h] < 0.05
        anyok = any(p < 0.05 for p in ps) if ps else main_ok
        return {"주판정": "H0 기각" if main_ok else "H0 기각 못 함", "Holm_p": R["Holm"][h],
                "종합": "가정 강건" if (main_ok and allok) else "방법 의존" if main_ok else
                ("모든 방법에서 기각 못 함" if not anyok else "방법 의존(주 판정은 기각 못 함)")}
    R["판정"] = {h: robust(h) for h in keys}

    # 재현·강건성
    var = []
    def add(name, sub, **kw):
        r, _, _ = hypotheses(sub, None, full=False, **kw)
        row = {"변형": name, "사건": len(sub), "H6_S": r["H6"]["평균"], "H6_p": r["H6"]["p"], "H7_xv": r["H7"]["평균"], "H7_p": r["H7"]["p"],
               "H7b_p": r["H7b"]["p"], "H8_p": r["H8"]["p"], "H11_p": r["H11"]["p"], "H12_S": r["H12"]["평균"], "H12_p": r["H12"]["p"]}
        if "H9" in r:
            row.update({"H9_R": r["H9"]["R"], "H9_상한": r["H9"]["단측95상한"], "H9_p": r["H9"]["p(H0:R≥1.1)"]})
        var.append(row)
    add("기본", P)
    add("재현 51~200", P[P["rank_200"] > 50]); add("재현 1~50", P[P["rank_200"] <= 50])
    add("2026 제외", P[P["event_date"] <= "2025-12-31"])
    add("오염일 포함(원래 값)", P, vcol="xvraw", scol="scarraw")
    add("창 안 다른 공시 없음(+2~+20)", P[P["wclean_2_20"].astype(bool)])
    add("겹침=어떤 공시도 없음", P[P["clean_any"].astype(str).eq("True")])
    add("1/99% 윈저화", P, wins=True)
    add("기준=사건 전 평소(1)", P, vcol="xv1")
    VB = pd.DataFrame(var)

    T = per_type(E)
    prof = {k: float(np.nanmean(P[f"p_{k}"])) for k in range(KMIN, KMAX + 1) if f"p_{k}" in P}
    VB.to_csv(OUT / "재현·강건성.csv", index=False, encoding="utf-8-sig")
    T.to_csv(OUT / "유형별_시간경로.csv", index=False, encoding="utf-8-sig")
    pd.Series(prof, name="부호맞춘_표준화AR_평균").rename_axis("상대일").to_csv(OUT / "평균경로_일별.csv", encoding="utf-8-sig")
    json.dump(R, open(OUT / "주결과.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=lambda o: o if not isinstance(o, np.generic) else o.item())
    for h, v in R["판정"].items():
        log(h, v)
    log("H9 구간별:", {k: (round(v["R"], 3), round(v["단측95상한"], 3), v["정상(상한<1.1)"]) for k, v in R["H9_구간별"].items()}, "정착:", R["H9_정착구간"])
    open(OUT / "실행로그.txt", "w", encoding="utf-8").write("\n".join(LOG))


if __name__ == "__main__":
    main()
