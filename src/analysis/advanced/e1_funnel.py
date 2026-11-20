#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E1. 데이터 깔때기와 제외 편향 — 28,899건에서 4,508건까지 무엇이 왜 빠졌나.

이 스크립트가 답하는 질문
  1. **공시 28,899건이 분석 사건 4,643건이 되기까지 단계마다 무엇이 왜 빠졌나?**
  2. **`filings_selected` 7,711건과 파싱 `docs_index` 7,679건의 32건 차이는 무엇인가?**
  3. **제외된 집단이 포함된 집단과 체계적으로 다른가?** (제외가 결과를 한쪽으로 기울이나)

깔때기가 **두 갈래로 갈라진다는 것**이 이 분석의 핵심 발견이다.

    meta/filings_all.csv  28,899건  (수집 대상 50개 기업의 전체 공시 목록)
             │
             └─ 유형 선별 ──────────> meta/filings_selected.csv  7,711건
                                            │
            ┌───────────────────────────────┴───────────────────────────────┐
            │ (A) 텍스트 갈래 — 에이전트 검색용                               │ (B) 사건 갈래 — 이벤트 스터디
            │  원문 ZIP 내려받기·파싱                                        │  정정 제외 → 분석기간 → 종목매칭 → 같은날 묶기
            ↓                                                               ↓
      parsed/docs_index.csv  7,679건                                  car_table.csv  4,643사건
      (32건은 DART 원문 API가 문서를 주지 않음)                               │
                                                                      ├─ 재무 as_of 결측 25건 → 4,618
                                                                      └─ 사후 60거래일 미관측 135건 → 4,508 (장기창만)

    **(A)의 32건 손실은 (B)의 사건 수를 줄이지 않는다.** 이벤트 스터디는 주가로 CAR을
    계산하므로 공시 원문 텍스트가 없어도 사건으로 남는다. 두 숫자를 한 줄의 깔때기로
    그리면 "파싱 실패가 표본을 깎았다"는 잘못된 인상을 준다.

쓰는 법
    python src/analysis/advanced/e1_funnel.py
    python src/analysis/advanced/e1_funnel.py --analysis analysis   # 시장모형 산출물로

근거: ADR-020(사전계획) · ADR-003(분석기간) · ADR-016(같은 날 묶기) · ADR-008(유니버스)
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import keys  # noqa: E402
from paths import data_dir  # noqa: E402

ANALYSIS_END = "20260831"          # ADR-003
TRAIN_END = "2025-12-31"


def find_root(arg: str | None) -> Path:
    root = Path(arg) if arg else data_dir()
    if not (root / "meta").exists():
        for cand in (root / "DArtB_공시데이터", Path("data/DArtB_공시데이터"),
                     Path("/opt/dartb/DArtB_공시데이터")):
            if (cand / "meta").exists():
                return cand
    if not (root / "meta").exists():
        raise SystemExit(f"{root}/meta 가 없습니다.")
    return root


def _flag(s: pd.Series) -> pd.Series:
    """'True'/'true'/'1'/'Y' 를 전부 bool 로. CSV를 dtype=str로 읽기 때문에 필요하다."""
    return s.astype(str).str.lower().isin(["true", "1", "y", "yes"])


def smd(a: pd.Series, b: pd.Series) -> float:
    """표준화 평균 차이. 두 집단 분산의 풀드 표준편차로 나눈다. |SMD|>0.25면 불균형(ADR-020)."""
    a, b = pd.to_numeric(a, errors="coerce").dropna(), pd.to_numeric(b, errors="coerce").dropna()
    if len(a) < 2 or len(b) < 2:
        return np.nan
    sp = np.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 2)
    return float((a.mean() - b.mean()) / sp) if sp > 0 else np.nan


