#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`car_table` + 재무위험 + 규모 + 공시 하위유형 → **조건별 분석용 이벤트 패널**.

이 스크립트가 답하는 질문: **"재무 상태가 공시 반응을 바꾸는가"를 보려면 한 행에 무엇이 있어야 하나?**

중간점검(2026-11-13)에서 확인된 공백을 메운다 — `car_table`에 재무위험·규모·하위유형 열이
없어서 `cross_section_regression()`과 `coverage()`를 한 번도 호출하지 못했다.

    run_event_study.py → car_table.csv
                              ↓  (이 스크립트)
                         event_panel.csv  →  run_conditional.py (회귀·커버리지)
                                          →  src/apps/car_dashboard (그림)

## 결정 4 (ADR-018)에서 정한 것 — 결과를 보고 바꾸지 않는다

| 항목 | 값 | 이유 |
|---|---|---|
| 주 재무위험 지표 | **부채비율(`debt_ratio`)**, 사건일 기준 `as_of` | 선행연구(무상증자·유상증자)와 비교 가능 |
| 보조 지표 | 이자보상배율(`icr`) | 적자 기업에서 값이 튀어 보조로만 |
| 회귀 투입 | **연속값** | 분위로 자르면 정보를 버리고 임계값 선택이 자의적 |
| 그림·표 | **3분위**(`debt_q3`) | 선행연구와 같은 제시 방식 |
| 분위 기준선 | **학습 기간(2023-01~2025-12) 분포** | 검증 기간 분포를 쓰면 미래 정보 누수(철칙 1) |
| 규모 통제 | **log(자산총계)** `log_assets` (as_of) | 시가총액은 기준일(2026-10-30) 한 장뿐이라 2023년 사건에 쓰면 누수다 |
| 유형 묶음 | 7개 그룹(`category_group`) | 유형×분위 칸마다 30건을 넘기려면 묶어야 한다 |
| 강건성 | 기업 내 편차(`debt_ratio_demeaned`) | 조선처럼 업종상 부채비율이 원래 높은 곳의 편향 제거 |

**미래 정보 누수 방지(철칙 1)**: 재무 수치는 실적 기간이 아니라 **해당 보고서 공시일부터**
쓴다. `risk_metrics.as_of()`가 `available_from`으로 그 처리를 하고, 공시일 당일 공개분은
시각을 모르므로 제외한다. 기업 내 편차도 **그 시점까지 공개된 값만**으로 평균을 낸다.

쓰는 법
    python src/analysis/build_event_panel.py                      # 주 결과 폴더
    python src/analysis/build_event_panel.py --analysis analysis   # 시장모형 산출물에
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

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import keys  # noqa: E402
import risk_metrics as rm  # noqa: E402
from paths import data_dir  # noqa: E402

# ADR-018에서 사전 확정
MAIN_RISK = "debt_ratio"          # 주 재무위험 지표
AUX_RISK = "icr"                  # 보조
TRAIN_END = "2025-12-31"          # 분위 기준선을 만드는 학습 기간의 끝 (ADR-003 홀드아웃)
RISK_COLS = ["debt_ratio", "liab_to_assets", "borrowing_dependence", "current_ratio",
             "op_margin", "roa_ytd", "ocf_to_assets_ytd", "icr", "interest_source",
             "marginal", "capital_impaired", "log_assets", "bsns_year", "reprt_code",
             "available_from"]

# 유형 묶음 — 유형×분위 칸마다 표본 30건을 넘기기 위한 사전 정의 (ADR-018)
CATEGORY_GROUP = {
    "증자감자": "자본조달", "사채발행": "자본조달",
    "자기주식": "주주환원", "배당": "주주환원",
    "공급계약": "영업·투자", "시설투자": "영업·투자", "유형자산": "영업·투자",
    "실적": "잠정실적",
    "사업보고서": "정기보고서", "반기보고서": "정기보고서", "분기보고서": "정기보고서",
    "대량보유": "지분변동", "최대주주변동": "지분변동",
    "합병분할": "구조변경", "타법인주식": "구조변경",
    "소송": "기타",
}


