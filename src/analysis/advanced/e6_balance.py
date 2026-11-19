#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E6. 비교 가능성 보조 — 고·저 재무위험 집단을 그냥 비교해도 되나.

이 스크립트가 답하는 질문: **"부채비율 상위 집단의 CAR이 하위 집단보다 크다"고 말할 때,
두 집단이 재무위험 말고 다른 것도 다르지 않은가?**

표준화 평균 차이(SMD)로 공변량 균형을 본다. **|SMD| > 0.25를 불균형으로 사전 고정**했다
(ADR-020 7절). 불균형이 크면 집단 간 단순 비교는 재무위험 효과가 아니라 규모·업종·시기
차이를 재는 것이 된다 — 그래서 주 결과는 **통제변수를 넣은 회귀(E2)** 다.

**PSM(성향점수 매칭)은 균형 점검용으로만 쓰고 주 결과로 쓰지 않는다.** 기업이 50개뿐이라
매칭의 유효 표본이 기업 수에 묶이고, 같은 기업의 공시를 서로 매칭하면 "재무위험이 다른
두 시점"을 비교하는 것이 되어 해석이 달라진다.

쓰는 법
    python src/analysis/advanced/e6_balance.py

근거: ADR-020 7절(사전계획) · ADR-018(3분위 기준선)
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import common as C  # noqa: E402

COVARS = ["log_assets", "roa_ytd", "sigma_pre", "CAR_-5_-1", "current_ratio", "icr_w"]
PS_X = ["log_assets", "roa_ytd", "sigma_pre", "current_ratio", "icr_w"]


