#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
DArt-B 학술제 주가·지수 수집기 (FinanceDataReader)

이 스크립트가 답하는 질문
  - 이벤트 스터디에 쓸 수정주가·지수를 어디서 받아 어떤 형태로 저장하는가?
  - 받은 주가가 정말 수정주가인가? 결측·거래정지·상장 기간 부족은 어디에 있나?

왜 스크립트로 고정하나
  팀원이 각자 받으면 수정주가 여부·결측 처리·거래일 달력이 달라져 CAR이 서로 맞지 않는다.
  주가는 모든 분석의 입력이므로 여기서 갈리면 분석 전체가 갈린다.

단계 (각 단계는 중단 후 다시 실행해도 이어서 진행됨)
  prices   : 종목별 일봉 수집 → market/raw/{종목코드}.csv
  index    : 코스피(KS11)·코스닥(KQ11) 지수 수집
  build    : 분석용 파일로 합치기 (prices.csv, indices.csv, market_of.csv, calendar.csv)
  quality  : 수정주가·결측·거래정지·추정 기간 확보 점검 → quality_report.md, price_issues.csv
  summary  : 실행 기록(manifest_market.json)
  all      : 위 단계를 순서대로 전부 실행

사용 예
  python market_collect.py all --out "G:/내 드라이브/DArtB_공시데이터"
  python market_collect.py all --out ./dart_data --limit-corps 3     # 먼저 3개로 시험
  python market_collect.py quality --out ./dart_data                 # 점검만 다시 실행

기본 시작일이 2021-12-01인 이유
  이벤트 스터디 추정 기간이 [-250, -30] 거래일이라 이벤트 앞에 250거래일(약 13개월)이 필요하다.
  분석 대상 공시가 2023-01-01부터이므로, 주가를 2022-07부터 받으면 2023년 상반기 공시가
  추정 기간 부족으로 전량 탈락한다 (event_study.abnormal_returns의 제외 사유로 남는다).

주의
  - 받은 원본(market/raw/)은 수정하지 않는다. 가공은 build 단계가 새 파일로 만든다.
  - quality 단계의 ⚠ 항목은 사람이 확인해야 한다. 수정주가가 아니면 그 상태로 분석하지 않는다.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

from dart_collect import CSV_ENC, load_universe   # 기업 목록·CSV 인코딩 규칙을 공시 수집기와 공유

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# 상장 시장 → 비교 지수. KOSDAQ GLOBAL은 코스닥 소속이라 코스닥 지수를 쓴다.
INDEX_OF_MARKET = {"KOSPI": "KOSPI", "KOSDAQ": "KOSDAQ", "KOSDAQ GLOBAL": "KOSDAQ"}
INDEX_TICKER = {"KOSPI": "KS11", "KOSDAQ": "KQ11"}      # FinanceDataReader 심볼
# 액면분할·무상증자가 반영 안 된 가격은 분할비만큼 '하루에' 떨어진다. 그 비율 근처를 의심 구간으로 본다.
SPLIT_RATIOS = (2, 3, 4, 5, 10, 20)
EST_DAYS = 250          # 추정 기간 시작(-250거래일) — 종목별 기간 확보 점검에 사용


def _fdr():
    try:
        import FinanceDataReader as fdr
    except ImportError:
        raise SystemExit("FinanceDataReader가 없어요. pip install -r requirements.txt 를 실행하세요.")
    return fdr


def fetch_ohlcv(symbol: str, start: str, end: str, tries: int = 3) -> pd.DataFrame:
    """일봉 [date, open, high, low, close, volume]. FDR의 국내 주가는 수정주가다(quality에서 재확인)."""
    fdr = _fdr()
    last = None
    for i in range(tries):
        try:
            df = fdr.DataReader(symbol, start, end)
            if df is None or df.empty:
                return pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])
            df = df.rename(columns=str.lower).reset_index()
            df = df.rename(columns={df.columns[0]: "date"})
            keep = [c for c in ("date", "open", "high", "low", "close", "volume") if c in df.columns]
            df = df[keep].dropna(subset=["close"])
            df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
            return df
        except Exception as e:           # 네트워크·캐시 일시 오류는 재시도로 넘긴다
            last = e
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"{symbol} 수집 실패: {type(last).__name__}: {last}")


