#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ADR-028 STEP 2~3. 거래량 순환성 제거 · 하방 꼬리위험 독립 검정 · OOS 보정.

  STEP 2  `AVOL₀`(공시 당일 비정상 거래량)를 **설명변수**로 두고 **이후** 결과를 본다.
          기존 [CAR 부호 × 거래량] 4분면은 **CAR 부호로 집단을 나눠 CAR을 보는 순환 설계**라 폐기.
  STEP 3  하위유형·복합 여부별 `P(CAR<−3%)` 격차를 Wild CB-t로 검정하고,
          2023~2025로 정한 고/저위험군이 2026-01~06에서도 유지되는지 본다.

판정은 **기업 단위 Wild Cluster Bootstrap-t (B=9,999)** 로만 한다 — 꼬리가 두꺼운 변수에서
해석적 t 근사가 깨지는 것을 ADR-027 D1에서 확인했다.

**2026-07 이후는 열지 않는다.**

쓰는 법
    python src/analysis/advanced/k1_volume_tail.py

근거: ADR-028 · ADR-027(D1 Wild) · ADR-016(단독 사건)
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
import i1_hierarchical as I1  # noqa: E402
import j1_diagnostics as J1  # noqa: E402

TRAIN_START, TRAIN_END = pd.Timestamp("2023-01-01"), pd.Timestamp("2025-12-31")
LOCK = pd.Timestamp("2026-06-30")
CRASH = -0.03
CTRL = ["is_bundled_f", "log_assets", "log_debt", "sigma_pre"]


def avol_and_post(root: Path, analysis: str, ev: pd.DataFrame) -> pd.DataFrame:
    """공시 당일 `AVOL₀`, 이후 변동성 `Vol(+2,+5)`, 증분 `CAR(+2,+5)`, `|AR₀|`.

    `AVOL₀ = log(거래량) − 추정기간[−250,−30] 평균 log(거래량)` (ADR-028 5절).
    """
    ar = pd.read_csv(root / analysis / "ar_panel.csv.gz",
                     dtype={"event_id": str, "stock_code": str})
    ar["rel_day"] = pd.to_numeric(ar["rel_day"], errors="coerce")
    ar["ar"] = pd.to_numeric(ar["ar"], errors="coerce")
    ar["date"] = pd.to_datetime(ar["date"])
    # 증분 CAR(+2,+5)와 사후 변동성
    w = ar[(ar["rel_day"] >= 2) & (ar["rel_day"] <= 5)]
    g = w.groupby("event_id")["ar"].agg(["sum", "count", "std"])
    # **패널에 이미 `CAR_2_5`가 있다**(common.load_panel의 증분 창). 같은 이름으로
    # 조인하면 _x/_y로 갈라져 조용히 엉뚱한 열을 읽는다 — 접미사를 붙인다.
    post = pd.DataFrame({"CARpost_2_5": g["sum"].where(g["count"] >= 4),
                         "Volpost_2_5": g["std"].where(g["count"] >= 4)})
    a0 = ar[ar["rel_day"] == 0].set_index("event_id")["ar"].abs().rename("absAR0")
    post = post.join(a0)

    px = pd.read_csv(root / "market" / "prices.csv", dtype={"stock_code": str})
    px["date"] = pd.to_datetime(px["date"])
    px["volume"] = pd.to_numeric(px["volume"], errors="coerce")
    px = px[px["volume"] > 0].copy()
    px["lv"] = np.log(px["volume"])
    px = px.sort_values(["stock_code", "date"])
    px["base"] = px.groupby("stock_code")["lv"].transform(
        lambda s: s.rolling(221, min_periods=120).mean().shift(30))
    px["AVOL0"] = px["lv"] - px["base"]
    k = px[["stock_code", "date", "AVOL0"]].rename(columns={"date": "event_date"})
    ev = ev.copy()
    ev["stock_code"] = ev["stock_code"].astype(str).str.zfill(6)
    ev = ev.merge(k, on=["stock_code", "event_date"], how="left")
    return ev.merge(post, left_on="event_id", right_index=True, how="left")


