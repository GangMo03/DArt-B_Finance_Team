#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""이벤트 스터디를 실데이터로 돌려 `data/analysis/`에 결과를 만든다.

이 스크립트가 답하는 질문: **공시가 나오면 주가가 어떻게 반응했고, 그 영향이 얼마나 지속됐나?**

이게 연구의 본체이고, 아래 전부가 이 산출물에 매달려 있다.

    car_table.csv  →  src/agent/tools.py 의 event_stats()  →  에이전트의 이벤트반응 답변
                   →  골든셋 이벤트반응 문항의 정답
                   →  2026년 홀드아웃 커버리지 검증
                   →  src/apps/car_dashboard 의 시각화 입력 (병익)

계산은 전부 `event_study.py`의 함수가 한다. 이 파일은 **순서대로 부르고 저장할 뿐**이다
(작업 철칙 2: 계산은 LLM에 맡기지 않는다).

쓰는 법
    python src/analysis/run_event_study.py                    # 기본값으로 전체
    python src/analysis/run_event_study.py --lag 1             # 민감도: 다음 거래일 기준
    python src/analysis/run_event_study.py --model market_adj  # 민감도: 시장조정모형
    python src/analysis/run_event_study.py --out data/analysis_lag1   # 다른 폴더에 저장

고정된 설계 — 결과를 보고 바꾸지 않는다
    사건일   공시일(거래일이 아니면 다음 거래일) = 0일            ADR-004
    추정기간 [−250, −30] 거래일, 최소 관측 120일                 ADR-001
    사건창   (−5,−1) 사전유출 / (−1,+1) 선행연구비교 /
             (0,+1) **주 결과** / (0,+5) / (0,+20), BHAR(0,+60)   ADR-004
    모형     시장모형 (AR = R − (α + β·Rm))
    주가     거래량 0인 날은 결측 — 거래정지를 수익률 0으로 쓰지 않는다  ADR-012
    조인     corp_code 하나로. stock_code는 주가 붙일 때만        ADR-013

만들어지는 파일
    car_table.csv      이벤트 × 사건창 CAR + BHAR + 메타 (**정본. 에이전트가 읽는다**)
    ar_panel.csv.gz    이벤트 × 상대일 AR (큰 파일. 재집계·그림용)
    aar_caar.csv       상대일별 평균 AR·누적 CAAR + t검정
    by_category.csv    공시 유형별 요약 (표본수·평균 CAR·유의성)
    duration.json      지속기간 추정(settle_day)·변동성 비율(variance_ratio)
    run_meta.json      이 실행의 설정·표본 수·제외 사유 — **재현에 필요하다**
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
    aar_caar, abnormal_returns, assign_event_dates, bhar_table, car_table,
    overlap_flags, settle_day, stock_returns, variance_ratio,
)
from panel import load_standard_panel  # noqa: E402
from paths import data_dir  # noqa: E402

# ADR-004에서 사전 확정. 결과를 보고 바꾸지 않는다.
CAR_WINDOWS = ((-5, -1), (-1, 1), (0, 1), (0, 5), (0, 20))
BHAR_WINDOWS = ((0, 20), (0, 60))
EST = (-250, -30)
MIN_OBS = 120
AR_WINDOW = (-5, 60)
MAIN_WINDOW = "CAR_0_1"          # 주 결과


