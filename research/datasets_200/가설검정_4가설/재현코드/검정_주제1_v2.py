"""
주제 1 가설검정 v2 — 트랙 A(겹침 없는 사건, 가정 강건 검정 추가) + 트랙 B(겹침 분리 보완) + 트랙 C(두 방법 일치)

이 스크립트가 답하는 질문
  - v1 가설 7개가 통계 가정(독립·정규·등분산·교환가능)을 직접 만족시키는 검정으로도 같은 결론인가?
  - 겹침 없는 사건으로는 못 재는 유형(배당·자사주 등)은 분리 회귀로 얼마인가?
  - 두 방법은 같은 답을 내나?

규칙: 00_사전고정_v2.md. v1의 사건 표(사건_전체.csv)와 함수를 그대로 다시 쓴다 → v1 숫자가 그대로 재현된다.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from statsmodels.stats.diagnostic import acorr_ljungbox

HERE = Path(__file__).resolve().parent
DESK = HERE.parent
V1DIR = DESK / "가설검정_주제1_공시영향크기"
OUT = HERE / "결과"
OUT.mkdir(exist_ok=True)
TB = HERE / "트랙B_겹침분리_2023"
B_REPS = 2000
RNG = np.random.default_rng(20261122)

spec = importlib.util.spec_from_file_location("v1", V1DIR / "검정_주제1.py")
v1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v1)

LOG = []


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.append(s)


# ---------------------------------------------------------------------------
# 가정 강건 검정 도구
# ---------------------------------------------------------------------------
def portfolio(y, dates):
    """공시일 포트폴리오: 같은 날 사건 평균 → 날짜 계열. HAC t, Ljung-Box, 분포 진단, Wilcoxon, 부호검정."""
    s = pd.Series(np.asarray(y, float), index=pd.DatetimeIndex(dates)).dropna()
    m = s.groupby(level=0).mean().sort_index()
    X = np.ones((len(m), 1))
    fit = sm.OLS(m.values, X).fit(cov_type="HAC", cov_kwds={"maxlags": 5})
    t = float(fit.tvalues[0])
    lb = acorr_ljungbox(m.values, lags=[10], return_df=True)["lb_pvalue"].iloc[0]
    pos = int((m > 0).sum()); nz = int((m != 0).sum())
    return {"날짜수": len(m), "포트폴리오평균": float(m.mean()), "HAC_t": t, "HAC_p": v1.one_sided(t, float(fit.pvalues[0])),
            "LjungBox10_p": float(lb), "날짜계열_왜도": float(stats.skew(m)), "날짜계열_초과첨도": float(stats.kurtosis(m)),
            "날짜계열_JB_p": float(stats.jarque_bera(m).pvalue),
            "Wilcoxon_p": float(stats.wilcoxon(m, alternative="greater").pvalue),
            "부호검정_p": float(stats.binomtest(pos, nz, 0.5, alternative="greater").pvalue)}


def date_boot_mean(y, dates, reps=B_REPS):
    """공시일 묶음 부트스트랩: 날짜를 복원추출, 사건 가중 평균의 분포. 단측 p = P(중심화 통계 ≥ 관측)."""
    df = pd.DataFrame({"y": np.asarray(y, float), "d": pd.DatetimeIndex(dates)}).dropna()
    g = df.groupby("d")["y"].agg(["sum", "count"])
    S, C = g["sum"].to_numpy(), g["count"].to_numpy()
    obs = S.sum() / C.sum()
    idx = RNG.integers(0, len(S), size=(reps, len(S)))
    bm = S[idx].sum(1) / C[idx].sum(1)
    p = float((np.sum(bm - obs >= obs) + 1) / (reps + 1))
    return {"부트_평균": float(obs), "부트_95CI": [float(np.quantile(bm, .025)), float(np.quantile(bm, .975))], "부트_p": p}


def date_boot_diff(y, grp, dates, reps=B_REPS):
    """두 집단 평균 차이(grp=1 − grp=0)의 공시일 묶음 부트스트랩 CI와 단측 p."""
    df = pd.DataFrame({"y": np.asarray(y, float), "g": np.asarray(grp, int), "d": pd.DatetimeIndex(dates)}).dropna()
    agg = df.groupby(["d", "g"])["y"].agg(["sum", "count"]).unstack(fill_value=0)
    S1, C1 = agg[("sum", 1)].to_numpy(), agg[("count", 1)].to_numpy()
    S0, C0 = agg[("sum", 0)].to_numpy(), agg[("count", 0)].to_numpy()
    obs = S1.sum() / C1.sum() - S0.sum() / C0.sum()
    idx = RNG.integers(0, len(S1), size=(reps, len(S1)))
    bd = S1[idx].sum(1) / np.maximum(C1[idx].sum(1), 1) - S0[idx].sum(1) / np.maximum(C0[idx].sum(1), 1)
    p = float((np.sum(bd - obs >= obs) + 1) / (reps + 1))
    return {"부트_차이": float(obs), "부트_95CI": [float(np.quantile(bd, .025)), float(np.quantile(bd, .975))], "부트_p": p}


def perm_within_month(y, labels, dates, stat, reps=B_REPS):
    """같은 달 안에서만 라벨을 섞는 층화 순열 검정. stat(y, labels) 큰 쪽이 대립. p = (1+#≥obs)/(1+reps)."""
    y = np.asarray(y, float); lab = np.asarray(labels)
    ok = ~np.isnan(y)
    y, lab = y[ok], lab[ok]
    mon = pd.DatetimeIndex(np.asarray(dates)[ok]).to_period("M").astype(str)
    blocks = [np.where(mon == m)[0] for m in np.unique(mon)]
    obs = stat(y, lab)
    cnt = 0
    for _ in range(reps):
        L = lab.copy()
        for b in blocks:
            if len(b) > 1:
                L[b] = L[RNG.permutation(b)]
        if stat(y, L) >= obs:
            cnt += 1
    return float(obs), float((cnt + 1) / (reps + 1))


def ssb(y, lab):
    codes, inv = np.unique(lab, return_inverse=True)
    n = np.bincount(inv); s = np.bincount(inv, weights=y)
    mu = y.mean()
    return float(np.sum(n * (s / n - mu) ** 2))


def mean_diff(y, lab):
    lab = np.asarray(lab).astype(int)
    return float(y[lab == 1].mean() - y[lab == 0].mean())


# ---------------------------------------------------------------------------
# 트랙 A
# ---------------------------------------------------------------------------
def track_a(ev):
    inper = ev["event_date"].between(v1.START, v1.END)
    base = ev[inper & ev["clean"]]
    main_r, E, H = v1.run(base, "전체 200", detail=True)
    T = v1.per_type(E, H)
    A = v1.assumptions(E)
    keys = {"H1": "H1_p", "H1-b": "H1b_p", "H2": "H2_p", "H3": "H3_p", "H3-b": "H3b_p", "H4": "H4_p", "H5": "H5_p"}
    holm = v1.holm({h: main_r[k] for h, k in keys.items()})

    X = {}
    g = E["event_date"].values
    # H1
    D_ = (E["V"] - E["Vplac"]).values
    X["H1"] = portfolio(D_, g) | date_boot_mean(D_, g)
    # H1-b
    X["H1-b"] = portfolio(E["SAV"].values, g) | date_boot_mean(E["SAV"].values, g)
    # H2
    Dd = E[E["sgn"].notna()]
    S = (Dd["sgn"] * Dd["SCAR"]).values
    X["H2"] = portfolio(S, Dd["event_date"].values) | date_boot_mean(S, Dd["event_date"].values)
    # H3: 층화 순열(SSB) + Levene
    obs, pp = perm_within_month(H["CAR"].values, H["cell"].values, H["event_date"].values, ssb)
    lev = stats.levene(*[H.loc[H["cell"] == c, "CAR"].values for c in H["cell"].unique()], center="median")
    X["H3"] = {"순열_SSB": obs, "순열_p": pp, "Levene_p": float(lev.pvalue),
               "참고": "Levene p<0.05면 등분산 아님 → 주 검정은 이분산 강건 군집 Wald·순열로 본다"}
    # H3-b
    G = E[E["exp"].isin(["+", "−", "-", "0"])]
    Dg = (G["V"] - G["Vplac"]).values
    lab = G["exp"].ne("0").astype(int).values
    obs, pp = perm_within_month(Dg, lab, G["event_date"].values, mean_diff)
    X["H3-b"] = {"순열_차이": obs, "순열_p": pp} | date_boot_diff(Dg, lab, G["event_date"].values)
    # H4
    P = E[E["cell"].isin(["EARN_DN", "EARN_UP"])]
    M = (P["sgn"] * P["CAR"]).values
    dn = P["cell"].eq("EARN_DN").astype(int).values
    obs, pp = perm_within_month(M, dn, P["event_date"].values, mean_diff)
    X["H4"] = {"순열_차이": obs, "순열_p": pp} | date_boot_diff(M, dn, P["event_date"].values)
    # H5
    Hh = H.copy()
    Hh["E"] = Hh["SCAR"] - Hh.groupby("cell")["SCAR"].transform("mean")
    Q = (Hh["E"] ** 2 - Hh["Vplac"]).values
    X["H5"] = portfolio(Q, Hh["event_date"].values) | date_boot_mean(Q, Hh["event_date"].values)

    # 가정 강건 판정
    verdict = {}
    for h in keys:
        x = X[h]
        ps = [v for k, v in x.items() if k.endswith("_p") and k not in ("LjungBox10_p", "날짜계열_JB_p", "Levene_p")]
        main_ok = holm[h] < 0.05
        allok = all(p < 0.05 for p in ps)
        verdict[h] = {"주판정_Holm_p": holm[h], "주판정": "H0 기각" if main_ok else "H0 기각 못 함",
                      "추가검정_p": {k: v for k, v in x.items() if k.endswith("_p")},
                      "가정강건": ("가정 강건" if (main_ok and allok) else
                               "방법 의존" if main_ok else
                               ("모든 방법에서 기각 못 함" if not any(p < 0.05 for p in ps) else "방법 의존(주 판정은 기각 못 함)"))}

    # 표본 분할 재현 + 강건성(v1과 같은 변형)
    rows = []
    for name, sub, kw in [
        ("재현 51~200", base[base["rank_200"] > 50], {}), ("재현 1~50", base[base["rank_200"] <= 50], {}),
        ("2026 제외", ev[ev["event_date"].between(v1.START, "2025-12-31") & ev["clean"]], {}),
        ("2022 포함", ev[ev["event_date"].between("2022-01-01", v1.END) & ev["clean"]], {}),
        ("겹침=어떤 공시도 없음", ev[inper & ev["clean_any"]], {}), ("겹침창 ±2", ev[inper & ev["clean_w2"]], {}),
        ("1/99% 윈저화", base, {"wins": True}), ("시장모형", base, {"model": "mm"}), ("이중 군집", base, {"two_way": True})]:
        r, _, _ = v1.run(sub, name, **kw)
        rows.append({"변형": name, "사건": r["사건"], **{h: r[k] for h, k in keys.items()}})
    RB = pd.DataFrame(rows)
    return main_r, holm, X, verdict, T, A, RB, E


# ---------------------------------------------------------------------------
# 트랙 B·C
# ---------------------------------------------------------------------------
def track_bc(T):
    eff = pd.read_csv(TB / "4_유형별_깨끗한효과.csv")
    v1t = pd.read_csv(TB / "V1_주입시험.csv")
    v4t = pd.read_csv(TB / "V4_겹침단독분할.csv")
    ok1 = set(v1t.loc[v1t["회수율"].between(0.9, 1.1), "주입 셀"])
    ok4 = set(v4t.loc[v4t["z(분리−단독)"].abs() < 2, "셀"])
    eff["V1통과"] = eff["셀코드"].isin(ok1)
    eff["V4통과"] = eff["셀코드"].isin(ok4)
    eff["검증통과"] = eff["V1통과"] & eff["V4통과"] & (eff["사건수"] >= 50)
    eff = eff[eff["역할"].eq("분석")]
    a_cells = set(T["셀코드"])
    # 트랙 B: A에서 빠진 유형
    B = eff[~eff["셀코드"].isin(a_cells) & (eff["사건수"] >= 30)].copy()
    B["③효과(%p)"] = B["③효과"] * 100
    B["③SE(%p)"] = B["③SE"] * 100
    B["보고"] = np.where(B["검증통과"], "보완 보고(검증 통과·50건+)", np.where(B["사건수"] >= 50, "보류(검증 미통과)", "참고(30~49건)"))
    # 트랙 C
    C = T.merge(eff[["셀코드", "사건수", "③효과", "③SE", "검증통과"]], on="셀코드")
    C = C[C["검증통과"]].copy()
    C["B(%p)"] = C["③효과"] * 100
    C["B_SE(%p)"] = C["③SE"] * 100
    C["z(A−B)"] = (C["평균CAR(%p)"] - C["B(%p)"]) / np.sqrt(C["SE(%p)"] ** 2 + C["B_SE(%p)"] ** 2)
    rho = stats.spearmanr(C["평균CAR(%p)"], C["B(%p)"])
    c1_p = rho.pvalue / 2 if rho.statistic > 0 else 1 - rho.pvalue / 2
    share = float((C["z(A−B)"].abs() < 2).mean())
    Cs = {"공통유형": len(C), "spearman_rho": float(rho.statistic), "C1_단측p": float(c1_p), "C2_|z|<2_비율": share,
          "부호같은유형": int((np.sign(C["평균CAR(%p)"]) == np.sign(C["B(%p)"])).sum()),
          "판정": "두 방법 일치" if (c1_p < 0.05 and share >= 0.8) else "일치 근거 부족"}
    return B, C, Cs


def main():
    ev = pd.read_csv(V1DIR / "결과" / "사건_전체.csv", dtype={"stock_code": str}, parse_dates=["event_date"])
    for c in ("clean", "clean_any", "clean_w2"):
        ev[c] = ev[c].astype(str).eq("True")
    main_r, holm, X, verdict, T, A, RB, E = track_a(ev)
    T.to_csv(OUT / "A_유형별_결과.csv", index=False, encoding="utf-8-sig")
    RB.to_csv(OUT / "A_재현·강건성_p.csv", index=False, encoding="utf-8-sig")
    res = {"A_주결과": main_r, "A_Holm": holm, "A_가정강건검정": X, "A_판정": verdict, "A_가정점검": A}
    if (TB / "4_유형별_깨끗한효과.csv").exists():
        B, C, Cs = track_bc(T)
        B.to_csv(OUT / "B_보완_유형별.csv", index=False, encoding="utf-8-sig")
        C.to_csv(OUT / "C_두방법_비교.csv", index=False, encoding="utf-8-sig")
        res["C_일치"] = Cs
    else:
        log("[주의] 트랙 B 결과 없음 — 트랙 B·C 건너뜀")
    json.dump(res, open(OUT / "v2_결과.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)
    for h, v in verdict.items():
        log(h, v["주판정"], f"Holm p={v['주판정_Holm_p']:.3g}", v["가정강건"], {k: round(p, 4) for k, p in v["추가검정_p"].items()})
    if "C_일치" in res:
        log("C:", res["C_일치"])
    open(OUT / "실행로그.txt", "w", encoding="utf-8").write("\n".join(LOG))


if __name__ == "__main__":
    main()
