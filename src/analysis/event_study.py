"""
이벤트 스터디 공통 계산 모듈 — 팀 전원이 같은 방식으로 CAR을 계산하기 위한 함수 모음.

이 모듈이 답하는 질문
  - 공시 후 주가가 시장 대비 얼마나 움직였나? (AR, CAR, BHAR)
  - 그 효과가 통계적으로 유의한가, 며칠 동안 이어졌나? (AAR/CAAR 검정, settle_day)
  - 공시 후 변동성은 언제 평소 수준으로 돌아왔나? (variance ratio)
  - 반응 크기가 공시 규모·재무위험에 따라 달랐나? (cross_section_regression)
  - 과거로 만든 예상 범위가 새 공시에서도 맞았나? (coverage)

입력 형식
  prices : DataFrame [date, stock_code, close]   수정주가, stock_code는 문자열 6자리
  market : DataFrame [date, index_code, close]   예: index_code = "KOSPI" / "KOSDAQ"
  events : DataFrame [rcept_no, stock_code, rcept_dt, ...]  rcept_dt = "YYYYMMDD" 또는 날짜

사용 예
  from event_study import *
  sret = stock_returns(prices); mret = stock_returns(market, key="index_code")
  ev = assign_event_dates(events, sret.index)            # 공시일(거래일 아니면 다음 거래일) = 0일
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
def stock_returns(prices: pd.DataFrame, key: str = "stock_code", log: bool = False,
                  halt_col: str | None = "volume", drop_resume: bool = True) -> pd.DataFrame:
    """[date, key, close(, volume)] → 날짜 × 종목 일간 수익률 표 (첫날 NaN)

    **거래정지 처리**: `halt_col`(기본 `volume`)이 있으면 거래량 0인 날의 수익률을 NaN으로 둔다.
    정지일은 종가가 전일과 같게 고정되는데 이를 수익률 0으로 두면, 시장이 움직인 만큼
    **−β·Rm의 가짜 비정상수익률이 매일 쌓인다.** 정지일은 "움직이지 않은 날"이 아니라
    "관측되지 않은 날"이다. NaN으로 두면 추정 기간에서는 `min_obs`가, 사건 창에서는
    `car_table`의 `min_coverage`가 알아서 걸러낸다.

    `drop_resume=True`면 정지 직후 첫 거래일도 NaN으로 한다. 그날 수익률은 하루치가 아니라
    정지 기간 전체의 누적이라 일별 AR로 쓸 수 없다.

    `halt_col`이 없거나 None이면 종가만으로 계산한다(기존 동작). 근거: ADR-012.
    """
    p = prices.assign(date=pd.to_datetime(prices["date"]))
    wide = p.pivot_table(index="date", columns=key, values="close", aggfunc="last").sort_index()
    ret = np.log(wide).diff() if log else wide.pct_change(fill_method=None)
    if halt_col and halt_col in p.columns:
        vol = p.pivot_table(index="date", columns=key, values=halt_col, aggfunc="last") \
               .reindex(index=wide.index, columns=wide.columns)
        halt = vol.fillna(0) == 0
        if drop_resume:
            halt = halt | halt.shift(1, fill_value=False)
        ret = ret.mask(halt & wide.notna())        # 상장 전 구간은 이미 NaN이라 세지 않는다
        ret.attrs["halt_days"] = int((halt & wide.notna()).to_numpy().sum())
    return ret


def assign_event_dates(events: pd.DataFrame, calendar: pd.Index, lag: int = 0) -> pd.DataFrame:
    """공시일 → 이벤트일(거래일).
    lag=0: 공시일이 거래일이면 그날, 아니면 다음 거래일 (**팀 기본값**)
    lag=1: 공시일 '다음' 거래일 (민감도 분석용)

    **왜 공시일을 0일로 두나**: 공시 시각을 모르지만, 주 사건창 CAR(0,+1)이 장중 공시(당일 반응)와
    장 마감 후 공시(다음날 반응)를 둘 다 담는다. 또 선행연구의 '공시일'과 우리 0일이 같아져서
    결과를 변환 없이 나란히 비교할 수 있다(윤평식 2020 등). 자세한 근거는 ADR-004."""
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
    (제외 사유는 반환 테이블 attrs['dropped']에 남김).

    추정 기간이 주가 데이터 시작에 걸리면 **통째로 버리지 않고 데이터 시작점까지만 줄여서** 추정한다.
    표본 초기(주가 시작 직후) 공시를 전부 날리지 않기 위한 처리이고, 줄여도 min_obs는 지켜야 한다.
    줄인 이벤트는 est_truncated=True로 표시되므로, 베타 추정이 짧은 구간에서 나왔는지 확인할 수 있다."""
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
        if b < 0:
            dropped.append((e.rcept_no, "추정 기간 전체가 주가 데이터 시작 이전"))
            continue
        truncated = a < 0
        a = max(a, 0)                      # 데이터 시작에 걸린 추정 기간은 시작점까지만 줄인다
        er, em = r[a:b + 1], m[a:b + 1]
        mask = ~(np.isnan(er) | np.isnan(em))
        if mask.sum() < min_obs:
            why = "(추정 기간이 데이터 시작에 걸림)" if truncated else ""
            dropped.append((e.rcept_no, f"추정 관측치 {int(mask.sum())} < {min_obs}{why}"))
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
        # 추정 구간의 모형 진단 두 개. 강병익님 car_lab.py(src/apps/car_dashboard)에서 가져왔다.
        #   r2 : 시장모형 설명력. 낮으면 그 종목의 베타 추정이 약하다는 뜻이다.
        #   dw : Durbin-Watson. 잔차 자기상관 지표로 2 근처면 정상이다. 2에서 멀면
        #        잔차가 독립이 아니라서 **CAR의 t-검정이 분산을 과소평가**한다.
        # 둘 다 이벤트별로 남겨, 진단이 나쁜 이벤트를 걸러 보거나 따로 보고할 수 있게 한다.
        ssr = float((resid ** 2).sum())
        tss = float(((y - y.mean()) ** 2).sum())
        r2 = 1.0 - ssr / tss if tss > 1e-25 else np.nan
        dw = float(np.diff(resid) @ np.diff(resid) / ssr) if ssr > 1e-25 else np.nan
        for k in range(win[0], win[1] + 1):
            p = pos + k
            if p >= len(cal):
                break
            ret, mk = r[p], m[p]
            exp = alpha + beta * mk if model != "mean_adj" else alpha
            rows.append((e.rcept_no, code, k, cal[p], ret, mk, ret - exp, alpha, beta, sigma,
                         int(mask.sum()), truncated, r2, dw))
    out = pd.DataFrame(rows, columns=["rcept_no", "stock_code", "rel_day", "date", "ret", "mkt", "ar",
                                      "alpha", "beta", "sigma", "n_est", "est_truncated", "r2", "dw"])
    meta_cols = [c for c in events.columns if c not in ("stock_code", "event_pos")]
    out = out.merge(events[meta_cols], on="rcept_no", how="left")
    out.attrs["dropped"] = dropped
    return out


