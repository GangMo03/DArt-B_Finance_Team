#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""이벤트 스터디를 실데이터로 돌려 `data/<...>/analysis_*/`에 결과를 만든다.

이 스크립트가 답하는 질문: **공시가 나오면 주가가 어떻게 반응했고, 그 영향이 얼마나 지속됐나?**

이게 연구의 본체이고, 아래 전부가 이 산출물에 매달려 있다.

    car_table.csv  →  src/analysis/build_event_panel.py (재무위험 결합)
                   →  src/analysis/run_conditional.py   (조건별 회귀·커버리지)
                   →  src/agent/tools.py 의 event_stats()  →  에이전트의 이벤트반응 답변
                   →  골든셋 이벤트반응 문항의 정답
                   →  src/apps/car_dashboard 의 시각화 입력 (병익)

계산은 전부 `event_study.py`의 함수가 한다. 이 파일은 **순서대로 부르고 저장할 뿐**이다
(작업 철칙 2: 계산은 LLM에 맡기지 않는다).

쓰는 법
    python src/analysis/run_event_study.py                    # 주 결과 (시장조정모형)
    python src/analysis/run_event_study.py --model market      # 강건성: 시장모형
    python src/analysis/run_event_study.py --model market_beta # 강건성: 알파 0 시장모형
    python src/analysis/run_event_study.py --no-merge-same-day # 같은 날 묶기 전 표본
    python src/analysis/run_event_study.py --lag 1             # 민감도: 다음 거래일 기준

고정된 설계 — 결과를 보고 바꾸지 않는다
    사건일   공시일(거래일이 아니면 다음 거래일) = 0일                   ADR-004
    추정기간 [−250, −30] 거래일, 최소 관측 120일                        ADR-001
    사건창   (−5,−1) 사전유출 / (−1,+1) 선행연구비교 /
             (0,+1) **주 결과** / (0,+5) / (0,+20), BHAR(0,+60)          ADR-004
    모형     **시장조정모형 AR = R − Rm (주 결과)**                      ADR-015
             시장모형·알파0 시장모형은 강건성으로 함께 보고한다
    사건단위 **같은 기업 같은 날 공시는 한 사건으로 묶는다**             ADR-016
    검정     **공시일 군집 보정 t (주 검정)** + 독립가정 t(비교) +
             달력시간 포트폴리오 Newey–West(강건성)                      ADR-016
    지속     **CAR 경로 검정(주) + 매칭 변동성 비율**,
             복귀 규칙 "1.1배 이내가 5거래일 연속" 사전 고정             ADR-017
    주가     거래량 0인 날은 결측 — 거래정지를 수익률 0으로 쓰지 않는다  ADR-012
    조인     corp_code 하나로. stock_code는 주가 붙일 때만              ADR-013

만들어지는 파일
    car_table.csv           이벤트 × 사건창 CAR + BHAR + 메타 (**정본. 다음 단계가 읽는다**)
    ar_panel.csv.gz         이벤트 × 상대일 AR (큰 파일. 재집계·그림용)
    aar_caar.csv            상대일별 평균 AR·누적 CAAR + 독립가정 t + **군집 보정 t**
    by_category.csv         공시 유형별 요약 (표본수·평균 CAR·독립 t·군집 t)
    duration.json           지속기간 — CAR 경로 검정 · 매칭 변동성 · 달력시간 포트폴리오
    duration_by_category.csv 유형별 지속기간 (에이전트가 읽는다)
    variance_by_day.csv     상대일별 변동성 비율 (추정기간 기준 / 매칭 기준 둘 다)
    calendar_time.csv       달력시간 포트폴리오 일별 시계열
    placebo.csv             가짜 사건일 진단 — 모형 편향 확인 (ADR-015)
    overlap_summary.csv     겹침 비율 (±1 / ±2 / ±20 거래일)
    run_meta.json           이 실행의 설정·표본 수·제외 사유 — **재현에 필요하다**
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
from event_study import (  # noqa: E402
    _cluster_test, _cs_test, aar_caar, abnormal_panel, abnormal_returns, assign_event_dates,
    bhar_table, calendar_time_portfolio, car_path_tests, car_table, control_denominator,
    merge_same_day_events, overlap_flags, placebo_events, placebo_test, settle_day,
    stock_returns, variance_ratio, variance_ratio_matched,
)
from panel import load_standard_panel  # noqa: E402
from paths import data_dir  # noqa: E402

