"""가설 4 (v3 주 검정) — 재무위험 상대점수와 공시로 인한 주가 변동(초과 변동성) 사이의 선형·비선형 관계

이 스크립트가 답하는 질문
  - 같은 공시 유형·같은 연도·비슷한 유동성에서 재무위험 점수가 다르면 공시 때 주가가 평소보다 더 크게(또는 덜) 움직이나?
    직선뿐 아니라 곡선·U자·문턱 등 어떤 형태라도.
입력: 결과/재무/사건_재무결합.csv (검정_최종200.py가 만든 가설 4 사건 — 공시 시점에 공개된 점수만)
출력: 결과/가설4_비선형/ (검정표·10분위표·강건성·판정)
규칙: ../00_사전고정_최종200.md 'v3 변경 기록' 2)
실행(리포 루트): python research/datasets_200/가설검정_4가설/재현코드/가설4_재무위험_비선형.py
"""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "결과" / "재무" / "사건_재무결합.csv"
OUT = HERE.parent / "결과" / "가설4_비선형"
OUT.mkdir(parents=True, exist_ok=True)
REPS = 2000


def rcs(x, k):
    K = len(k); pos = lambda u: np.clip(u, 0, None) ** 3
    cols = [x]
    for j in range(K - 2):
        cols.append(pos(x - k[j]) - pos(x - k[K - 2]) * (k[K - 1] - k[j]) / (k[K - 1] - k[K - 2])
                    + pos(x - k[K - 1]) * (k[K - 2] - k[j]) / (k[K - 1] - k[K - 2]))
    return np.column_stack(cols) / (k[-1] - k[0]) ** np.r_[0, [2] * (K - 2)]


def analyse(d, seed=20261124, reps=REPS, full=True):
    rng = np.random.default_rng(seed)
    d = d.copy()
    ctrl = pd.get_dummies(d[["cell", "year"]].astype(str), drop_first=True).astype(float)
    ctrl["LIQ"] = d["LIQ"].values
    ctrl = sm.add_constant(ctrl)
    groups = np.column_stack([pd.factorize(d["date"])[0], pd.factorize(d["corp_code"])[0]])
    strata = [np.where(d["strata"].values == s)[0] for s in d["strata"].unique()]

    def wald(y, extra, names, test):
        X = pd.concat([ctrl, pd.DataFrame(extra, columns=names, index=ctrl.index)], axis=1)
        r = sm.OLS(y, X).fit(cov_type="cluster", cov_kwds={"groups": groups})
        R = np.zeros((len(test), X.shape[1]))
        for i, n in enumerate(test):
            R[i, list(X.columns).index(n)] = 1
        w = r.wald_test(R, scalar=True)
        return float(w.statistic), len(test), float(w.pvalue), r

    resid = lambda v: v - sm.OLS(v, ctrl).fit().fittedvalues.values
    knots = np.percentile(d["X"], [5, 35, 65, 95])
    B = rcs(d["X"].values, knots)
    q5 = d.groupby("year")["X"].transform(lambda s: pd.qcut(s, 5, labels=False, duplicates="drop"))
    Q = pd.get_dummies(q5.astype(int), prefix="q", drop_first=True).astype(float)
    xc = ((d["X"] - d["X"].mean()) / 10).values
    out = {}
    for yname in (["XV", "ABSCAR"] if full else ["XV"]):
        y = d[yname].values.astype(float)
        s1, k1, p1, _ = wald(y, B, ["s1", "s2", "s3"], ["s1", "s2", "s3"])
        rows = [("M1 스플라인(곡선 전체) ★", s1, k1, p1, "")]
        rx, ry = resid(d["X"].values.astype(float)), resid(y)
        A = np.abs(rx[:, None] - rx[None, :]); A = A - A.mean(0) - A.mean(1)[:, None] + A.mean()
        Bm = np.abs(ry[:, None] - ry[None, :]); Bm = Bm - Bm.mean(0) - Bm.mean(1)[:, None] + Bm.mean()
        den = np.sqrt((A * A).mean() * (Bm * Bm).mean())
        dc = np.sqrt(max((A * Bm).mean(), 0) / den)
        rho = stats.spearmanr(rx, ry).statistic
        cs = cd_ = 0
        for _ in range(reps):
            p = np.arange(len(d))
            for ix in strata:
                p[ix] = rng.permutation(ix)
            if full and abs(stats.spearmanr(rx[p], ry).statistic) >= abs(rho): cs += 1
            if np.sqrt(max((A[np.ix_(p, p)] * Bm).mean(), 0) / den) >= dc: cd_ += 1
        if full:
            s1b, k1b, p1b, _ = wald(y, B, ["s1", "s2", "s3"], ["s2", "s3"])
            s2, k2, p2, _ = wald(y, Q.values, list(Q.columns), list(Q.columns))
            s3, k3, p3, r3 = wald(y, np.column_stack([xc, xc ** 2]), ["lin", "sq"], ["sq"])
            sl, kl, pl, rl = wald(y, xc[:, None], ["lin"], ["lin"])
            rows += [("M1b 비선형 부분만", s1b, k1b, p1b, ""),
                     ("M2 5분위 계단", s2, k2, p2, ""),
                     ("M3 2차항(U자)", s3, k3, p3, f"2차항 {r3.params['sq']:+.4f}"),
                     ("참고: 직선 기울기", sl, kl, pl, f"점수 10점당 {rl.params['lin']:+.4f}"),
                     ("M4 부분 Spearman(단조)", rho, None, (cs + 1) / (reps + 1), f"ρ = {rho:+.3f}")]
        rows.append(("M5 부분 거리상관(모든 형태) ★", dc, None, (cd_ + 1) / (reps + 1), f"dCor = {dc:.3f}"))
        out[yname] = pd.DataFrame(rows, columns=["방법", "통계량", "자유도", "p", "비고"])
        if full:
            d["_r"] = ry
            out[yname + "_10분위"] = d.assign(D10=pd.qcut(d["X"], 10, labels=False)).groupby("D10").agg(
                점수구간=("X", lambda s: f"{s.min():.0f}~{s.max():.0f}"), 사건=("X", "size"),
                통제후평균=("_r", "mean"), 원평균=(yname, "mean")).round(4)
    return out