def car_table(ar: pd.DataFrame, windows=((-5, -1), (-1, 1), (0, 1), (0, 5), (0, 20)),
              min_coverage: float = 0.8) -> pd.DataFrame:
    """이벤트별 CAR. 창 안의 AR이 min_coverage 비율 미만이면(거래정지 등) NaN.

    기본 창 (ADR-004에서 사전 확정 — 결과를 보고 바꾸지 않는다)
      (−5,−1) 사전 유출: 공시 전 반응. **별도 결과로 보고한다**(선행연구에서 이 구간이 크다)
      (−1,+1) 선행연구 비교용
      ( 0,+1) **주 결과** — 장중 공시의 당일 반응과 장 마감 후 공시의 다음날 반응을 둘 다 담는다
      ( 0,+5), (0,+20) 지속. 더 긴 구간은 복리 왜곡이 있어 bhar_table(0,60)을 쓴다

    창이 관측 범위를 벗어나면 그 창은 NaN이다. 최근 공시(예: 2026년 반기보고서)는 사후 거래일이
    아직 없어서 60일 창을 채울 수 없는데, 그때 짧은 구간 합을 CAR_0_60으로 보고하면 반응을
    과소평가한 값이 조용히 섞인다. `obs_max_rel_day`로 이벤트별 관측 가능 지평을 함께 돌려주므로,
    장기 창 분석은 `cars[cars.obs_max_rel_day >= 60]`처럼 먼저 거르고 표본 수를 보고한다."""
    out = []
    for rno, g in ar.groupby("rcept_no", sort=False):
        s = g.set_index("rel_day")["ar"]
        lo, hi = int(s.index.min()), int(s.index.max())
        row = {"rcept_no": rno, "obs_max_rel_day": hi}
        for a, b in windows:
            if a < lo or b > hi:
                row[f"CAR_{a}_{b}"] = np.nan
                continue
            seg = s.reindex(range(a, b + 1))
            need = b - a + 1
            row[f"CAR_{a}_{b}"] = seg.sum() if seg.notna().sum() >= min_coverage * need else np.nan
        out.append(row)
    return pd.DataFrame(out)


