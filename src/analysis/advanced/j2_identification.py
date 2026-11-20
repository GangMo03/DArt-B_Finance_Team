#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ADR-027 P1~P3. 식별력 검증 · 분포/꼬리 · 거래량 · 재무 3축 · Selective Prediction.

  P1  모형 4종 비교 · 윈도우 민감도 · 단독 vs 복합 · Placebo
  P2  분포(중앙값·IQR·q10·q90·P(CAR<−3%)) · 분위수회귀 · 비정상 거래량 · 4분면
  P3  재무 3축 프로파일 · Selective Prediction 3등급

**유의성을 찾으러 가지 않는다.** G1·G2·G5는 검정이 아니라 강건성·기술이다(ADR-027 3-2).
**2026-07 이후는 열지 않는다.**

쓰는 법
    python src/analysis/advanced/j2_identification.py

근거: ADR-027 · ADR-026 · ADR-015(모형) · ADR-016(단독 사건)
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import warnings
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import common as C  # noqa: E402
import h2_independence as H2  # noqa: E402
import i1_hierarchical as I1  # noqa: E402
import j1_diagnostics as J1  # noqa: E402
from event_study import _cluster_test  # noqa: E402

TRAIN_START, TRAIN_END = pd.Timestamp("2023-01-01"), pd.Timestamp("2025-12-31")
LOCK = pd.Timestamp("2026-06-30")
MODELS = {"주: 시장조정": "analysis_market_adj", "보조1: 시장모형": "analysis",
          "보조2: 알파0 시장모형": "analysis_market_beta"}
WINDOWS = ("CAR_0_0", "CAR_0_1", "CAR_0_2", "CAR_-1_1", "CAR_-5_-1", "CAR_0_5")
CRASH = -0.03


