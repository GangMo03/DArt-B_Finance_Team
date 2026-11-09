#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
수작업 수집 주가 CSV → 표준 분석 입력 형식 변환기

이 스크립트가 답하는 질문
  - market_collect.py로 받지 않고 직접 모은 주가(주가.csv·기업.csv)를
    event_study.py가 읽는 형태(prices.csv, indices.csv, market_of.csv, calendar.csv)로 어떻게 바꾸나?

이 출력이 분석 정본이다 (ADR-011)
  주가 분석 입력의 정본은 이 스크립트가 만드는 `market/prices.csv`·`indices.csv`·
  `market_of.csv`·`calendar.csv`다. 원본 `주가.csv`는 `market/manual_raw/`에 그대로 두고
  수정하지 않는다(철칙 5). 분석 코드는 `src/analysis/panel.py`의
  `load_standard_panel()`로 이 파일들을 읽는다 — 로더가 유니버스 50개 매칭과
  분석 상한을 다시 검사한다.

입력 (원본 — 수정하지 않는다)
  {out}/market/manual_raw/주가.csv : 날짜,티커,종목명,종가,시가,고가,저가,거래량,코스피_종가,...,코스닥_종가,...
  {out}/market/manual_raw/기업.csv : 순위,티커,종목명,시가총액,종가,거래량,거래대금,다트고유번호

출력 ({out}/market/) — market_collect.py build 단계와 같은 형식
  prices.csv    : date, stock_code, close, volume, open, high, low
  indices.csv   : date, index_code(KOSPI/KOSDAQ), close
  market_of.csv : stock_code, name, market, index_code, corp_code
  calendar.csv  : date (지수 날짜 기준 거래일 달력)

무엇을 바꾸나
  - 티커 앞자리 0 복구: 원본은 숫자로 저장돼 '5930'처럼 0이 빠져 있다 → 6자리 '005930'
  - 한글 컬럼명 → 영문 표준 컬럼명
  - 종목 행마다 반복된 지수 값을 날짜별 지수 테이블로 분리 (같은 날짜에 값이 다르면 중단)
  - 분석 상한(--end, 기본 2026-10-31 = ADR-003) 밖의 날짜를 잘라낸다

멈추는 경우 (종료코드 1) — 조용히 어긋난 데이터로 분석이 돌아가는 것을 막는다
  - 종목 수가 --expect-n 과 다르다 (ADR-007: 50이 아니면 분석을 진행하지 않는다)
  - --universe 를 준 경우, 그 목록과 종목이 하나라도 어긋난다
  - 같은 종목·같은 날짜 중복 행이 있다 (수집 문제의 신호 → issues 파일로 남긴다)

사용 예
  python market_convert.py --out ./dart_data --market KOSPI \
      --universe ../../data/DArtB_공시데이터/meta/universe.csv
  python market_collect.py quality --out ./dart_data      # 변환 후 품질 점검
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

CSV_ENC = "utf-8-sig"
INDEX_OF_MARKET = {"KOSPI": "KOSPI", "KOSDAQ": "KOSDAQ", "KOSDAQ GLOBAL": "KOSDAQ"}
# 분석 상한. src/analysis/panel.py 의 ANALYSIS_END 와 같은 값이어야 한다 (ADR-003)
ANALYSIS_END = "2026-10-31"

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def zfill_code(s: pd.Series, width: int) -> pd.Series:
    """앞자리 0을 복구한다. 엑셀이 `150.0`으로 저장한 경우도 처리한다."""
    v = s.astype(str).str.strip().str.replace(r"\.0+$", "", regex=True)
    return v.str.zfill(width)