def balance_table(hi: pd.DataFrame, lo: pd.DataFrame, weights_hi=None, weights_lo=None):
    """연속형 공변량의 평균·SMD, 범주형(연도·가족)의 구성비 차이."""
    rows = []
    for c in COVARS:
        a, b = pd.to_numeric(hi[c], errors="coerce"), pd.to_numeric(lo[c], errors="coerce")
        rows.append({"변수": c, "종류": "연속",
                     "상_평균": a.mean(), "하_평균": b.mean(),
                     "상_n": int(a.notna().sum()), "하_n": int(b.notna().sum()),
                     "SMD": C.smd(a, b)})
    for c in ("year", "category_group"):
        va = hi[c].astype(str).value_counts(normalize=True)
        vb = lo[c].astype(str).value_counts(normalize=True)
        for k in sorted(set(va.index) | set(vb.index)):
            pa, pb = float(va.get(k, 0.0)), float(vb.get(k, 0.0))
            # 비율의 표준화 차이 (Austin 2009)
            sp = np.sqrt((pa * (1 - pa) + pb * (1 - pb)) / 2)
            rows.append({"변수": f"{c}={k}", "종류": "구성비",
                         "상_평균": pa, "하_평균": pb,
                         "상_n": int((hi[c].astype(str) == k).sum()),
                         "하_n": int((lo[c].astype(str) == k).sum()),
                         "SMD": (pa - pb) / sp if sp > 0 else np.nan})
    return pd.DataFrame(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="E6 공변량 균형")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    a = ap.parse_args(argv)

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    print(f"데이터: {root}\n산출:   {out}\n")
    d = C.load_panel(root, a.analysis)
    d = d.dropna(subset=["debt_q3"])

    hi = d[d["debt_q3"].astype(str).str.startswith("상")]
    lo = d[d["debt_q3"].astype(str).str.startswith("하")]
    print(f"  상(높은위험) {len(hi):,}건 · 기업 {hi['corp_code'].nunique()}개")
    print(f"  하(낮은위험) {len(lo):,}건 · 기업 {lo['corp_code'].nunique()}개")
    both = set(hi["corp_code"]) & set(lo["corp_code"])
    n_firms = d["corp_code"].nunique()
    print(f"  **두 집단에 모두 나타나는 기업 {len(both)}개 / 전체 {n_firms}개**")
    if len(both) <= 3:
        print("  → 부채비율 3분위는 사실상 **기업을 나누는 분류**이지 같은 기업의 시간 변화가 아니다.")
        print("    집단 비교 = 서로 다른 기업 집합의 비교이므로 업종·사업모형 차이가 통째로 섞인다.")
        print("    (E2 모형 c의 기업FE는 분위가 아니라 **연속 부채비율의 기업 내 변동**으로 식별한다)")

    # ------------------------------------------------------------------
    # 1. 매칭 전 균형
    # ------------------------------------------------------------------
    print("\n" + "=" * 82)
    print("[1/3] 매칭 전 공변량 균형 — |SMD| > 0.25 를 불균형으로 본다")
    print("=" * 82)
    bt = balance_table(hi, lo)
    bt["불균형"] = bt["SMD"].abs() > C.SMD_LIMIT
    cont = bt[bt["종류"] == "연속"]
    print(f"  {'변수':<16}{'상 평균':>12}{'하 평균':>12}{'SMD':>9}")
    for _, r in cont.iterrows():
        flag = "  ← 불균형" if r["불균형"] else ""
        print(f"  {r['변수']:<16}{r['상_평균']:>12.4f}{r['하_평균']:>12.4f}{r['SMD']:>+9.2f}{flag}")
    cat = bt[(bt["종류"] == "구성비") & bt["불균형"]].reindex(
        bt[(bt["종류"] == "구성비") & bt["불균형"]]["SMD"].abs().sort_values(ascending=False).index)
    print(f"\n  구성비가 불균형한 항목 {len(cat)}개 (상위 8개)")
    for _, r in cat.head(8).iterrows():
        print(f"  {r['변수']:<24} 상 {r['상_평균']:6.1%} vs 하 {r['하_평균']:6.1%}  SMD {r['SMD']:+.2f}")

    n_unbal = int(bt["불균형"].sum())
    print(f"\n  → 불균형 항목 {n_unbal}개 / 전체 {len(bt)}개. "
          "**집단 간 단순 비교로는 재무위험 효과를 분리할 수 없다.**")

    # ------------------------------------------------------------------
    # 2. PSM — 균형 점검용
    # ------------------------------------------------------------------
    print("\n" + "=" * 82)
    print("[2/3] 성향점수 매칭 — **균형 점검용만**. 주 결과로 쓰지 않는다")
    print("=" * 82)
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    pool = pd.concat([hi.assign(_t=1), lo.assign(_t=0)]).dropna(subset=PS_X)
    X = StandardScaler().fit_transform(pool[PS_X].to_numpy(float))
    ps = LogisticRegression(max_iter=2000).fit(X, pool["_t"]).predict_proba(X)[:, 1]
    pool = pool.assign(ps=ps)
    print(f"  성향점수 모형 X: {', '.join(PS_X)}  (표본 {len(pool):,})")
    print(f"  성향점수 분포 — 상: {pool.loc[pool._t == 1, 'ps'].mean():.3f}, "
          f"하: {pool.loc[pool._t == 0, 'ps'].mean():.3f}")

    # 1:1 최근접 이웃, 캘리퍼 = 성향점수 로짓 표준편차의 0.2배 (Austin 관례)
    logit = np.log(np.clip(pool["ps"], 1e-6, 1 - 1e-6) / np.clip(1 - pool["ps"], 1e-6, 1))
    pool = pool.assign(_logit=logit)
    cal = 0.2 * float(logit.std(ddof=1))
    tre = pool[pool["_t"] == 1].sort_values("_logit").reset_index()
    con = pool[pool["_t"] == 0].sort_values("_logit").reset_index()
    used, pairs = np.zeros(len(con), bool), []
    cl = con["_logit"].to_numpy()
    for _, t in tre.iterrows():
        j = int(np.searchsorted(cl, t["_logit"]))
        best, bestd = -1, np.inf
        for k in range(max(0, j - 40), min(len(con), j + 40)):
            if used[k]:
                continue
            dd = abs(cl[k] - t["_logit"])
            if dd < bestd:
                best, bestd = k, dd
        if best >= 0 and bestd <= cal:
            used[best] = True
            pairs.append((t["index"], con.loc[best, "index"]))
    print(f"  캘리퍼 {cal:.4f} (로짓 SD의 0.2배) · 매칭쌍 **{len(pairs):,}쌍** "
          f"(상 {len(tre):,}건 중 {len(pairs) / max(len(tre), 1):.1%} 매칭)")

    if pairs:
        mh = d.loc[[p[0] for p in pairs]]
        ml = d.loc[[p[1] for p in pairs]]
        bt2 = balance_table(mh, ml)
        bt2["불균형"] = bt2["SMD"].abs() > C.SMD_LIMIT
        print(f"\n  매칭 후 — 기업 수: 상 {mh['corp_code'].nunique()}개 / "
              f"하 {ml['corp_code'].nunique()}개")
        print(f"  {'변수':<16}{'매칭전 SMD':>12}{'매칭후 SMD':>12}")
        for c in COVARS:
            s1 = float(bt.loc[bt["변수"] == c, "SMD"].iloc[0])
            s2 = float(bt2.loc[bt2["변수"] == c, "SMD"].iloc[0])
            print(f"  {c:<16}{s1:>+12.2f}{s2:>+12.2f}"
                  + ("  ← 여전히 불균형" if abs(s2) > C.SMD_LIMIT else ""))
        n_unbal2 = int(bt2["불균형"].sum())
        print(f"\n  불균형 항목: 매칭 전 {n_unbal}개 → 매칭 후 **{n_unbal2}개**")
        bt2.assign(단계="매칭후").to_csv(out / "e6_balance_matched.csv", index=False,
                                     encoding="utf-8-sig")
        # 매칭 표본의 CAR 차이 — **참고용**
        print(f"\n  매칭 표본 CAR 차이 (참고용 — 주 결과는 E2 회귀다)")
        for y in C.ALL_Y:
            a_, b_ = mh[y].dropna(), ml[y].dropna()
            print(f"    {y:<12} 상 {a_.mean():+.3%}  하 {b_.mean():+.3%}  "
                  f"차이 {a_.mean() - b_.mean():+.3%}")
    else:
        bt2, n_unbal2 = None, None
        print("  ⚠ 캘리퍼 안에서 매칭된 쌍이 없다 — 두 집단의 성향점수 분포가 거의 겹치지 않는다.")

    bt.assign(단계="매칭전").to_csv(out / "e6_balance.csv", index=False, encoding="utf-8-sig")

    # ------------------------------------------------------------------
    # 3. 한계
    # ------------------------------------------------------------------
    print("\n" + "=" * 82)
    print("[3/3] 한계 — 이 표에서 읽으면 안 되는 것")
    print("=" * 82)
    print(f"  · 기업이 50개뿐이다. 매칭 쌍이 {len(pairs):,}개여도 **독립 단위는 기업 수**이고,")
    print(f"    두 집단에 모두 나타나는 기업이 {len(both)}개라 상당수 쌍이 '같은 기업의 다른 시점'이다.")
    print("  · PSM은 **관측된** 공변량만 맞춘다. 업종·지배구조처럼 넣지 않은 변수는 그대로 남는다.")
    print("  · 그래서 주 결과는 매칭이 아니라 **통제변수를 넣은 회귀 + 기업 고정효과(E2 모형 c)** 다.")

    json.dump({"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
               "상태": "균형 점검용 — PSM을 주 결과로 쓰지 않는다",
               "집단": {"상_n": len(hi), "상_기업": int(hi["corp_code"].nunique()),
                      "하_n": len(lo), "하_기업": int(lo["corp_code"].nunique()),
                      "양쪽에_모두_나타나는_기업": len(both)},
               "SMD_기준": C.SMD_LIMIT,
               "불균형_항목수": {"매칭전": n_unbal, "매칭후": n_unbal2},
               "매칭쌍": len(pairs), "캘리퍼_로짓": float(cal),
               "연속형_SMD_매칭전": {r["변수"]: float(r["SMD"]) for _, r in cont.iterrows()},
               "근거": "ADR-020 7절 ADR-018"},
              open(out / "e6_balance.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2,
              default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))

    print("\n저장:")
    for f in sorted(out.glob("e6_*")):
        print(f"  {f.stat().st_size:>10,}B  {f.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