# --------------------------------------------------------------------------
# 단계 1~2. prices / index
# --------------------------------------------------------------------------
def _collect(symbols: list[tuple[str, str]], raw: Path, a, label: str) -> list[dict]:
    """symbols = [(파일이름, FDR심볼)]. 이미 받은 파일은 건너뛴다(--redo면 다시 받음)."""
    raw.mkdir(parents=True, exist_ok=True)
    log = []
    for n, (name, symbol) in enumerate(symbols, 1):
        path = raw / f"{name}.csv"
        if path.exists() and not a.redo:
            df = pd.read_csv(path, dtype={"date": str})
            log.append({"name": name, "symbol": symbol, "rows": len(df), "status": "skip"})
            continue
        try:
            df = fetch_ohlcv(symbol, a.start, a.end)
        except RuntimeError as e:
            print(f"  ❌ {name}: {e}")
            log.append({"name": name, "symbol": symbol, "rows": 0, "status": "fail"})
            continue
        df.to_csv(path, index=False, encoding=CSV_ENC)
        log.append({"name": name, "symbol": symbol, "rows": len(df),
                    "first": df["date"].min() if len(df) else "", "last": df["date"].max() if len(df) else "",
                    "status": "ok" if len(df) else "empty"})
        if n % 10 == 0 or n == len(symbols):
            print(f"  [{label}] {n}/{len(symbols)}")
        time.sleep(a.sleep)
    ok = sum(1 for r in log if r["status"] in ("ok", "skip"))
    print(f"[{label}] {ok}/{len(symbols)}개 확보 (실패 {sum(1 for r in log if r['status'] == 'fail')}개)")
    return log


def stage_prices(out: Path, a) -> None:
    uni = load_universe(out, a.limit_corps)
    symbols = [(r.stock_code, r.stock_code) for r in uni.itertuples(index=False)]
    log = _collect(symbols, out / "market" / "raw", a, "prices")
    pd.DataFrame(log).to_csv(out / "market" / "logs_prices.csv", index=False, encoding=CSV_ENC)


def stage_index(out: Path, a) -> None:
    symbols = [(f"index_{k}", v) for k, v in INDEX_TICKER.items()]
    log = _collect(symbols, out / "market" / "raw", a, "index")
    pd.DataFrame(log).to_csv(out / "market" / "logs_index.csv", index=False, encoding=CSV_ENC)


# --------------------------------------------------------------------------
# 단계 3. build — event_study.py가 그대로 읽는 형태로 합친다
# --------------------------------------------------------------------------
def stage_build(out: Path, a) -> None:
    mkt, raw = out / "market", out / "market" / "raw"
    uni = load_universe(out, a.limit_corps)

    frames = []
    for r in uni.itertuples(index=False):
        p = raw / f"{r.stock_code}.csv"
        if not p.exists():
            continue
        df = pd.read_csv(p, dtype={"date": str})
        df.insert(1, "stock_code", str(r.stock_code).zfill(6))
        frames.append(df)
    if not frames:
        raise SystemExit("받아 둔 주가가 없어요. 먼저 prices 단계를 실행하세요.")
    prices = pd.concat(frames, ignore_index=True).drop_duplicates(["stock_code", "date"])
    prices = prices.sort_values(["stock_code", "date"])
    prices[["date", "stock_code", "close", "volume", "open", "high", "low"]].to_csv(
        mkt / "prices.csv", index=False, encoding=CSV_ENC)

    idx = []
    for code in INDEX_TICKER:
        p = raw / f"index_{code}.csv"
        if not p.exists():
            continue
        df = pd.read_csv(p, dtype={"date": str})
        df.insert(1, "index_code", code)
        idx.append(df[["date", "index_code", "close"]])
    if not idx:
        raise SystemExit("받아 둔 지수가 없어요. 먼저 index 단계를 실행하세요.")
    indices = pd.concat(idx, ignore_index=True).drop_duplicates(["index_code", "date"]).sort_values(["index_code", "date"])
    indices.to_csv(mkt / "indices.csv", index=False, encoding=CSV_ENC)

    # 종목 → 비교 지수 (event_study.abnormal_returns의 market_of 인자)
    mo = uni[["stock_code", "name", "market"]].copy()
    mo["stock_code"] = mo["stock_code"].astype(str).str.zfill(6)
    mo["index_code"] = mo["market"].map(INDEX_OF_MARKET)
    unknown = mo[mo["index_code"].isna()]
    if len(unknown):
        print("  ⚠ 시장 구분을 모르는 기업(지수 미지정):", ", ".join(unknown["name"]))
    mo.to_csv(mkt / "market_of.csv", index=False, encoding=CSV_ENC)

    # 거래일 달력은 지수 날짜를 기준으로 한다 (개별 종목은 거래정지로 날짜가 빠질 수 있다)
    cal = sorted(set(indices["date"]))
    pd.DataFrame({"date": cal}).to_csv(mkt / "calendar.csv", index=False, encoding=CSV_ENC)
    print(f"[build] 주가 {len(prices):,}행 / {prices['stock_code'].nunique()}종목, "
          f"지수 {indices['index_code'].nunique()}종, 거래일 {len(cal):,}일 ({cal[0]} ~ {cal[-1]})")
    print("        → market/prices.csv, indices.csv, market_of.csv, calendar.csv")


