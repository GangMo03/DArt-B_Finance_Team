#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
수작업 수집 주가 CSV → market_collect.py 표준 형식 변환기

이 스크립트가 답하는 질문
  - market_collect.py로 받지 않고 직접 모은 주가(주가.csv·기업.csv)를
    event_study.py가 읽는 형태(prices.csv, indices.csv, market_of.csv, calendar.csv)로 어떻게 바꾸나?

입력 (원본 — 수정하지 않는다, CLAUDE.md 철칙 5)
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

사용 예
  python market_convert.py --out ./dart_data --market KOSPI
  python market_collect.py quality --out ./dart_data      # 변환 후 품질 점검
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

CSV_ENC = "utf-8-sig"
INDEX_OF_MARKET = {"KOSPI": "KOSPI", "KOSDAQ": "KOSDAQ", "KOSDAQ GLOBAL": "KOSDAQ"}

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def convert(out: Path, market: str) -> None:
    src = out / "market" / "manual_raw"
    mkt = out / "market"
    raw = pd.read_csv(src / "주가.csv", dtype=str, encoding=CSV_ENC)
    corp = pd.read_csv(src / "기업.csv", dtype=str, encoding=CSV_ENC)

    # ① prices
    p = pd.DataFrame({
        "date": raw["날짜"],
        "stock_code": raw["티커"].str.strip().str.zfill(6),
        "close": pd.to_numeric(raw["종가"]),
        "volume": pd.to_numeric(raw["거래량"]),
        "open": pd.to_numeric(raw["시가"]),
        "high": pd.to_numeric(raw["고가"]),
        "low": pd.to_numeric(raw["저가"]),
    })
    dup = p.duplicated(["stock_code", "date"]).sum()
    p = p.drop_duplicates(["stock_code", "date"]).sort_values(["stock_code", "date"])
    p.to_csv(mkt / "prices.csv", index=False, encoding=CSV_ENC)

    # ② indices — 같은 날짜의 지수 값은 모든 종목 행에서 같아야 한다
    idx = []
    for code, col in (("KOSPI", "코스피_종가"), ("KOSDAQ", "코스닥_종가")):
        s = raw[["날짜", col]].dropna()
        s[col] = pd.to_numeric(s[col])
        n_val = s.groupby("날짜")[col].nunique()
        if (n_val > 1).any():
            raise SystemExit(f"{col}: 같은 날짜에 값이 여러 개인 날 {int((n_val > 1).sum())}일 — 원본 확인 필요")
        s = s.drop_duplicates("날짜").rename(columns={"날짜": "date", col: "close"})
        s.insert(1, "index_code", code)
        idx.append(s)
    indices = pd.concat(idx, ignore_index=True).sort_values(["index_code", "date"])
    indices.to_csv(mkt / "indices.csv", index=False, encoding=CSV_ENC)

    # ③ market_of — 원본 기업.csv에 시장 구분이 없어 --market 인자로 받는다
    mo = pd.DataFrame({
        "stock_code": corp["티커"].str.strip().str.zfill(6),
        "name": corp["종목명"],
        "market": market,
        "corp_code": corp["다트고유번호"].str.strip().str.zfill(8),
    })
    mo["index_code"] = mo["market"].map(INDEX_OF_MARKET)
    mo = mo[["stock_code", "name", "market", "index_code", "corp_code"]]
    mo.to_csv(mkt / "market_of.csv", index=False, encoding=CSV_ENC)

    # ④ calendar — 지수 날짜 기준
    cal = sorted(set(indices["date"]))
    pd.DataFrame({"date": cal}).to_csv(mkt / "calendar.csv", index=False, encoding=CSV_ENC)

    missing = set(mo["stock_code"]) ^ set(p["stock_code"])
    print(f"[convert] 주가 {len(p):,}행 / {p['stock_code'].nunique()}종목 (중복 제거 {dup}행)")
    print(f"          지수 {indices['index_code'].nunique()}종, 거래일 {len(cal):,}일 ({cal[0]} ~ {cal[-1]})")
    if missing:
        print("  ⚠ 기업.csv와 주가.csv 종목 불일치:", sorted(missing))
    print("          → market/prices.csv, indices.csv, market_of.csv, calendar.csv")


def main(argv=None):
    ap = argparse.ArgumentParser(description="수작업 주가 CSV → 표준 형식 변환")
    ap.add_argument("--out", default="./dart_data")
    ap.add_argument("--market", default="KOSPI", choices=list(INDEX_OF_MARKET),
                    help="기업.csv에 시장 구분이 없어 전 종목에 적용 (현재 50개 모두 코스피)")
    a = ap.parse_args(argv)
    convert(Path(a.out), a.market)


if __name__ == "__main__":
    main()
