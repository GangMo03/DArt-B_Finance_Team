#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ADR-023. 공시 하위유형 — 가족 단위 상쇄를 없애고 다시 본다.

이 스크립트가 답하는 질문: **"자본조달"·"주주환원"처럼 묶으면 호재와 악재가 상쇄된다.
공시 내용으로 하위유형을 나누면 방향이 보이는가?**

분류·방향·검정은 **ADR-023에 계산 전에 고정**했다. 새 가설을 만들지 않는다.

    1  서술표      하위유형별 n·기업수·평균·중앙값·양(+)비율·기업군집 95% 구간·MDE
    2  확인 검정    선행연구 방향이 있고 n>=30인 하위유형 최대 6개, 단측, Holm 보정
    3  방향 적중률  2023~2025 중앙값 부호로 2026(~06) 부호 맞히기 — 하위유형 vs 가족

쓰는 법
    python src/analysis/advanced/g1_subtype.py

근거: ADR-023 · ADR-016(단독 사건) · ADR-018(최소 30건) · ADR-015(공급계약 순환 주의)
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

ANALYSIS_END = "20260831"
TRAIN_END = pd.Timestamp("2025-12-31")
TEST_END = pd.Timestamp("2026-06-30")      # ADR-023 4절 (분석 상한보다 짧다)
MIN_N = C.MIN_CELL                          # 30
Z = st.norm.ppf(0.95) + st.norm.ppf(0.80)   # 2.487 — 단측 5%·검정력 80% MDE 계수

# ADR-023 3절 — 선행연구 방향. (방향, 출처, 직접수치 여부, 비고)
DIRECTION = {
    "자기주식-취득결정": ("+", "L003,L006", True, ""),
    "증자감자-주주배정": ("-", "L004,L007,L008", True, ""),
    "증자감자-일반공모": ("-", "L007", False, ""),
    "증자감자-제3자배정": ("+", "L004", False, ""),
    "사채발행-CB": ("+", "L001", True, ""),
    "공급계약-규모상": ("+", "L015", True, "순환주의"),
    "공급계약-규모하": ("+", "L015", True, "순환주의"),
    "실적-영업이익증가": ("+", "L011", False, "부호는 간접"),
    "실적-영업이익감소": ("-", "L011", False, "부호는 간접"),
}

ROW_CONTRACT = re.compile(r"매출액\s*대비")
ROW_DIV_KIND = re.compile(r"배당구분")
ROW_DIV_PS = re.compile(r"1주당\s*배당금")
NUM = re.compile(r"-?[\d,]+(?:\.\d+)?")


