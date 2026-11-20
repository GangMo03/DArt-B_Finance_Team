#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ADR-024 Phase G. 경제적 정보 내용 재분류 · 소표본 보정 · 설명력/예측력 분리.

이 스크립트가 답하는 질문
  G2  문서 제목이 아니라 **경제적 내용**으로 나누면 칸이 어떻게 달라지나?
  G3  (2023~2025만) 경제적 요인이 반응을 갈랐나 — **소표본 보정 후에도**?
  G4  (2026-01~06, **단 1회**) 그 요인으로 새 공시의 방향을 맞힐 수 있나?

분류 공식·임계값·검정 방법은 **ADR-024에 계산 전 고정**했다. 결과를 보고 바꾸지 않는다.

**2026 데이터는 G4에서만 열린다.** G2·G3는 전부 2023~2025로만 돈다.

쓰는 법
    python src/analysis/advanced/g2_economic.py

근거: ADR-024 · ADR-023 · ADR-021(F2 추출) · ADR-015(공급계약 순환 주의)
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats as st  # noqa: E402

import common as C  # noqa: E402
from event_study import _cluster_test, assign_event_dates  # noqa: E402

TRAIN_START, TRAIN_END = pd.Timestamp("2023-01-01"), pd.Timestamp("2025-12-31")
TEST_END = pd.Timestamp("2026-06-30")
WILD_B, WILD_SEED = 9999, 20261120
BIG_PCT = 30.0            # 대폭/소폭 경계 — DART 손익구조 공시 의무 기준 (ADR-024 3-2)
MAJORITY_BASE = 0.612     # ADR-023에서 관측된 다수부호 기준선
MIN_N, MIN_FIRMS, MAX_TOP3 = 30, 10, 0.70

NUM = re.compile(r"-?[\d,]+(?:\.\d+)?")
R_CONTRACT_AMT = re.compile(r"계약금액")
R_CONTRACT_PCT = re.compile(r"매출액\s*대비")
R_OPI = re.compile(r"^-?\s*영업이익")
R_REV = re.compile(r"^-?\s*매출액")


def to_num(s):
    m = NUM.search(str(s or "").replace(" ", ""))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


# --------------------------------------------------------------------------- G2
def scan_econ(root: Path, want: dict) -> dict:
    """tables.jsonl 1회 스캔 — 공급계약 금액·매출액대비, 실적 영업이익(당기/전기)·매출액.

    실적은 **두 양식**을 모두 읽는다. 기존에 `판정불가` 280건이 나온 이유가
    `매출액또는손익구조30%이상변경` 양식을 안 읽어서였다(ADR-024 3-2).
      (a) 영업(잠정)실적:  | 영업이익 | 당해실적 | 당기 | 전기 | 전기대비% | 전년동기 | 전년동기대비% |
      (b) 손익구조변경:    | - 영업이익 | - 영업이익 | 당해사업연도 | 직전사업연도 | 증감금액 | 증감비율(%) |
    """
    out = defaultdict(dict)
    for line in open(root / "parsed" / "tables.jsonl", encoding="utf-8"):
        d = json.loads(line)
        r = d.get("rcept_no")
        cat = want.get(r)
        if cat is None:
            continue
        o = out[r]
        for raw in (d.get("markdown") or "").split("\n"):
            s = raw.strip()
            if not s.startswith("|"):
                continue
            p = [x.strip() for x in s.strip("|").split("|")]
            if len(p) < 3:
                continue
            if cat == "공급계약":
                if R_CONTRACT_AMT.search(p[1] if len(p) > 1 else ""):
                    v = to_num(p[2])
                    if v:
                        o.setdefault("계약금액", v)
                elif R_CONTRACT_PCT.search(p[1] if len(p) > 1 else ""):
                    v = to_num(p[2])
                    if v is not None:
                        o.setdefault("매출액대비", v)
            elif cat == "실적":
                lab0 = p[0]
                if R_OPI.match(lab0):
                    if "당해실적" in (p[1] if len(p) > 1 else ""):      # (a)
                        cur, prev = to_num(p[2]), (to_num(p[5]) if len(p) > 5 else None)
                        if cur is not None:
                            o.setdefault("영업이익_당기", cur)
                        if prev is not None:
                            o.setdefault("영업이익_전기", prev)
                        o.setdefault("양식", "잠정실적")
                    elif R_OPI.match(p[1] if len(p) > 1 else "") and len(p) >= 6:  # (b)
                        cur, prev = to_num(p[2]), to_num(p[3])
                        if cur is not None:
                            o.setdefault("영업이익_당기", cur)
                        if prev is not None:
                            o.setdefault("영업이익_전기", prev)
                        o.setdefault("양식", "손익구조변경")
                elif R_REV.match(lab0):
                    if "당해실적" in (p[1] if len(p) > 1 else "") and len(p) > 5:
                        v = to_num(p[5])
                        if v is not None:
                            o.setdefault("매출액_전기", v)
                    elif R_REV.match(p[1] if len(p) > 1 else "") and len(p) >= 4:
                        v = to_num(p[3])
                        if v is not None:
                            o.setdefault("매출액_전기", v)
    return dict(out)