# ADR-004에서 사전 확정. 결과를 보고 바꾸지 않는다.
CAR_WINDOWS = ((-5, -1), (-1, 1), (0, 1), (0, 5), (0, 20))
BHAR_WINDOWS = ((0, 20), (0, 60))
EST = (-250, -30)
PRE = (-60, -11)                 # sigma_pre 구간 (ADR-017)
MIN_OBS = 120
AR_WINDOW = (-5, 60)
MAIN_WINDOW = "CAR_0_1"          # 주 결과
# 분석 기간의 끝 — **공시일 기준**. CLAUDE.md 분석 기간과 ADR-003 홀드아웃 정의가
# "2026년 반기보고서(공시일 2026-08 중순)까지"이므로 2026-08-31에서 끊는다.
# 수집은 2026-10-31까지 돼 있지만(ADR-008 표본), 2026-09·10 공시를 분석에 넣으면
# 검증 구간이 ADR-003에 적은 '2026-01~08'과 달라진다. 민감도로 보려면 --analysis-end로 늘린다.
ANALYSIS_END = "20260831"
# ADR-016: 겹침은 주 사건창 기준으로 본다. ±20은 비교용으로 남긴다.
OVERLAP_WINDOWS = (1, 2, 20)
# ADR-017: 지속기간 판정 규칙 — 사전 고정
PATH_WINDOWS = ((2, 5), (2, 20))
PATH_END = 20
VR_TOL, VR_RUN, VR_EXCLUDE = 0.10, 5, 2
MIN_CAT_N = 30                   # 유형별 결과를 "보통 이렇다"로 말할 최소 표본


