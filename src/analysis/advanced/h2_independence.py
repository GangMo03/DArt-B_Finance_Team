#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ADR-025 Phase H. 표본 독립성(N_eff·LOFO) + 잠정실적 표적 검정.

이 스크립트가 답하는 질문
  H2  **사건 수 30건을 믿어도 되나** — 그 사건들이 몇 개 기업의 반복은 아닌가?
  H3  잠정실적에서 `소폭감소`가 `대폭감소`보다 더 부정적인 역설은 무엇인가?

기준·검정 범위는 **ADR-025에 계산 전 고정**했다. 52개 하위유형을 다시 훑지 않는다.

**예측 모형은 동결**이다(ADR-025 1절). 이 파일은 모형을 학습하지 않는다.

쓰는 법
    python src/analysis/advanced/h2_independence.py

근거: ADR-025 · ADR-024(Wild CB-t) · ADR-023(하위유형) · ADR-020(통제)
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import common as C  # noqa: E402
import g2_economic as G2  # noqa: E402
from event_study import _cluster_test  # noqa: E402

TRAIN_START, TRAIN_END = pd.Timestamp("2023-01-01"), pd.Timestamp("2025-12-31")
NEFF_MIN, TOP3_MAX = 10.0, 0.50     # ADR-025 2절 — 일반화 판정선
WILD_B = 9999


