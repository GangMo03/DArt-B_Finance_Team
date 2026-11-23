"""최종 공시·파싱 자료의 2025년 시간순 검증. python -m src.analysis.advanced.final_reaction_validation."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.agent import final_data, parsed_evidence
from src.analysis.event_study import coverage


TRAIN_YEARS = (2023, 2024)
TEST_YEAR = 2025
MIN_TRAIN = 30
QUANTILES = (0.1, 0.9)
WINDOW = final_data.DEFAULT_WINDOW
VALUE = f"same_{WINDOW}"
NEXT_VALUE = f"next_{WINDOW}"
CALENDAR = Path(__file__).resolve().parents[3] / "research/datasets_200/기업_주가패널/calendar.csv"


def cohorts(data: final_data.Dataset, parsed: parsed_evidence.Parsed, calendar: pd.Series) -> pd.DataFrame:
    frame = data.car.copy()
    frame["selected_on_day"] = frame.groupby(["stock", "same_day"])["receipt"].transform("size")
    frame = frame[frame["date"].dt.year.isin((*TRAIN_YEARS, TEST_YEAR))].merge(
        data.catalog[["receipt", "corp_code"]], on="receipt", validate="one_to_one"
    )
    frame["parser_group"] = [parsed.records[row.receipt]["group_code"]
                             if parsed_evidence.matches(parsed.records.get(row.receipt), row) else None
                             for row in frame.itertuples(index=False)]
    next_session = pd.Series(calendar.shift(-1).array, index=calendar)
    if not frame.loc[frame[VALUE].notna(), "same_day"].isin(next_session.index).all():
        raise ValueError("최종 엑셀의 유효 사건일이 거래일 달력에 없습니다.")
    # 연말 사건창의 다음 거래일이 검증 구간에 들어오는 것을 막는다.
    frame["year"] = frame["same_day"].dt.year
    return frame[frame["year"].eq(frame["date"].dt.year)
                 & frame["year"].eq(frame["same_day"].map(next_session).dt.year)]


def interval_metrics(events: pd.DataFrame) -> pd.DataFrame:
    low_miss = (events["lo"] - events[VALUE]).clip(lower=0)
    high_miss = (events[VALUE] - events["hi"]).clip(lower=0)
    width = events["hi"] - events["lo"]
    miss_weight = 2 / (1 - (QUANTILES[1] - QUANTILES[0]))
    return events.assign(width=width, below=low_miss.gt(0), above=high_miss.gt(0),
                         interval_score=width + miss_weight * (low_miss + high_miss))


def weekly_ci(values: pd.Series, dates: pd.Series) -> list[float]:
    """같은 달력 주의 사건을 함께 추출해 사건 가중 평균의 구간을 구한다."""
    weeks = dates.dt.to_period("W-SUN")
    grouped = values.groupby(weeks).agg(["sum", "count"])
    if len(grouped) < 2:
        raise ValueError("부트스트랩에 필요한 검증 주차가 부족합니다.")
    draws = np.random.default_rng(20261123).integers(len(grouped), size=(4000, len(grouped)))
    means = grouped["sum"].to_numpy()[draws].sum(axis=1) / grouped["count"].to_numpy()[draws].sum(axis=1)
    return np.quantile(means, (0.025, 0.975)).tolist()


def contract_availability(sample: pd.DataFrame, parsed: parsed_evidence.Parsed) -> dict:
    """본문 변수의 채움률과 수치 불일치만 확인한다."""
    keys = sample.loc[sample["parser_group"].eq("H04"), ["receipt", "year"]].set_index("receipt")
    contracts = keys.join(parsed.contracts, validate="one_to_one")
    published = pd.to_numeric(contracts["reported_sales_ratio_pct"], errors="coerce")
    calculated = pd.to_numeric(contracts["calculated_sales_ratio_pct"], errors="coerce")
    active = contracts["is_termination"].eq(False)
    with_ratio = active & published.gt(0)
    both = with_ratio & calculated.gt(0)
    counts = contracts.assign(non_termination=active, published_ratio=with_ratio, comparable=both,
                              gap_gt_point_1=both & (published - calculated).abs().gt(0.1))
    return counts.groupby("year").agg(total=("non_termination", "size"),
                                      non_termination=("non_termination", "sum"),
                                      published_ratio=("published_ratio", "sum"), comparable=("comparable", "sum"),
                                      gap_gt_point_1=("gap_gt_point_1", "sum")).to_dict("index")


def audit(data: final_data.Dataset, parsed: parsed_evidence.Parsed, calendar: pd.Series) -> dict:
    frame = cohorts(data, parsed, calendar)
    sample = frame[frame["selected_on_day"].eq(1) & frame["parser_group"].notna() & frame[VALUE].notna()]
    train = sample[sample["year"].isin(TRAIN_YEARS)]
    validation = sample[sample["year"].eq(TEST_YEAR)]
    counts = train["parser_group"].value_counts()
    groups = counts[counts.ge(MIN_TRAIN)].index
    train = train[train["parser_group"].isin(groups)]
    test = validation[validation["parser_group"].isin(groups)]
    if train.empty or test.empty:
        raise ValueError("사전 기준을 충족한 학습·검증 자료가 없습니다.")
    _, pooled = coverage(train.assign(model="all"), test.assign(model="all"), VALUE,
                         by="model", q=QUANTILES, min_train=MIN_TRAIN)
    _, grouped = coverage(train, test, VALUE, by="parser_group", q=QUANTILES, min_train=MIN_TRAIN)
    pooled = interval_metrics(pooled.set_index("receipt", verify_integrity=True))
    grouped = interval_metrics(grouped.set_index("receipt", verify_integrity=True))
    delta = grouped["interval_score"] - pooled["interval_score"]

    # 다음 기준 창도 검증 연도 안에 들어오는 공시만 같은 접수번호로 짝짓는다.
    next_session = pd.Series(calendar.shift(-1).array, index=calendar)
    pairs = validation[validation[NEXT_VALUE].notna()
                       & validation["next_day"].map(next_session).dt.year.eq(TEST_YEAR)]
    sign_diff = np.sign(pairs[VALUE]).ne(np.sign(pairs[NEXT_VALUE]))
    measures = ["covered", "below", "above", "width", "interval_score"]
    by_group = grouped.groupby("parser_group").agg(n=(VALUE, "size"), covered=("covered", "mean"),
                                                     n_train=("n_train", "first"), lo=("lo", "first"), hi=("hi", "first"))
    by_year = frame.assign(valid=frame[VALUE].notna(), parsed=frame["parser_group"].notna(),
                           singleton=frame["selected_on_day"].eq(1)).groupby("year")
    return {
        "selected_by_year": by_year.agg(total=("receipt", "size"), valid=("valid", "sum"),
                                        parsed=("parsed", "sum"), singleton=("singleton", "sum")).to_dict("index"),
        "eligible_by_year": sample.groupby("year").size().to_dict(),
        "contract_availability": contract_availability(sample, parsed),
        "scored": {"train": len(train), "test": len(test), "test_stocks": test["stock"].nunique(),
                   "test_days": test["same_day"].nunique(), "test_weeks": test["same_day"].dt.to_period("W-SUN").nunique()},
        "pooled": pooled[measures].mean().to_dict(),
        "by_type": grouped[measures].mean().to_dict(),
        "by_type_coverage_95_interval": weekly_ci(grouped["covered"], grouped["same_day"]),
        "score_diff": {"mean": delta.mean(), "weekly_95_interval": weekly_ci(delta, grouped["same_day"])},
        "types": by_group.to_dict("index"),
        "timing": {"pairs": len(pairs), "sign_diff_n": int(sign_diff.sum()), "sign_diff": sign_diff.mean(),
                   "weekly_95_interval": weekly_ci(sign_diff, pairs["same_day"]),
                   "median_absolute_delta": (pairs[VALUE] - pairs[NEXT_VALUE]).abs().median()},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=final_data.DATA_DIR)
    args = parser.parse_args()
    data = final_data.load(args.data)
    parsed = parsed_evidence.load()
    if parsed is None:
        parser.error("opendart_11groups/results의 파싱 자료를 확인해 주세요.")
    calendar = pd.read_csv(CALENDAR, parse_dates=["date"])["date"].sort_values().reset_index(drop=True)
    print(json.dumps(audit(data, parsed, calendar), ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