def earnings_direction(cur, prev) -> tuple[str, float]:
    """ADR-024 3-2의 8분류. 반환 (분류, 증감률%)."""
    if cur is None or prev is None:
        return "판정불가", np.nan
    pct = (cur - prev) / abs(prev) * 100 if prev != 0 else np.nan
    if prev <= 0 and cur > 0:
        return "흑자전환", pct
    if prev > 0 and cur <= 0:
        return "적자전환", pct
    if prev <= 0 and cur <= 0:
        return ("적자확대" if cur < prev else "적자축소"), pct
    if pct >= BIG_PCT:
        return "대폭증가", pct
    if pct > 0:
        return "소폭증가", pct
    if pct > -BIG_PCT:
        return "소폭감소", pct
    return "대폭감소", pct


# --------------------------------------------------------------------------- 소표본 보정
def _cl_se(resid_by_g, XtXi, Xg_list, k):
    meat = np.zeros((k, k))
    for Xg, rg in zip(Xg_list, resid_by_g):
        s = Xg.T @ rg
        meat += np.outer(s, s)
    return XtXi @ meat @ XtXi


def wild_cluster_t(y: np.ndarray, X: np.ndarray, groups: np.ndarray, j: int,
                   B: int = WILD_B, seed: int = WILD_SEED) -> dict:
    """Wild Cluster Bootstrap-t — H0: beta_j = 0 (ADR-024 2절).

    Rademacher 가중치, **귀무가설을 건 제약 잔차**로 재표본한다. 기업 수가 20~35개면
    일반 군집 SE는 과대 기각한다(Cameron-Gelbach-Miller 2008). 제약 잔차를 쓰는 이유는
    비제약 잔차를 쓰면 귀무가 참일 때도 분포가 치우치기 때문이다.
    """
    n, k = X.shape
    uniq, gidx = np.unique(groups, return_inverse=True)
    G = len(uniq)
    rows = [np.where(gidx == g)[0] for g in range(G)]
    Xg_list = [X[r] for r in rows]

    def fit(yy):
        b = np.linalg.lstsq(X, yy, rcond=None)[0]
        e = yy - X @ b
        XtXi = np.linalg.pinv(X.T @ X)
        V = _cl_se([e[r] for r in rows], XtXi, Xg_list, k) * (G / max(G - 1, 1))
        se = np.sqrt(np.abs(np.diag(V)))
        return b, e, se

    b, _, se = fit(y)
    t_obs = b[j] / se[j] if se[j] > 0 else np.nan
    # 제약 모형: j열을 뺀 회귀
    keep = [c for c in range(k) if c != j]
    Xr = X[:, keep]
    br = np.linalg.lstsq(Xr, y, rcond=None)[0]
    fitted_r = Xr @ br
    er = y - fitted_r
    rng = np.random.default_rng(seed)
    cnt = 0
    for _ in range(B):
        w = rng.choice(np.array([-1.0, 1.0]), G)[gidx]
        ys = fitted_r + w * er
        bs, _, ses = fit(ys)
        ts = bs[j] / ses[j] if ses[j] > 0 else np.nan
        if np.isfinite(ts) and abs(ts) >= abs(t_obs) - 1e-12:
            cnt += 1
    return {"coef": float(b[j]), "se_cl": float(se[j]), "t": float(t_obs),
            "p_wild": (cnt + 1) / (B + 1), "G": G, "n": n}


