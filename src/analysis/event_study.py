"""
이벤트 스터디 공통 계산 모듈 — 팀 전원이 같은 방식으로 CAR을 계산하기 위한 함수 모음.

이 모듈이 답하는 질문
  - 공시 후 주가가 시장 대비 얼마나 움직였나? (AR, CAR, BHAR)
  - 그 효과가 통계적으로 유의한가, 며칠 동안 이어졌나? (AAR/CAAR 검정, settle_day)
  - 공시 후 변동성은 언제 평소 수준으로 돌아왔나? (variance ratio)
  - 과거로 만든 예상 범위가 새 공시에서도 맞았나? (coverage)

입력 형식
  prices : DataFrame [date, stock_code, close]   수정주가, stock_code는 문자열 6자리
  market : DataFrame [date, index_code, close]   예: index_code = "KOSPI" / "KOSDAQ"
  events : DataFrame [rcept_no, stock_code, rcept_dt, ...]  rcept_dt = "YYYYMMDD" 또는 날짜

사용 예
  from event_study import *
  sret = stock_returns(prices); mret = stock_returns(market, key="index_code")
  ev = assign_event_dates(events, sret.index)            # 공시 다음 거래일
  ar = abnormal_returns(ev, sret, mret, market_of={"005930": "KOSPI", ...})
  cars = car_table(ar); stats = aar_caar(ar); settle = settle_day(ar)
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

try:
    from scipy import stats as _st

    def _p_two_sided(t: float, df: int) -> float:
        return float(2 * _st.t.sf(abs(t), df)) if df > 0 else float("nan")
except Exception:  # scipy가 없으면 정규근사
    def _p_two_sided(t: float, df: int) -> float:
        return float(math.erfc(abs(t) / math.sqrt(2))) if df > 0 else float("nan")


# ----------------------------------------------------------------------------
# 1. 수익률과 이벤트 날짜
# ----------------------------------------------------------------------------
def stock_returns(prices: pd.DataFrame, key: str = "stock_code", log: bool = False) -> pd.DataFrame:
    """[date, key, close] → 날짜 × 종목 일간 수익률 표 (첫날 NaN)"""
    wide = prices.assign(date=pd.to_datetime(prices["date"])).pivot_table(
        index="date", columns=key, values="close", aggfunc="last").sort_index()
    return np.log(wide).diff() if log else wide.pct_change(fill_method=None)


def assign_event_dates(events: pd.DataFrame, calendar: pd.Index, lag: int = 1) -> pd.DataFrame:
    """공시일 → 이벤트일(거래일).
    lag=1: 공시일 '다음' 거래일 (팀 기본값. 공시 시각을 몰라 장 마감 후 공시를 가정)
    lag=0: 공시일이 거래일이면 그날, 아니면 다음 거래일 (민감도 분석용)"""
    cal = pd.DatetimeIndex(calendar).sort_values()
    ev = events.copy()
    d = pd.to_datetime(ev["rcept_dt"].astype(str))
    pos = cal.searchsorted(d, side="right" if lag >= 1 else "left") + max(lag - 1, 0)
    ok = pos < len(cal)
    ev["event_date"] = pd.NaT
    ev.loc[ok, "event_date"] = cal[pos[ok]]
    ev["event_pos"] = np.where(ok, pos, -1)
    return ev


# ----------------------------------------------------------------------------
# 2. 비정상수익률
# ----------------------------------------------------------------------------
def abnormal_returns(events: pd.DataFrame, sret: pd.DataFrame, mret: pd.DataFrame | pd.Series,
                     market_of: dict | None = None, est: tuple[int, int] = (-250, -30),
                     win: tuple[int, int] = (-5, 60), model: str = "market",
                     min_obs: int = 120) -> pd.DataFrame:
    """이벤트별 비정상수익률(AR) long 테이블.
    model = "market"      : AR = R - (alpha + beta*Rm), 추정 기간 OLS (기본)
            "market_adj"  : AR = R - Rm
            "mean_adj"    : AR = R - 추정기간 평균 R
    추정 기간은 이벤트일 기준 상대 거래일(est). 관측치가 min_obs 미만이면 그 이벤트는 제외된다
    (제외 사유는 반환 테이블 attrs['dropped']에 남김)."""
    cal = sret.index
    if isinstance(mret, pd.Series):
        mret = mret.to_frame("MKT")
    mret = mret.reindex(cal)
    rows, dropped = [], []
    for e in events.itertuples(index=False):
        code = str(e.stock_code)
        pos = int(getattr(e, "event_pos", -1))
        if pos < 0 or code not in sret.columns:
            dropped.append((e.rcept_no, "이벤트일 없음 또는 주가 없음"))
            continue
        mcol = (market_of or {}).get(code, mret.columns[0])
        r, m = sret[code].to_numpy(), mret[mcol].to_numpy()
        a, b = pos + est[0], pos + est[1]
        if a < 0:
            dropped.append((e.rcept_no, "추정 기간이 데이터 시작 이전"))
            continue
        er, em = r[a:b + 1], m[a:b + 1]
        mask = ~(np.isnan(er) | np.isnan(em))
        if mask.sum() < min_obs:
            dropped.append((e.rcept_no, f"추정 관측치 {int(mask.sum())} < {min_obs}"))
            continue
        x, y = em[mask], er[mask]
        if model == "market":
            beta = float(np.cov(x, y, ddof=1)[0, 1] / np.var(x, ddof=1))
            alpha = float(y.mean() - beta * x.mean())
            resid = y - (alpha + beta * x)
            dof = len(y) - 2
        elif model == "market_adj":
            alpha, beta = 0.0, 1.0
            resid, dof = y - x, len(y) - 1
        elif model == "mean_adj":
            alpha, beta = float(y.mean()), 0.0
            resid, dof = y - alpha, len(y) - 1
        else:
            raise ValueError(model)
        sigma = float(np.sqrt((resid ** 2).sum() / dof))
        for k in range(win[0], win[1] + 1):
            p = pos + k
            if p >= len(cal):
                break
            ret, mk = r[p], m[p]
            exp = alpha + beta * mk if model != "mean_adj" else alpha
            rows.append((e.rcept_no, code, k, cal[p], ret, mk, ret - exp, alpha, beta, sigma, int(mask.sum())))
    out = pd.DataFrame(rows, columns=["rcept_no", "stock_code", "rel_day", "date", "ret", "mkt", "ar",
                                      "alpha", "beta", "sigma", "n_est"])
    meta_cols = [c for c in events.columns if c not in ("stock_code", "event_pos")]
    out = out.merge(events[meta_cols], on="rcept_no", how="left")
    out.attrs["dropped"] = dropped
    return out


def car_table(ar: pd.DataFrame, windows=((0, 1), (0, 5), (0, 20), (0, 60)), min_coverage: float = 0.8) -> pd.DataFrame:
    """이벤트별 CAR. 창 안의 AR이 min_coverage 비율 미만이면(거래정지 등) NaN."""
    out = []
    for rno, g in ar.groupby("rcept_no", sort=False):
        row = {"rcept_no": rno}
        s = g.set_index("rel_day")["ar"]
        for a, b in windows:
            seg = s.loc[a:b]
            need = b - a + 1
            row[f"CAR_{a}_{b}"] = seg.sum() if seg.notna().sum() >= min_coverage * need else np.nan
        out.append(row)
    return pd.DataFrame(out)


def bhar_table(ar: pd.DataFrame, windows=((0, 20), (0, 60))) -> pd.DataFrame:
    """시장조정 BHAR = Π(1+R) − Π(1+Rm). 장기 구간에서 CAR보다 해석이 정확하다."""
    out = []
    for rno, g in ar.groupby("rcept_no", sort=False):
        g = g.set_index("rel_day")
        row = {"rcept_no": rno}
        for a, b in windows:
            seg = g.loc[a:b, ["ret", "mkt"]].dropna()
            row[f"BHAR_{a}_{b}"] = (np.prod(1 + seg["ret"]) - np.prod(1 + seg["mkt"])) if len(seg) >= 0.8 * (b - a + 1) else np.nan
        out.append(row)
    return pd.DataFrame(out)


# ----------------------------------------------------------------------------
# 3. 검정과 지속기간
# ----------------------------------------------------------------------------
def _cs_test(x: np.ndarray) -> tuple[int, float, float, float]:
    x = x[~np.isnan(x)]
    n = len(x)
    if n < 2:
        return n, float("nan"), float("nan"), float("nan")
    mean, sd = float(x.mean()), float(x.std(ddof=1))
    t = mean / (sd / math.sqrt(n)) if sd > 0 else float("nan")
    return n, mean, t, _p_two_sided(t, n - 1)


def aar_caar(ar: pd.DataFrame, start: int = 0, end: int = 60) -> pd.DataFrame:
    """날짜별 평균 AR(AAR)과 누적(CAAR). 검정은 횡단면 t-검정(이벤트 간 독립 가정).
    같은 날 여러 이벤트가 몰리면 독립 가정이 깨지므로 overlap_flags 결과와 함께 해석한다."""
    wide = ar.pivot_table(index="rcept_no", columns="rel_day", values="ar")
    rows = []
    for d in range(start, end + 1):
        if d not in wide.columns:
            continue
        n, aar, t, p = _cs_test(wide[d].to_numpy())
        cols = [c for c in wide.columns if start <= c <= d]
        car = wide[cols].sum(axis=1, min_count=1).to_numpy()
        n2, caar, t2, p2 = _cs_test(car)
        rows.append({"rel_day": d, "N": n, "AAR": aar, "t_AAR": t, "p_AAR": p,
                     "CAAR": caar, "t_CAAR": t2, "p_CAAR": p2})
    pre = [c for c in wide.columns if c < start]
    res = pd.DataFrame(rows)
    if pre:   # 공시 전 구간(정보 유출 여부 확인용)
        n, m, t, p = _cs_test(wide[pre].sum(axis=1, min_count=1).to_numpy())
        res.attrs["pre_event_CAR"] = {"window": (min(pre), max(pre)), "N": n, "mean": m, "t": t, "p": p}
    return res


def settle_day(ar: pd.DataFrame, end: int = 60, alpha: float = 0.05, start: int = 0,
               horizons: tuple[int, ...] = (1, 5)) -> dict:
    """영향 지속기간 추정.
    settle_day = 다음 조건을 모두 만족하는 가장 이른 d (d 이후로는 의미 있는 추가 반응이 없다)
      ① 바로 뒤 구간 CAR(d+1, d+h)가 각 h(기본 1일, 5일)에 대해 유의하지 않음 — 짧은 잔여 효과를 놓치지 않기 위해
      ② 남은 전체 구간 CAR(d+1, end)도 유의하지 않음 — 천천히 쌓이는 효과(drift)를 놓치지 않기 위해
    last_sig_day = 날짜별 AAR이 Bonferroni 보정(alpha/일수) 기준으로 유의했던 마지막 날.
      보정 없이 60일을 각각 검정하면 효과가 없어도 우연히 3일쯤은 유의하게 나오기 때문.
    effect_detected = 효과 자체가 있었는지(CAR(start,end) 또는 첫날 AAR이 유의). False면 settle_day는 의미 없음."""
    wide = ar.pivot_table(index="rcept_no", columns="rel_day", values="ar")
    days = [d for d in range(start, end + 1) if d in wide.columns]
    res = {"settle_day": None, "last_sig_day": None, "alpha": alpha, "end": end, "N": int(len(wide))}
    if not days:
        return res

    def p_of(a: int, b: int) -> float:
        cols = [c for c in days if a <= c <= b]
        return _cs_test(wide[cols].sum(axis=1, min_count=1).to_numpy())[3] if cols else float("nan")

    total = _cs_test(wide[days].sum(axis=1, min_count=1).to_numpy())
    res.update(CAR_total=total[1], p_CAR_total=total[3],
               effect_detected=bool(total[3] < alpha) or bool(p_of(days[0], days[0]) < alpha))
    bonf = alpha / len(days)
    for d in days:
        if _cs_test(wide[d].to_numpy())[3] < bonf:
            res["last_sig_day"] = d
    for d in [start - 1] + days:
        if d >= days[-1]:
            res["settle_day"] = days[-1]
            break
        short_ok = all(not (p_of(d + 1, min(d + h, end)) < alpha) for h in horizons)
        long_ok = not (p_of(d + 1, end) < alpha)
        if short_ok and long_ok:
            res["settle_day"] = max(d, start)
            break
    return res


def variance_ratio(ar: pd.DataFrame, start: int = 0, end: int = 60, tol: float = 0.25, run: int = 5) -> dict:
    """공시 후 변동성 변화. 날짜별 평균(AR²/σ²) — 평소면 약 1.
    normal_day = 이후 run일 이동평균이 계속 1+tol 이하로 유지되기 시작하는 첫날."""
    x = ar[(ar["rel_day"] >= start) & (ar["rel_day"] <= end)].copy()
    x["vr"] = (x["ar"] / x["sigma"]) ** 2
    s = x.groupby("rel_day")["vr"].mean()
    roll = s.rolling(run, min_periods=run).mean().shift(-(run - 1))
    normal = None
    for d in s.index:
        tail = roll.loc[d:].dropna()
        if len(tail) and (tail <= 1 + tol).all():
            normal = int(d)
            break
    return {"by_day": s, "normal_day": normal, "peak_ratio": float(s.max()) if len(s) else float("nan")}


# ----------------------------------------------------------------------------
# 4. 겹침과 검증
# ----------------------------------------------------------------------------
def overlap_flags(events: pd.DataFrame, window: int = 20) -> pd.Series:
    """같은 종목의 다른 이벤트가 ±window 거래일 안에 있으면 True (같은 날 여러 공시 포함).
    앞선 이벤트의 공시 후 반응이 뒤 이벤트의 창에 섞이고, 그 반대도 마찬가지라서 양방향으로 본다.
    window는 분석에 쓰는 가장 긴 CAR 창 끝(예: CAR(0,20)이면 20)으로 맞춘다."""
    flag = pd.Series(False, index=events.index)
    for _, g in events[events["event_pos"] >= 0].groupby("stock_code"):
        pos = g["event_pos"].to_numpy()
        for i, idx in enumerate(g.index):
            others = np.delete(pos, i)
            flag[idx] = bool((np.abs(others - pos[i]) <= window).any())
    return flag


def coverage(train: pd.DataFrame, test: pd.DataFrame, value: str, by: str = "category",
             q: tuple[float, float] = (0.1, 0.9), min_train: int = 20) -> tuple[pd.DataFrame, pd.DataFrame]:
    """예측 범위 검증. 학습 기간(train) 이벤트의 value 분포에서 그룹별 [q_low, q_high] 범위를 만들고,
    검증 기간(test) 이벤트가 그 안에 들어간 비율을 계산한다. 명목 수준은 q_high - q_low (기본 80%).
    학습 표본이 min_train 미만인 그룹은 범위를 만들지 않는다."""
    tr = train.dropna(subset=[value]).groupby(by)[value]
    bands = pd.DataFrame({"lo": tr.quantile(q[0]), "hi": tr.quantile(q[1]), "n_train": tr.size()})
    bands = bands[bands["n_train"] >= min_train]
    t = test.dropna(subset=[value]).merge(bands, left_on=by, right_index=True, how="inner")
    t["covered"] = (t[value] >= t["lo"]) & (t[value] <= t["hi"])
    summary = t.groupby(by).agg(n_test=("covered", "size"), coverage=("covered", "mean")).join(bands)
    summary.loc["전체"] = [len(t), t["covered"].mean() if len(t) else np.nan, np.nan, np.nan, bands["n_train"].sum()]
    summary.attrs["nominal"] = q[1] - q[0]
    return summary, t