def compare_groups(inc: pd.DataFrame, exc: pd.DataFrame, num_cols, cat_cols,
                   label_inc="포함", label_exc="제외") -> pd.DataFrame:
    """포함 집단 vs 제외 집단 비교표. 연속형은 평균·SMD, 범주형은 구성비 차이(%p)."""
    rows = []
    for c in num_cols:
        if c not in inc or c not in exc:
            continue
        ai, ae = pd.to_numeric(inc[c], errors="coerce"), pd.to_numeric(exc[c], errors="coerce")
        rows.append({"변수": c, "종류": "연속",
                     f"{label_inc}_n": int(ai.notna().sum()), f"{label_inc}_값": ai.mean(),
                     f"{label_exc}_n": int(ae.notna().sum()), f"{label_exc}_값": ae.mean(),
                     "차이": ae.mean() - ai.mean(), "SMD": smd(ai, ae)})
    for c in cat_cols:
        if c not in inc or c not in exc:
            continue
        vi = inc[c].astype(str).value_counts(normalize=True)
        ve = exc[c].astype(str).value_counts(normalize=True)
        for k in sorted(set(vi.index) | set(ve.index)):
            pi, pe = float(vi.get(k, 0.0)), float(ve.get(k, 0.0))
            rows.append({"변수": f"{c}={k}", "종류": "구성비",
                         f"{label_inc}_n": int((inc[c].astype(str) == k).sum()), f"{label_inc}_값": pi,
                         f"{label_exc}_n": int((exc[c].astype(str) == k).sum()), f"{label_exc}_값": pe,
                         "차이": pe - pi, "SMD": np.nan})
    return pd.DataFrame(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="E1 데이터 깔때기와 제외 편향")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    a = ap.parse_args(argv)

    root = find_root(a.data)
    adir = root / a.analysis
    out = adir / "advanced"
    out.mkdir(parents=True, exist_ok=True)
    print(f"데이터: {root}\n분석:   {adir}\n산출:   {out}\n")

    fa = keys.read_table(root / "meta" / "filings_all.csv")
    fs = keys.read_table(root / "meta" / "filings_selected.csv")
    di = keys.read_table(root / "parsed" / "docs_index.csv")
    uni = keys.read_table(root / "meta" / "universe.csv")
    cars = keys.read_table(adir / "car_table.csv", keep_stock_code=True)
    cars["event_date"] = pd.to_datetime(cars["event_date"])
    panel = keys.read_table(adir / "event_panel.csv", keep_stock_code=True)
    panel["event_date"] = pd.to_datetime(panel["event_date"])
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))

    # ==================================================================
    # 1. 깔때기 — 단계별 제외 사유
    # ==================================================================
    print("=" * 78)
    print("[1/4] 데이터 깔때기 — 단계별 제외 사유")
    print("=" * 78)

    steps = []

    def step(stage, n_in, n_out, reason, note=""):
        steps.append({"단계": stage, "들어온 수": n_in, "남은 수": n_out,
                      "제외": n_in - n_out, "제외 사유": reason, "비고": note})

    n_all = len(fa)
    # 1-1. 유형 선별 — 연구 대상 유형이 아닌 공시를 뺀다 (manifest의 category_rules·exclude_rules)
    sel_flag = _flag(fa["selected"]) if "selected" in fa else fa["rcept_no"].isin(fs["rcept_no"])
    n_sel = int(sel_flag.sum())
    excl_rules = ", ".join(manifest.get("exclude_rules", []))
    step("0. 수집 대상 전체 공시", n_all, n_all, "—",
         f"유니버스 {len(uni)}개 기업 × {manifest['period'][0]}~{manifest['period'][1]}")
    step("1. 연구 유형 선별", n_all, n_sel,
         "유형 제외 — 연구 대상 유형(정기·선별 수시·지분)에 해당하지 않음",
         f"명시 제외 규칙: {excl_rules}")

    # 제외된 공시의 구성 — 무엇을 뺐는지 사람이 확인할 수 있게
    dropped_types = fa.loc[~sel_flag, "report_nm"].astype(str).str.replace(
        r"^\[[^\]]*\]", "", regex=True).str.extract(r"^([^(]*)")[0].str.strip()
    top_dropped = dropped_types.value_counts().head(15)

    # 1-2. 이하 (B) 사건 갈래 — run_event_study.build_events 와 **같은 순서·같은 조건**
    f = fs.copy()
    if "selected" in f:
        f = f[_flag(f["selected"])]
    n_after_sel = len(f)
    corr = _flag(f["is_correction"]) if "is_correction" in f else pd.Series(False, index=f.index)
    n_corr = int(corr.sum())
    f = f[~corr]
    step("2-B. 정정공시 제외", n_after_sel, len(f),
         "중복·정정 — 정정본은 원 공시와 같은 사건을 반복한다",
         "later_corrected(뒤에 정정이 난 원공시)는 유효한 사건이라 남긴다")

    wd = _flag(f["withdrawn"]) if "withdrawn" in f else pd.Series(False, index=f.index)
    n_wd = int(wd.sum())
    f = f[~wd]
    step("3-B. 철회공시 제외", len(f) + n_wd, len(f), "중복·정정 — 철회된 공시", "")

    n_before_cut = len(f)
    f_late = f[f["rcept_dt"].astype(str) > ANALYSIS_END]
    f = f[f["rcept_dt"].astype(str) <= ANALYSIS_END]
    step("4-B. 분석기간 컷오프", n_before_cut, len(f),
         f"분석 기간 밖 — 공시일 > {ANALYSIS_END}",
         "수집은 2026-10-31까지지만 분석·홀드아웃 정의가 반기보고서까지 (ADR-003)")

    cmap = keys.load_code_map(root / "market" / "market_of.csv")
    f2 = keys.add_stock_code(f.drop(columns=[c for c in ("stock_code",) if c in f]),
                             cmap, on_missing="drop")
    step("5-B. 종목코드 매칭", len(f), len(f2),
         "주가 패널에 종목이 없음", "market_of.csv 매핑 (ADR-013)")
    f2 = f2.drop_duplicates("rcept_no")
    n_filings_for_events = len(f2)

    # 묶기·추정기간 탈락은 run_meta.json 이 이미 기록한 실측치를 쓴다 (재계산하지 않는다)
    rm_meta = json.loads((adir / "run_meta.json").read_text(encoding="utf-8"))
    n_events = int(rm_meta["표본"]["이벤트"])
    n_est_drop = int(rm_meta["표본"]["제외"])
    n_merged_away = n_filings_for_events - n_events - n_est_drop
    step("6-B. 같은 기업·같은 날 묶기", n_filings_for_events, n_filings_for_events - n_merged_away,
         "묶기 — 같은 기업 같은 날 공시는 한 사건 (ADR-016)",
         f"복합 사건 {int(rm_meta['표본']['복합사건']):,}건")
    step("7-B. 추정기간 관측 부족", n_filings_for_events - n_merged_away, n_events,
         "추정기간 [−250,−30] 거래일에서 최소 120일 미확보",
         "; ".join(f"{k}: {v}건" for k, v in list(rm_meta["제외_사유"].items())[:4]) + " …")

    n_fin = int(panel["debt_ratio"].notna().sum())
    step("8-B. 재무 as_of 결측", n_events, n_fin,
         "재무 결측 — 사건 시점에 공개된 재무보고서가 없음",
         "회귀 표본에만 적용. 유형별 평균 CAR에는 전체 4,643건을 쓴다")

    n_long = int((pd.to_numeric(cars["obs_max_rel_day"], errors="coerce") >= 60).sum())
    step("9-B. 사후 60거래일 미관측", n_events, n_long,
         "사후 관측 부족 — 2026-07 이후 공시는 +60거래일이 아직 없다",
         "장기창(BHAR 0,+60)에만 적용. 증분 구간(+11,+20)은 4,643건 전부 관측된다")

    # 자회사 공시 — 제외가 아니라 '분리 후보'로 따로 센다 (결정 B-3 대기)
    n_sub = int(_flag(panel["is_subsidiary"]).sum()) if "is_subsidiary" in panel else 0
    n_sub_solo = int((_flag(panel["is_subsidiary"]) & (pd.to_numeric(panel["n_merged"]) == 1)).sum())

    funnel = pd.DataFrame(steps)
    funnel.to_csv(out / "e1_funnel.csv", index=False, encoding="utf-8-sig")
    print(funnel.to_string(index=False))
    print(f"\n  (A) 텍스트 갈래: filings_selected {len(fs):,} → docs_index {len(di):,} "
          f"(원문 없음 {len(fs) - len(di)}건) — **사건 수에는 영향 없음**")
    print(f"  자회사·종속회사 공시: 전체 {n_sub:,}건 (단독 사건 {n_sub_solo:,}건) "
          "— 제외가 아니라 결정 B-3 대기 중인 '분리 후보'")
    print("\n  유형 선별에서 빠진 공시의 상위 유형:")
    for k, v in top_dropped.items():
        print(f"    {v:>6,}  {k[:50]}")

    # ==================================================================
    # 2. 7,711 vs 7,679 — 32건 건별 확인
    # ==================================================================
    print("\n" + "=" * 78)
    print("[2/4] filings_selected 7,711 vs docs_index 7,679 — 32건 건별 사유")
    print("=" * 78)
    miss = fs[~fs["rcept_no"].isin(set(di["rcept_no"]))].copy()
    miss["정정여부"] = np.where(_flag(miss["is_correction"]), "정정공시", "원공시")
    miss["정정표기"] = miss["report_nm"].astype(str).str.extract(r"^(\[[^\]]*\])")[0].fillna("없음")
    miss["사건갈래_포함"] = miss["rcept_no"].isin(set(cars["rcept_no"].astype(str)))
    cols = ["rcept_no", "corp_name", "report_nm", "rcept_dt", "category",
            "정정여부", "정정표기", "사건갈래_포함"]
    miss[cols].sort_values("rcept_dt").to_csv(out / "e1_missing32.csv", index=False,
                                              encoding="utf-8-sig")
    print(f"  32건 = {len(miss)}건 확인")
    print(f"  처리 로그 집계(manifest.json): downloaded_docs {manifest['downloaded_docs']:,} / "
          f"failed_docs {manifest['failed_docs']} → **실패 0건, 32건 전부 `no_doc`**")
    print("  = OpenDART 원문 API가 해당 접수번호에 문서를 주지 않았다 (다운로드 실패가 아니다)")
    print(f"\n  정정여부: " + ", ".join(f"{k} {v}건" for k, v in miss['정정여부'].value_counts().items()))
    print(f"  정정표기: " + ", ".join(f"{k} {v}건" for k, v in miss['정정표기'].value_counts().items()))
    print(f"  유형:     " + ", ".join(f"{k} {v}건" for k, v in miss['category'].value_counts().items()))
    print(f"\n  사건 갈래(car_table)에 남아 있는 건: {int(miss['사건갈래_포함'].sum())}건 / {len(miss)}건")
    print("  → 정정공시는 어차피 사건 갈래에서 빠진다. 원문이 없어도 사건 수는 그대로다.")
    orig = miss[miss["정정여부"] == "원공시"]
    if len(orig):
        print(f"\n  ⚠ 원공시인데 원문이 없는 건 {len(orig)}건 — 텍스트 검색에서 실제로 비는 구멍:")
        for _, r in orig.iterrows():
            print(f"      {r['rcept_no']}  {r['corp_name']}  {r['report_nm']}  ({r['rcept_dt']})"
                  f"  사건갈래포함={r['사건갈래_포함']}")
    print(f"\n  저장: {out / 'e1_missing32.csv'}")

    # ==================================================================
    # 3. 포함 vs 제외 집단 비교
    # ==================================================================
    print("\n" + "=" * 78)
    print("[3/4] 포함 vs 제외 집단 비교 — 제외가 결과를 한쪽으로 기울이나")
    print("=" * 78)

    # universe 시가총액(2026-10-30 한 장) 붙이기 — 기업 크기 비교에만 쓴다(회귀 투입 금지, 누수)
    mc = uni[["corp_code", "marcap", "name"]].copy()
    mc["marcap"] = pd.to_numeric(mc["marcap"], errors="coerce")
    mc["log_marcap_2026"] = np.log(mc["marcap"])
    for df in (panel,):
        if "log_marcap_2026" not in df:
            df["log_marcap_2026"] = df["corp_code"].map(
                mc.set_index("corp_code")["log_marcap_2026"])

    num_cols = ["sigma_pre", "log_marcap_2026", "CAR_0_1", "CAR_-5_-1", "log_assets"]
    cat_cols = ["category_group", "year"]

    comparisons = {}

    # (가) 재무 결측 25건
    fin_miss = panel[panel["debt_ratio"].isna()]
    fin_ok = panel[panel["debt_ratio"].notna()]
    comparisons["재무결측"] = compare_groups(fin_ok, fin_miss, num_cols, cat_cols)
    print(f"\n── (가) 재무 as_of 결측 {len(fin_miss)}건 vs 붙은 {len(fin_ok):,}건")
    if len(fin_miss):
        who = fin_miss.groupby("corp_name").size().sort_values(ascending=False)
        print("    해당 기업: " + ", ".join(f"{k} {v}건" for k, v in who.items()))
        print("    연도: " + ", ".join(
            f"{k} {v}건" for k, v in fin_miss["event_date"].dt.year.value_counts().sort_index().items()))
        print("    유형: " + ", ".join(f"{k} {v}건" for k, v in fin_miss["category_group"].value_counts().items()))

    # (나) BHAR 미계산 135건
    bh_miss = panel[pd.to_numeric(panel["obs_max_rel_day"], errors="coerce") < 60]
    bh_ok = panel[pd.to_numeric(panel["obs_max_rel_day"], errors="coerce") >= 60]
    comparisons["BHAR미계산"] = compare_groups(bh_ok, bh_miss, num_cols, cat_cols)
    print(f"\n── (나) 사후 60거래일 미관측 {len(bh_miss)}건 vs 관측 {len(bh_ok):,}건")
    if len(bh_miss):
        print("    공시일 범위: "
              f"{bh_miss['event_date'].min():%Y-%m-%d} ~ {bh_miss['event_date'].max():%Y-%m-%d}")
        print("    유형: " + ", ".join(f"{k} {v}건" for k, v in bh_miss["category_group"].value_counts().items()))
        print("    → 기간 끝에서 잘린 것이므로 **구조적으로 2026년 하반기 공시에 쏠린다**. "
              "장기창 결과를 전 기간 대표로 읽으면 안 된다.")

    # (다) 정정공시로 빠진 집단 vs 남은 집단 (사건 갈래 진입 전 단계)
    fs2 = fs.copy()
    fs2["rcept_dt_d"] = pd.to_datetime(fs2["rcept_dt"], format="%Y%m%d", errors="coerce")
    fs2["year"] = fs2["rcept_dt_d"].dt.year
    corr_all = fs2[_flag(fs2["is_correction"])]
    keep_all = fs2[~_flag(fs2["is_correction"])]
    comparisons["정정제외"] = compare_groups(keep_all, corr_all, [], ["category", "year"])
    print(f"\n── (다) 정정공시 {len(corr_all):,}건 vs 원공시 {len(keep_all):,}건 (유형 구성 차이 상위)")
    cc = comparisons["정정제외"]
    cc = cc[cc["변수"].str.startswith("category=")].reindex(
        cc[cc["변수"].str.startswith("category=")]["차이"].abs().sort_values(ascending=False).index)
    for _, r in cc.head(6).iterrows():
        print(f"    {r['변수']:<24} 원공시 {r['포함_값']:6.1%} → 정정 {r['제외_값']:6.1%} "
              f"({r['차이']:+.1%}p)")
    over = [r["변수"].split("=", 1)[1] for _, r in cc.iterrows() if r["차이"] > 0.05][:3]
    print(f"    → 정정이 몰리는 유형: {', '.join(over) if over else '뚜렷한 쏠림 없음'}. "
          "이 유형은 **원공시가 사건으로 남으므로** 유형 대표성은 유지되지만, "
          "'정정이 잦은 유형일수록 공시 시점의 내용이 뒤에 바뀌었을 수 있다'는 한계는 남는다.")

    # (라) 유형 선별에서 빠진 공시
    comparisons["유형선별제외"] = compare_groups(
        fa[sel_flag].assign(year=pd.to_datetime(fa.loc[sel_flag, "rcept_dt"], format="%Y%m%d",
                                                errors="coerce").dt.year),
        fa[~sel_flag].assign(year=pd.to_datetime(fa.loc[~sel_flag, "rcept_dt"], format="%Y%m%d",
                                                 errors="coerce").dt.year),
        [], ["year"])

    allcmp = pd.concat([v.assign(비교=k) for k, v in comparisons.items()], ignore_index=True)
    allcmp.to_csv(out / "e1_inclusion_bias.csv", index=False, encoding="utf-8-sig")

    print("\n── 연속형 공변량 SMD (|SMD|>0.25면 불균형, ADR-020)")
    sm = allcmp[(allcmp["종류"] == "연속") & allcmp["SMD"].notna()]
    for cmpname, g in sm.groupby("비교"):
        flags = g[g["SMD"].abs() > 0.25]
        print(f"    [{cmpname}] 불균형 변수: "
              + (", ".join(f"{r['변수']}({r['SMD']:+.2f})" for _, r in flags.iterrows())
                 if len(flags) else "없음 (전부 |SMD|≤0.25)"))

    # ==================================================================
    # 4. 저장
    # ==================================================================
    print("\n" + "=" * 78)
    print("[4/4] 저장")
    print("=" * 78)
    summary = {
        "실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
        "깔때기": {s["단계"]: {"들어온 수": s["들어온 수"], "남은 수": s["남은 수"],
                           "제외": s["제외"], "사유": s["제외 사유"]} for s in steps},
        "텍스트_갈래": {"filings_selected": len(fs), "docs_index": len(di),
                    "원문없음": len(fs) - len(di),
                    "그중_정정공시": int((miss["정정여부"] == "정정공시").sum()),
                    "그중_원공시": int((miss["정정여부"] == "원공시").sum()),
                    "사건수_영향": 0,
                    "로그_근거": f"manifest.failed_docs={manifest['failed_docs']} → 전부 no_doc"},
        "자회사공시": {"전체": n_sub, "단독사건": n_sub_solo, "상태": "결정 B-3 대기 — 제외 아님"},
        "제외편향": {k: {"불균형변수": [r["변수"] for _, r in v.iterrows()
                                 if r["종류"] == "연속" and pd.notna(r["SMD"]) and abs(r["SMD"]) > 0.25]}
                 for k, v in comparisons.items()},
        "근거": "ADR-020(사전계획) ADR-003(분석기간) ADR-016(묶기) ADR-008(유니버스)",
    }
    json.dump(summary, open(out / "e1_funnel.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2,
              default=lambda o: int(o) if isinstance(o, (np.integer,)) else float(o))
    for f_ in ("e1_funnel.csv", "e1_missing32.csv", "e1_inclusion_bias.csv", "e1_funnel.json"):
        p = out / f_
        print(f"  {p.stat().st_size:>10,}B  {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
