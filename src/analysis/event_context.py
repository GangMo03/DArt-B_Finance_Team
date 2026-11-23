"""공시 한 건의 관측 반응을 시장·평소 움직임·앞선 동종 공시와 비교한다."""
from __future__ import annotations

import pandas as pd


MIN_HISTORY = 30


def event_context(prices: pd.DataFrame, index: pd.DataFrame, calendar: pd.Series, events: pd.DataFrame,
                  *, ticker: str, cell: str, date: str, observed: float, overlap: bool) -> dict:
    """같은 분석 창에서 비교한다. 백분위는 절댓값의 중간순위로 계산한다."""
    dates = pd.DatetimeIndex(calendar).sort_values().unique()
    day = pd.Timestamp(date)
    k = dates.get_indexer([day])[0]
    if k < 1 or k + 1 >= len(dates) or pd.isna(observed):
        return {}

    firm = prices.loc[(prices["stock_code"] == ticker) & ~prices["halted"]].set_index("date")["close"]
    market = index.set_index("date")["close"]
    window = dates[max(0, k - 61):k + 2]
    panel = pd.DataFrame({"stock": firm.reindex(window), "market": market.reindex(window)})
    adjusted = panel.pct_change(fill_method=None).eval("stock - market")
    pre = adjusted.reindex(dates[max(0, k - 60):max(0, k - 10)]).rolling(2).sum().dropna()

    recent = panel.reindex(dates[max(0, k - 5):k + 2])
    baseline = recent.loc[dates[k - 1]]
    moves = leg = {}
    if baseline.gt(0).all() and recent.loc[dates[k:k + 2]].notna().all().all():
        moves = (recent.loc[dates[k + 1]] / baseline - 1).to_dict()
        legs = recent.divide(baseline).multiply(100).reset_index(names="date")
        legs["date"] = legs["date"].dt.strftime("%Y-%m-%d")
        leg = legs.astype(object).where(pd.notna(legs), None).to_dict("records")

    # The second session must end before the studied event. Exclude multi-filing windows.
    peers = events[(events["cell"] == cell) & (events["event_date"] < dates[k - 1]) & ~events["겹침"]]
    peers = peers.sort_values("event_date").drop_duplicates(["stock_code", "event_date"])
    values = peers["CAR"].dropna()
    cohort = {}
    if len(values) >= MIN_HISTORY:
        samples = values.abs()
        cohort = {"n": len(values), "median": float(values.median()), "lo": float(values.quantile(.10)),
                  "hi": float(values.quantile(.90)), "positive": float((values > 0).mean()),
                  "from": peers.loc[values.index, "event_date"].min().date().isoformat(),
                  "to": peers.loc[values.index, "event_date"].max().date().isoformat(),
                  "percentile": None if overlap else _percentile(samples, abs(observed))}
    history = {}
    if len(pre) >= MIN_HISTORY:
        history = {"n": len(pre), "percentile": _percentile(pre.abs(), abs(observed)),
                   "lo": float(pre.quantile(.10)), "hi": float(pre.quantile(.90)),
                   "from": pre.index.min().date().isoformat(), "to": pre.index.max().date().isoformat()}
    return {"day": day.date().isoformat(), "end": dates[k + 1].date().isoformat(), "observed": float(observed),
            "same_type": cohort, "history": history, "overlap": overlap, "moves": moves, "path": leg}


def _percentile(values: pd.Series, value: float) -> float:
    return float(((values < value).sum() + .5 * (values == value).sum()) / len(values))