def load():
    d = pd.read_csv(SRC, dtype={"stock_code": str, "corp_code": str})
    d = d[d["재무위험상대점수"].notna() & d["xv_0_1"].notna() & d["LIQ"].notna()].copy()
    d["X"], d["XV"], d["ABSCAR"] = d["재무위험상대점수"], d["xv_0_1"], d["CAR"].abs() * 100
    d["date"] = pd.to_datetime(d["event_date"])
    d["strata"] = d["cell"].astype(str) + "|" + d["year"].astype(str)
    return d


def main():
    d = load()
    print(f"[가설4 비선형] 사건 {len(d):,} · 기업 {d['corp_code'].nunique()} · 공시일 {d['date'].nunique()} · 유형 {d['cell'].nunique()}")
    res = analyse(d)
    for k, v in res.items():
        v.to_csv(OUT / f"{k}.csv", index="10분위" in k, encoding="utf-8-sig")
        print(f"\n[{k}]\n{v.to_string()}")
    rob = []
    W = d.copy(); lo, hi = W["XV"].quantile([.01, .99]); W["XV"] = W["XV"].clip(lo, hi)
    for name, sub in (("2026 제외", d[d["date"] <= "2025-12-31"]), ("시총 51~200위", d[d["rank_200"] > 50]),
                      ("시총 1~50위", d[d["rank_200"] <= 50]), ("XV 1/99% 윈저화", W)):
        r = analyse(sub, reps=1000, full=False)["XV"].set_index("방법")["p"]
        rob.append({"변형": name, "사건": len(sub), "M1_p": r.iloc[0], "M5_p": r.iloc[1]})
    rob = pd.DataFrame(rob); rob.to_csv(OUT / "강건성.csv", index=False, encoding="utf-8-sig")
    print("\n[강건성]\n" + rob.to_string(index=False))
    m = res["XV"].set_index("방법")["p"]
    summ = {"사건": len(d), "기업": int(d["corp_code"].nunique()),
            "M1_p": float(m["M1 스플라인(곡선 전체) ★"]), "M5_p": float(m["M5 부분 거리상관(모든 형태) ★"])}
    json.dump(summ, open(OUT / "요약.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return summ


if __name__ == "__main__":
    main()