def convert(out: Path, market: str, end: str | None, expect_n: int | None,
            universe: Path | None) -> int:
    src = out / "market" / "manual_raw"
    mkt = out / "market"
    mkt.mkdir(parents=True, exist_ok=True)
    raw = pd.read_csv(src / "주가.csv", dtype=str, encoding=CSV_ENC)
    corp = pd.read_csv(src / "기업.csv", dtype=str, encoding=CSV_ENC)
    fail: list[str] = []

    # ① prices
    p = pd.DataFrame({
        "date": raw["날짜"],
        "stock_code": zfill_code(raw["티커"], 6),
        "close": pd.to_numeric(raw["종가"]),
        "volume": pd.to_numeric(raw["거래량"]),
        "open": pd.to_numeric(raw["시가"]),
        "high": pd.to_numeric(raw["고가"]),
        "low": pd.to_numeric(raw["저가"]),
    })

    # 중복은 조용히 버리지 않는다 — 수집 문제의 신호다
    dmask = p.duplicated(["stock_code", "date"], keep=False)
    if dmask.any():
        dpath = mkt / "convert_duplicates.csv"
        p[dmask].sort_values(["stock_code", "date"]).to_csv(dpath, index=False, encoding=CSV_ENC)
        n_pairs = p.loc[dmask, ["stock_code", "date"]].drop_duplicates().shape[0]
        fail.append(f"같은 종목·같은 날짜 중복 {int(dmask.sum()):,}행({n_pairs:,}쌍) — {dpath} 확인")
        p = p.drop_duplicates(["stock_code", "date"])

    # ② 분석 상한으로 자른다 (수익률 계산 전에 자르는 것이 panel.py와 같은 순서)
    full_max = p["date"].max()
    if end:
        p = p[p["date"] <= end]
        if p.empty:
            print(f"[convert] end={end} 로 자르니 데이터가 없습니다 (원본 최대 {full_max})")
            return 1
    cut = f" (원본 최대 {full_max} → 상한 {end} 적용)" if end and full_max > end else ""
    p = p.sort_values(["stock_code", "date"])

    # ③ 종목 수 검사 — ADR-007: 50이 아니면 분석을 진행하지 않는다
    codes = sorted(p["stock_code"].unique())
    if expect_n is not None and len(codes) != expect_n:
        fail.append(f"종목 수가 {len(codes)}개입니다 (기대 {expect_n}개) — 기업이 조용히 탈락했을 수 있습니다")
    if universe is not None:
        uni = pd.read_csv(universe, dtype=str, encoding=CSV_ENC)
        ucol = "stock_code" if "stock_code" in uni.columns else "티커"
        want = set(zfill_code(uni[ucol], 6))
        miss, extra = sorted(want - set(codes)), sorted(set(codes) - want)
        print(f"[convert] 유니버스 대조: 기대 {len(want)}개 중 {len(want & set(codes))}개 매칭")
        if miss or extra:
            fail.append(f"유니버스와 어긋납니다 — 주가에 없는 종목 {len(miss)}개{miss[:5]}, "
                        f"유니버스에 없는 종목 {len(extra)}개{extra[:5]}")

    # ④ indices — 같은 날짜의 지수 값은 모든 종목 행에서 같아야 한다
    rawe = raw[raw["날짜"] <= end] if end else raw
    idx = []
    for code, col in (("KOSPI", "코스피_종가"), ("KOSDAQ", "코스닥_종가")):
        if col not in rawe.columns:
            continue
        s = rawe[["날짜", col]].dropna().copy()
        s[col] = pd.to_numeric(s[col])
        n_val = s.groupby("날짜")[col].nunique()
        if (n_val > 1).any():
            fail.append(f"{col}: 같은 날짜에 값이 여러 개인 날 {int((n_val > 1).sum())}일 — 원본 확인 필요")
        s = s.drop_duplicates("날짜").rename(columns={"날짜": "date", col: "close"})
        s.insert(1, "index_code", code)
        idx.append(s)
    if not idx:
        print("[convert] 지수 열(코스피_종가·코스닥_종가)이 없습니다")
        return 1
    indices = pd.concat(idx, ignore_index=True).sort_values(["index_code", "date"])

    # ⑤ market_of — 원본 기업.csv에 시장 구분이 없어 --market 인자로 받는다
    mo = pd.DataFrame({
        "stock_code": zfill_code(corp["티커"], 6),
        "name": corp["종목명"],
        "market": market,
        "corp_code": zfill_code(corp["다트고유번호"], 8),
    })
    mo["index_code"] = mo["market"].map(INDEX_OF_MARKET)
    mo = mo[["stock_code", "name", "market", "index_code", "corp_code"]]

    mismatch = set(mo["stock_code"]) ^ set(codes)
    if mismatch:
        fail.append(f"기업.csv와 주가.csv 종목 불일치 {len(mismatch)}개: {sorted(mismatch)[:5]}")

    cal = sorted(set(indices["date"]))

    print(f"[convert] 주가 {len(p):,}행 / {len(codes)}종목{cut}")
    print(f"          지수 {indices['index_code'].nunique()}종, 거래일 {len(cal):,}일 ({cal[0]} ~ {cal[-1]})")

    if fail:
        print("\n[convert] 멈춤 — 아래를 고치고 다시 돌리세요. 파일을 쓰지 않았습니다.")
        for m in fail:
            print(f"  X {m}")
        return 1

    p.to_csv(mkt / "prices.csv", index=False, encoding=CSV_ENC)
    indices.to_csv(mkt / "indices.csv", index=False, encoding=CSV_ENC)
    mo.to_csv(mkt / "market_of.csv", index=False, encoding=CSV_ENC)
    pd.DataFrame({"date": cal}).to_csv(mkt / "calendar.csv", index=False, encoding=CSV_ENC)
    print("          → market/prices.csv, indices.csv, market_of.csv, calendar.csv")
    print("          분석에서는 panel.load_standard_panel() 로 읽으세요 (ADR-011)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="수작업 주가 CSV → 표준 분석 입력 형식")
    ap.add_argument("--out", default="./dart_data")
    ap.add_argument("--market", default="KOSPI", choices=list(INDEX_OF_MARKET),
                    help="기업.csv에 시장 구분이 없어 전 종목에 적용 (현재 50개 모두 코스피)")
    ap.add_argument("--end", default=ANALYSIS_END,
                    help=f"분석 상한. 기본 {ANALYSIS_END} (ADR-003). 자르지 않으려면 --end ''")
    ap.add_argument("--expect-n", type=int, default=50,
                    help="기대 종목 수. 다르면 멈춘다 (ADR-007). 검사하지 않으려면 0")
    ap.add_argument("--universe", default=None,
                    help="universe.csv 경로. 주면 종목 목록을 대조하고 어긋나면 멈춘다")
    a = ap.parse_args(argv)
    return convert(Path(a.out), a.market, a.end or None,
                   a.expect_n or None, Path(a.universe) if a.universe else None)


if __name__ == "__main__":
    sys.exit(main())