def find_root(arg: str | None) -> Path:
    root = Path(arg) if arg else data_dir()
    if not (root / "meta").exists():
        for cand in (root / "DArtB_공시데이터", Path("data/DArtB_공시데이터"),
                     Path("/opt/dartb/DArtB_공시데이터")):
            if (cand / "meta").exists():
                return cand
    if not (root / "meta").exists():
        raise SystemExit(f"{root}/meta 가 없습니다. --data 로 지정하거나 fetch_data.py 로 받으세요.")
    return root


def expanding_firm_mean(metrics: pd.DataFrame, col: str) -> pd.DataFrame:
    """기업별 **그 시점까지 공개된** 지표의 누적 평균. 기업 내 편차(강건성)의 기준선이다.

    왜 단순 기업 평균이 아닌가: 전체 기간 평균에는 사건 이후에 공개된 보고서가 들어간다.
    그걸 기준선으로 쓰면 미래 정보가 섞인다(철칙 1). `expanding()`은 과거만 본다."""
    m = metrics.dropna(subset=["available_from"]).sort_values(["corp_code", "available_from"]).copy()
    m[f"{col}_firm_mean"] = m.groupby("corp_code")[col].transform(
        lambda s: s.expanding().mean())
    return m


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="조건별 분석용 이벤트 패널 만들기")
    ap.add_argument("--data", help="데이터 폴더")
    ap.add_argument("--available-from", choices=("api", "original"), default="api",
                    help="재무 지표의 공개일 기준. api(기본)=재무 API가 가리키는 공시일, "
                         "original=같은 기간 정기보고서의 최초 공시일. "
                         "original은 결측을 471->288건으로 줄이지만 재작성값을 원공시일에 "
                         "쓰는 누수 위험이 있다 (_workspace/p5_... 회의자료 1-2절)")
    ap.add_argument("--restated-values", choices=("api", "original"), default="api",
                    help="재작성(restated) 보고서의 부채비율을 무엇으로 계산할지. "
                         "api(기본)=재무 API의 재작성값, original=최초 공시 원문의 "
                         "부채총계·자본총계 파싱값(parsed/validation.csv 정정비교). "
                         "--available-from original과 같이 쓰면 날짜와 숫자가 둘 다 "
                         "그 시점 것이 된다 (_workspace/p5_... 회의자료 1-2절)")
    ap.add_argument("--analysis", default="analysis_market_adj",
                    help="car_table이 있는 폴더 이름 (기본: analysis_market_adj = 주 결과)")
    a = ap.parse_args(argv)

    root = find_root(a.data)
    adir = root / a.analysis
    car_path = adir / "car_table.csv"
    if not car_path.exists():
        raise SystemExit(f"{car_path} 가 없습니다. 먼저 run_event_study.py 를 돌리세요.")
    print(f"데이터: {root}\n분석:   {adir}\n")

    # 1. car_table
    print("[1/6] car_table")
    cars = keys.read_table(car_path, keep_stock_code=True)
    cars["event_date"] = pd.to_datetime(cars["event_date"])
    print(f"  {len(cars):,}행 · 열 {len(cars.columns)}개")

    # 2. 재무지표 — 보고서 공시일부터 사용 가능 (철칙 1)
    print("[2/6] 재무지표 (as_of 사건일)")
    fin = keys.read_table(root / "meta" / "financials_api.csv")
    # 추가 수집분(2022 3분기 등)은 **별도 파일**에 있다. 원본을 덮어쓰지 않으려고
    # 나눠 뒀으므로(철칙 5) 읽을 때 합친다. 없으면 그냥 넘어간다.
    extra_p = root / "meta" / "financials_api_extra.csv"
    if extra_p.exists():
        extra = keys.read_table(extra_p)
        # **이미 원본에 있는 (기업·연도·보고서)는 버린다.** 같은 기간이 두 번 들어오면
        # 차입금처럼 **여러 행을 합산하는 계정이 두 배가 된다**(risk_metrics.borrowings).
        # extra는 "원본에 없는 기간"을 담는 파일이므로 기간 단위로 거르는 것이 맞다.
        have = set(zip(fin["corp_code"].astype(str), fin["bsns_year"].astype(str),
                       fin["reprt_code"].astype(str)))
        key3 = list(zip(extra["corp_code"].astype(str), extra["bsns_year"].astype(str),
                        extra["reprt_code"].astype(str)))
        keep = [k not in have for k in key3]
        dropped = len(extra) - sum(keep)
        extra = extra[keep]
        before = len(fin)
        fin = pd.concat([fin, extra], ignore_index=True)
        print(f"  추가 재무 {len(extra):,}행 합침 ({before:,} -> {len(fin):,}) — {extra_p.name}"
              + (f" · 원본에 이미 있는 기간 {dropped:,}행은 버렸다(이중 합산 방지)" if dropped else ""))
    filings = keys.read_table(root / "meta" / "filings_selected.csv")
    # 수집 범위 밖(2022년) 공시 목록 — **공개일 찾기에만** 쓴다.
    #
    # 왜 필요한가: 2022 3분기 재무를 추가 수집해도(--fin-extra 2022:11014) 그 보고서의
    # **공시일을 모르면 쓸 수 없다.** attach_available_from이 공시일을 filings에서 찾는데
    # 2022-11 공시가 수집 범위(2023-01-01~) 밖이라 available_from이 NaT가 되고,
    # as_of가 그 행을 버린다(실측 49행 중 48행). 그래서 목록만 따로 받아 붙인다:
    #   python src/pipeline/dart_collect.py filings --filings-extra 20221001:20221231
    # **사건 모집단은 늘지 않는다** — car_table(=수집 대상 공시)만이 사건이고,
    # 이 파일은 날짜 조회용이다 (수집 기간 고정: ADR-003).
    extra_f = sorted((root / "meta").glob("filings_extra_*.csv"))
    if extra_f:
        add = pd.concat([keys.read_table(p) for p in extra_f], ignore_index=True)
        need = [c for c in ("corp_code", "rcept_no", "rcept_dt", "report_nm") if c in add]
        before = len(filings)
        filings = pd.concat([filings, add[need]], ignore_index=True).drop_duplicates("rcept_no")
        print(f"  수집 범위 밖 공시 목록 {len(add):,}건 합침 ({before:,} -> {len(filings):,}) — "
              f"{', '.join(p.name for p in extra_f)} (공개일 조회용)")
    # 재작성 행의 수치를 원문으로 되돌리는 옵션 — 원문 대조값은 parsed/validation.csv에만 있다
    val = None
    if a.restated_values == "original":
        val_p = root / "parsed" / "validation.csv"
        if not val_p.exists():
            raise SystemExit(f"{val_p} 가 없습니다 (fetch_data.py --set small). "
                             "--restated-values original은 이 파일이 있어야 합니다.")
        val = pd.read_csv(val_p, dtype=str)
    metrics = rm.build_metrics(fin, filings, prefer_original_date=(a.available_from == "original"),
                               validation=val)
    print(f"  재무 보고서 {len(metrics):,}행 (기업 {metrics['corp_code'].nunique()}개), "
          f"공개일 확인 {int(metrics['available_from'].notna().sum()):,}행")
    if "restated" in metrics:
        n_re = int(metrics["restated"].sum())
        swapped = int((metrics.get("debt_ratio_source", pd.Series(dtype=str)) == "원공시파싱").sum())
        print(f"  재작성(restated) 보고서 {n_re:,}행"
              + (f" · 그중 부채비율을 원문값으로 되돌린 행 {swapped:,}개" if a.restated_values == "original"
                 else " (수치는 API 재작성값 그대로 — --restated-values original로 바꿀 수 있다)"))
    metrics = expanding_firm_mean(metrics, MAIN_RISK)
    # merge_asof는 조인 키의 dtype이 정확히 같아야 한다. keys.read_table은 pandas StringDtype을
    # 주고 risk_metrics는 object(str)을 주므로, 둘 다 평범한 str로 맞춘다.
    cars["corp_code"] = cars["corp_code"].astype("object").astype(str)
    metrics["corp_code"] = metrics["corp_code"].astype("object").astype(str)
    panel = rm.as_of(cars, metrics, date_col="event_date", key="corp_code",
                     cols=RISK_COLS + [f"{MAIN_RISK}_firm_mean"])
    got = int(panel[MAIN_RISK].notna().sum())
    print(f"  {MAIN_RISK} 붙은 이벤트: {got:,}건 / {len(panel):,}건 ({got / len(panel):.1%})")
    if got < len(panel):
        miss = panel[panel[MAIN_RISK].isna()]
        print(f"    못 붙은 {len(miss):,}건 — 사유: 사건 전 공개된 재무보고서가 없음"
              f"(가장 이른 사건 {panel['event_date'].min():%Y-%m}) 또는 자본잠식(비교 불가)")
        print("    연도별 결측: " + ", ".join(
            f"{y}년 {n:,}건" for y, n in miss["event_date"].dt.year.value_counts().sort_index().items()))

    # 3. 공시 하위유형 — events_base.csv (코스피 교체 전 산출물일 수 있어 대조하고 쓴다)
    print("[3/6] 공시 하위유형")
    eb_path = root / "meta" / "events_base.csv"
    if eb_path.exists():
        eb = keys.read_table(eb_path)
        cols = [c for c in ("rcept_no", "subtype", "offer_type", "is_original_event",
                            "subsidiary_report", "dup_separate") if c in eb]
        eb = eb[cols].drop_duplicates("rcept_no")
        before = len(panel)
        panel = panel.merge(eb, on="rcept_no", how="left")
        assert len(panel) == before, "하위유형 조인에서 행이 늘었다 — rcept_no 중복 확인"
        hit = int(panel["subtype"].notna().sum()) if "subtype" in panel else 0
        print(f"  events_base 조인: {hit:,}건에 subtype (나머지는 하위유형이 없는 유형)")
    else:
        print("  events_base.csv 없음 — subtype 없이 진행")

    # 3-b. 자회사 공시 표시 — **보고서명이 기준이다**
    #
    # `유상증자결정(종속회사의주요경영사항)`은 **해외·종속회사의 증자**를 모회사가
    # 알리는 공시다. 모회사 주주에게는 다른 사건이라 같은 유형으로 묶어 평균을 내면
    # 안 된다(결정 B-3). 실측: 단독 사건 3,743건 중 320건이고 **자본조달 묶음은
    # 62%가 자회사 공시**다 — 빼면 그 묶음 CAR(0,+1) 중앙값이 -0.85%에서 +0.23%로
    # 부호가 바뀐다.
    #
    # `events_base.subsidiary_report`만으로는 모자란다. 그 플래그가 True인데 보고서명에
    # 표기가 없는 경우는 0건이고, 반대로 **보고서명에만 있는 경우가 50건**이다
    # (`주요사항보고서(유상증자결정)(자회사의 주요경영사항)` 등). 게다가 플래그가 빈
    # 값인 사건이 793건이다. 그래서 보고서명을 기준으로 삼고 플래그를 합집합으로 더한다.
    print("[3-b/6] 자회사 공시 표시")
    nm = panel["report_nm"].astype(str) if "report_nm" in panel else pd.Series("", index=panel.index)
    if "report_nm" not in panel:
        docs = root / "parsed" / "docs_index.csv"
        if docs.exists():
            di = keys.read_table(docs)[["rcept_no", "report_nm"]].drop_duplicates("rcept_no")
            panel = panel.merge(di, on="rcept_no", how="left")
            nm = panel["report_nm"].astype(str)
    by_name = nm.str.contains("종속회사|자회사", regex=True, na=False)
    by_flag = (panel["subsidiary_report"].astype(str).str.lower() == "true"
               if "subsidiary_report" in panel else False)
    panel["is_subsidiary"] = by_name | by_flag
    n_sub = int(panel["is_subsidiary"].sum())
    print(f"  자회사 공시 {n_sub:,}건 (보고서명 {int(by_name.sum()):,} / 플래그 "
          f"{int(by_flag.sum()) if hasattr(by_flag, 'sum') else 0:,})")

    # 4. 유형 묶음과 연도
    print("[4/6] 유형 묶음 · 연도")
    panel["category_group"] = panel["category"].map(CATEGORY_GROUP).fillna("기타")
    panel["year"] = panel["event_date"].dt.year
    panel["period"] = np.where(panel["event_date"] <= pd.Timestamp(TRAIN_END), "학습", "검증")
    unmapped = sorted(set(panel.loc[panel["category_group"] == "기타", "category"].dropna()) - {"소송"})
    if unmapped:
        print(f"  ⚠ 묶음 정의에 없는 유형 → '기타'로: {unmapped}  (CATEGORY_GROUP에 추가할지 결정 필요)")
    print("  " + ", ".join(f"{k} {v:,}" for k, v in panel["category_group"].value_counts().items()))

    # 5. 3분위 — 학습 기간 분포로 기준선을 만들고 검증 기간에 그대로 적용 (누수 방지)
    print("[5/6] 부채비율 3분위 (기준선 = 학습 기간)")
    tr = panel[(panel["period"] == "학습") & panel[MAIN_RISK].notna()][MAIN_RISK]
    if len(tr) >= 30:
        cut = [tr.quantile(1 / 3), tr.quantile(2 / 3)]
        panel["debt_q3"] = pd.cut(panel[MAIN_RISK], [-np.inf] + list(cut) + [np.inf],
                                  labels=["하(낮은위험)", "중", "상(높은위험)"])
        print(f"  기준선: {cut[0]:.3f} / {cut[1]:.3f} (학습 {len(tr):,}건의 1/3·2/3 분위)")
        for p in ("학습", "검증"):
            vc = panel.loc[panel["period"] == p, "debt_q3"].value_counts().reindex(
                ["하(낮은위험)", "중", "상(높은위험)"])
            print(f"    {p}: " + ", ".join(f"{k} {int(v):,}" for k, v in vc.items()))
    else:
        panel["debt_q3"] = pd.NA
        print(f"  ⚠ 학습 표본 {len(tr)}건 — 3분위를 만들지 않았다")
    # 기업 내 편차 (강건성) — 업종상 부채비율이 원래 높은 기업의 편향을 뺀다
    panel["debt_ratio_demeaned"] = panel[MAIN_RISK] - panel[f"{MAIN_RISK}_firm_mean"]
    # 한계기업은 집단이 거의 비어 보조 표시로만 쓴다 (ADR-018)
    n_marg = int(panel["marginal"].astype(str).str.lower().eq("true").sum()) if "marginal" in panel else 0
    print(f"  한계기업 플래그: {n_marg:,}건 — 집단이 작아 **보조 표시로만** 쓴다 (ADR-018)")

    # 6. 저장
    print("[6/6] 저장")
    panel.to_csv(adir / "event_panel.csv", index=False, encoding="utf-8-sig")
    # 유형 묶음 × 분위 칸별 표본 — 30건 미만 칸은 해석하지 않는다
    if panel["debt_q3"].notna().any():
        cell = panel.pivot_table(index="category_group", columns="debt_q3", values="rcept_no",
                                 aggfunc="count", fill_value=0, observed=False)
        cell["합계"] = cell.sum(axis=1)
        cell.to_csv(adir / "cell_counts.csv", encoding="utf-8-sig")
        print("\n유형 묶음 × 부채비율 3분위 표본 수 (30건 미만 칸은 해석 금지)")
        print(cell.to_string())
        thin = [(i, c) for i in cell.index for c in cell.columns[:-1] if 0 < cell.loc[i, c] < 30]
        if thin:
            print("  ⚠ 30건 미만 칸: " + ", ".join(f"{i}×{c}({cell.loc[i, c]})" for i, c in thin))
    json.dump({
        "실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
        "입력": str(car_path), "행": int(len(panel)),
        "설정": {"main_risk": MAIN_RISK, "aux_risk": AUX_RISK, "train_end": TRAIN_END,
                "size_control": "log_assets (as_of) — 시가총액은 누수라 쓰지 않는다",
                "category_group": CATEGORY_GROUP},
        "결측": {MAIN_RISK: int(panel[MAIN_RISK].isna().sum()),
                "log_assets": int(panel["log_assets"].isna().sum())},
        "근거": "철칙 1(누수) ADR-003(홀드아웃) ADR-018(재무위험 집단화)",
    }, open(adir / "event_panel_meta.json", "w", encoding="utf-8"), ensure_ascii=False,
        indent=2, default=str)
    for f in ("event_panel.csv", "cell_counts.csv", "event_panel_meta.json"):
        p = adir / f
        if p.exists():
            print(f"  {p.stat().st_size:>12,}B  {f}")
    print("\n다음: python src/analysis/run_conditional.py  (조건별 회귀 + 2026 커버리지)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
