"""공시 시점까지의 거래 이력과 시장조정 수익률로 설명용 지표를 계산한다."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from event_study import abnormal_panel, stock_returns


MARKET_DIR = Path(__file__).resolve().parents[2] / "research/datasets_200/기업_주가패널"
FIRST_EVENT = pd.Timestamp("2023-01-01")
HISTORY_END = pd.Timestamp("2025-12-31")
MIN_CASES = 30
HORIZON = 20
RECOVERY_RUN = 3


def _prior_sigma(returns):
    # 사건 -60일부터 -11일까지의 50거래일. 사건 시점의 움직임은 분모에 들어가지 않는다.
    return returns.shift(11).rolling(50, min_periods=30).std()


@dataclass(frozen=True)
class Market:
    ar: pd.DataFrame
    stock_sigma: pd.DataFrame
    index_sigma: pd.Series
    volume: pd.DataFrame | None = None

    @property
    def calendar(self):
        return self.ar.index


@lru_cache(maxsize=1)
def load_market() -> Market:
    prices = pd.read_csv(MARKET_DIR / "prices_krx_200.csv", dtype={"stock_code": str}, parse_dates=["date"],
                         usecols=["date", "stock_code", "close", "volume"])
    index = pd.read_csv(MARKET_DIR / "indices.csv")
    returns = stock_returns(index[index["index_code"].eq("KOSPI")], key="index_code")["KOSPI"]
    returns = returns.loc[:"2026-10-30"]
    stocks = stock_returns(prices).reindex(returns.index)
    ar = abnormal_panel(stocks, returns)
    volume = prices.pivot(index="date", columns="stock_code", values="volume").reindex_like(ar)
    return Market(ar, _prior_sigma(ar), _prior_sigma(returns), volume)


def filing_counts(catalog: pd.DataFrame, market: Market) -> pd.DataFrame:
    """휴일 접수도 첫 거래일에 붙인다. 선별·파싱 대상 밖 공시도 포함한다."""
    positions = market.calendar.searchsorted(catalog["date"], side="left")
    counts = catalog.assign(position=positions).groupby(["position", "stock"]).size().unstack(fill_value=0)
    return counts.reindex(index=range(len(market.calendar)), columns=market.ar.columns, fill_value=0)


def _scaled(car, sigma):
    return car / (np.sqrt(2) * sigma)


def _event_positions(market: Market, events: pd.DataFrame) -> np.ndarray:
    recorded = market.calendar.get_indexer(events["same_day"])
    assigned = market.calendar.searchsorted(events["date"], side="left")
    return np.where(recorded == assigned, recorded, -1)


def standardized_reactions(market: Market, selected: pd.DataFrame) -> pd.Series:
    """접수번호별 방향을 가진 이틀 시장조정 반응 / 사건 전 이틀 변동성 기준."""
    ids = selected.set_index("receipt")
    sessions = _event_positions(market, ids)
    columns = market.ar.columns.get_indexer(ids["stock"])
    valid = (sessions >= 0) & (sessions + 1 < len(market.calendar)) & (columns >= 0)
    valid &= ids["date"].ge(FIRST_EVENT).to_numpy()
    pos, cols = sessions[valid], columns[valid]
    ar = market.ar.to_numpy()
    car = ar[pos, cols] + ar[pos + 1, cols]
    sigma = market.stock_sigma.to_numpy()[pos, cols]
    known = np.isfinite(car) & np.isfinite(sigma) & (sigma > 0)
    return pd.Series(_scaled(car[known], sigma[known]), index=ids.index[valid][known], dtype=float)


def _benchmark(market: Market, stock: str, pos: int, ar: np.ndarray, filings: np.ndarray) -> dict:
    sigma = market.stock_sigma[stock].to_numpy()
    market_sigma = market.index_sigma.to_numpy()
    raw = ar[pos:pos + 2]
    if len(raw) < 2 or not np.isfinite(raw).all() or not (sigma[pos] > 0):
        return {"reason": "이 공시의 이틀 거래 기록이나 공시 전 변동성 자료가 부족해요."}
    car = float(raw.sum())
    score = abs(_scaled(car, sigma[pos]))
    result = {"car": car, "multiple": float(score), "other_filings": int(filings[max(0, pos - 1):pos + 3].sum() - 1)}
    if not (market_sigma[pos] > 0):
        return {**result, "reason": "비슷한 장세를 고를 지수 이력이 부족해요."}
    # 후보 창 [-1,+2]와 그 공시 집계가 모두 초점 사건일보다 앞서야 한다.
    starts = np.arange(max(1, pos - 252), pos - 2, dtype=int)
    regime = market_sigma[starts] / market_sigma[pos]
    clean = (filings[starts - 1] + filings[starts] + filings[starts + 1] + filings[starts + 2]) == 0
    valid = clean & (regime >= .5) & (regime <= 2) & (sigma[starts] > 0)
    valid &= np.isfinite(ar[starts]) & np.isfinite(ar[starts + 1])
    starts, regime = starts[valid], regime[valid]
    # 같은 장세에 가까운 날 우선. 동률이면 가까운 날짜를 먼저 고른다.
    chosen = starts[np.lexsort((-starts, np.abs(np.log(regime))))[:60]]
    result["n"] = len(chosen)
    if len(chosen) < MIN_CASES:
        return {**result, "reason": "비슷한 장세에 공시가 없었던 비교 구간이 30개 미만이에요."}
    comparison = np.abs(_scaled(ar[chosen] + ar[chosen + 1], sigma[chosen]))
    return {**result, "at_least": int(np.sum(comparison >= score)),
            "dates": [market.calendar[i].date().isoformat() for i in (min(chosen), max(chosen))]}


def _track(ar: np.ndarray, filings: np.ndarray, pos: int, stop: int, sigma: float) -> dict:
    """새 공시 또는 관측 중단 전까지 3일 연속 변동 기준을 충족했는지 관찰한다."""
    if not (np.isfinite(sigma) and sigma > 0 and np.isfinite(ar[pos])):
        return {"reason": "공시일 또는 공시 전 거래 이력이 부족해요."}
    if filings[pos] != 1:
        return {"reason": "같은 거래일에 다른 공시가 있어 이 공시만의 복귀를 구분하기 어려워요."}
    if pos > 0 and filings[pos - 1]:
        return {"reason": "직전 거래일에도 다른 공시가 있어 반응이 겹칠 수 있어요."}
    rows = [{"day": 0, "ar": float(ar[pos])}]
    left_range = abs(ar[pos]) > sigma
    recovered, run = None, 0
    reason = "20거래일 관찰"
    for day in range(1, HORIZON + 1):
        i = pos + day
        if i >= stop or not np.isfinite(ar[i]):
            reason = "관측 종료 또는 거래 자료 누락"
            break
        if filings[i]:
            reason = "새 공시 접수"
            break
        rows.append({"day": day, "ar": float(ar[i])})
        if day == 1:
            left_range |= abs(ar[i]) > sigma
        elif left_range:
            run = run + 1 if abs(ar[i]) <= sigma else 0
            if run == RECOVERY_RUN and recovered is None:
                recovered = day  # 3일 연속을 실제로 관측한 날
    result = {"sigma": float(sigma), "path": rows}
    if not left_range:
        note = ("첫 이틀 움직임이 평소 범위 안에 있었어요." if len(rows) >= 2 else
                "공시일은 평소 범위였고 다음 거래일은 다른 공시나 자료 부족으로 확인하기 어려워요.")
        return {**result, "reason": note}
    return {**result, "recovered": recovered, "observed": rows[-1]["day"], "reason": reason}


def episode(market: Market, catalog: pd.DataFrame, stock: str, event_day: pd.Timestamp) -> dict:
    if (pd.isna(event_day) or event_day < FIRST_EVENT or event_day not in market.calendar
            or stock not in market.ar):
        return {"reason": "이 비교는 2023년 이후, 주가와 사건 거래일을 확인할 수 있는 공시부터 제공해요."}
    pos = market.calendar.get_loc(event_day)
    ar = market.ar[stock].to_numpy()
    counts = filing_counts(catalog[catalog["stock"].eq(stock)], market)[stock].to_numpy()
    if not counts[pos]:
        return {"reason": "공시 접수일과 사건 거래일을 같은 기준으로 연결하지 못했어요."}
    track = _track(ar, counts, pos, len(ar), market.stock_sigma[stock].iat[pos])
    if market.volume is not None and track.get("path"):
        volume = market.volume[stock]
        prior = volume.iloc[max(0, pos - 60):max(0, pos - 10)].dropna()
        prior = prior[prior.gt(0)]
        if len(prior) >= 30:
            usual = prior.median()
            for point in track["path"]:
                traded = volume.iat[pos + point["day"]]
                if np.isfinite(traded) and traded > 0:
                    point["volume_multiple"] = float(traded / usual)
    return {"impact": _benchmark(market, stock, pos, ar, counts), "recovery": track}


def _milestones(observations: list[tuple[int, bool]]) -> list[dict]:
    # Kaplan–Meier. 같은 날 확인된 복귀를 반영한 뒤 그날 추적 종료를 처리한다.
    survival = 1.0
    points = []
    for day in range(1, HORIZON + 1):
        at_risk = sum(time >= day for time, _ in observations)
        if at_risk:
            failures = sum(time == day and recovered for time, recovered in observations)
            survival *= 1 - failures / at_risk
        if day in (5, 20):
            points.append({"day": day, "at_risk": at_risk,
                           "confirmed": sum(time <= day and recovered for time, recovered in observations),
                           "rate": 1 - survival if len(observations) >= MIN_CASES and at_risk >= 10 else None})
    return points


def recovery_summary(market: Market, catalog: pd.DataFrame, selected: pd.DataFrame) -> dict:
    """과거 선별 공시 중 사건일 단독 사례의 복귀와 우측 검열을 집계한다."""
    selected = selected[selected["date"].between(FIRST_EVENT, HISTORY_END)
                        & selected["same_day"].between(FIRST_EVENT, HISTORY_END)]
    selected = selected.sort_values(["date", "receipt"], ascending=False)
    counts = filing_counts(catalog, market)
    stop = market.calendar.searchsorted(HISTORY_END, side="right")
    positions = _event_positions(market, selected)
    observations = []
    examples = []
    reasons = {}
    for row, pos in zip(selected.itertuples(index=False), positions):
        if pos < 0 or row.stock not in market.ar:
            continue
        track = _track(market.ar[row.stock].to_numpy(), counts[row.stock].to_numpy(), pos, stop,
                       market.stock_sigma[row.stock].iat[pos])
        if "recovered" not in track:
            continue
        if len(examples) < 3:
            examples.append(row.receipt)
        recovered = track["recovered"]
        observations.append((track["observed"] if recovered is None else recovered, recovered is not None))
        if recovered is None:
            reasons[track["reason"]] = reasons.get(track["reason"], 0) + 1
    return {"eligible": len(selected), "n": len(observations), "unconfirmed": sum(reasons.values()), "examples": examples,
            "reasons": reasons, "milestones": _milestones(observations)}