def wild_row(df, y, x, label, b=9999):
    g = df.dropna(subset=[y, "AVOL0"] + CTRL).copy()
    if len(g) < 40:
        return None
    X = np.column_stack([np.ones(len(g)), g["AVOL0"].astype(float).to_numpy()]
                        + [g[c].astype(float).to_numpy() for c in CTRL])
    r = I1.wild_t(g[y].astype(float).to_numpy(), X,
                  g["corp_code"].astype(str).to_numpy(), 1, B=b)
    return {"모형": label, "종속변수": y, **r}


def crash_gap_test(df, key, b=9999):
    """두 집단의 `P(CAR<−3%)` 격차를 기업 군집 Wild로 검정 (더미 회귀)."""
    g = df.dropna(subset=[C.MAIN_Y]).copy()
    g["_crash"] = (g[C.MAIN_Y] < CRASH).astype(float)
    g["_k"] = g[key].astype(float)
    if g["_k"].nunique() < 2 or len(g) < 40:
        return None
    X = np.column_stack([np.ones(len(g)), g["_k"].to_numpy(),
                         g["log_assets"].fillna(g["log_assets"].median()).to_numpy(),
                         g["sigma_pre"].fillna(g["sigma_pre"].median()).to_numpy()])
    r = I1.wild_t(g["_crash"].to_numpy(), X, g["corp_code"].astype(str).to_numpy(), 1, B=b)
    hi = float(g.loc[g["_k"] == 1, "_crash"].mean())
    lo = float(g.loc[g["_k"] == 0, "_crash"].mean())
    return {**r, "집단1_급락률": hi, "집단0_급락률": lo, "격차": hi - lo}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ADR-028 STEP 2~3")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    ap.add_argument("--b", type=int, default=9999)
    a = ap.parse_args(argv)
    warnings.filterwarnings("ignore")

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    repo = HERE.parents[2]
    print(f"데이터: {root}")
    d, solo = J1.build_panel(root, a.analysis)
    # 복합 여부는 **전체 사건**에서 본다 (solo는 단독만 남긴 표본이다)
    allev = d[(d["event_date"] <= LOCK) & d[C.MAIN_Y].notna()].copy()
    allev["is_bundled_f"] = (allev["n_merged"] > 1).astype(float)
    allev = avol_and_post(root, a.analysis, allev)
    tr = allev[(allev["event_date"] >= TRAIN_START) & (allev["event_date"] <= TRAIN_END)].copy()
    te = allev[allev["event_date"] > TRAIN_END].copy()
    print(f"  학습 {len(tr):,} · 평가(2026-01~06) {len(te):,} · "
          f"AVOL0 있는 건 {int(tr['AVOL0'].notna().sum()):,}")

    # ================= STEP 2 =================
    print(f"[STEP 2] 거래량 순환성 제거 (Wild B={a.b:,})")
    tr["crash_post"] = (tr["CARpost_2_5"] < CRASH).astype(float)
    rows = []
    for y, lab in (("CARpost_2_5", "V1 지연 반응"), ("Volpost_2_5", "V2 후속 변동성"),
                   ("crash_post", "V3 후속 급락"), ("absAR0", "V4 동시 충격 |AR₀|")):
        r = wild_row(tr, y, "AVOL0", lab, b=a.b)
        if r:
            rows.append(r)
    V = pd.DataFrame(rows)
    V.to_csv(out / "k1_volume.csv", index=False, encoding="utf-8-sig")

    # ================= STEP 3-1 꼬리위험 격차 검정 =================
    print("[STEP 3-1] 꼬리위험 격차 Wild 검정")
    trs = tr[tr["econ"].notna()].copy()
    tests = []
    # (a) 실적 vs 공급계약
    sub = trs[trs["econ"].str.startswith(("실적-", "공급계약-"), na=False)].copy()
    sub["_k"] = sub["econ"].str.startswith("실적-").astype(float)
    r = crash_gap_test(sub, "_k", b=a.b)
    if r:
        tests.append({"검정": "실적 vs 공급계약", **r})
    # (b) 단독 vs 복합
    r = crash_gap_test(tr.assign(_k=tr["is_bundled_f"]), "_k", b=a.b)
    if r:
        tests.append({"검정": "복합 vs 단독", **r})
    T = pd.DataFrame(tests)
    if len(T):
        T.to_csv(out / "k1_tail_tests.csv", index=False, encoding="utf-8-sig")

    # ================= STEP 3-2 OOS 보정 =================
    print("[STEP 3-2] 고/저위험군 OOS 보정")
    # 경계는 **2023~2025에서만** 정한다
    by_tr = trs.groupby("econ")[C.MAIN_Y].agg(
        n="size", 급락률=lambda s: float((s < CRASH).mean()),
        q10=lambda s: float(s.quantile(0.10)))
    big = by_tr[by_tr["n"] >= 30]
    cut = float(big["급락률"].median())
    hi_types = set(big[big["급락률"] >= cut].index)
    grp = {t: ("고위험군" if t in hi_types else "저위험군") for t in big.index}
    rows = []
    for period, df in (("학습 2023~2025", trs), ("평가 2026-01~06", te[te["econ"].notna()])):
        df = df[df["econ"].isin(grp)].copy()
        df["위험군"] = df["econ"].map(grp)
        for g_, sub2 in df.groupby("위험군"):
            x = sub2[C.MAIN_Y].dropna()
            if not len(x):
                continue
            rows.append({"구간": period, "위험군": g_, "n": len(x),
                         "기업": int(sub2["corp_code"].nunique()),
                         "급락률": float((x < CRASH).mean()),
                         "q10": float(x.quantile(0.10)),
                         "중앙값": float(x.median())})
    CAL = pd.DataFrame(rows)
    CAL.to_csv(out / "k1_calibration.csv", index=False, encoding="utf-8-sig")
    gaps = {}
    for period in CAL["구간"].unique():
        s = CAL[CAL["구간"] == period].set_index("위험군")
        if {"고위험군", "저위험군"} <= set(s.index):
            gaps[period] = {"급락률 격차": float(s.loc["고위험군", "급락률"] - s.loc["저위험군", "급락률"]),
                            "q10 격차": float(s.loc["고위험군", "q10"] - s.loc["저위험군", "q10"])}

    # 하위유형별 꼬리위험표 (에이전트가 읽는다)
    tail = by_tr[by_tr["n"] >= 30].copy()
    tail["위험군"] = [grp.get(t, "") for t in tail.index]
    tail.to_csv(out / "k1_tail_by_subtype.csv", encoding="utf-8-sig")

    res = {"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
           "표본": {"학습": len(tr), "평가": len(te), "상한": str(LOCK.date())},
           "거래량": V.to_dict("records"),
           "꼬리검정": T.to_dict("records") if len(T) else [],
           "보정": CAL.to_dict("records"), "격차": gaps,
           "위험군_경계_급락률": cut, "고위험군": sorted(hi_types),
           "하위유형_꼬리": tail.reset_index().to_dict("records"),
           "근거": "ADR-028 · ADR-027(D1) · ADR-016"}
    json.dump(res, open(out / "k1_volume_tail.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2,
              default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))

    print("\n[STEP 2]"); print(V[["모형", "종속변수", "coef", "se_cl", "t", "p", "n", "G"]]
                              .to_string(index=False, formatters={
                                  "coef": "{:+.5f}".format, "se_cl": "{:.5f}".format,
                                  "t": "{:+.2f}".format, "p": "{:.4f}".format}))
    if len(T):
        print("\n[STEP 3-1]"); print(T[["검정", "집단1_급락률", "집단0_급락률", "격차", "t", "p", "n", "G"]]
                                    .to_string(index=False, formatters={
                                        "집단1_급락률": "{:.1%}".format,
                                        "집단0_급락률": "{:.1%}".format,
                                        "격차": "{:+.1%}".format, "t": "{:+.2f}".format,
                                        "p": "{:.4f}".format}))
    print("\n[STEP 3-2] 경계 급락률", f"{cut:.1%}", "· 고위험군:", sorted(hi_types))
    print(CAL.to_string(index=False, formatters={"급락률": "{:.1%}".format,
                                                 "q10": "{:+.2%}".format,
                                                 "중앙값": "{:+.2%}".format}))
    print("격차:", json.dumps(gaps, ensure_ascii=False, default=lambda v: round(v, 4)))
    return 0


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    raise SystemExit(main())