def build_events(root: Path, calendar, lag: int, merge_same_day: bool = True,
                 analysis_end: str = ANALYSIS_END) -> pd.DataFrame:
    """`meta/filings_selected.csv` → 이벤트 테이블 (rcept_no, corp_code, stock_code, event_pos, 메타).

    조인은 `corp_code` 하나로 한다(ADR-013). `stock_code`는 주가를 붙일 때만 쓰고,
    파일에 들어 있는 `stock_code` 열은 믿지 않고 `market_of.csv` 매핑으로 다시 만든다.

    `merge_same_day=True`(기본)면 **같은 기업·같은 이벤트일 공시를 한 사건으로 묶는다**(ADR-016).
    같은 날 잠정실적과 배당이 나오면 반응을 둘로 나눌 수 없는데, 둘을 독립 관측치로 세면
    같은 하루를 두 번 쓰는 것이 되어 t값이 부풀려진다.
    """
    f = keys.read_table(root / "meta" / "filings_selected.csv")
    before = len(f)
    if "selected" in f:
        f = f[f["selected"].astype(str).str.lower().isin(["true", "1", "y", "yes"])]
    # 정정공시가 원 공시와 같은 내용을 반복한다. 원 공시를 쓰고 정정본은 뺀다
    # (`later_corrected`는 '이 공시 뒤에 정정이 나왔다'는 표시이므로 그 자체는 유효한 사건이다).
    corrections = f["is_correction"].astype(str).str.lower().isin(["true", "1", "y", "yes"]) \
        if "is_correction" in f else pd.Series(False, index=f.index)
    f = f[~corrections]
    withdrawn = f["withdrawn"].astype(str).str.lower().isin(["true", "1", "y", "yes"]) \
        if "withdrawn" in f else pd.Series(False, index=f.index)
    f = f[~withdrawn]
    # 분석 기간 컷오프 (공시일 기준) — CLAUDE.md 분석 기간 · ADR-003 홀드아웃
    if analysis_end:
        n0 = len(f)
        f = f[f["rcept_dt"].astype(str) <= str(analysis_end)]
        if n0 - len(f):
            print(f"  분석 기간 컷오프 {analysis_end}: {n0 - len(f):,}건 제외 "
                  f"(수집은 2026-10-31까지지만 분석은 2026년 반기보고서까지)")

    cmap = keys.load_code_map(root / "market" / "market_of.csv")
    f = keys.add_stock_code(f.drop(columns=[c for c in ("stock_code",) if c in f]),
                            cmap, on_missing="drop")
    keep = [c for c in ("rcept_no", "corp_code", "stock_code", "corp_name", "rcept_dt",
                        "group", "category", "report_nm", "later_corrected") if c in f]
    ev = f[keep].drop_duplicates("rcept_no").reset_index(drop=True)
    ev = assign_event_dates(ev, calendar, lag=lag)
    print(f"  공시 {before:,}건 → 선별·정정제외·종목매칭 후 {len(ev):,}건")
    no_date = int((ev["event_pos"] < 0).sum())
    if no_date:
        print(f"  이벤트일을 못 잡은 건 {no_date:,}건 (주가 달력 범위 밖)")
    if merge_same_day:
        ev = merge_same_day_events(ev)
        n_comp = int((ev["n_merged"] > 1).sum())
        print(f"  같은 기업·같은 날 공시 묶기(ADR-016): {ev.attrs['n_before']:,}건 "
              f"→ {ev.attrs['n_after']:,}사건 (복합 사건 {n_comp:,}건)")
    else:
        ev["n_merged"] = 1
        ev["categories"] = ev.get("category")
        ev["event_id"] = ev["rcept_no"]
        print("  같은 날 묶기 건너뜀 (--no-merge-same-day)")
    return ev


def summarize_by(cars: pd.DataFrame, by: str, win: str = MAIN_WINDOW) -> pd.DataFrame:
    """유형별 평균 CAR과 검정. **독립가정 t와 공시일 군집 보정 t를 나란히** 돌려준다(ADR-016).

    군집 보정 t가 주 결과다. 둘을 같이 싣는 이유는 "겹침을 보정하면 t가 얼마나 깎이는가"를
    그대로 보여주기 위해서다. **계산은 event_study의 함수, 해석은 사람이 한다.**"""
    out = []
    has_date = "event_date" in cars.columns
    for key, g in cars.groupby(by, dropna=False):
        x = pd.to_numeric(g[win], errors="coerce").to_numpy()
        n, mean, t, p = _cs_test(x)
        row = {by: key, "n": n, "mean": mean, "median": float(np.nanmedian(x)) if n else np.nan,
               "t": t, "p": p,
               "pos_ratio": float(np.nanmean(x[~np.isnan(x)] > 0)) if n else np.nan}
        if has_date:
            _, _, tc, pc, G = _cluster_test(x, g["event_date"].astype(str).to_numpy())
            row.update(t_cl=tc, p_cl=pc, G=G)
        out.append(row)
    return pd.DataFrame(out).sort_values("n", ascending=False).reset_index(drop=True)