def independence(g: pd.DataFrame, y: str) -> dict:
    """ADR-025 2절의 독립성 지표 5종 + LOFO."""
    x = pd.to_numeric(g[y], errors="coerce")
    g = g[x.notna()]
    x = x.dropna()
    firms = g["corp_code"].astype(str)
    n = len(x)
    share = firms.value_counts(normalize=True)
    n_eff = float(1.0 / np.sum(share.to_numpy() ** 2))
    top = {k: float(share.head(k).sum()) for k in (1, 3, 5)}
    by_firm = x.groupby(firms.to_numpy()).mean()
    mean_all = float(x.mean())
    # LOFO — 기업 하나를 통째로 빼면 평균이 얼마나 움직이나
    lofo, worst = [], None
    for f in share.index:
        keep = firms.to_numpy() != f
        if keep.sum() < 2:
            continue
        xm = float(x[keep].mean())
        lofo.append(abs(mean_all - xm))
        if worst is None or abs(mean_all - xm) > worst[1]:
            _, _, t2, p2, _ = _cluster_test(x[keep].to_numpy(),
                                            firms[keep].to_numpy())
            worst = (f, abs(mean_all - xm), xm, p2)
    _, _, t0, p0, _ = _cluster_test(x.to_numpy(), firms.to_numpy())
    flag = (n_eff < NEFF_MIN) or (top[3] >= TOP3_MAX)
    return {
        "n": n, "기업수": int(firms.nunique()), "N_eff": n_eff,
        "기업당평균": n / max(firms.nunique(), 1),
        "상위1사": top[1], "상위3사": top[3], "상위5사": top[5],
        "기업간CAR표준편차": float(by_firm.std(ddof=1)) if len(by_firm) > 1 else np.nan,
        "평균": mean_all, "중앙값": float(x.median()), "p_군집": p0,
        "LOFO_최대변동": max(lofo) if lofo else np.nan,
        "LOFO_최악기업": worst[0] if worst else "",
        "LOFO_제거후평균": worst[2] if worst else np.nan,
        "LOFO_부호역전": bool(worst and np.sign(worst[2]) != np.sign(mean_all)),
        "LOFO_유의역전": bool(worst and (p0 < 0.05) != (worst[3] < 0.05)),
        "일반화": "소수 기업 집중(일반화 불가)" if flag else "가능",
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ADR-025 Phase H")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    ap.add_argument("--wild-b", type=int, default=WILD_B)
    a = ap.parse_args(argv)

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    repo = HERE.parents[2]
    print(f"데이터: {root}")

    # ---- 패널 + econ 라벨 (g2와 같은 경로를 재사용, 모형 학습 없음)
    d = C.load_panel(root, a.analysis, verbose=False)
    import re

    from event_study import assign_event_dates
    fs = pd.read_csv(root / "meta" / "filings_selected.csv", dtype=str)
    fs = fs[(fs["is_correction"].str.lower() != "true") & (fs["rcept_dt"] <= "20260831")]
    ft = pd.read_csv(root / "meta" / "filing_terms.csv", dtype={"rcept_no": str})
    fs = fs.merge(ft[["rcept_no", "증자방식", "자금조달목적_최대", "소각포함"]],
                  on="rcept_no", how="left")
    want = {r.rcept_no: r.category for r in fs.itertuples()
            if r.category in ("공급계약", "실적")}
    ex = G2.scan_econ(root, want)
    rows = []
    for r in fs.itertuples():
        e = ex.get(r.rcept_no, {})
        nm = re.sub(r"^\[[^\]]*\]", "", str(r.report_nm))
        pre = "자회사-" if re.search(r"종속회사|자회사", nm) else ""
        econ, imp = None, np.nan
        if r.category == "공급계약":
            해지 = bool(re.search(r"해지|취소", nm))
            econ = f"{pre}공급계약-{'해지' if 해지 else '신규체결'}"
            v = e.get("매출액대비")
            if v is not None:
                imp = -abs(v) if 해지 else v
        elif r.category == "실적":
            lab, _ = G2.earnings_direction(e.get("영업이익_당기"), e.get("영업이익_전기"))
            econ = f"{pre}실적-{lab}"
            rev = e.get("매출액_전기")
            if e.get("영업이익_당기") is not None and e.get("영업이익_전기") is not None and rev:
                imp = (e["영업이익_당기"] - e["영업이익_전기"]) / abs(rev)
        elif r.category == "자기주식":
            for k in ("취득결정", "처분결정", "소각결정"):
                if k in nm:
                    econ = f"{pre}자기주식-{k}"
        elif r.category in ("증자감자", "사채발행"):
            m = str(getattr(r, "증자방식", "") or "")
            econ = f"{pre}{r.category}-{m or '기타'}"
        if econ:
            rows.append({"rcept_no": r.rcept_no, "corp_code": r.corp_code,
                         "rcept_dt": r.rcept_dt, "econ": econ, "중요도": imp})
    E = pd.DataFrame(rows)
    cal = pd.DatetimeIndex(pd.read_csv(root / "market" / "calendar.csv")["date"].astype(str))
    E = assign_event_dates(E, cal.sort_values(), lag=0)
    E = E[E["event_pos"] >= 0]
    E["event_date"] = pd.to_datetime(E["event_date"])
    E["corp_code"] = E["corp_code"].astype(str)
    agg = E.groupby(["corp_code", "event_date"]).agg(
        econ=("econ", lambda s: s.iloc[0] if s.nunique() == 1 else None),
        중요도=("중요도", "mean")).reset_index()
    d = d.merge(agg, on=["corp_code", "event_date"], how="left")
    solo = d[(d["n_merged"] == 1) & d[C.MAIN_Y].notna()].copy()
    tr = solo[(solo["event_date"] >= TRAIN_START) & (solo["event_date"] <= TRAIN_END)].copy()
    print(f"  학습(2023~2025) {len(tr):,}건 · econ 라벨 {int(tr['econ'].notna().sum()):,}")

    # ================== H2. 독립성 지표 ==================
    print("[H2] N_eff · LOFO")
    rows = []
    for stp, g in tr[tr["econ"].notna()].groupby("econ"):
        if len(g) < 10:
            continue
        rows.append({"하위유형": stp, **independence(g, C.MAIN_Y)})
    # 가족 단위도 같이 (비교용)
    for fam, g in tr.groupby("category_group"):
        rows.append({"하위유형": f"[가족] {fam}", **independence(g, C.MAIN_Y)})
    I = pd.DataFrame(rows).sort_values("n", ascending=False)
    I.to_csv(out / "h2_independence.csv", index=False, encoding="utf-8-sig")
    n_flag = int((I["일반화"] != "가능").sum())
    print(f"  유형 {len(I)}개 중 **일반화 불가 {n_flag}개**")

    # ================== H3. 잠정실적 표적 검정 ==================
    print(f"[H3] 잠정실적 표적 검정 (Wild CB-t B={a.wild_b:,})")
    ea = tr[tr["econ"].str.startswith("실적-", na=False)].copy()
    ea["dir"] = ea["econ"].str.replace("^실적-", "", regex=True)
    tests, hb_rows = [], []

    # --- H-a 소폭감소 vs 대폭감소 직접 차이
    two = ea[ea["dir"].isin(["소폭감소", "대폭감소"])].dropna(
        subset=[C.MAIN_Y] + C.CONTROLS).copy()
    if len(two) >= 30:
        two["_big"] = (two["dir"] == "대폭감소").astype(float)
        X = np.column_stack([np.ones(len(two)), two["_big"].to_numpy()]
                            + [two[c].astype(float).to_numpy() for c in C.CONTROLS])
        w = G2.wild_cluster_t(two[C.MAIN_Y].astype(float).to_numpy(), X,
                              two["corp_code"].astype(str).to_numpy(), 1, B=a.wild_b)
        m_s = two.loc[two["dir"] == "소폭감소", C.MAIN_Y].mean()
        m_b = two.loc[two["dir"] == "대폭감소", C.MAIN_Y].mean()
        tests.append({"검정": "H-a 대폭감소−소폭감소 ΔCAR", "계수": w["coef"],
                      "se": w["se_cl"], "t": w["t"], "p_wild": w["p_wild"],
                      "n": w["n"], "기업수": w["G"],
                      "참고": f"소폭 {m_s:+.3%} / 대폭 {m_b:+.3%}"})

    # --- H-b 공시 전 선반영 (기술 비교 — Holm 족 제외)
    for lab in ("대폭증가", "소폭증가", "소폭감소", "대폭감소"):
        g = ea[ea["dir"] == lab]
        x = pd.to_numeric(g["CAR_-5_-1"], errors="coerce").dropna()
        if not len(x):
            continue
        _, mean, t, p, _ = _cluster_test(x.to_numpy(),
                                         g.loc[x.index, "corp_code"].astype(str).to_numpy())
        hb_rows.append({"집단": lab, "n": len(x), "기업수": int(g["corp_code"].nunique()),
                        "CAR(-5,-1) 평균": mean, "중앙값": float(x.median()),
                        "p_군집": p})
    # 감소 두 집단의 선반영 차이 검정 (기술 비교지만 숫자는 낸다)
    tw = ea[ea["dir"].isin(["소폭감소", "대폭감소"])].dropna(subset=["CAR_-5_-1"]).copy()
    hb_diff = None
    if len(tw) >= 30:
        tw["_big"] = (tw["dir"] == "대폭감소").astype(float)
        ctrl = [c for c in C.CONTROLS if c != "CAR_-5_-1"]      # 종속변수라 뺀다
        tw = tw.dropna(subset=ctrl)
        X = np.column_stack([np.ones(len(tw)), tw["_big"].to_numpy()]
                            + [tw[c].astype(float).to_numpy() for c in ctrl])
        hb_diff = G2.wild_cluster_t(tw["CAR_-5_-1"].astype(float).to_numpy(), X,
                                    tw["corp_code"].astype(str).to_numpy(), 1, B=a.wild_b)

    # --- H-c 감소더미 × 재무위험
    dec = ea[ea["dir"].isin(["소폭감소", "대폭감소", "소폭증가", "대폭증가"])].copy()
    dec["_dec"] = dec["dir"].str.contains("감소").astype(float)
    for risk in ("log_debt", "icr_w"):
        g = dec.dropna(subset=[C.MAIN_Y, risk] + C.CONTROLS).copy()
        if len(g) < 30:
            continue
        g["_r"] = g[risk].astype(float)
        g["_i"] = g["_dec"] * g["_r"]
        X = np.column_stack([np.ones(len(g)), g["_dec"].to_numpy(), g["_r"].to_numpy(),
                             g["_i"].to_numpy()]
                            + [g[c].astype(float).to_numpy() for c in C.CONTROLS])
        w = G2.wild_cluster_t(g[C.MAIN_Y].astype(float).to_numpy(), X,
                              g["corp_code"].astype(str).to_numpy(), 3, B=a.wild_b)
        tests.append({"검정": f"H-c 감소더미×{risk}", "계수": w["coef"], "se": w["se_cl"],
                      "t": w["t"], "p_wild": w["p_wild"], "n": w["n"], "기업수": w["G"],
                      "참고": ""})

    T = pd.DataFrame(tests)
    if len(T):
        T["p_Holm"] = G2.holm(T["p_wild"].to_numpy())      # H-a + H-c 2개만 (ADR-025 3절)
        T["판정"] = np.where(T["p_Holm"] < 0.05, "유의", "비유의")
        T.to_csv(out / "h3_earnings_tests.csv", index=False, encoding="utf-8-sig")
    HB = pd.DataFrame(hb_rows)
    if len(HB):
        HB.to_csv(out / "h3_pre_announcement.csv", index=False, encoding="utf-8-sig")

    # ================== 문서 ==================
    doc = repo / "docs" / "analysis" / "표본독립성-실적심화.md"
    L = ["# 표본 독립성(N_eff·LOFO)과 잠정실적 심화 (Phase H)", "",
         "이 문서가 답하는 질문: **사건 수 30건을 믿어도 되는가, 그리고 잠정실적의 "
         "`소폭감소 < 대폭감소` 역설은 무엇인가.**", "",
         "- 작성 2026-11-20. 경모. 사전계획 "
         "[ADR-025](../decisions/ADR-025-표본독립성-기준과-에이전트-역할-확정.md) "
         "— **기준·검정 범위를 계산 전에 커밋**했다. 사후 변경 없음.",
         "- 표본: 단독 사건(ADR-016) 중 **2023~2025만**. 주 창 CAR(0,+1).",
         "- **예측 모형은 동결**이다(ADR-025 1절). 이 단계에서 모형을 학습하지 않았다.",
         "- 산출: `advanced/h2_independence.csv` · `h3_earnings_tests.csv` · "
         "`h3_pre_announcement.csv`", "", "---", "",
         "## 1. 표본 독립성 — `n ≥ 30`은 왜 못 믿는가", "",
         "`N_eff = 1 / Σ s_j²` (기업 비중의 Herfindahl 역수). 집중이 없으면 기업 수와 같고, "
         "한 기업에 몰리면 1에 가까워진다. **`N_eff < 10` 또는 상위 3사 ≥ 50%면 일반화하지 않는다.**", "",
         "| 하위유형 | n | 기업 | **N_eff** | 상위1사 | 상위3사 | 기업간 SD | LOFO 최대변동 | 역전 | 판정 |",
         "|---|---:|---:|---:|---:|---:|---:|---:|---|---|"]
    for _, r in I.iterrows():
        rev = []
        if r["LOFO_부호역전"]:
            rev.append("부호")
        if r["LOFO_유의역전"]:
            rev.append("유의")
        L.append(f"| {r['하위유형']} | {r['n']} | {r['기업수']} | **{r['N_eff']:.1f}** | "
                 f"{r['상위1사']:.0%} | {r['상위3사']:.0%} | "
                 f"{r['기업간CAR표준편차'] * 100:.2f}%p | "
                 f"{r['LOFO_최대변동'] * 100:.2f}%p | {'·'.join(rev) or '—'} | "
                 f"{'**' + r['일반화'] + '**' if r['일반화'] != '가능' else '가능'} |")
    L += ["", f"유형 {len(I)}개 중 **일반화 불가 {n_flag}개**. "
              "LOFO 최대변동은 기업 하나를 통째로 뺐을 때 평균 CAR이 움직인 최대 폭이다 — "
              "이 값이 평균 자체보다 크면 결론이 기업 한 곳에 매달려 있다는 뜻이다.", "",
          "---", "", "## 2. 잠정실적 표적 검정 (2023~2025)", "",
          "관측된 역설: `소폭감소` −1.35%(Wild p 0.024)가 `대폭감소` −1.07%(p 0.115)보다 "
          "**더** 부정적이다. ADR-025 3절이 정한 3개만 검정한다.", ""]
    if len(T):
        L += ["| 검정 | 계수 | 군집 SE | t | **Wild p** | Holm p | n | 기업 | 판정 | 참고 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---|---|"]
        for _, r in T.iterrows():
            L.append(f"| {r['검정']} | {r['계수']:+.5f} | {r['se']:.5f} | {r['t']:+.2f} | "
                     f"**{r['p_wild']:.3f}** | {r['p_Holm']:.3f} | {r['n']} | {r['기업수']} | "
                     f"{r['판정']} | {r['참고']} |")
        ha = T[T["검정"].str.startswith("H-a")]
        if len(ha) and ha["p_Holm"].iloc[0] >= 0.05:
            L += ["", "> **H-a 비유의 → 사전에 정한 해석을 적용한다**: 시장은 영업이익 "
                  "**감소 폭**에 반응한 것이 아니라 **'감소했다'는 사실 자체**에 반응했다"
                  "(threshold effect). `소폭감소`가 `대폭감소`보다 더 부정적으로 보이는 것은 "
                  "두 집단을 가를 만한 차이가 아니다.", ""]
    L += ["", "### 2-1. 공시 전 선반영 `CAR(−5,−1)` (기술 비교 — Holm 족에 넣지 않았다)", "",
          "| 집단 | n | 기업 | CAR(−5,−1) 평균 | 중앙값 | 군집 p |", "|---|---:|---:|---:|---:|---:|"]
    for _, r in HB.iterrows():
        L.append(f"| {r['집단']} | {r['n']} | {r['기업수']} | "
                 f"{r['CAR(-5,-1) 평균'] * 100:+.2f}% | {r['중앙값'] * 100:+.2f}% | "
                 f"{r['p_군집']:.3f} |")
    if hb_diff:
        L += ["", f"감소 두 집단의 선반영 차이(대폭−소폭): "
                  f"**{hb_diff['coef'] * 100:+.2f}%p** (Wild p {hb_diff['p_wild']:.3f}, "
                  f"n={hb_diff['n']}, 기업 {hb_diff['G']}). "
                  "`CAR(−5,−1)`이 종속변수이므로 통제에서 뺐다.", ""]
    L += ["---", "", "## 3. 한계", "",
          "- **2023~2025 표본 내 분석이다.** 2026은 ADR-024에서 예측 평가에 이미 한 번 썼고, "
          "여기서 다시 열지 않았다.",
          "- 잠정실적 네 집단은 각각 46~104건·기업 20~33곳이다. **`N_eff`는 1절 표에서 "
          "같이 읽어야 한다** — 집단이 작으면 Wild CB-t도 보수적으로만 답한다.",
          "- LOFO는 **기업 1개 제거**만 본다. 두 기업이 함께 끌고 있으면 잡지 못한다.",
          "- 컨센서스 데이터가 없어 '예상 대비'가 아니라 **전년 대비**만 본다(ADR-024).", ""]
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_text("\n".join(L), encoding="utf-8")

    json.dump({"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
               "wild_B": a.wild_b, "학습표본": int(len(tr)),
               "독립성": I.to_dict("records"),
               "잠정실적검정": T.to_dict("records") if len(T) else [],
               "선반영": HB.to_dict("records") if len(HB) else [],
               "선반영차이": hb_diff,
               "일반화불가": n_flag,
               "근거": "ADR-025 · ADR-024 · ADR-023"},
              open(out / "h2_h3.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2,
              default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))

    cols = ["하위유형", "n", "기업수", "N_eff", "상위3사", "LOFO_최대변동", "일반화"]
    print("\n" + I[cols].to_string(index=False, formatters={
        "N_eff": "{:.1f}".format, "상위3사": "{:.0%}".format,
        "LOFO_최대변동": "{:.3%}".format}))
    if len(T):
        print("\n" + T.to_string(index=False, formatters={
            "계수": "{:+.5f}".format, "se": "{:.5f}".format, "t": "{:+.2f}".format,
            "p_wild": "{:.3f}".format, "p_Holm": "{:.3f}".format}))
    print("\n" + HB.to_string(index=False, formatters={
        "CAR(-5,-1) 평균": "{:+.3%}".format, "중앙값": "{:+.3%}".format,
        "p_군집": "{:.3f}".format}))
    if hb_diff:
        print(f"\n선반영 차이(대폭−소폭): {hb_diff['coef']:+.5f} "
              f"Wild p {hb_diff['p_wild']:.3f}")
    print(f"\n문서: {doc}")
    return 0


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    raise SystemExit(main())
