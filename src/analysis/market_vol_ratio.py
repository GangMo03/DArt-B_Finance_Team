"""
학습 ↔ 검증 기간 시장 변동성 배수.

이 모듈이 답하는 질문
  - 2026년 검증 기간(홀드아웃)의 시장은 학습 기간보다 몇 배 출렁였나?
  - 그래서 2026년 커버리지(실제 반응이 예상 범위 안에 든 비율)가 명목치보다
    낮게 나오는 것을 "예측 실패"가 아니라 "장세 차이"로 설명할 근거가 있나?

정의
  - 일간 수익률 r_t = P_t / P_{t-1} - 1  (event_study.returns 의 기본값과 같은 단순수익률)
  - 변동성 = 구간 안 일간 수익률의 표본 표준편차(ddof=1)
  - 배수 = 검증 변동성 ÷ 학습 변동성   (지수별로 따로)
  - 구간 첫날의 수익률은 직전 거래일 종가를 쓴다(수익률은 전체 시계열에서 먼저 계산하고 자른다).

기본 구간 (CLAUDE.md 데이터 범위 · 팀-역할과-분담.md 8절 ④)
  - 학습: 2023-01-01 ~ 2025-12-31
  - 검증: 2026-01-01 ~ 2026-08-31

쓰는 법
  python src/analysis/market_vol_ratio.py                      # paths.py 규칙으로 market/indices.csv 탐색
  python src/analysis/market_vol_ratio.py --indices <경로>     # 파일 직접 지정
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

TRAIN = ("2023-01-01", "2025-12-31")
TEST = ("2026-01-01", "2026-08-31")


def load_index_returns(path: str | Path) -> pd.DataFrame:
    """indices.csv(date, index_code, close) → 날짜 × 지수 단순수익률 표."""
    df = pd.read_csv(path, dtype={"index_code": str}, parse_dates=["date"], encoding="utf-8-sig")
    wide = df.pivot(index="date", columns="index_code", values="close").sort_index()
    return wide.pct_change(fill_method=None)


def vol_ratio(ret: pd.DataFrame, train=TRAIN, test=TEST) -> pd.DataFrame:
    """지수별 학습·검증 일간 표준편차와 배수. 연율화 값(√252)도 같이 준다."""
    rows = []
    for code in ret.columns:
        tr = ret.loc[train[0]:train[1], code].dropna()
        te = ret.loc[test[0]:test[1], code].dropna()
        sd_tr, sd_te = tr.std(ddof=1), te.std(ddof=1)
        rows.append({
            "index_code": code,
            "train_n": len(tr), "train_sd": sd_tr, "train_sd_ann": sd_tr * np.sqrt(252),
            "test_n": len(te), "test_sd": sd_te, "test_sd_ann": sd_te * np.sqrt(252),
            "ratio_test_over_train": sd_te / sd_tr,
        })
    return pd.DataFrame(rows).set_index("index_code")


def yearly_sd(ret: pd.DataFrame, start="2023-01-01", end="2026-08-31") -> pd.DataFrame:
    """연도별 일간 표준편차 — 학습 기간 안에서도 장세가 고르게 조용했는지 보는 참고표."""
    r = ret.loc[start:end]
    return r.groupby(r.index.year).agg(["count", "std"])


def big_moves(ret: pd.DataFrame, start=TEST[0], end=TEST[1], thr=0.08) -> pd.DataFrame:
    """검증 기간에서 |일간 수익률| > thr 인 날 — 원천 대조(KRX)용 목록. 판정하지 않는다."""
    r = ret.loc[start:end].stack().rename("ret").reset_index()
    r.columns = ["date", "index_code", "ret"]
    return r[r["ret"].abs() > thr].sort_values(["index_code", "date"]).reset_index(drop=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--indices", help="indices.csv 경로. 없으면 paths.data_file('market','indices.csv')")
    ap.add_argument("--thr", type=float, default=0.08, help="큰 변동일 표시 기준(기본 0.08 = 8%%)")
    a = ap.parse_args(argv)
    if a.indices:
        path = Path(a.indices)
    else:
        sys.path.insert(0, str(Path(__file__).parent))
        from paths import data_file
        path = data_file("market", "indices.csv")

    ret = load_index_returns(path)
    pd.set_option("display.width", 160)
    print(f"입력: {path}")
    print(f"학습 {TRAIN[0]}~{TRAIN[1]} / 검증 {TEST[0]}~{TEST[1]}\n")
    print("[변동성 배수]")
    print(vol_ratio(ret).round(5).to_string(), "\n")
    print("[연도별 일간 표준편차]")
    print(yearly_sd(ret).round(5).to_string(), "\n")
    print(f"[검증 기간 |수익률| > {a.thr:.0%} 인 날]")
    print(big_moves(ret, thr=a.thr).round(4).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