def build_events(root: Path, calendar, lag: int) -> pd.DataFrame:
    """`meta/filings_selected.csv` → 이벤트 테이블 (rcept_no, corp_code, stock_code, event_pos, 메타).

    조인은 `corp_code` 하나로 한다(ADR-013). `stock_code`는 주가를 붙일 때만 쓰고,
    파일에 들어 있는 `stock_code` 열은 믿지 않고 `market_of.csv` 매핑으로 다시 만든다.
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
    return ev


def summarize_by(cars: pd.DataFrame, by: str, win: str = MAIN_WINDOW) -> pd.DataFrame:
    """유형별 평균 CAR과 횡단면 t-검정. **계산은 numpy, 해석은 사람이 한다.**"""
    out = []
    for key, g in cars.groupby(by, dropna=False):
        x = pd.to_numeric(g[win], errors="coerce").dropna().to_numpy()
        n = len(x)
        if n < 2:
            out.append({by: key, "n": n, "mean": np.nan, "median": np.nan,
                        "t": np.nan, "p": np.nan, "pos_ratio": np.nan})
            continue
        se = x.std(ddof=1) / np.sqrt(n)
        t = x.mean() / se if se > 0 else np.nan
        # 정규근사 양측 p. 표본이 크므로 t분포와 거의 같다.
        from math import erfc, sqrt
        p = erfc(abs(t) / sqrt(2)) if np.isfinite(t) else np.nan
        out.append({by: key, "n": n, "mean": float(x.mean()), "median": float(np.median(x)),
                    "t": float(t) if np.isfinite(t) else np.nan, "p": float(p) if p == p else np.nan,
                    "pos_ratio": float((x > 0).mean())})
    return pd.DataFrame(out).sort_values("n", ascending=False).reset_index(drop=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="이벤트 스터디 실행")
    ap.add_argument("--data", help="데이터 폴더 (기본: DARTB_DATA 또는 data/DArtB_공시데이터)")
    ap.add_argument("--out", help="결과 폴더 (기본: <데이터폴더>/analysis)")
    ap.add_argument("--lag", type=int, default=0, help="0=공시일 기준(기본, ADR-004) / 1=다음 거래일")
    ap.add_argument("--model", default="market", choices=["market", "market_adj", "mean_adj"])
    ap.add_argument("--min-obs", type=int, default=MIN_OBS, help=f"추정 최소 관측일 (기본 {MIN_OBS})")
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
    out = Path(a.out) if a.out else root / "analysis"
    out.mkdir(parents=True, exist_ok=True)
    print(f"데이터: {root}\n결과:   {out}\n")

    # 1. 주가 패널 — 거래정지(거래량 0) 처리와 티커 복구를 로더가 한다 (ADR-011·012)
    print("[1/6] 주가 패널")
    uni = keys.read_table(root / "meta" / "universe.csv", keep_stock_code=True)
    panel = load_standard_panel(str(root / "market"), expect_n=50,
                                expect_codes=uni["stock_code"])
    print("  " + panel.report.replace("\n", "\n  "))
    sret = stock_returns(panel.prices)          # 거래량 0인 날을 결측으로 (ADR-012)
    mret, cal = panel.mret, panel.calendar

    # 2. 이벤트
    print("\n[2/6] 이벤트")
    ev = build_events(root, cal, a.lag)

    # 3. 비정상수익률
    print("\n[3/6] 비정상수익률 (추정 "
          f"[{EST[0]},{EST[1]}], 최소 {a.min_obs}일, 모형 {a.model})")
    ar = abnormal_returns(ev, sret, mret, market_of=panel.market_of, est=EST,
                          win=AR_WINDOW, model=a.model, min_obs=a.min_obs)
    dropped = ar.attrs.get("dropped", [])
    n_ev = ar["rcept_no"].nunique()
    print(f"  이벤트 {n_ev:,}건 × 상대일 → {len(ar):,}행,  제외 {len(dropped):,}건")
    if dropped:
        why = pd.Series([d[1] for d in dropped]).value_counts()
        for k, v in why.items():
            print(f"    {v:>5,}건  {k}")

    # 4. 사건창 CAR·BHAR
    print("\n[4/6] 사건창")
    cars = car_table(ar, windows=CAR_WINDOWS)
    bh = bhar_table(ar, windows=BHAR_WINDOWS)
    cars = cars.merge(bh, on="rcept_no", how="left")
    meta = ev[[c for c in ("rcept_no", "corp_code", "stock_code", "corp_name", "rcept_dt",
                           "event_date", "group", "category", "later_corrected") if c in ev]]
    cars = meta.merge(cars, on="rcept_no", how="inner")
    diag = ar.groupby("rcept_no")[["beta", "sigma", "n_est", "r2", "dw"]].first()
    cars = cars.merge(diag, on="rcept_no", how="left")
    # 겹침은 `event_pos`가 있는 이벤트 테이블에서 계산해 접수번호로 붙인다.
    # 가장 긴 CAR 창 끝(0,+20)에 맞춰 ±20거래일로 본다.
    ov = ev[["rcept_no"]].copy()
    ov["overlap_20"] = overlap_flags(ev, window=20).to_numpy()
    cars = cars.merge(ov, on="rcept_no", how="left")
    cars["overlap_20"] = cars["overlap_20"].fillna(False)
    print(f"  car_table {len(cars):,}행 · 열 {len(cars.columns)}개")
    have60 = int((pd.to_numeric(cars.get("obs_max_rel_day"), errors="coerce") >= 60).sum())
    print(f"  장기 창(60거래일) 관측 가능: {have60:,}건 / {len(cars):,}건"
          "   ← 2026-07 이후 공시는 사후 60일이 없다 (CLAUDE.md 분석 기간)")
    print(f"  ±20거래일 안에 같은 종목 다른 이벤트가 있는 건: {int(cars['overlap_20'].sum()):,}건")

    # 5. 평균 반응과 지속기간
    print("\n[5/6] 평균 반응·지속기간")
    ac = aar_caar(ar, start=AR_WINDOW[0], end=AR_WINDOW[1])
    sd = settle_day(ar, end=60)
    vr = variance_ratio(ar, start=0, end=60)
    main_col = MAIN_WINDOW if MAIN_WINDOW in cars else cars.filter(like="CAR_0_1").columns[0]
    x = pd.to_numeric(cars[main_col], errors="coerce").dropna()
    print(f"  주 결과 {main_col}: 표본 {len(x):,}건, 평균 {x.mean():+.4%}, 중앙값 {np.median(x):+.4%}")
    print(f"  지속기간(settle_day): {sd}")
    print(f"  변동성 비율(variance_ratio): {vr}")

    # 6. 저장
    print("\n[6/6] 저장")
    cars.to_csv(out / "car_table.csv", index=False, encoding="utf-8-sig")
    ar.to_csv(out / "ar_panel.csv.gz", index=False, encoding="utf-8-sig", compression="gzip")
    ac.to_csv(out / "aar_caar.csv", index=False, encoding="utf-8-sig")
    cat = summarize_by(cars, "category", main_col) if "category" in cars else pd.DataFrame()
    if len(cat):
        cat.to_csv(out / "by_category.csv", index=False, encoding="utf-8-sig")
    # variance_ratio의 by_day는 Series라 JSON에 못 담는다 — 따로 CSV로 저장한다.
    vr_day = vr.pop("by_day", None)
    if vr_day is not None:
        vr_day.rename("variance_ratio").to_frame().to_csv(
            out / "variance_by_day.csv", encoding="utf-8-sig")
    json.dump({"settle_day": sd, "variance_ratio": vr}, open(out / "duration.json", "w",
              encoding="utf-8"), ensure_ascii=False, indent=2, default=float)
    json.dump({
        "실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
        "설정": {"lag": a.lag, "model": a.model, "est": list(EST), "min_obs": a.min_obs,
                "car_windows": [list(w) for w in CAR_WINDOWS],
                "bhar_windows": [list(w) for w in BHAR_WINDOWS], "ar_window": list(AR_WINDOW)},
        "표본": {"이벤트": int(len(cars)), "AR행": int(len(ar)),
                "제외": len(dropped), "장기창_관측가능": have60,
                "겹침_20일": int(cars["overlap_20"].sum())},
        "제외_사유": pd.Series([d[1] for d in dropped]).value_counts().to_dict() if dropped else {},
        "근거": "ADR-001(추정기간) ADR-004(사건일·사건창) ADR-011(패널) ADR-012(거래정지) ADR-013(조인키)",
    }, open(out / "run_meta.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    for f in ("car_table.csv", "ar_panel.csv.gz", "aar_caar.csv", "by_category.csv",
              "variance_by_day.csv", "duration.json", "run_meta.json"):
        p = out / f
        if p.exists():
            print(f"  {p.stat().st_size:>12,}B  {f}")

    if len(cat):
        print("\n공시 유형별 " + main_col + " (표본 많은 순 10개)")
        print(cat.head(10).to_string(index=False,
              formatters={"mean": "{:+.3%}".format, "median": "{:+.3%}".format,
                          "pos_ratio": "{:.1%}".format, "t": "{:+.2f}".format, "p": "{:.3g}".format}))

    print("\n다음에 할 일")
    print("  · 선행연구 예상 결과 기준표와 대조 — research/literature/선행연구-정리-5편상세.pdf 2-2절")
    print("    부호가 반대이거나 크기가 지나치게 다르면 데이터·코드부터 본다")
    print("  · 에이전트 연결 — src/agent/tools.py 의 event_stats()가 car_table.csv를 읽는다")
    print("  · 겹침 이벤트와 dw가 2에서 먼 이벤트를 따로 빼고 다시 보기 (강건성)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