def bhar_table(ar: pd.DataFrame, windows=((0, 20), (0, 60))) -> pd.DataFrame:
    """시장조정 BHAR = Π(1+R) − Π(1+Rm). 장기 구간에서 CAR보다 해석이 정확하다.
    car_table과 같은 이유로, 창이 관측 범위를 벗어나면 NaN으로 둔다."""
    out = []
    for rno, g in ar.groupby("rcept_no", sort=False):
        g = g.set_index("rel_day")
        lo, hi = int(g.index.min()), int(g.index.max())
        row = {"rcept_no": rno}
        for a, b in windows:
            if a < lo or b > hi:
                row[f"BHAR_{a}_{b}"] = np.nan
                continue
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


# ----------------------------------------------------------------------------
# 5. 조건별 차이 (횡단면 회귀)
# ----------------------------------------------------------------------------
def cross_section_regression(df: pd.DataFrame, y: str, x, fe=("year",),
                             cluster="corp_code", add_const: bool = True,
                             min_clusters: int = 30, cov_type: str | None = None,
                             alpha: float = 0.05) -> pd.DataFrame:
    """이벤트 하나가 한 행인 테이블로 CAR을 설명하는 회귀. 예: CAR_0_5 ~ 공시규모 + 재무위험 + log_assets + 연도FE

    계산은 statsmodels OLS가 하고, 이 함수는 (1) 고정효과 더미 생성 (2) 군집 키 변환
    (3) 팀 규약에 맞는 결과표·경고를 맡는다. 팀원이 각자 다른 방식으로 회귀를 돌리면 계수를 합칠 수
    없으므로 **회귀는 이 함수 하나로만** 돌린다.

    df       : 이벤트 단위 테이블 (car_table 결과에 피처·재무지표를 붙인 것)
    y        : 종속변수 컬럼 (CAR_0_5 등)
    x        : 설명변수 컬럼 목록 (숫자형. 범주형은 fe에 넣거나 미리 더미로 만든다)
    fe       : 고정효과로 넣을 범주 컬럼 (기본 연도). 더미로 펼쳐 넣는다.
               "year"가 df에 없으면 event_date(없으면 rcept_dt)에서 만든다.
    cluster  : 표준오차를 묶을 컬럼. 문자열 1개(기본: 기업) 또는 2개 목록(예: ["corp_code", "event_date"])
               이면 이중 군집. None이면 cov_type이 HC1(불균일분산 보정)로 바뀐다.
    cov_type : statsmodels 공분산 종류 직접 지정 ("cluster", "HC1", "HC3", "nonrobust").
               민감도 분석에서 군집 방식을 바꿔 비교할 때 쓴다.

    **왜 기업 단위 군집인가**: 같은 기업의 여러 공시는 잔차가 함께 움직인다(기업 고유 요인).
    이를 무시하면 표준오차가 작게 나와 유의하지 않은 계수가 유의해 보인다. 발표 질의응답에서
    "같은 기업 공시가 여러 건인데 독립으로 봤나"는 반드시 나오는 질문이다.
    **이벤트일을 함께 묶는 이중 군집**은 실적 시즌처럼 같은 날 공시가 몰릴 때의 횡단면 상관을 잡는다
    (`cluster=["corp_code", "event_date"]`).

    반환: 항별 coef·se·t·p·ci_low·ci_high·term_type(const/x/fe) 표.
    attrs: N, K, n_clusters(컬럼별 군집 수), dof(검정에 쓴 자유도 — 군집이면 군집 수 − 1),
           r2, r2_adj, dropped_rows, dropped_cols, cov_type, formula,
           joint_x(설명변수 공동 유의성 Wald 검정), fit(statsmodels 결과 객체 — `.summary()`로 발표 부록용 표),
           warnings(사람이 반드시 읽어야 하는 경고 목록)
    """
    try:
        import statsmodels.api as sm
    except ImportError:
        raise SystemExit("statsmodels가 필요해요. pip install -r requirements.txt 를 실행하세요.")

    x, fe = list(x), list(fe or ())
    d = df.copy()
    if "year" in fe and "year" not in d.columns:
        src = "event_date" if "event_date" in d.columns else ("rcept_dt" if "rcept_dt" in d.columns else None)
        if src is None:
            raise KeyError("year 고정효과를 쓰려면 year 또는 event_date·rcept_dt 컬럼이 필요하다")
        d["year"] = pd.to_datetime(d[src].astype(str)).dt.year
    clusters = [cluster] if isinstance(cluster, str) else list(cluster or ())
    need = [y] + x + fe + clusters
    miss = [c for c in need if c not in d.columns]
    if miss:
        raise KeyError(f"회귀에 필요한 컬럼이 없다: {miss}")

    n0 = len(d)
    for c in [y] + x:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna(subset=need)

    X, kind = pd.DataFrame(index=d.index), {}
    if add_const:
        X["const"], kind["const"] = 1.0, "const"
    for c in x:
        X[c], kind[c] = d[c].astype(float), "x"
    for f in fe:
        for c, col in pd.get_dummies(d[f].astype(str), prefix=f, drop_first=True, dtype=float).items():
            X[c], kind[c] = col, "fe"
    # 표본을 줄이고 나면 더미가 전부 0이 되는 수준(예: 그 연도 관측치가 없음)이 생긴다 → 빼고 기록
    const_cols = [c for c in X.columns if c != "const" and float(X[c].std(ddof=0)) == 0.0]
    X = X.drop(columns=const_cols)
    N, K = X.shape
    if N <= K:
        raise ValueError(f"관측치({N})가 설명변수 수({K})보다 적거나 같아 회귀할 수 없다")

    cov_type = cov_type or ("cluster" if clusters else "HC1")
    kwds = None
    if cov_type == "cluster":
        if not clusters:
            raise ValueError("cov_type='cluster'에는 cluster 컬럼이 필요하다")
        # 군집 키는 숫자 코드로 변환해 넘긴다. corp_code 같은 문자열을 그대로 주면 statsmodels가
        # TypeError(Cannot change data-type for array of references)를 낸다 — 우리 키는 전부 문자열이다.
        codes = np.column_stack([pd.factorize(d[c].astype(str))[0] for c in clusters])
        kwds = {"groups": codes if len(clusters) > 1 else codes[:, 0]}
    # use_t=True: 군집 추론의 유효 표본은 관측치 수가 아니라 군집 수이므로 t(군집 수 − 1)로 검정한다.
    # statsmodels 기본값(use_t=False)은 정규분포를 써서 p값과 신뢰구간이 실제보다 좁게 나온다.
    fit = sm.OLS(d[y].astype(float), X).fit(cov_type=cov_type, cov_kwds=kwds, use_t=True)

    ci = fit.conf_int(alpha=alpha)
    res = pd.DataFrame({"coef": fit.params, "se": fit.bse, "t": fit.tvalues, "p": fit.pvalues,
                        "ci_low": ci.iloc[:, 0], "ci_high": ci.iloc[:, 1],
                        "term_type": [kind[c] for c in X.columns]})
    res.index.name = "term"

    warn = []
    n_clusters = {c: int(d[c].astype(str).nunique()) for c in clusters}
    if n0 - N:
        warn.append(f"결측으로 {n0 - N}행 제외 (전체 {n0}행 중)")
    if const_cols:
        warn.append(f"변동 없는 항 제외: {', '.join(const_cols[:8])}{' …' if len(const_cols) > 8 else ''}")
    if np.linalg.matrix_rank(X.to_numpy(float)) < K:
        warn.append("설계행렬 랭크 부족(다중공선성) — 유사 중복 변수를 빼고 다시 돌릴 것")
    for c, g in n_clusters.items():
        if g < min_clusters:
            warn.append(f"군집 수 {c}={g} < {min_clusters} — 군집 표준오차가 과소추정될 수 있다 "
                        f"(유의성 주장 전에 와일드 부트스트랩이나 기업 평균 회귀로 확인)")
    if not clusters:
        warn.append(f"군집 보정 없음(cov_type={cov_type}) — 같은 기업 공시가 여러 건이면 표준오차가 과소추정된다")

    joint = None                     # 설명변수 전체가 공동으로 유의한가 (고정효과·절편은 제외)
    xi = [i for i, c in enumerate(X.columns) if kind[c] == "x"]
    if xi:
        R = np.zeros((len(xi), K))
        R[range(len(xi)), xi] = 1
        ft = fit.f_test(R)
        joint = {"terms": x, "stat": float(np.squeeze(ft.statistic)), "p": float(np.squeeze(ft.pvalue))}

    res.attrs.update(N=N, K=K, n_clusters=n_clusters,
                     dof=float(getattr(fit, "df_resid_inference", fit.df_resid)),
                     r2=float(fit.rsquared), r2_adj=float(fit.rsquared_adj),
                     dropped_rows=n0 - N, dropped_cols=const_cols,
                     cov_type=cov_type, cluster=clusters,
                     formula=f"{y} ~ {' + '.join(x)}" + (f" + FE({', '.join(fe)})" if fe else ""),
                     joint_x=joint, fit=fit, warnings=warn)
    return res