def to_num(s):
    m = NUM.search(str(s or "").replace(" ", ""))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def scan_tables(root: Path, want: dict) -> dict:
    """tables.jsonl 1회 스캔 — 공급계약 매출액대비 / 배당 구분·주당배당금 / 실적 영업이익 증감율."""
    out = defaultdict(dict)
    with open(root / "parsed" / "tables.jsonl", encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            r = d.get("rcept_no")
            cat = want.get(r)
            if cat is None:
                continue
            for raw in (d.get("markdown") or "").split("\n"):
                s = raw.strip()
                if not s.startswith("|"):
                    continue
                p = [x.strip() for x in s.strip("|").split("|")]
                if len(p) < 2:
                    continue
                if cat == "공급계약" and len(p) >= 3 and ROW_CONTRACT.search(p[1]):
                    v = to_num(p[2])
                    if v is not None:
                        out[r]["매출액대비"] = v
                elif cat == "배당":
                    if ROW_DIV_KIND.search(p[0]):
                        out[r]["배당구분"] = p[-1]
                    elif ROW_DIV_PS.search(p[0]) and len(p) >= 3 and "보통" in p[1]:
                        v = to_num(p[2])
                        if v is not None:
                            out[r]["주당배당금"] = v
                elif cat == "실적" and p[0].startswith("영업이익") and len(p) >= 7:
                    # | 영업이익 | 당해실적 | 당기 | 전기 | 전기대비% | 전년동기 | 전년동기대비% |
                    if "당해" in p[1]:
                        v = to_num(p[-1])
                        if v is not None:
                            out[r]["영업이익_전년동기증감율"] = v
    return dict(out)


def subtype_of(row, ex: dict, med_ratio: float) -> str | None:
    """ADR-023 1절의 분류. 추론에서 뺄 공시는 None."""
    nm = str(row["report_nm"])
    cat = row["category"]
    base = re.sub(r"^\[[^\]]*\]", "", nm)
    sub_pref = "자회사-" if re.search(r"종속회사|자회사", nm) else ""
    if re.search(r"결과보고서", base):            # 결과보고서는 추론 제외 (ADR-023 2절)
        return None
    if cat == "자기주식":
        for k, lab in (("취득결정", "취득결정"), ("처분결정", "처분결정"),
                       ("소각결정", "소각결정")):
            if k in base:
                return f"{sub_pref}자기주식-{lab}"
        if "신탁계약" in base:
            return f"{sub_pref}자기주식-신탁계약"
        return f"{sub_pref}자기주식-기타"
    if cat == "증자감자":
        if "감자" in base:
            return f"{sub_pref}증자감자-감자"
        m = str(row.get("증자방식") or "")
        return f"{sub_pref}증자감자-{m}" if m else f"{sub_pref}증자감자-방식미상"
    if cat == "사채발행":
        if "전환사채" in base:
            return f"{sub_pref}사채발행-CB"
        if "신주인수권부" in base:
            return f"{sub_pref}사채발행-BW"
        if "교환사채" in base:
            return f"{sub_pref}사채발행-EB"
        return f"{sub_pref}사채발행-기타"
    if cat == "공급계약":
        if "해지" in base:
            return f"{sub_pref}공급계약-해지"
        v = ex.get("매출액대비")
        if v is None:
            return f"{sub_pref}공급계약-규모미상"
        return f"{sub_pref}공급계약-규모{'상' if v >= med_ratio else '하'}"
    if cat == "실적":
        v = ex.get("영업이익_전년동기증감율")
        if v is None:
            return f"{sub_pref}실적-판정불가"
        return f"{sub_pref}실적-영업이익{'증가' if v > 0 else '감소'}"
    if cat == "배당":
        d = ex.get("_배당방향")
        return f"{sub_pref}배당-{d}" if d else f"{sub_pref}배당-비교불가"
    return f"{sub_pref}{cat}"


def firm_stats(g: pd.DataFrame, y: str) -> dict:
    """기업 군집 평균 검정 + 부트스트랩 구간 + MDE."""
    x = pd.to_numeric(g[y], errors="coerce").to_numpy()
    n, mean, t, p, G = _cluster_test(x, g["corp_code"].astype(str).to_numpy())
    se = abs(mean / t) if t and np.isfinite(t) and t != 0 else np.nan
    ci = C.cluster_bootstrap_ci(g, y, "mean")
    xx = x[~np.isnan(x)]
    return {"n": n, "기업수": G, "평균": mean, "중앙값": float(np.nanmedian(x)) if n else np.nan,
            "양의비율": float((xx > 0).mean()) if len(xx) else np.nan,
            "se_군집": se, "t": t, "p_양측": p,
            "ci_lo": ci["lo"], "ci_hi": ci["hi"], "MDE": Z * se if se == se else np.nan}


def holm(p: np.ndarray) -> np.ndarray:
    """Holm 보정 p값 (FWER). 검정 수가 작을 때 BH보다 보수적이다."""
    p = np.asarray(p, float)
    m = len(p)
    order = np.argsort(p)
    adj = np.empty(m)
    run = 0.0
    for i, j in enumerate(order):
        run = max(run, (m - i) * p[j])
        adj[j] = min(run, 1.0)
    return adj


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ADR-023 하위유형 분석")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    a = ap.parse_args(argv)

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    repo = HERE.parents[2]
    print(f"데이터: {root}\n")

    d = C.load_panel(root, a.analysis, verbose=False)
    fs = pd.read_csv(root / "meta" / "filings_selected.csv", dtype=str)
    fs = fs[(fs["is_correction"].str.lower() != "true") & (fs["rcept_dt"] <= ANALYSIS_END)]
    ft = pd.read_csv(root / "meta" / "filing_terms.csv", dtype={"rcept_no": str})
    fs = fs.merge(ft[["rcept_no", "증자방식"]], on="rcept_no", how="left")

    want = {r.rcept_no: r.category for r in fs.itertuples()
            if r.category in ("공급계약", "배당", "실적")}
    print(f"[1/4] tables.jsonl 스캔 ({len(want):,}건 대상)")
    ex = scan_tables(root, want)
    print(f"  매출액대비 {sum('매출액대비' in v for v in ex.values()):,} · "
          f"배당구분 {sum('배당구분' in v for v in ex.values()):,} · "
          f"주당배당금 {sum('주당배당금' in v for v in ex.values()):,} · "
          f"영업이익증감율 {sum('영업이익_전년동기증감율' in v for v in ex.values()):,}")

    # 배당 방향 — 같은 기업·같은 배당구분의 **직전 공시** 대비 (ADR-023 1절 F)
    dv = fs[fs["category"] == "배당"].copy()
    dv["ps"] = dv["rcept_no"].map(lambda r: ex.get(r, {}).get("주당배당금"))
    dv["kind"] = dv["rcept_no"].map(lambda r: ex.get(r, {}).get("배당구분"))
    dv = dv.sort_values("rcept_dt")
    prev: dict = {}
    for r in dv.itertuples():
        key = (r.corp_code, r.kind)
        if r.ps is not None and r.ps == r.ps:
            if key in prev:
                ex.setdefault(r.rcept_no, {})["_배당방향"] = (
                    "증가" if r.ps > prev[key] else ("감소" if r.ps < prev[key] else "유지"))
            prev[key] = r.ps

    # 공급계약 규모 기준선 — **학습기간 중앙값** (누수 방지)
    cr = fs[(fs["category"] == "공급계약") & (fs["rcept_dt"] <= "20251231")]
    vals = [ex.get(r, {}).get("매출액대비") for r in cr["rcept_no"]]
    vals = [v for v in vals if v is not None]
    med_ratio = float(np.median(vals)) if vals else np.nan
    print(f"  공급계약 매출액대비 학습기간 중앙값 = {med_ratio:.2f}% (n={len(vals):,})")

    print("[2/4] 하위유형 라벨링 → 사건 단위")
    fs["subtype"] = [subtype_of(r, ex.get(r["rcept_no"], {}), med_ratio)
                     for _, r in fs.iterrows()]
    lab = fs.dropna(subset=["subtype"]).copy()
    cal = pd.DatetimeIndex(pd.read_csv(root / "market" / "calendar.csv")["date"].astype(str))
    lab = assign_event_dates(lab, cal.sort_values(), lag=0)
    lab = lab[lab["event_pos"] >= 0]
    lab["event_date"] = pd.to_datetime(lab["event_date"])
    lab["corp_code"] = lab["corp_code"].astype(str)
    # 사건에 하위유형이 하나만 대응할 때만 쓴다(단독 사건이므로 보통 1:1)
    # **`subtype`이라는 이름은 이미 패널에 있다**(events_base에서 온 열). 그대로 조인하면
    # subtype_x / subtype_y로 갈라져 조용히 엉뚱한 열을 읽는다 — 다른 이름을 쓴다.
    uniq = (lab.groupby(["corp_code", "event_date"])["subtype"]
            .agg(lambda s: s.iloc[0] if s.nunique() == 1 else None)
            .rename("sub_g1").reset_index())
    n0 = len(d)
    d = d.merge(uniq, on=["corp_code", "event_date"], how="left")
    assert len(d) == n0 and "sub_g1" in d.columns
    solo = d[(d["n_merged"] == 1) & d["sub_g1"].notna() & d[C.MAIN_Y].notna()].copy()
    print(f"  단독 사건 중 하위유형이 붙은 것 {len(solo):,}건 / "
          f"{int((d['n_merged'] == 1).sum()):,}건")

    # ---------------- 1. 서술표 ----------------
    print("[3/4] 서술표")
    rows = []
    for stp, g in solo.groupby("sub_g1"):
        r = firm_stats(g, C.MAIN_Y)
        dirn, src, direct, note = DIRECTION.get(stp, ("", "", False, ""))
        rows.append({"하위유형": stp, "가족": g["category_group"].mode().iloc[0],
                     **r, "선행연구방향": dirn, "출처": src,
                     "직접수치": direct, "비고": note,
                     "해석가능": r["n"] >= MIN_N})
    T = pd.DataFrame(rows).sort_values("n", ascending=False)
    T.to_csv(out / "g1_subtype_descriptive.csv", index=False, encoding="utf-8-sig")
    big = T[T["해석가능"]]
    print(f"  하위유형 {len(T)}개 (30건 이상 {len(big)}개)")

    # ---------------- 2. 확인 검정 ----------------
    print("[4/4] 확인 검정 (단측·기업군집·Holm)")
    cand = T[T["선행연구방향"].isin(["+", "-"]) & T["해석가능"]].copy()
    cand = cand.sort_values(["직접수치", "n"], ascending=[False, False]).head(6)
    conf = []
    for _, r in cand.iterrows():
        want_pos = r["선행연구방향"] == "+"
        t, p2 = r["t"], r["p_양측"]
        # 단측 p: 방향이 맞으면 양측/2, 아니면 1 - 양측/2
        same = (t > 0) if want_pos else (t < 0)
        p1 = p2 / 2 if same else 1 - p2 / 2
        conf.append({"하위유형": r["하위유형"], "예상": r["선행연구방향"], "출처": r["출처"],
                     "n": r["n"], "기업수": r["기업수"], "평균": r["평균"],
                     "se": r["se_군집"], "t": t, "p_단측": p1, "MDE": r["MDE"],
                     "비고": r["비고"]})
    Cf = pd.DataFrame(conf)
    if len(Cf):
        Cf["p_Holm"] = holm(Cf["p_단측"].to_numpy())
        Cf["판정"] = np.where(Cf["p_Holm"] < 0.05, "방향 지지", "지지 못함")
        Cf = Cf.sort_values("p_단측")
        Cf.to_csv(out / "g1_confirmatory.csv", index=False, encoding="utf-8-sig")

    # ---------------- 3. 방향 적중률 ----------------
    def accuracy(df: pd.DataFrame, key: str) -> dict:
        tr = df[df["event_date"] <= TRAIN_END]
        te = df[(df["event_date"] > TRAIN_END) & (df["event_date"] <= TEST_END)]
        sign = tr.groupby(key)[C.MAIN_Y].median().apply(np.sign)
        te = te[te[key].isin(sign.index)].copy()
        if not len(te):
            return {}
        te["맞음"] = (np.sign(te[C.MAIN_Y]) == te[key].map(sign)).astype(float)
        ci = C.cluster_bootstrap_ci(te.assign(_a=te["맞음"]), "_a", "mean")
        maj = max((te[C.MAIN_Y] > 0).mean(), (te[C.MAIN_Y] < 0).mean())
        return {"기준": key, "학습n": len(tr), "검증n": len(te),
                "기업수": int(te["corp_code"].nunique()),
                "적중률": float(te["맞음"].mean()), "ci_lo": ci["lo"], "ci_hi": ci["hi"],
                "다수부호_기준선": float(maj)}

    acc = pd.DataFrame([x for x in (accuracy(solo, "sub_g1"),
                                    accuracy(solo, "category_group")) if x])
    if len(acc):
        acc.to_csv(out / "g1_direction_accuracy.csv", index=False, encoding="utf-8-sig")

    # ---------------- 문서 ----------------
    doc = repo / "docs" / "analysis" / "하위유형-분석.md"
    doc.parent.mkdir(parents=True, exist_ok=True)
    L = ["# 공시 하위유형 분석 — 가족 단위 상쇄를 없애고 다시 보기", "",
         "이 문서가 답하는 질문: **가족으로 묶여 상쇄되던 반응이, 공시 내용 기반 "
         "하위유형으로 나누면 보이는가?**", "",
         f"- 작성 2026-11-20. 경모. 사전계획 [ADR-023](../decisions/ADR-023-공시-하위유형-체계.md) "
         "— **분류·방향·검정을 계산 전에 커밋**했다. 사후 변경 없음.",
         f"- 표본: 단독 사건(ADR-016) 중 하위유형이 붙은 **{len(solo):,}건**. 주 창 CAR(0,+1).",
         "- 산출: `advanced/g1_subtype_descriptive.csv` · `g1_confirmatory.csv` · "
         "`g1_direction_accuracy.csv` · 스크립트 `src/analysis/advanced/g1_subtype.py`",
         "", "**새 가설은 세우지 않았다.** 기존 결과를 더 잘게 나눠 다시 본 것이다.", "",
         "---", "", "## 1. 서술표 — 하위유형별 CAR(0,+1)", "",
         "MDE = 단측 5%·검정력 80%에서 탐지 가능한 최소 효과(2.487 × 기업군집 SE). "
         "**평균이 MDE보다 작으면 이 표본으로는 애초에 잡을 수 없는 크기다.**", "",
         "| 하위유형 | n | 기업 | 평균 | 중앙값 | 양(+) | 기업군집 95% 구간 | MDE | 선행연구 |",
         "|---|---:|---:|---:|---:|---:|---|---:|---|"]
    for _, r in T.iterrows():
        if r["해석가능"]:
            ci = f"[{r['ci_lo'] * 100:+.2f}%, {r['ci_hi'] * 100:+.2f}%]"
            mde = f"{r['MDE'] * 100:.2f}%p" if r["MDE"] == r["MDE"] else "—"
        else:
            ci, mde = "— (30건 미만)", "—"
        lit = (f"{r['선행연구방향']} {r['출처']}" if r["선행연구방향"] else "—")
        if r["비고"]:
            lit += f" ⚠{r['비고']}"
        L.append(f"| {r['하위유형']} | {r['n']} | {r['기업수']} | {r['평균'] * 100:+.2f}% | "
                 f"{r['중앙값'] * 100:+.2f}% | {r['양의비율']:.0%} | {ci} | {mde} | {lit} |")
    L += ["", "30건 미만 하위유형은 ADR-018에 따라 **숫자만 싣고 검정하지 않는다.**", "",
          "---", "", "## 2. 확인 검정 — 선행연구 방향, 단측, Holm 보정", ""]
    if len(Cf):
        L += ["| 하위유형 | 예상 | 평균 | SE | t | 단측 p | Holm p | n | 기업 | 판정 |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---|"]
        for _, r in Cf.iterrows():
            L.append(f"| {r['하위유형']}{' ⚠' + r['비고'] if r['비고'] else ''} | {r['예상']} | "
                     f"{r['평균'] * 100:+.2f}% | {r['se'] * 100:.2f}%p | {r['t']:+.2f} | "
                     f"{r['p_단측']:.3g} | {r['p_Holm']:.3g} | {r['n']} | {r['기업수']} | "
                     f"**{r['판정']}** |")
        L += ["", f"검정 {len(Cf)}개(ADR-023 선정 규칙: 직접 수치 우선 → n 큰 순, 최대 6개). "
                  f"Holm 보정 후 지지 **{int((Cf['p_Holm'] < 0.05).sum())}개**.", ""]
        if (Cf["비고"] == "순환주의").any():
            L += ["> ⚠ **순환 주의**: ADR-015가 공급계약 CAR(0,+1)(n=808)을 선행연구 대형주 "
                  "수치와 맞춰 시장조정모형을 주 모형으로 골랐다. 공급계약 하위유형이 "
                  "선행연구 방향과 맞는 것은 **독립된 확인이 아니다.**", ""]
    else:
        L += ["선행연구 방향이 있으면서 30건을 넘는 하위유형이 없어 확인 검정을 돌리지 못했다.", ""]
    L += ["---", "", "## 3. 방향 적중률 — 하위유형 vs 가족", "",
          f"학습 2023-01~2025-12 중앙값 부호로 검증 **2026-01~{TEST_END:%Y-%m}** 공시의 "
          "부호를 맞힌 비율. 구간은 기업 군집 부트스트랩 95%.", "",
          "| 기준 | 학습 n | 검증 n | 기업 | 적중률 | 95% 구간 | 다수부호 기준선 |",
          "|---|---:|---:|---:|---:|---|---:|"]
    for _, r in acc.iterrows():
        nm = "하위유형" if r["기준"] == "sub_g1" else "가족(기존)"
        L.append(f"| {nm} | {int(r['학습n'])} | {int(r['검증n'])} | {int(r['기업수'])} | "
                 f"**{r['적중률']:.1%}** | [{r['ci_lo']:.1%}, {r['ci_hi']:.1%}] | "
                 f"{r['다수부호_기준선']:.1%} |")
    L += ["", "**기준선은 50%가 아니라 '항상 다수 부호로 찍었을 때의 적중률'이다.** "
              "그보다 높아야 하위유형이 정보를 더한 것이다.", "",
          "---", "", "## 4. 한계", "",
          "- 유상증자·사채는 모회사 자체 공시가 수십 건대라 하위유형으로 쪼개면 "
          "대부분 30건에 못 미친다. 선행연구 방향이 가장 뚜렷한 쪽이 정작 검정이 안 된다.",
          "- 배당 방향은 같은 기업·같은 배당구분의 **직전 공시** 대비라 첫 공시는 비교불가다.",
          "- 실적 증감율은 공시 표의 `전년동기대비증감율`을 그대로 쓴다 — 기업이 적은 값이다.",
          "- 공급계약은 ADR-015 모형 선택에 쓰인 표본이다(2절 순환 주의).", ""]
    doc.write_text("\n".join(L), encoding="utf-8")

    json.dump({"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
               "표본": int(len(solo)), "하위유형수": int(len(T)),
               "해석가능": int(len(big)), "공급계약_중앙값기준": med_ratio,
               "확인검정": Cf.to_dict("records") if len(Cf) else [],
               "적중률": acc.to_dict("records") if len(acc) else [],
               "근거": "ADR-023 · ADR-016 · ADR-018 · ADR-015(순환 주의)"},
              open(out / "g1_subtype.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2,
              default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))

    print("\n" + "=" * 78)
    print(T[T["해석가능"]][["하위유형", "n", "기업수", "평균", "중앙값", "양의비율", "MDE"]]
          .to_string(index=False, formatters={"평균": "{:+.3%}".format,
                                              "중앙값": "{:+.3%}".format,
                                              "양의비율": "{:.0%}".format,
                                              "MDE": "{:.3%}".format}))
    if len(Cf):
        print("\n확인 검정")
        print(Cf[["하위유형", "예상", "평균", "t", "p_단측", "p_Holm", "n", "기업수", "판정"]]
              .to_string(index=False, formatters={"평균": "{:+.3%}".format,
                                                  "t": "{:+.2f}".format,
                                                  "p_단측": "{:.3g}".format,
                                                  "p_Holm": "{:.3g}".format}))
    print("\n방향 적중률")
    print(acc.to_string(index=False, formatters={"적중률": "{:.1%}".format,
                                                 "ci_lo": "{:.1%}".format,
                                                 "ci_hi": "{:.1%}".format,
                                                 "다수부호_기준선": "{:.1%}".format}))
    print(f"\n문서: {doc}")
    return 0


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    raise SystemExit(main())