def holm(p):
    p = np.asarray(p, float)
    m = len(p)
    order = np.argsort(p)
    adj = np.empty(m)
    run = 0.0
    for i, j in enumerate(order):
        run = max(run, (m - i) * p[j])
        adj[j] = min(run, 1.0)
    return adj


# --------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ADR-024 Phase G")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    ap.add_argument("--wild-b", type=int, default=WILD_B)
    a = ap.parse_args(argv)

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    repo = HERE.parents[2]
    print(f"데이터: {root}")

    d = C.load_panel(root, a.analysis, verbose=False)
    fs = pd.read_csv(root / "meta" / "filings_selected.csv", dtype=str)
    fs = fs[(fs["is_correction"].str.lower() != "true") & (fs["rcept_dt"] <= "20260831")]
    ft = pd.read_csv(root / "meta" / "filing_terms.csv", dtype={"rcept_no": str})
    fs = fs.merge(ft[["rcept_no", "증자방식", "자금조달목적_최대", "소각포함"]],
                  on="rcept_no", how="left")

    want = {r.rcept_no: r.category for r in fs.itertuples()
            if r.category in ("공급계약", "실적")}
    print(f"[G2] tables 스캔 ({len(want):,}건)")
    ex = scan_econ(root, want)

    # --- 경제적 방향·연속형
    rows = []
    for r in fs.itertuples():
        e = ex.get(r.rcept_no, {})
        nm = re.sub(r"^\[[^\]]*\]", "", str(r.report_nm))
        sub_pref = "자회사-" if re.search(r"종속회사|자회사", nm) else ""
        econ, imp, pct, form = None, np.nan, np.nan, ""
        if r.category == "공급계약":
            해지 = bool(re.search(r"해지|취소", nm))
            econ = f"{sub_pref}공급계약-{'해지' if 해지 else '신규체결'}"
            v = e.get("매출액대비")
            if v is not None:
                imp = -abs(v) if 해지 else v          # 해지는 음수 (ADR-024 3-1)
        elif r.category == "실적":
            cur, prev = e.get("영업이익_당기"), e.get("영업이익_전기")
            lab, pct = earnings_direction(cur, prev)
            econ = f"{sub_pref}실적-{lab}"
            form = e.get("양식", "")
            rev = e.get("매출액_전기")
            if cur is not None and prev is not None and rev:
                imp = (cur - prev) / abs(rev)         # 영업이익충격
        if econ:
            rows.append({"rcept_no": r.rcept_no, "corp_code": r.corp_code,
                         "rcept_dt": r.rcept_dt, "econ": econ, "중요도": imp,
                         "증감률": pct, "양식": form})
    E = pd.DataFrame(rows)
    rec = E[E["econ"].str.contains("실적")]
    print(f"  실적 {len(rec):,}건 중 판정불가 "
          f"{int(rec['econ'].str.contains('판정불가').sum()):,}건 "
          f"(복원 전 280건 → 이번 분류 기준)")

    cal = pd.DatetimeIndex(pd.read_csv(root / "market" / "calendar.csv")["date"].astype(str))
    E = assign_event_dates(E, cal.sort_values(), lag=0)
    E = E[E["event_pos"] >= 0]
    E["event_date"] = pd.to_datetime(E["event_date"])
    E["corp_code"] = E["corp_code"].astype(str)
    agg = E.groupby(["corp_code", "event_date"]).agg(
        econ=("econ", lambda s: s.iloc[0] if s.nunique() == 1 else None),
        중요도=("중요도", "mean"), 증감률=("증감률", "mean")).reset_index()
    n0 = len(d)
    d = d.merge(agg, on=["corp_code", "event_date"], how="left")
    assert len(d) == n0

    solo = d[(d["n_merged"] == 1) & d[C.MAIN_Y].notna()].copy()
    tr = solo[(solo["event_date"] >= TRAIN_START) & (solo["event_date"] <= TRAIN_END)].copy()
    print(f"  단독 사건 {len(solo):,} · 학습(2023~2025) {len(tr):,} "
          f"· econ 라벨 {int(tr['econ'].notna().sum()):,}")

    # ================= G3-1 표본 질 + 소표본 보정 =================
    print(f"[G3-1] 표본 질 + Wild CB-t (B={a.wild_b:,})")
    qrows = []
    for stp, g in tr[tr["econ"].notna()].groupby("econ"):
        x = pd.to_numeric(g[C.MAIN_Y], errors="coerce")
        g = g[x.notna()]
        x = x.dropna().to_numpy()
        if not len(x):
            continue
        firms = g["corp_code"].astype(str).to_numpy()
        n, G = len(x), len(np.unique(firms))
        vc = pd.Series(firms).value_counts()
        top3 = float(vc.head(3).sum() / n)
        _, mean, t_cl, p_cl, _ = _cluster_test(x, firms)
        w = (wild_cluster_t(x, np.ones((n, 1)), firms, 0, B=a.wild_b)
             if n >= MIN_N else {"p_wild": np.nan, "se_cl": np.nan})
        qrows.append({"하위유형": stp, "n": n, "기업수": G,
                      "기업당평균": n / G, "상위3사비중": top3,
                      "평균": mean, "중앙값": float(np.median(x)),
                      "t_군집": t_cl, "p_군집": p_cl, "p_wild": w["p_wild"],
                      "순환주의": "공급계약" in stp,
                      "표본질": ("충족" if n >= MIN_N and G >= MIN_FIRMS and top3 <= MAX_TOP3
                              else "미달")})
    Q = pd.DataFrame(qrows).sort_values("n", ascending=False)
    ok = Q[(Q["표본질"] == "충족") & Q["p_wild"].notna()].copy()
    if len(ok):
        ok["p_Holm"] = holm(ok["p_wild"].to_numpy())
        Q = Q.merge(ok[["하위유형", "p_Holm"]], on="하위유형", how="left")
    Q.to_csv(out / "g2_sample_quality.csv", index=False, encoding="utf-8-sig")

    # ================= G3-2 연속형 회귀 =================
    print("[G3-2] 연속형 × 재무위험 회귀 (Wild CB-t on 상호작용)")
    regs = []
    specs = [("공급계약", "중요도", "계약중요도"), ("실적", "중요도", "영업이익충격")]
    for fam_key, col, label in specs:
        for risk in ("log_debt", "icr_w"):
            g = tr[tr["econ"].str.contains(fam_key, na=False) & tr[col].notna()].copy()
            g = g.dropna(subset=[C.MAIN_Y, risk] + C.CONTROLS)
            if len(g) < MIN_N:
                continue
            g["_x"] = g[col].astype(float)
            g["_r"] = g[risk].astype(float)
            g["_xr"] = g["_x"] * g["_r"]
            cols = ["_x", "_r", "_xr"] + C.CONTROLS
            X = np.column_stack([np.ones(len(g))] + [g[c].astype(float).to_numpy()
                                                     for c in cols])
            y = g[C.MAIN_Y].astype(float).to_numpy()
            firms = g["corp_code"].astype(str).to_numpy()
            for jj, nm2 in ((1, label), (3, f"{label}×{risk}")):
                w = wild_cluster_t(y, X, firms, jj, B=a.wild_b)
                regs.append({"모형": f"{label} / {risk}", "항": nm2, **w})
    R = pd.DataFrame(regs)
    if len(R):
        R.to_csv(out / "g2_continuous_regression.csv", index=False, encoding="utf-8-sig")

    # ================= G4 예측력 (2026-01~06, 단 1회) =================
    print("[G4] 예측력 — 2026-01~06 (단 1회)")
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import GridSearchCV, TimeSeriesSplit
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.tree import DecisionTreeClassifier

    def featurize(df, cats):
        f = pd.DataFrame(index=df.index)
        f["중요도"] = df["중요도"].fillna(0.0)
        f["중요도_있음"] = df["중요도"].notna().astype(float)
        f["log_debt"] = df["log_debt"].fillna(df["log_debt"].median())
        f["icr_w"] = df["icr_w"].fillna(df["icr_w"].median())
        f["x_debt"] = f["중요도"] * f["log_debt"]
        f["CAR_pre"] = df["CAR_-5_-1"].fillna(0.0)
        for c in cats:
            f[f"d_{c}"] = (df["econ"] == c).astype(float)
        for c in sorted(df["category_group"].dropna().unique()):
            f[f"g_{c}"] = (df["category_group"] == c).astype(float)
        return f

    te = solo[(solo["event_date"] > TRAIN_END) & (solo["event_date"] <= TEST_END)].copy()
    cats = sorted(tr["econ"].dropna().unique())
    Xtr, ytr = featurize(tr, cats), (tr[C.MAIN_Y] > 0).astype(int)
    Xte, yte = featurize(te, cats), (te[C.MAIN_Y] > 0).astype(int)
    Xte = Xte.reindex(columns=Xtr.columns, fill_value=0.0)
    tscv = TimeSeriesSplit(n_splits=5)
    models = {
        "로지스틱(L2)": GridSearchCV(
            Pipeline([("s", StandardScaler()), ("m", LogisticRegression(max_iter=3000))]),
            {"m__C": [0.01, 0.1, 1, 10]}, cv=tscv, scoring="accuracy"),
        "결정트리(깊이3)": GridSearchCV(
            DecisionTreeClassifier(max_depth=3, random_state=WILD_SEED),
            {"min_samples_leaf": [20, 50, 100]}, cv=tscv, scoring="accuracy"),
    }
    prows = []
    for nm2, m in models.items():
        m.fit(Xtr, ytr)
        prob = m.predict_proba(Xte)[:, 1]
        pred = (prob > 0.5).astype(int)
        conf = np.abs(prob - 0.5)
        base_row = {"모형": nm2, "구간": "전체", "커버리지": 1.0,
                    "n": len(yte), "적중률": float((pred == yte).mean())}
        tmp = te.assign(_ok=(pred == yte).astype(float))
        ci = C.cluster_bootstrap_ci(tmp, "_ok", "mean")
        base_row.update({"ci_lo": ci["lo"], "ci_hi": ci["hi"]})
        prows.append(base_row)
        for frac in (0.20, 0.30, 0.50):
            k = max(int(round(len(conf) * frac)), 1)
            idx = np.argsort(-conf)[:k]
            sub = te.iloc[idx].assign(_ok=(pred[idx] == yte.iloc[idx]).astype(float))
            ci = C.cluster_bootstrap_ci(sub, "_ok", "mean")
            prows.append({"모형": nm2, "구간": f"확신도 상위 {int(frac * 100)}%",
                          "커버리지": k / len(conf), "n": k,
                          "적중률": float(sub["_ok"].mean()),
                          "ci_lo": ci["lo"], "ci_hi": ci["hi"]})
    P = pd.DataFrame(prows)
    P["기준선"] = MAJORITY_BASE
    P.to_csv(out / "g2_prediction.csv", index=False, encoding="utf-8-sig")

    # ================= 문서 =================
    doc = repo / "docs" / "analysis" / "경제정보-심화분석.md"
    doc.parent.mkdir(parents=True, exist_ok=True)
    L = ["# 경제적 정보 내용 기반 재분류 · 소표본 보정 · 예측 분리 검증 (Phase G)", "",
         "이 문서가 답하는 질문: **문서 제목이 아니라 투자자가 받아들이는 경제적 내용으로 "
         "나누면 무엇이 보이는가 — 그리고 소표본에서 그 결과를 믿어도 되는가.**", "",
         "- 작성 2026-11-20. 경모. 사전계획 "
         "[ADR-024](../decisions/ADR-024-경제정보-재분류와-소표본-보정.md) — "
         "**분류·임계값·검정을 계산 전에 커밋**했다. 사후 변경 없음.",
         f"- 설명력(G3)은 **2023~2025만**, 예측력(G4)은 **2026-01~06을 단 1회** 썼다.",
         "- 산출: `advanced/g2_sample_quality.csv` · `g2_continuous_regression.csv` · "
         "`g2_prediction.csv` · 스크립트 `src/analysis/advanced/g2_economic.py`", "",
         "---", "", "## 1. 표본 질과 소표본 보정 (2023~2025)", "",
         "`p_wild` = Wild Cluster Bootstrap-t (B=9,999, Rademacher, 귀무 제약 잔차). "
         "**이것이 주 p값**이고 일반 군집 p와 갈리면 보정 쪽을 따른다.", "",
         "| 하위유형 | n | 기업 | 기업당 | 상위3사 | 평균 | 중앙값 | 군집 p | **Wild p** | Holm p | 표본질 |",
         "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for _, r in Q.iterrows():
        pw = f"{r['p_wild']:.3f}" if r["p_wild"] == r["p_wild"] else "—"
        ph = (f"{r['p_Holm']:.3f}" if "p_Holm" in Q.columns and r.get("p_Holm") == r.get("p_Holm")
              else "—")
        warn = " ⚠순환" if r["순환주의"] else ""
        L.append(f"| {r['하위유형']}{warn} | {r['n']} | {r['기업수']} | {r['기업당평균']:.1f} | "
                 f"{r['상위3사비중']:.0%} | {r['평균'] * 100:+.2f}% | {r['중앙값'] * 100:+.2f}% | "
                 f"{r['p_군집']:.3f} | **{pw}** | {ph} | {r['표본질']} |")
    L += ["", "표본질 '충족' = n≥30 · 기업≥10 · 상위3사 비중≤70%. "
              "**기업당 평균이 높고 상위3사 비중이 크면 '여러 사건'이 아니라 '몇 기업의 반복'이다.**",
          "", "> ⚠순환: 공급계약은 ADR-015가 모형을 고를 때 쓴 표본이라 독립된 확인이 아니다.",
          "", "---", "", "## 2. 연속형 중요도 × 재무위험 회귀 (2023~2025)", ""]
    if len(R):
        L += ["| 모형 | 항 | 계수 | 군집 SE | t | **Wild p** | n | 기업 |",
              "|---|---|---:|---:|---:|---:|---:|---:|"]
        for _, r in R.iterrows():
            L.append(f"| {r['모형']} | {r['항']} | {r['coef']:+.5f} | {r['se_cl']:.5f} | "
                     f"{r['t']:+.2f} | **{r['p_wild']:.3f}** | {r['n']} | {r['G']} |")
        L += ["", "통제: `log_assets` · `roa_ytd` · `sigma_pre` · `CAR(−5,−1)`.", ""]
    else:
        L += ["연속형 변수를 붙인 표본이 30건에 못 미쳐 회귀를 돌리지 않았다.", ""]
    L += ["---", "", "## 3. 예측력 — 2026-01~06 (단 1회 평가)", "",
          f"목표는 CAR(0,+1)의 **부호**. 기준선은 ADR-023에서 관측된 다수부호 비율 "
          f"**{MAJORITY_BASE:.1%}**.", "",
          "| 모형 | 구간 | 커버리지 | n | 적중률 | 95% 구간 | 기준선 |",
          "|---|---|---:|---:|---:|---|---:|"]
    for _, r in P.iterrows():
        L.append(f"| {r['모형']} | {r['구간']} | {r['커버리지']:.0%} | {int(r['n'])} | "
                 f"**{r['적중률']:.1%}** | [{r['ci_lo']:.1%}, {r['ci_hi']:.1%}] | "
                 f"{r['기준선']:.1%} |")
    L += ["", "기권(abstain)한 공시에는 **방향을 말하지 않고 범위만 제시**한다 "
              "(작업 철칙 4 · E7 결론 유지).", "",
          "---", "", "## 4. 한계 — 지시 대비 못 한 것과 그 이유", "",
          "1. **공급계약 '계약 변경(증액/감액/기간연장)'은 표본에 0건이다.** 변경은 "
          "`[기재정정]`으로만 오고 정정공시는 제외 대상이다(ADR-023 2절). "
          "실측 2023~25: 체결 425 · 해지 12 · 변경 0. 3분류가 아니라 **2분류**가 됐다.",
          "2. **'장마감 후 공시 여부'는 만들 수 없다.** DART가 공시 시각을 주지 않는다"
          "(ADR-004). 만들어 내지 않고 피처에서 뺐다.",
          "3. **'시가총액 대비 규모'는 자산총계 대비로 대체했다.** `universe.csv`의 시총은 "
          "2026-10-30 한 장뿐이라 2023년 사건에 쓰면 미래 정보 누수다(ADR-018).",
          "4. **컨센서스 데이터가 없다.** '시장 예상치 상회/하회' 같은 표현을 쓰지 않았다 — "
          "우리가 아는 것은 전년 대비 변화뿐이다.",
          "5. **기업 집중도가 높은 칸이 많다.** 상위 3사 비중이 큰 칸은 사건 수가 많아도 "
          "독립 정보가 적다. 1절 표에서 같이 읽어야 한다.", ""]
    doc.write_text("\n".join(L), encoding="utf-8")

    json.dump({"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
               "wild_B": a.wild_b, "표본": {"단독": int(len(solo)), "학습": int(len(tr)),
                                          "평가": int(len(te))},
               "표본질": Q.to_dict("records"), "회귀": R.to_dict("records") if len(R) else [],
               "예측": P.to_dict("records"),
               "근거": "ADR-024 · ADR-023 · ADR-021 · ADR-015(순환)"},
              open(out / "g2_economic.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2,
              default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))

    cols = ["하위유형", "n", "기업수", "기업당평균", "상위3사비중", "평균", "p_군집", "p_wild", "표본질"]
    print("\n" + Q[Q["n"] >= MIN_N][cols].to_string(
        index=False, formatters={"기업당평균": "{:.1f}".format, "상위3사비중": "{:.0%}".format,
                                 "평균": "{:+.3%}".format, "p_군집": "{:.3f}".format,
                                 "p_wild": "{:.3f}".format}))
    if len(R):
        print("\n" + R.to_string(index=False, formatters={
            "coef": "{:+.5f}".format, "se_cl": "{:.5f}".format, "t": "{:+.2f}".format,
            "p_wild": "{:.3f}".format}))
    print("\n" + P.to_string(index=False, formatters={
        "커버리지": "{:.0%}".format, "적중률": "{:.1%}".format, "ci_lo": "{:.1%}".format,
        "ci_hi": "{:.1%}".format, "기준선": "{:.1%}".format}))
    print(f"\n문서: {doc}")
    return 0


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    raise SystemExit(main())