# --------------------------------------------------------------------------
# 단계 4. quality — 분석 전에 반드시 사람이 읽는다
# --------------------------------------------------------------------------
def _split_like(ratio: float) -> str | None:
    """가격이 하루에 1/n 수준으로 떨어졌으면 분할·무상증자 미반영 의심."""
    for n in SPLIT_RATIOS:
        if abs(ratio - 1 / n) < 0.03:
            return f"1/{n} 수준 하락 — 액면분할·무상증자 미반영 의심"
    return None


def stage_quality(out: Path, a) -> None:
    mkt = out / "market"
    prices = pd.read_csv(mkt / "prices.csv", dtype={"stock_code": str, "date": str}, encoding=CSV_ENC)
    cal = pd.read_csv(mkt / "calendar.csv", dtype=str, encoding=CSV_ENC)["date"].tolist()
    cal_set, cal_pos = set(cal), {d: i for i, d in enumerate(cal)}
    mo = pd.read_csv(mkt / "market_of.csv", dtype={"stock_code": str}, encoding=CSV_ENC)
    name_of = dict(zip(mo["stock_code"], mo["name"]))

    issues, rows = [], []
    for code, g in prices.groupby("stock_code"):
        g = g.sort_values("date")
        ret = g["close"].pct_change()
        dates = g["date"].tolist()
        # ① 수정주가 의심: 하루에 급락·급등
        for i, r in enumerate(ret.to_numpy()):
            if pd.isna(r) or (a.drop_threshold < r < a.jump_threshold):
                continue
            reason = _split_like(1 + r) or ("급락(확인 필요)" if r < 0 else "급등(확인 필요)")
            issues.append({"stock_code": code, "name": name_of.get(code, ""), "date": dates[i],
                           "type": "수정주가_의심", "value": round(float(r), 4), "reason": reason})
        # ② 거래정지·휴장 의심: 거래량 0
        zero = g[g["volume"].fillna(0) == 0]
        for d in zero["date"]:
            issues.append({"stock_code": code, "name": name_of.get(code, ""), "date": d,
                           "type": "거래량_0", "value": 0, "reason": "거래정지 또는 데이터 누락 의심"})
        # ③ 달력 대비 결측, ④ 추정 기간 확보
        have = set(dates)
        first, last = dates[0], dates[-1]
        span = [d for d in cal if first <= d <= last]
        missing = len([d for d in span if d not in have])
        extra = len([d for d in dates if d not in cal_set])
        # 첫 거래일 + 250거래일 = 추정 기간이 온전히 확보되는 시점. 데이터 기간 안에 그 시점이 없으면
        # (상장 1년 미만) 추정 자체가 불가능한 가장 나쁜 경우이므로 '문제 없음'으로 넘기지 않는다.
        i_ready = cal_pos.get(first, 0) + EST_DAYS
        est_ready = cal[i_ready] if i_ready < len(cal) else ""
        rows.append({"stock_code": code, "name": name_of.get(code, ""), "rows": len(g),
                     "first": first, "last": last, "missing_days": missing,
                     "missing_rate": round(missing / max(len(span), 1), 4),
                     "zero_volume_days": len(zero), "off_calendar_days": extra,
                     "est_ready_from": est_ready or "확보 불가(데이터 기간 안에 250거래일 없음)",
                     "est_short": (est_ready == "") or (est_ready > a.event_start),
                     "suspect_adj": sum(1 for x in issues if x["stock_code"] == code and x["type"] == "수정주가_의심")})

    cov = pd.DataFrame(rows).sort_values("missing_rate", ascending=False)
    iss = pd.DataFrame(issues, columns=["stock_code", "name", "date", "type", "value", "reason"])
    cov.to_csv(mkt / "price_coverage.csv", index=False, encoding=CSV_ENC)
    iss.to_csv(mkt / "price_issues.csv", index=False, encoding=CSV_ENC)

    adj = iss[iss["type"] == "수정주가_의심"]
    split_like = adj[adj["reason"].str.contains("미반영")]
    late = cov[cov["est_short"]]
    lines = [
        "# 주가 데이터 품질 점검",
        "",
        f"이 문서가 답하는 질문: 받은 주가로 이벤트 스터디를 해도 되는가? (생성 {datetime.now():%Y-%m-%d %H:%M})",
        "",
        f"- 종목 {len(cov)}개 / 주가 {len(prices):,}행 / 기간 {prices['date'].min()} ~ {prices['date'].max()}",
        f"- 거래일 달력 {len(cal):,}일 (지수 기준)",
        "",
        "## 1. 수정주가 점검",
        "",
        f"- 급변일(일간 {a.drop_threshold:+.0%} 이하 또는 {a.jump_threshold:+.0%} 이상) {len(adj)}건",
        f"- 그중 분할비 근사 {len(split_like)}건 — **이것이 남아 있으면 수정주가가 아니다. 분석하지 않는다.**",
    ]
    if len(split_like):
        lines += ["", "| 종목 | 종목코드 | 날짜 | 수익률 | 사유 |", "|---|---|---|---|---|"]
        lines += [f"| {r['name']} | {r['stock_code']} | {r['date']} | {r['value']:+.1%} | {r['reason']} |"
                  for _, r in split_like.head(20).iterrows()]
        lines += ["", "확인 방법: 해당 날짜의 공시(액면분할·무상증자 결정)와 대조한다. 미반영이면 수정주가를 다시 받는다."]
    lines += [
        "",
        "## 2. 결측·거래정지",
        "",
        f"- 결측률 1% 이상 종목 {int((cov['missing_rate'] >= 0.01).sum())}개",
        f"- 거래량 0인 날 합계 {int(cov['zero_volume_days'].sum())}일",
        f"- 거래일 달력에 없는 날짜가 있는 종목 {int((cov['off_calendar_days'] > 0).sum())}개 (있으면 달력 기준을 다시 본다)",
        "",
        "## 3. 추정 기간 확보 (이벤트 스터디 탈락 예방)",
        "",
        f"추정 기간 시작이 -{EST_DAYS}거래일이므로, 종목의 첫 거래일로부터 {EST_DAYS}거래일이 지난 뒤의 공시만 분석에 쓸 수 있다.",
        f"- 분석 대상 공시 시작일: {a.event_start}",
        f"- 그 시점에 추정 기간이 부족한 종목: **{len(late)}개**",
    ]
    if len(late):
        lines += ["", "| 종목 | 종목코드 | 첫 거래일 | 추정 가능 시점 |", "|---|---|---|---|"]
        lines += [f"| {r['name']} | {r['stock_code']} | {r['first']} | {r['est_ready_from']} |"
                  for _, r in late.head(20).iterrows()]
        lines += ["", "대응: ① 주가 시작일을 더 앞으로 당겨 다시 받는다 ② 신규 상장이라 불가능하면 "
                  "해당 종목의 이른 공시는 표본에서 빠진다는 사실을 분석 보고서에 적는다."]
    lines += ["", "## 다음 할 일", "",
              "**대조 (이승문)** — 아래를 확인하고 결과를 이 파일 맨 아래에 적는다",
              "- [ ] 1절의 '분할비 근사' 행마다, 그 날짜 전후의 해당 기업 공시(액면분할·무상증자 결정)를 DART에서 찾아 날짜·분할비율을 적는다",
              "- [ ] 3절의 종목이 신규 상장인지 확인한다 (상장일을 적는다)",
              "- [ ] 2절 거래량 0인 날이 거래정지였는지 확인한다",
              "",
              "**판정 (김경모·강병익)**",
              "- [ ] 위 대조 결과로 수정주가 여부를 결론 내고, 문제가 없으면 `market/prices.csv`를 분석 입력으로 확정한다",
              "- [ ] 미반영이면 수집 방법을 바꿔 재수집하고 그 결정을 ADR에 남긴다",
              "",
              "상세 목록: `price_issues.csv`(건별), `price_coverage.csv`(종목별)"]
    (mkt / "quality_report.md").write_text("\n".join(lines), encoding="utf-8")

    print(f"[quality] 수정주가 의심 {len(adj)}건(분할비 근사 {len(split_like)}건) / "
          f"결측률 1%↑ {int((cov['missing_rate'] >= 0.01).sum())}개 종목 / 추정 기간 부족 {len(late)}개 종목")
    if len(split_like):
        print("  ⚠ 분할비 근사 급락이 남아 있어요. 수정주가가 아닐 수 있으니 확인 전에는 분석하지 마세요.")
    print("          → market/quality_report.md (사람이 읽고 확인란을 채운다)")