def duration_by_category(ar: pd.DataFrame, cars: pd.DataFrame, denom: pd.Series,
                         min_n: int = MIN_CAT_N) -> pd.DataFrame:
    """유형별 지속기간 표 — **에이전트가 읽는 계약 파일**(duration_by_category.csv).

    표본 처리: CAR 경로는 `obs_max_rel_day >= PATH_END`, 매칭 변동성은 `>= 60`인 이벤트만 쓴다.
    2026-07 이후 공시는 사후 관측이 없어 장기 구간이 비어 있는데(CLAUDE.md 분석 기간),
    그대로 섞으면 짧은 관측이 조용히 평균을 깎는다."""
    obs = pd.to_numeric(cars["obs_max_rel_day"], errors="coerce")
    ok20 = set(cars.loc[obs >= PATH_END, "rcept_no"])
    ok60 = set(cars.loc[obs >= 60, "rcept_no"])
    rows = []
    for cat, g in cars.groupby("category", dropna=False):
        nos = set(g["rcept_no"])
        a20 = ar[ar["rcept_no"].isin(nos & ok20)]
        if a20["rcept_no"].nunique() < min_n:
            continue
        cp = car_path_tests(a20, main=(0, 1), paths=PATH_WINDOWS, end=PATH_END)
        a60 = ar[ar["rcept_no"].isin(nos & ok60)]
        vr = (variance_ratio_matched(a60, denom=denom, start=0, end=60,
                                     tol=VR_TOL, run=VR_RUN, exclude=VR_EXCLUDE)
              if a60["rcept_no"].nunique() >= min_n else None)
        row = {"category": cat, "n": cp["CAR_0_1"]["n"],
               "car_0_1_mean": cp["CAR_0_1"]["mean"],
               "p_car_0_1": cp["CAR_0_1"].get("p_cl", cp["CAR_0_1"]["p"]),
               "car_2_5_mean": cp["CAR_2_5"]["mean"],
               "p_car_2_5": cp["CAR_2_5"].get("p_cl", cp["CAR_2_5"]["p"]),
               "car_2_20_mean": cp["CAR_2_20"]["mean"],
               "p_car_2_20": cp["CAR_2_20"].get("p_cl", cp["CAR_2_20"]["p"]),
               "car90_day": cp.get("car90_day"),
               "verdict_2_5": cp["verdict"]["2_5"], "verdict_2_20": cp["verdict"]["2_20"],
               "settled_in_main_window": cp["settled_in_main_window"],
               "n_long": int(a60["rcept_no"].nunique()),
               "vr_normal_day": vr["normal_day"] if vr else None,
               "vr_peak": vr["peak_ratio"] if vr else None}
        rows.append(row)
    return pd.DataFrame(rows).sort_values("n", ascending=False).reset_index(drop=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="이벤트 스터디 실행")
    ap.add_argument("--data", help="데이터 폴더 (기본: DARTB_DATA 또는 data/DArtB_공시데이터)")
    ap.add_argument("--out", help="결과 폴더 (기본: <데이터폴더>/analysis_<모형>)")
    ap.add_argument("--lag", type=int, default=0, help="0=공시일 기준(기본, ADR-004) / 1=다음 거래일")
    ap.add_argument("--model", default="market_adj",
                    choices=["market_adj", "market", "market_beta", "mean_adj"],
                    help="기본 market_adj = 주 결과 (ADR-015)")
    ap.add_argument("--min-obs", type=int, default=MIN_OBS, help=f"추정 최소 관측일 (기본 {MIN_OBS})")
    ap.add_argument("--no-merge-same-day", action="store_true",
                    help="같은 기업·같은 날 공시를 묶지 않는다 (ADR-016 전 표본 재현용)")
    ap.add_argument("--analysis-end", default=ANALYSIS_END,
                    help=f"분석에 쓸 마지막 공시일 YYYYMMDD (기본 {ANALYSIS_END} = 2026 반기보고서까지, "
                         "ADR-003). 민감도로 늘리려면 20261031")
    ap.add_argument("--no-placebo", action="store_true", help="가짜 사건일 진단을 건너뛴다 (느림)")
    ap.add_argument("--placebo-n", type=int, default=2000, help="플라시보 표본 수 (기본 2000)")
    a = ap.parse_args(argv)

    root = Path(a.data) if a.data else data_dir()
    # paths.py가 상위 폴더를 돌려줄 수 있다. meta/가 바로 안에 없으면 한 단계 내려가 찾는다
    # (check_parse_quality.py의 find_data와 같은 규약).
    if not (root / "meta").exists():
        for cand in (root / "DArtB_공시데이터", Path("data/DArtB_공시데이터"),
                     Path("/opt/dartb/DArtB_공시데이터")):
            if (cand / "meta").exists():
                root = cand
                break
    if not (root / "meta").exists():
        raise SystemExit(
            f"{root}/meta 가 없습니다. --data 로 데이터 폴더를 지정하거나\n"
            "  python src/pipeline/fetch_data.py --set small\n"
            "로 먼저 받아 주세요.")
    # 모형별로 폴더를 나눈다 — ADR-015: 두 산출물을 모두 남기고 인용할 때 어느 쪽인지 밝힌다.
    out = Path(a.out) if a.out else root / ("analysis" if a.model == "market" else f"analysis_{a.model}")
    out.mkdir(parents=True, exist_ok=True)
    print(f"데이터: {root}\n결과:   {out}\n모형:   {a.model}"
          f"{'  ← 주 결과 (ADR-015)' if a.model == 'market_adj' else '  ← 강건성'}\n")

    # 1. 주가 패널 — 거래정지(거래량 0) 처리와 티커 복구를 로더가 한다 (ADR-011·012)
    print("[1/8] 주가 패널")
    uni = keys.read_table(root / "meta" / "universe.csv", keep_stock_code=True)
    panel = load_standard_panel(str(root / "market"), expect_n=50,
                                expect_codes=uni["stock_code"])
    print("  " + panel.report.replace("\n", "\n  "))
    sret = stock_returns(panel.prices)          # 거래량 0인 날을 결측으로 (ADR-012)
    mret, cal = panel.mret, panel.calendar

    # 2. 이벤트 (+ 같은 날 묶기)
    print("\n[2/8] 이벤트")
    ev = build_events(root, cal, a.lag, merge_same_day=not a.no_merge_same_day,
                      analysis_end=a.analysis_end)

    # 3. 비정상수익률
    print(f"\n[3/8] 비정상수익률 (추정 [{EST[0]},{EST[1]}], 최소 {a.min_obs}일, "
          f"직전 변동성 [{PRE[0]},{PRE[1]}], 모형 {a.model})")
    ar = abnormal_returns(ev, sret, mret, market_of=panel.market_of, est=EST,
                          win=AR_WINDOW, model=a.model, min_obs=a.min_obs, pre=PRE)
    dropped = ar.attrs.get("dropped", [])
    n_ev = ar["rcept_no"].nunique()
    print(f"  이벤트 {n_ev:,}건 × 상대일 → {len(ar):,}행,  제외 {len(dropped):,}건")
    if dropped:
        why = pd.Series([d[1] for d in dropped]).value_counts()
        for k, v in why.items():
            print(f"    {v:>5,}건  {k}")

    # 4. 사건창 CAR·BHAR
    print("\n[4/8] 사건창")
    cars = car_table(ar, windows=CAR_WINDOWS)
    bh = bhar_table(ar, windows=BHAR_WINDOWS)
    cars = cars.merge(bh, on="rcept_no", how="left")
    meta = ev[[c for c in ("rcept_no", "event_id", "corp_code", "stock_code", "corp_name",
                           "rcept_dt", "event_date", "group", "category", "categories",
                           "n_merged", "later_corrected") if c in ev]]
    cars = meta.merge(cars, on="rcept_no", how="inner")
    diag = ar.groupby("rcept_no")[["beta", "sigma", "sigma_pre", "n_est", "r2", "dw"]].first()
    cars = cars.merge(diag, on="rcept_no", how="left")
    # 겹침 — ADR-016: 주 사건창 기준(±1·±2)이 실제 오염 규모다. ±20은 비교용.
    ov = ev[["rcept_no"]].copy()
    for w in OVERLAP_WINDOWS:
        ov[f"overlap_{w}"] = overlap_flags(ev, window=w).to_numpy()
    cars = cars.merge(ov, on="rcept_no", how="left")
    for w in OVERLAP_WINDOWS:
        cars[f"overlap_{w}"] = cars[f"overlap_{w}"].fillna(False)
    print(f"  car_table {len(cars):,}행 · 열 {len(cars.columns)}개")
    have60 = int((pd.to_numeric(cars.get("obs_max_rel_day"), errors="coerce") >= 60).sum())
    print(f"  장기 창(60거래일) 관측 가능: {have60:,}건 / {len(cars):,}건"
          "   ← 2026-07 이후 공시는 사후 60일이 없다 (CLAUDE.md 분석 기간)")
    ov_sum = pd.DataFrame([{"window": f"±{w}거래일", "n": int(cars[f'overlap_{w}'].sum()),
                            "ratio": float(cars[f"overlap_{w}"].mean())} for w in OVERLAP_WINDOWS])
    print("  겹침 비율 (같은 종목 다른 사건이 창 안에 있는 비율)")
    for r in ov_sum.itertuples(index=False):
        print(f"    {r.window:>8}  {r.n:>6,}건  {r.ratio:6.1%}"
              + ("   ← 주 사건창 기준" if r.window == "±2거래일" else ""))

    # 5. 평균 반응 — 군집 보정 t가 주 검정 (ADR-016)
    print("\n[5/8] 평균 반응 (군집 보정 t = 주 검정)")
    ac = aar_caar(ar, start=AR_WINDOW[0], end=AR_WINDOW[1])
    main_col = MAIN_WINDOW if MAIN_WINDOW in cars else cars.filter(like="CAR_0_1").columns[0]
    x = pd.to_numeric(cars[main_col], errors="coerce").to_numpy()
    n_m, mean_m, t_m, p_m = _cs_test(x)
    _, _, t_cl, p_cl, G = _cluster_test(x, cars["event_date"].astype(str).to_numpy())
    print(f"  {main_col}: 표본 {n_m:,}건, 평균 {mean_m:+.4%}, 중앙값 {np.nanmedian(x):+.4%}")
    print(f"    독립가정 t {t_m:+.2f} (p {p_m:.3g})  →  **군집 보정 t {t_cl:+.2f} (p {p_cl:.3g}, "
          f"군집 {G:,}일)**")
    ctp = calendar_time_portfolio(ar, rel=(0, 1))
    print(f"  달력시간 포트폴리오(강건성): 거래일 {ctp['n_days']:,}일, 내포 CAR "
          f"{ctp['implied_CAR']:+.4%}, NW t {ctp['t']:+.2f} (p {ctp['p']:.3g})")

    # 6. 지속기간 — CAR 경로(주) + 매칭 변동성 (ADR-017)
    print("\n[6/8] 지속기간")
    obs = pd.to_numeric(cars["obs_max_rel_day"], errors="coerce")
    ok20 = set(cars.loc[obs >= PATH_END, "rcept_no"])
    ok60 = set(cars.loc[obs >= 60, "rcept_no"])
    ar20, ar60 = ar[ar["rcept_no"].isin(ok20)], ar[ar["rcept_no"].isin(ok60)]
    cp = car_path_tests(ar20, main=(0, 1), paths=PATH_WINDOWS, end=PATH_END)
    print(f"  CAR 경로 (표본 {cp['CAR_0_1']['n']:,}건, obs≥{PATH_END}일만)")
    for k in (f"CAR_0_1",) + tuple(f"CAR_{a_}_{b_}" for a_, b_ in PATH_WINDOWS):
        d = cp[k]
        print(f"    {k:<10} 평균 {d['mean']:+.4%}  군집t {d.get('t_cl', float('nan')):+.2f} "
              f"(p {d.get('p_cl', float('nan')):.3g})")
    print(f"    판정: {cp['verdict']}  /  car90_day = {cp.get('car90_day')}")
    print(f"    주 사건창 안에서 종결됐나: {cp['settled_in_main_window']}")
    apanel = abnormal_panel(sret, mret, market_of=panel.market_of)
    denom = control_denominator(ar, apanel, exclude=VR_EXCLUDE)
    vrm = variance_ratio_matched(ar60, denom=denom, start=0, end=60,
                                 tol=VR_TOL, run=VR_RUN, exclude=VR_EXCLUDE)
    vr_old = variance_ratio(ar60, start=0, end=60)      # 비교용 (추정기간 σ 분모 — 오염됨)
    print(f"  매칭 변동성 비율 (분모 = 같은 날 비공시 종목, 대조 날짜 {vrm['n_control_dates']:,}일)")
    print(f"    최고 {vrm['peak_ratio']:.2f}배 @{vrm['peak_day']}일 → 복귀 {vrm['normal_day']}일 "
          f"(규칙 '{vrm['rule']}', 유지 기준 {vrm['normal_day_sustained']}일)")
    print(f"    비교: 추정기간 σ 분모(기존) 최고 {vr_old['peak_ratio']:.2f}배, "
          f"복귀 {vr_old['normal_day']} ← 체제 변화에 오염된 값 (ADR-017)")
    sd = settle_day(ar20, end=PATH_END)
    dur_cat = duration_by_category(ar, cars, denom)
    print(f"  유형별 지속기간: {len(dur_cat)}개 유형 (표본 {MIN_CAT_N}건 이상)")

    # 7. 플라시보 — 모형 편향 진단 (ADR-015)
    print("\n[7/8] 가짜 사건일(플라시보) 진단")
    pl = pd.DataFrame()
    if a.no_placebo:
        print("  건너뜀 (--no-placebo)")
    else:
        fake = placebo_events(ev, n_days=len(cal), n_per=1)
        if a.placebo_n and len(fake) > a.placebo_n:
            fake = fake.sample(a.placebo_n, random_state=20261113).sort_values("rcept_no")
        pl = placebo_test(fake, sret, mret, market_of=panel.market_of,
                          models=("market_adj", "market", "market_beta"), win=(0, 1),
                          est=EST, min_obs=a.min_obs)
        print(f"  공시 없는 날 {len(fake):,}건으로 CAR(0,+1) 평균이 0인지 검정")
        for r in pl.itertuples(index=False):
            mark = "  ← 편향 의심" if abs(r.t) > 2 else "  ← 편향 없음"
            print(f"    {r.model:<12} N {r.N:>5,}  평균 {r.mean:+.4%}  t {r.t:+.2f}  "
                  f"p {r.p:.3g}{mark}")

    # 8. 저장
    print("\n[8/8] 저장")
    cars.to_csv(out / "car_table.csv", index=False, encoding="utf-8-sig")
    ar.to_csv(out / "ar_panel.csv.gz", index=False, encoding="utf-8-sig", compression="gzip")
    ac.to_csv(out / "aar_caar.csv", index=False, encoding="utf-8-sig")
    ov_sum.to_csv(out / "overlap_summary.csv", index=False, encoding="utf-8-sig")
    # 유형별 요약은 **단독 사건만**으로 센다 — 복합 사건은 유형을 하나로 말할 수 없다(ADR-016)
    solo = cars[cars["n_merged"] == 1] if "n_merged" in cars else cars
    cat = summarize_by(solo, "category", main_col) if "category" in cars else pd.DataFrame()
    if len(cat):
        cat.to_csv(out / "by_category.csv", index=False, encoding="utf-8-sig")
    if len(dur_cat):
        dur_cat.to_csv(out / "duration_by_category.csv", index=False, encoding="utf-8-sig")
    if len(pl):
        pl.to_csv(out / "placebo.csv", index=False, encoding="utf-8-sig")
    ctp["series"].rename("portfolio_ar").to_frame().to_csv(
        out / "calendar_time.csv", encoding="utf-8-sig")
    # 변동성은 두 분모를 나란히 저장한다 (어느 쪽을 썼는지 숨기지 않기 위해)
    vr_day = pd.DataFrame({"matched": vrm.pop("by_day"), "est_sigma": vr_old.pop("by_day")})
    vr_day.to_csv(out / "variance_by_day.csv", encoding="utf-8-sig")
    ctp_save = {k: v for k, v in ctp.items() if k != "series"}
    cp_save = {k: (v if k != "caar_path" else None) for k, v in cp.items()}
    cp_save.pop("caar_path")
    json.dump({
        "main_window": main_col,
        "main_result": {"n": n_m, "mean": mean_m, "t_independent": t_m, "p_independent": p_m,
                        "t_cluster": t_cl, "p_cluster": p_cl, "n_clusters": G},
        "car_path": cp_save,
        "variance_matched": vrm,
        "variance_est_sigma_비교": vr_old,
        "calendar_time": ctp_save,
        "settle_day": sd,
        "표본": {"CAR경로_obs>=20": len(ok20), "매칭변동성_obs>=60": len(ok60)},
        "근거": "ADR-015(모형) ADR-016(겹침·검정) ADR-017(지속기간)",
    }, open(out / "duration.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2,
        default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))
    json.dump({
        "실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
        "설정": {"lag": a.lag, "model": a.model, "est": list(EST), "pre": list(PRE),
                "analysis_end": a.analysis_end,
                "min_obs": a.min_obs, "merge_same_day": not a.no_merge_same_day,
                "car_windows": [list(w) for w in CAR_WINDOWS],
                "bhar_windows": [list(w) for w in BHAR_WINDOWS], "ar_window": list(AR_WINDOW),
                "overlap_windows": list(OVERLAP_WINDOWS),
                "path_windows": [list(w) for w in PATH_WINDOWS], "path_end": PATH_END,
                "vr_rule": f"{1 + VR_TOL:.1f}배 이내 {VR_RUN}거래일 연속, 대조군 ±{VR_EXCLUDE}일 제외"},
        "표본": {"이벤트": int(len(cars)), "AR행": int(len(ar)), "제외": len(dropped),
                "장기창_관측가능": have60,
                "복합사건": int((cars["n_merged"] > 1).sum()) if "n_merged" in cars else 0,
                **{f"겹침_{w}일": int(cars[f"overlap_{w}"].sum()) for w in OVERLAP_WINDOWS}},
        "제외_사유": pd.Series([d[1] for d in dropped]).value_counts().to_dict() if dropped else {},
        "근거": "ADR-001(추정기간) ADR-004(사건일·사건창) ADR-011(패널) ADR-012(거래정지) "
               "ADR-013(조인키) ADR-015(모형) ADR-016(겹침) ADR-017(지속기간)",
    }, open(out / "run_meta.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    for f in ("car_table.csv", "ar_panel.csv.gz", "aar_caar.csv", "by_category.csv",
              "duration_by_category.csv", "variance_by_day.csv", "calendar_time.csv",
              "placebo.csv", "overlap_summary.csv", "duration.json", "run_meta.json"):
        p = out / f
        if p.exists():
            print(f"  {p.stat().st_size:>12,}B  {f}")

    if len(cat):
        print(f"\n공시 유형별 {main_col} — 단독 사건만 (표본 많은 순 10개)")
        show = cat.head(10)[[c for c in ("category", "n", "mean", "median", "t", "t_cl", "p_cl",
                                         "pos_ratio") if c in cat]]
        print(show.to_string(index=False,
              formatters={"mean": "{:+.3%}".format, "median": "{:+.3%}".format,
                          "pos_ratio": "{:.1%}".format, "t": "{:+.2f}".format,
                          "t_cl": "{:+.2f}".format, "p_cl": "{:.3g}".format}))

    print("\n다음에 할 일")
    print("  · python src/analysis/build_event_panel.py   재무위험·규모·하위유형을 붙인다 (결정 4)")
    print("  · python src/analysis/run_conditional.py     조건별 회귀 + 2026 커버리지 검증")
    print(f"  · 강건성: --model market / --model market_beta 로 다시 돌려 세 결과를 나란히 보고")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
