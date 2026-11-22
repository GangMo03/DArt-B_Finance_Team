"""
최종 4가설 검정 — 공시마다 반응 크기·방향·지속시간이 다른가, 같은 유형이라도 재무상태에 따라 다른가

이 스크립트가 답하는 질문
  가설 1 크기: 유형마다 0~+1일 움직임 크기(XV)가 다른가
  가설 2 방향: 유형마다 오르는 비율(UP)이 다른가
  가설 3 지속: 유형마다 +2~+20일 추가 움직임(DRIFT)이 다른가 (보조: 정상 복귀일 SETTLE, +2~+10 변동성)
  가설 4 재무: 주제 3 사전 고정 검정(H13~H16) 결과를 그대로 읽는다

규칙: 00_사전고정_4가설.md. 사건 표는 주제 1(사건_전체.csv)·주제 2(사건별_시간경로.csv) 결과를 그대로 쓴다.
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
REPS = 2000
RNG = np.random.default_rng(20261125)
MIN_N = 30
LOG = []


def _imp(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


v1 = _imp("v1", DESK / "가설검정_주제1_공시영향크기" / "검정_주제1.py")
v2 = _imp("v2", DESK / "가설검정_주제1_v2" / "검정_주제1_v2.py")


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.append(s)


# ---------------------------------------------------------------------------
# 정상 복귀일(SETTLE) — 사건별 일별 경로가 필요해 새로 계산
# ---------------------------------------------------------------------------
def settle_days(D, ev):
    days, codes = D["days"], D["codes"]
    n, m = len(days), len(codes)
    ARdf = D["ar"]
    SD = ARdf.shift(30).rolling(221, min_periods=v1.MIN_EST).std().to_numpy()
    AR = ARdf.to_numpy()
    col = {c: i for i, c in enumerate(codes)}
    cls, role = D["cls"], D["role"]
    blockm = cls["cell"].map(lambda c: role.get(c, "") == "분석" or c.endswith("_?")) | cls["cell"].isin(v1.STRICT_CTL)
    blk = cls[blockm]
    B = np.zeros((n, m), bool)
    for s, g in blk.groupby("stock_code"):
        j = col.get(s)
        if j is None:
            continue
        for d in (-1, 0, 1):
            t = g["t"].to_numpy() + d
            t = t[(t >= 0) & (t < n)]
            B[t, j] = True
    by = {s: g[["t", "cell"]].to_numpy() for s, g in blk.groupby("stock_code")}
    ks = np.arange(0, 61)
    out = np.full(len(ev), np.nan)
    for idx, r in enumerate(ev.itertuples()):
        i = col.get(r.stock_code); t0 = int(r.t)
        if i is None or t0 + 60 >= n or not np.isfinite(SD[t0, i]) or SD[t0, i] <= 0:
            continue
        tau = t0 + ks
        a = AR[tau, i]; ze = a ** 2 / SD[t0, i] ** 2
        Z = AR[tau, :] ** 2 / SD[t0, :] ** 2
        okb = ~B[tau, :] & np.isfinite(Z); okb[:, i] = False
        bench = np.where(okb.sum(1) >= 20, np.nansum(np.where(okb, Z, 0), 1) / np.maximum(okb.sum(1), 1), np.nan)
        cont = np.zeros(len(ks), bool)
        oth = by.get(r.stock_code)
        if oth is not None:
            ot = oth[:, 0].astype(int); oc = oth[:, 1]
            ot = ot[~((ot == t0) & (oc == r.cell))]
            for d in (-1, 0, 1):
                cont |= np.isin(tau, ot + d)
        use = np.isfinite(ze) & np.isfinite(bench) & ~cont
        val = 57
        for k in range(2, 57):
            w = use[k:k + 5]
            if w.sum() >= 3 and ze[k:k + 5][w].sum() / bench[k:k + 5][w].sum() <= 1.1:
                val = k
                break
        out[idx] = val
    return out


# ---------------------------------------------------------------------------
# 유형 간 비교 검정 묶음
# ---------------------------------------------------------------------------
def wald_types(H, y, two_way=False):
    dmy = pd.get_dummies(H["cell"]).astype(float)
    g = pd.factorize(H["event_date"].values)[0]
    grp = np.column_stack([g, pd.factorize(H["stock_code"].values)[0]]) if two_way else g
    mod = sm.OLS(H[y].values, dmy.values).fit(cov_type="cluster", cov_kwds={"groups": grp})
    k = dmy.shape[1]
    R = np.zeros((k - 1, k))
    for i in range(k - 1):
        R[i, i], R[i, i + 1] = 1, -1
    w = mod.wald_test(R, use_f=False, scalar=True)
    return float(w.statistic), int(k - 1), float(w.pvalue)


def compare_types(E, y, two_way_main=False, binary=False, rank=True, label=""):
    d = E.dropna(subset=[y])
    cnt = d["cell"].value_counts()
    keep = cnt[cnt >= MIN_N].index
    H = d[d["cell"].isin(keep)].copy()
    res = {"측정": y, "유형수": int(len(keep)), "사건": len(H), "공시일": int(H["event_date"].nunique()),
           "빠진유형(30건미만)": int((cnt < MIN_N).sum())}
    if len(keep) < 5:
        res["판정메모"] = "30건 이상 유형이 5개 미만 — 검정 불가(표본 부족)"
        return res, H
    chi, df, p = wald_types(H, y, two_way=two_way_main)
    res.update({"주검정": "Wald(" + ("공시일·기업 이중 군집" if two_way_main else "공시일 군집") + ")", "chi2": chi, "df": df, "p": p})
    chi2, _, p2 = wald_types(H, y, two_way=True)
    res["이중군집_p"] = p2
    _, pp = v2.perm_within_month(H[y].values.astype(float), H["cell"].values, H["event_date"].values, v2.ssb, REPS)
    res["순열_p"] = pp
    groups = [H.loc[H["cell"] == c, y].values for c in keep]
    if binary:
        tab = pd.crosstab(H["cell"], H[y])
        c2 = stats.chi2_contingency(tab)
        res["카이제곱_p(독립가정)"] = float(c2.pvalue)
    elif rank:
        res["KruskalWallis_p(독립가정)"] = float(stats.kruskal(*groups).pvalue)
    res["Levene_p"] = float(stats.levene(*groups, center="median").pvalue) if not binary else None
    ss_t = ((H[y] - H[y].mean()) ** 2).sum()
    ss_b = H.groupby("cell")[y].apply(lambda x: len(x) * (x.mean() - H[y].mean()) ** 2).sum()
    res["eta2(유형이 설명하는 몫)"] = float(ss_b / ss_t) if ss_t > 0 else None
    return res, H


def type_table(H, y, null=0.0, describe_only=False):
    """유형별 표. null = 귀무 기준값(상승비율은 0.5). describe_only면 p·q를 계산하지 않는다(기준값이 의미 없을 때)."""
    rows = []
    for c, x in H.groupby("cell"):
        mu, se, t, p2, n, nd = v1.cl_mean(x[y].values.astype(float) - null, x["event_date"].values)
        mu += null
        rows.append({"셀코드": c, "유형": x["name"].iloc[0], "예상부호": x["exp"].iloc[0], "사건": n, "평균": mu, "SE": se,
                     "t": t, "p": p2, "중앙값": float(x[y].median()), "P10": float(x[y].quantile(.1)), "P90": float(x[y].quantile(.9))})
    T = pd.DataFrame(rows)
    if describe_only:
        return T.drop(columns=["t", "p"]).sort_values("평균", ascending=False)
    p = T["p"].values; o = np.argsort(p); m = len(p); q = np.empty(m)
    q[o] = np.minimum.accumulate((p[o] * m / np.arange(1, m + 1))[::-1])[::-1]
    T["q_BH"] = np.minimum(q, 1)
    return T.sort_values("평균", ascending=False)


def holm(ps):
    names = list(ps); p = np.array([ps[k] for k in names]); o = np.argsort(p); m = len(p)
    adj = np.empty(m); run = 0
    for r, i in enumerate(o):
        run = max(run, (m - r) * p[i]); adj[i] = min(run, 1)
    return dict(zip(names, adj))


def main():
    e1 = pd.read_csv(DESK / "가설검정_주제1_공시영향크기" / "결과" / "사건_전체.csv", dtype={"stock_code": str}, parse_dates=["event_date"])
    for c in ("clean", "clean_any"):
        e1[c] = e1[c].astype(str).eq("True")
    allper = e1[e1["event_date"].between(v1.START, v1.END)]
    e1 = allper[allper["clean"]].dropna(subset=["SCAR"])
    e2 = pd.read_csv(DESK / "가설검정_주제2_영향지속기간" / "결과" / "사건별_시간경로.csv", dtype={"stock_code": str})
    e2 = e2[["stock_code", "t", "cell", "xv_0_1", "scar_2_20", "scar_2_60", "xv_2_5", "xv_6_10"]]
    E = e1.merge(e2, on=["stock_code", "t", "cell"], how="left")
    E["XV"] = E["xv_0_1"]
    E["ABSCAR"] = E["CAR"].abs() * 100
    E["UP"] = (E["CAR"] > 0).astype(float)
    E["CARp"] = E["CAR"] * 100
    E["DRIFT"] = E["scar_2_20"]
    E["DRIFT60"] = E["scar_2_60"]
    E["XV210"] = E["xv_2_5"] * 4 / 9 + E["xv_6_10"] * 5 / 9
    log(f"[사건] 겹침 없는 사건 {len(E):,} (전체 분석기간 사건 {len(allper):,}의 {len(E)/len(allper):.0%})")

    D = v1.load()
    E["SETTLE"] = settle_days(D, E)
    E.to_csv(OUT / "사건_4가설.csv", index=False, encoding="utf-8-sig")

    # 표본 부족 보고
    full = allper["cell"].value_counts(); cl = E["cell"].value_counts()
    short = pd.DataFrame({"전체사건": full, "겹침없음": cl}).fillna(0).astype(int)
    short = short[(short["전체사건"] >= MIN_N) & (short["겹침없음"] < MIN_N)].sort_values("전체사건", ascending=False)
    short["이름"] = short.index.map(D["name"])
    short.to_csv(OUT / "표본부족_빠진유형.csv", encoding="utf-8-sig")
    log(f"[표본 부족] 전체로는 30건 이상인데 겹침 없는 공시로는 30건 미만이 된 유형 {len(short)}개")

    R = {}
    R["가설1"], H1 = compare_types(E, "XV")
    R["가설1_보조_|CAR|"], _ = compare_types(E, "ABSCAR")
    R["가설2"], H2 = compare_types(E, "UP", binary=True)
    R["가설2_보조_평균CAR"], H2b = compare_types(E, "CARp")
    R["가설3"], H3 = compare_types(E, "DRIFT", two_way_main=True)
    R["가설3_보조_+2~+60"], _ = compare_types(E, "DRIFT60", two_way_main=True)
    R["가설3_보조_정상복귀일"], H3s = compare_types(E, "SETTLE")
    R["가설3_보조_+2~+10변동성"], _ = compare_types(E, "XV210")
    # 정상 복귀일 기술
    s = E["SETTLE"].dropna()
    R["정상복귀일_분포"] = {"사건": int(len(s)), "중앙값": float(s.median()), "2일(+2부터정상)비율": float((s == 2).mean()),
                       "5일이내비율": float((s <= 5).mean()), "20일이내비율": float((s <= 20).mean()), "56일까지복귀못함비율": float((s == 57).mean())}

    # 가설 4: 주제 3 결과 그대로
    t3 = json.load(open(DESK / "가설검정_주제3_재무비율" / "결과" / "주결과.json", encoding="utf-8"))
    R["가설4"] = {h: {k: t3[h][k] for k in ("사건", "계수", "t", "p", "이중군집_p", "부트_95CI", "Holm_p") if k in t3[h]} for h in ("H13", "H14", "H15", "H16")}
    R["가설4"]["주제3_Holm_최소"] = float(min(t3["Holm"].values()))
    t = t3["H13"]["t"]
    R["가설4"]["참고_H13양측p(사후, 판정에 쓰지 않음)"] = float(2 * stats.norm.sf(abs(t)))

    # 판정
    prim = {"가설1": R["가설1"].get("p", np.nan), "가설2": R["가설2"].get("p", np.nan), "가설3": R["가설3"].get("p", np.nan),
            "가설4": R["가설4"]["주제3_Holm_최소"]}
    adj = holm(prim)
    verdict = {}
    for h in ("가설1", "가설2", "가설3"):
        x = R[h]; ok = adj[h] < 0.05
        others = [x.get("이중군집_p"), x.get("순열_p")]
        if ok:
            tag = "성립 · 가정 강건" if all(p < 0.05 for p in others) else "성립 · 방법 의존"
        else:
            tag = "불성립 · 모든 방법에서 같음" if not any(p < 0.05 for p in others) else "불성립 · 방법 의존"
        verdict[h] = {"Holm_p": adj[h], "판정": tag}
    verdict["가설4"] = {"Holm_p": adj["가설4"], "판정": "성립" if adj["가설4"] < 0.05 else "불성립 · 모든 방법에서 같음(주제 3)"}
    R["Holm"] = adj; R["판정"] = verdict

    # 강건성(주 검정)
    rob = []
    variants = [("기본", E), ("재현 51~200", E[E["rank_200"] > 50]), ("재현 1~50", E[E["rank_200"] <= 50]),
                ("2026 제외", E[E["event_date"] <= "2025-12-31"]), ("겹침=어떤 공시도 없음", E[E["clean_any"]])]
    for name, sub in variants:
        row = {"변형": name, "사건": len(sub)}
        for h, y, tw in (("가설1", "XV", False), ("가설2", "UP", False), ("가설3", "DRIFT", True)):
            r, _ = compare_types(sub, y, two_way_main=tw, binary=(y == "UP"), rank=False)
            row[f"{h}_유형수"] = r["유형수"]; row[f"{h}_p"] = r.get("p", np.nan)
        rob.append(row)
    sub = E.copy()
    for c in ("XV", "DRIFT"):
        lo, hi = sub[c].quantile([.01, .99]); sub[c] = sub[c].clip(lo, hi)
    row = {"변형": "1/99% 윈저화", "사건": len(sub)}
    for h, y, tw in (("가설1", "XV", False), ("가설2", "UP", False), ("가설3", "DRIFT", True)):
        r, _ = compare_types(sub, y, two_way_main=tw, binary=(y == "UP"), rank=False)
        row[f"{h}_유형수"] = r["유형수"]; row[f"{h}_p"] = r.get("p", np.nan)
    rob.append(row)
    RB = pd.DataFrame(rob)
    # 사후 점검(판정에 쓰지 않음): 유형을 하나씩 빼고 가설 2·3 주 검정 p
    loo = []
    for c in sorted(H3["cell"].unique()):
        r3, _ = compare_types(E[E["cell"] != c], "DRIFT", two_way_main=True, rank=False)
        r2, _ = compare_types(E[E["cell"] != c], "UP", binary=True, rank=False)
        loo.append({"뺀유형": c, "가설2_p": r2.get("p"), "가설3_p": r3.get("p")})
    pd.DataFrame(loo).to_csv(OUT / "사후_유형하나씩빼기.csv", index=False, encoding="utf-8-sig")
    RB.to_csv(OUT / "강건성.csv", index=False, encoding="utf-8-sig")

    type_table(H1, "XV").to_csv(OUT / "가설1_유형별_크기.csv", index=False, encoding="utf-8-sig")
    type_table(H1, "ABSCAR", describe_only=True).to_csv(OUT / "가설1_유형별_절대CAR.csv", index=False, encoding="utf-8-sig")
    type_table(H2, "UP", null=0.5).to_csv(OUT / "가설2_유형별_상승비율.csv", index=False, encoding="utf-8-sig")
    type_table(H2b, "CARp").to_csv(OUT / "가설2_유형별_평균CAR.csv", index=False, encoding="utf-8-sig")
    type_table(H3, "DRIFT").to_csv(OUT / "가설3_유형별_드리프트.csv", index=False, encoding="utf-8-sig")
    type_table(H3s, "SETTLE", describe_only=True).to_csv(OUT / "가설3_유형별_정상복귀일.csv", index=False, encoding="utf-8-sig")
    json.dump(R, open(OUT / "주결과.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1,
              default=lambda o: o.item() if isinstance(o, np.generic) else str(o))
    for k in ("가설1", "가설1_보조_|CAR|", "가설2", "가설2_보조_평균CAR", "가설3", "가설3_보조_+2~+60", "가설3_보조_정상복귀일", "가설3_보조_+2~+10변동성"):
        log(k, {a: (round(b, 5) if isinstance(b, float) else b) for a, b in R[k].items()})
    log("정상복귀일", R["정상복귀일_분포"]); log("가설4", R["가설4"]); log("판정", R["판정"])
    log(RB.round(5).to_string(index=False))
    open(OUT / "실행로그.txt", "w", encoding="utf-8").write("\n".join(LOG))


if __name__ == "__main__":
    main()