# --------------------------------------------------------------------------
# 단계 5. summary
# --------------------------------------------------------------------------
def stage_summary(out: Path, a) -> None:
    mkt = out / "market"
    prices = pd.read_csv(mkt / "prices.csv", dtype={"stock_code": str, "date": str}, encoding=CSV_ENC)
    manifest = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "source": "FinanceDataReader", "period": [a.start, a.end],
        "event_start": a.event_start, "est_days": EST_DAYS,
        "n_stocks": int(prices["stock_code"].nunique()), "n_rows": int(len(prices)),
        "first_date": prices["date"].min(), "last_date": prices["date"].max(),
        "index_tickers": INDEX_TICKER, "index_of_market": INDEX_OF_MARKET,
        "adj_check": {"drop_threshold": a.drop_threshold, "jump_threshold": a.jump_threshold,
                      "split_ratios": list(SPLIT_RATIOS)},
    }
    (out / "manifest_market.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[summary] {manifest['n_stocks']}종목 {manifest['n_rows']:,}행 "
          f"({manifest['first_date']} ~ {manifest['last_date']}) → manifest_market.json")


# --------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="DArt-B 주가·지수 수집기 (FinanceDataReader)")
    ap.add_argument("stage", choices=["prices", "index", "build", "quality", "summary", "all"])
    ap.add_argument("--out", default=os.environ.get("DARTB_DATA", "./dart_data"),
                    help="공시 수집기와 같은 저장 폴더 (기본: 환경변수 DARTB_DATA). meta/universe.csv를 읽음")
    ap.add_argument("--start", default="2021-12-01", help="주가 시작일. 추정 기간 250거래일 확보용 (기본값 설명은 파일 상단)")
    ap.add_argument("--end", default="2026-10-31")
    ap.add_argument("--event-start", default="2023-01-01", help="분석 대상 공시 시작일 (추정 기간 확보 점검 기준)")
    ap.add_argument("--limit-corps", type=int, help="시험용: 앞에서 N개 기업만")
    ap.add_argument("--redo", action="store_true", help="이미 받은 종목도 다시 받기")
    ap.add_argument("--sleep", type=float, default=0.2, help="호출 간 대기(초)")
    ap.add_argument("--drop-threshold", type=float, default=-0.30, help="수정주가 의심 급락 기준")
    ap.add_argument("--jump-threshold", type=float, default=0.40, help="수정주가 의심 급등 기준")
    a = ap.parse_args(argv)

    out = Path(a.out)
    (out / "market" / "raw").mkdir(parents=True, exist_ok=True)
    stages = ["prices", "index", "build", "quality", "summary"] if a.stage == "all" else [a.stage]
    for st in stages:
        {"prices": stage_prices, "index": stage_index, "build": stage_build,
         "quality": stage_quality, "summary": stage_summary}[st](out, a)
    print(f"\n완료. 저장 위치: {(out / 'market').resolve()}")


if __name__ == "__main__":
    main()