def incr_windows(root: Path, analysis: str) -> pd.DataFrame:
    """ar_panel에서 ADR-027 5절의 6개 창을 전부 만든다."""
    ar = pd.read_csv(root / analysis / "ar_panel.csv.gz",
                     dtype={"event_id": str, "rcept_no": str})
    ar["rel_day"] = pd.to_numeric(ar["rel_day"], errors="coerce")
    ar["ar"] = pd.to_numeric(ar["ar"], errors="coerce")
    out = {}
    for lo, hi in ((0, 0), (0, 1), (0, 2), (-1, 1), (-5, -1), (0, 5)):
        w = ar[(ar["rel_day"] >= lo) & (ar["rel_day"] <= hi)]
        g = w.groupby("event_id")["ar"].agg(["sum", "count"])
        full = hi - lo + 1
        s = g["sum"].where(g["count"] >= full)
        out[f"CAR_{lo}_{hi}"] = s
    return pd.DataFrame(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ADR-027 P1~P3")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    a = ap.parse_args(argv)
    warnings.filterwarnings("ignore")

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    repo = HERE.parents[2]
    print(f"데이터: {root}")
    d, solo = J1.build_panel(root, a.analysis)
    tr = solo[(solo["event_date"] >= TRAIN_START) & (solo["event_date"] <= TRAIN_END)].copy()
    print(f"  학습 {len(tr):,} · econ {int(tr['econ'].notna().sum()):,}")

    # ================= P1-1 모형 4종 =================
    print("[P1-1] 모형 비교")
    rows = []
    keys = tr[["corp_code", "event_date", "event_id", "econ"]].copy()
    for label, folder in MODELS.items():
        p = root / folder / "car_table.csv"
        if not p.exists():
            continue
        ct = pd.read_csv(p, dtype={"event_id": str, "corp_code": str})
        ct["event_date"] = pd.to_datetime(ct["event_date"])
        m = keys.merge(ct[["event_id", C.MAIN_Y]], on="event_id", how="left")
        for stp, g in m[m["econ"].notna()].groupby("econ"):
            x = pd.to_numeric(g[C.MAIN_Y], errors="coerce").dropna()
            if len(x) < 30:
                continue
            f = g.loc[x.index, "corp_code"].astype(str).to_numpy()
            _, mean, t, pv, G = _cluster_test(x.to_numpy(), f)
            X = np.ones((len(x), 1))
            w = I1.wild_t(x.to_numpy(), X, f, 0, B=1999)
            rows.append({"모형": label, "하위유형": stp, "n": len(x), "기업": G,
                         "평균": mean, "p_군집": pv, "p_wild": w["p"],
                         "부호": "+" if mean > 0 else "−"})
    MC = pd.DataFrame(rows)
    if len(MC):
        piv = MC.pivot_table(index="하위유형", columns="모형", values="평균")
        sign_ok = MC.groupby("하위유형")["부호"].nunique().eq(1)
        MC.to_csv(out / "j2_model_compare.csv", index=False, encoding="utf-8-sig")

    # ================= P1-2 윈도우 민감도 =================
    print("[P1-2] 윈도우 민감도")
    W = incr_windows(root, a.analysis)
    trw = tr.merge(W, left_on="event_id", right_index=True, how="left",
                   suffixes=("", "_w"))
    wrows = []
    for stp, g in trw[trw["econ"].notna()].groupby("econ"):
        if len(g) < 30:
            continue
        r = {"하위유형": stp, "n": len(g), "기업": int(g["corp_code"].nunique())}
        for w in WINDOWS:
            col = w if w in g else f"{w}_w"
            if col in g:
                x = pd.to_numeric(g[col], errors="coerce").dropna()
                r[w] = float(x.mean()) if len(x) else np.nan
        # 사전 반응과 사후 반응의 관계
        pre = pd.to_numeric(g.get("CAR_-5_-1"), errors="coerce")
        post = pd.to_numeric(g.get("CAR_0_1"), errors="coerce")
        ok = pre.notna() & post.notna()
        r["사전-사후 상관"] = float(np.corrcoef(pre[ok], post[ok])[0, 1]) if ok.sum() > 5 else np.nan
        wrows.append(r)
    WS = pd.DataFrame(wrows)
    WS.to_csv(out / "j2_window_sensitivity.csv", index=False, encoding="utf-8-sig")

    # ================= P1-3 단독 vs 복합 + Placebo =================
    print("[P1-3] 단독 vs 복합 · Placebo")
    allev = d[(d["event_date"] <= LOCK) & (d["event_date"] >= TRAIN_START)
              & (d["event_date"] <= TRAIN_END) & d[C.MAIN_Y].notna()].copy()
    brows = []
    for lab, sub in (("단독(n_merged=1)", allev[allev["n_merged"] == 1]),
                     ("복합(n_merged>1)", allev[allev["n_merged"] > 1])):
        for fam, g in sub.groupby("category_group"):
            if len(g) < 30:
                continue
            x = g[C.MAIN_Y].astype(float).to_numpy()
            _, mean, t, pv, G = _cluster_test(x, g["corp_code"].astype(str).to_numpy())
            brows.append({"표본": lab, "가족": fam, "n": len(g), "기업": G,
                          "평균": mean, "중앙값": float(np.median(x)), "p_군집": pv})
    BD = pd.DataFrame(brows)
    BD.to_csv(out / "j2_bundled.csv", index=False, encoding="utf-8-sig")
    # placebo.csv는 **사건별이 아니라 모형별 집계**다 (model, N, mean, t, p).
    pl = {}
    pp = root / a.analysis / "placebo.csv"
    if pp.exists():
        pdf = pd.read_csv(pp, encoding="utf-8-sig")
        if {"model", "N", "mean"} <= set(pdf.columns):
            r = pdf.iloc[0]
            pl = {"모형": str(r["model"]), "n": int(r["N"]), "평균": float(r["mean"]),
                  "t": float(r.get("t", np.nan)), "p": float(r.get("p", np.nan))}

    # ================= P2-1 분포·꼬리 =================
    print("[P2-1] 분포·꼬리 + 분위수회귀")
    drows = []
    for stp, g in tr[tr["econ"].notna()].groupby("econ"):
        x = pd.to_numeric(g[C.MAIN_Y], errors="coerce").dropna()
        if len(x) < 30:
            continue
        drows.append({"하위유형": stp, "n": len(x),
                      "기업": int(g.loc[x.index, "corp_code"].nunique()),
                      "중앙값": float(x.median()), "q25": float(x.quantile(0.25)),
                      "q75": float(x.quantile(0.75)), "q10": float(x.quantile(0.10)),
                      "q90": float(x.quantile(0.90)),
                      "P(CAR<-3%)": float((x < CRASH).mean()),
                      "IQR": float(x.quantile(0.75) - x.quantile(0.25))})
    DIST = pd.DataFrame(drows).sort_values("q10")
    DIST.to_csv(out / "j2_distribution.csv", index=False, encoding="utf-8-sig")
    # BH 보정 (G3) — 분위수회귀 log_debt 계수
    qrows = []
    qx = ["log_debt"] + C.CONTROLS
    for tau in (0.10, 0.50, 0.90):
        g = tr.dropna(subset=[C.MAIN_Y] + qx)
        q = I1.__dict__.get("cluster_boot_quantreg")
        try:
            import f3_retest as F3
            r = F3.cluster_boot_quantreg(g, C.MAIN_Y, qx, tau, b=999)
            qrows.append({"tau": tau, "coef": float(r.loc["log_debt", "coef"]),
                          "se": float(r.loc["log_debt", "se_boot"]),
                          "p": float(r.loc["log_debt", "p"]), "n": int(r["n"].iloc[0])})
        except Exception as ex:
            qrows.append({"tau": tau, "오류": f"{type(ex).__name__}"})
    QR = pd.DataFrame(qrows)
    if "p" in QR:
        rej, adj = C.bh_fdr(QR["p"].to_numpy(), q=0.05)
        QR["p_BH"], QR["BH_기각"] = adj, rej
    QR.to_csv(out / "j2_quantile_reg.csv", index=False, encoding="utf-8-sig")

    # ================= P2-2 비정상 거래량·변동성 =================
    print("[P2-2] 비정상 거래량 · 4분면")
    px = pd.read_csv(root / "market" / "prices.csv",
                     dtype={"stock_code": str})
    px["date"] = pd.to_datetime(px["date"])
    px["volume"] = pd.to_numeric(px["volume"], errors="coerce")
    px = px[px["volume"] > 0].copy()
    px["lv"] = np.log(px["volume"])
    px = px.sort_values(["stock_code", "date"])
    # 추정기간 [-250,-30] 평균 로그거래량 대비 사건일 초과분
    g = px.groupby("stock_code")["lv"]
    px["base"] = g.transform(lambda s: s.rolling(221, min_periods=120).mean().shift(30))
    px["avol"] = px["lv"] - px["base"]
    ev = tr[["corp_code", "stock_code", "event_date", "econ", C.MAIN_Y]].dropna(
        subset=["stock_code"]).copy()
    ev["stock_code"] = ev["stock_code"].astype(str).str.zfill(6)
    px_k = px[["stock_code", "date", "avol"]].rename(columns={"date": "event_date"})
    ev = ev.merge(px_k, on=["stock_code", "event_date"], how="left")
    ev = ev.dropna(subset=["avol"])
    ev["거래량증가"] = ev["avol"] > 0
    ev["주가상승"] = ev[C.MAIN_Y] > 0
    quad = (ev.groupby(["주가상승", "거래량증가"])
            .agg(n=(C.MAIN_Y, "size"), 평균CAR=(C.MAIN_Y, "mean"),
                 중앙값CAR=(C.MAIN_Y, "median"), 평균초과거래량=("avol", "mean"))
            .reset_index())
    quad["사분면"] = np.where(quad["주가상승"], "상승", "하락") + "×" + np.where(
        quad["거래량증가"], "거래량↑", "거래량↓")
    quad.to_csv(out / "j2_volume_quadrant.csv", index=False, encoding="utf-8-sig")

    # ================= P3-1 재무 3축 프로파일 =================
    print("[P3-1] 재무 3축 프로파일")
    ax = {"레버리지": "liab_to_assets", "상환능력": "icr_w", "유동성": "current_ratio"}
    prof = tr.dropna(subset=list(ax.values()) + [C.MAIN_Y]).copy()
    cuts = {}
    for nm, col in ax.items():
        med = float(prof[col].median())
        cuts[nm] = med
        # 레버리지는 높을수록 위험, 나머지는 낮을수록 위험
        hi_risk = prof[col] >= med if nm == "레버리지" else prof[col] < med
        prof[f"H_{nm}"] = np.where(hi_risk, "위험", "안전")
    prof["프로파일"] = (prof["H_레버리지"] + "/" + prof["H_상환능력"] + "/" + prof["H_유동성"])
    prows = []
    for key, g in prof.groupby("프로파일"):
        x = g[C.MAIN_Y].astype(float)
        _, mean, t, pv, G = _cluster_test(x.to_numpy(), g["corp_code"].astype(str).to_numpy())
        prows.append({"프로파일(레버리지/상환/유동)": key, "n": len(g), "기업": G,
                      "평균": mean, "중앙값": float(x.median()),
                      "q10": float(x.quantile(0.10)),
                      "P(CAR<-3%)": float((x < CRASH).mean()), "p_군집": pv,
                      "해석가능": len(g) >= 30 and G >= 10})
    PR = pd.DataFrame(prows).sort_values("q10")
    okp = PR[PR["해석가능"]]
    if len(okp):
        PR.loc[okp.index, "p_Holm"] = G2_holm(okp["p_군집"].to_numpy())
    PR.to_csv(out / "j2_risk_profile.csv", index=False, encoding="utf-8-sig")
    # 단일 변수 모형과 비교 (q10 분리도)
    single = {}
    for nm, col in ax.items():
        med = cuts[nm]
        hi = prof[prof[col] >= med][C.MAIN_Y] if nm == "레버리지" else prof[prof[col] < med][C.MAIN_Y]
        lo = prof[prof[col] < med][C.MAIN_Y] if nm == "레버리지" else prof[prof[col] >= med][C.MAIN_Y]
        single[nm] = {"위험 q10": float(hi.quantile(0.10)), "안전 q10": float(lo.quantile(0.10)),
                      "q10 격차": float(hi.quantile(0.10) - lo.quantile(0.10))}
    prof3 = {"3축 q10 최악": float(PR[PR["해석가능"]]["q10"].min()) if len(okp) else None,
             "3축 q10 최선": float(PR[PR["해석가능"]]["q10"].max()) if len(okp) else None}
    prof3["3축 q10 격차"] = ((prof3["3축 q10 최선"] - prof3["3축 q10 최악"])
                          if prof3["3축 q10 최악"] is not None else None)

    # ================= P3-2 Selective Prediction =================
    print("[P3-2] Selective Prediction 3등급")
    rel = {}
    for stp, g in tr[tr["econ"].notna()].groupby("econ"):
        if len(g) < 10:
            continue
        ind = H2.independence(g, C.MAIN_Y)
        ci = C.cluster_bootstrap_ci(g, C.MAIN_Y, "mean")
        alt = None
        rel[stp] = {**ind, **I1.caution(ind, (ci["lo"], ci["hi"]), alt)}
    grade = {}
    for stp, r in rel.items():
        # ADR-027 6절: C는 **주의 높음 OR n<30 OR N_eff<10**. N_eff 조건을 B에서도
        # 걸러야 한다 — 기업 1곳짜리 유형이 '보통'으로 분류돼 B로 새어 나갔다.
        if r["n"] < 30 or r["N_eff"] < 10 or r["주의수준"] == "높음":
            grade[stp] = "C. 판단 유보"
        elif r["주의수준"] == "낮음":
            grade[stp] = "A. 판단 가능"
        else:
            grade[stp] = "B. 제한적 판단"
    te = solo[(solo["event_date"] > TRAIN_END) & (solo["event_date"] <= LOCK)
              & solo["econ"].notna()].copy()
    te["등급"] = te["econ"].map(grade).fillna("C. 판단 유보")
    sign_map = tr[tr["econ"].notna()].groupby("econ")[C.MAIN_Y].median().apply(np.sign)
    te["예측부호"] = te["econ"].map(sign_map)
    te["맞음"] = (np.sign(te[C.MAIN_Y]) == te["예측부호"]).astype(float)
    srows = []
    order = ["A. 판단 가능", "B. 제한적 판단", "C. 판단 유보"]
    for lv in order:
        g = te[te["등급"] == lv]
        if not len(g):
            continue
        ci = C.cluster_bootstrap_ci(g.assign(_a=g["맞음"]), "_a", "mean")
        srows.append({"등급": lv, "n": len(g), "커버리지": len(g) / len(te),
                      "적중률": float(g["맞음"].mean()),
                      "ci_lo": ci["lo"], "ci_hi": ci["hi"],
                      "P(CAR<-3%)": float((g[C.MAIN_Y] < CRASH).mean()),
                      "Brier": float(np.mean((g["맞음"] - g["맞음"].mean()) ** 2))})
    # Risk-Coverage: A → A+B → A+B+C
    for i in range(1, len(order) + 1):
        g = te[te["등급"].isin(order[:i])]
        if not len(g):
            continue
        srows.append({"등급": f"누적 {'+'.join(o[0] for o in order[:i])}", "n": len(g),
                      "커버리지": len(g) / len(te), "적중률": float(g["맞음"].mean()),
                      "ci_lo": np.nan, "ci_hi": np.nan,
                      "P(CAR<-3%)": float((g[C.MAIN_Y] < CRASH).mean()), "Brier": np.nan})
    SEL = pd.DataFrame(srows)
    SEL["다수부호기준선"] = float(max((te[C.MAIN_Y] > 0).mean(), (te[C.MAIN_Y] < 0).mean()))
    SEL.to_csv(out / "j2_selective.csv", index=False, encoding="utf-8-sig")
    json.dump({"등급표": grade}, open(out / "j2_grades.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    res = {"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
           "모형비교": MC.to_dict("records") if len(MC) else [],
           "윈도우": WS.to_dict("records"), "단독복합": BD.to_dict("records"),
           "placebo": pl, "분포": DIST.to_dict("records"),
           "분위수회귀": QR.to_dict("records"), "4분면": quad.to_dict("records"),
           "재무3축": PR.to_dict("records"), "단일축비교": single, "3축격차": prof3,
           "등급": grade, "selective": SEL.to_dict("records"),
           "근거": "ADR-027"}
    json.dump(res, open(out / "j2_identification.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2,
              default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))

    print("\n[모형비교 부호 일치]")
    if len(MC):
        pv = MC.pivot_table(index="하위유형", columns="모형", values="평균")
        print(pv.to_string(float_format=lambda v: f"{v * 100:+.2f}%"))
        agree = MC.groupby("하위유형")["부호"].nunique()
        print("부호 전부 일치한 유형:", int((agree == 1).sum()), "/", len(agree))
    print("\n[윈도우]"); print(WS.to_string(index=False, float_format=lambda v: f"{v:+.4f}"))
    print("\n[단독vs복합]"); print(BD.to_string(index=False, formatters={
        "평균": "{:+.3%}".format, "중앙값": "{:+.3%}".format, "p_군집": "{:.3f}".format}))
    print("placebo:", pl)
    print("\n[분포]"); print(DIST.to_string(index=False, formatters={
        c: "{:+.2%}".format for c in ("중앙값", "q25", "q75", "q10", "q90", "IQR")} | {
        "P(CAR<-3%)": "{:.1%}".format}))
    print("\n[분위수회귀]"); print(QR.to_string(index=False))
    print("\n[4분면]"); print(quad[["사분면", "n", "평균CAR", "중앙값CAR", "평균초과거래량"]].to_string(
        index=False, formatters={"평균CAR": "{:+.3%}".format, "중앙값CAR": "{:+.3%}".format,
                                 "평균초과거래량": "{:+.3f}".format}))
    print("\n[재무3축]"); print(PR.to_string(index=False, formatters={
        "평균": "{:+.3%}".format, "중앙값": "{:+.3%}".format, "q10": "{:+.2%}".format,
        "P(CAR<-3%)": "{:.1%}".format, "p_군집": "{:.3f}".format}))
    print(" 단일축 q10 격차:", {k: round(v["q10 격차"], 5) for k, v in single.items()})
    print(" 3축 q10 격차:", round(prof3["3축 q10 격차"], 5) if prof3["3축 q10 격차"] else None)
    print("\n[Selective]"); print(SEL.to_string(index=False, formatters={
        "커버리지": "{:.0%}".format, "적중률": "{:.1%}".format,
        "P(CAR<-3%)": "{:.1%}".format}))
    print("\n등급 배정:", json.dumps(grade, ensure_ascii=False))
    return 0


def G2_holm(p):
    import g2_economic as G2
    return G2.holm(p)


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    raise SystemExit(main())
