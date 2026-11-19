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
                     win: tuple[int, int] = (-5, 60), model: str = "market_adj",
                     min_obs: int = 120, pre: tuple[int, int] = (-60, -11),
                     min_pre: int = 20) -> pd.DataFrame:
    """이벤트별 비정상수익률(AR) long 테이블.
    model = "market_adj"  : AR = R - Rm                        **주 결과 (ADR-015)**
            "market"      : AR = R - (alpha + beta*Rm), 추정 기간 OLS  (강건성)
            "market_beta"  : AR = R - beta*Rm (알파 0, 베타만 추정)      (강건성, ADR-015)
            "mean_adj"    : AR = R - 추정기간 평균 R
    추정 기간은 이벤트일 기준 상대 거래일(est). 관측치가 min_obs 미만이면 그 이벤트는 제외된다
    (제외 사유는 반환 테이블 attrs['dropped']에 남김).

    추정 기간이 주가 데이터 시작에 걸리면 **통째로 버리지 않고 데이터 시작점까지만 줄여서** 추정한다.
    표본 초기(주가 시작 직후) 공시를 전부 날리지 않기 위한 처리이고, 줄여도 min_obs는 지켜야 한다.
    줄인 이벤트는 est_truncated=True로 표시되므로, 베타 추정이 짧은 구간에서 나왔는지 확인할 수 있다.

    **sigma vs sigma_pre** — 두 가지 변동성을 돌려준다.
      sigma     : 추정 기간([est]) 잔차 표준편차. 모형 적합도 진단용
      sigma_pre : **사건 직전 [pre] 구간** 잔차 표준편차 (기본 [−60,−11]거래일)
    추정 기간 σ는 사건창과 200거래일 넘게 떨어져 있어 시장 체제가 바뀌면 어긋난다. 2026년
    변동성이 학습 기간의 3.35배라(ADR-014) 추정 기간 σ로 나누면 공시 효과가 아니라 체제
    변화를 재게 된다. **지속기간·커버리지 표준화에는 sigma_pre를 쓴다**(ADR-017).
    [pre] 구간 관측치가 min_pre 미만이면 sigma_pre는 NaN이다(이벤트 자체는 남긴다)."""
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
        elif model == "market_beta":
            # 알파 0 시장모형(ADR-015 강건성). 시장모형 오염의 원인은 알파 하나다 —
            # 추정 구간(상승장)과 사건창(하락 전환 뒤)의 장세 차이가 알파로 들어와
            # 기대수익률을 과대평가한다. 그 알파만 0으로 두고 **종목별 베타 차이는 살린다.**
            # 베타는 절편 있는 OLS 기울기로 추정한다. 절편 없이 추정하면 기울기가 알파를
            # 흡수해서 같은 오염이 베타로 옮겨간다.
            beta = float(np.cov(x, y, ddof=1)[0, 1] / np.var(x, ddof=1))
            alpha = 0.0
            resid, dof = y - beta * x, len(y) - 1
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
        # 사건 직전 변동성 — 지속기간·커버리지 표준화의 분모 (ADR-017)
        pa, pb = pos + pre[0], pos + pre[1]
        sigma_pre = np.nan
        if pb >= 0:
            pr, pm = r[max(pa, 0):pb + 1], m[max(pa, 0):pb + 1]
            pmask = ~(np.isnan(pr) | np.isnan(pm))
            if pmask.sum() >= min_pre:
                pexp = alpha if model == "mean_adj" else alpha + beta * pm[pmask]
                sigma_pre = float((pr[pmask] - pexp).std(ddof=1))
        for k in range(win[0], win[1] + 1):
            p = pos + k
            if p >= len(cal):
                break
            ret, mk = r[p], m[p]
            exp = alpha + beta * mk if model != "mean_adj" else alpha
            rows.append((e.rcept_no, code, k, cal[p], ret, mk, ret - exp, alpha, beta, sigma,
                         sigma_pre, int(mask.sum()), truncated, r2, dw))
    out = pd.DataFrame(rows, columns=["rcept_no", "stock_code", "rel_day", "date", "ret", "mkt", "ar",
                                      "alpha", "beta", "sigma", "sigma_pre", "n_est", "est_truncated",
                                      "r2", "dw"])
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


def _cluster_test(x: np.ndarray, groups: np.ndarray) -> tuple[int, float, float, float, int]:
    """군집 보정 평균 검정 — 같은 군집(기본: 같은 공시일) 안의 이벤트는 상관을 허용한다.

    **왜 필요한가**: 횡단면 t검정은 이벤트가 서로 독립이라고 가정한다. 우리 표본은 50종목에
    6천여 건이라 같은 날 공시가 몰리고(실적 시즌 등), 같은 날 사건들의 AR은 그날의 시장·업종
    충격을 함께 타서 양의 상관이 있다. 독립으로 보면 **분산이 과소추정돼 t값이 부풀려진다.**

    군집 로버스트 SE: SE² = (G/(G−1)) · Σ_g (Σ_{i∈g}(x_i − x̄))² / n²  — 군집 안의 편차를
    먼저 합쳐서 제곱하므로 양의 상관이 분산에 그대로 반영된다. 검정 자유도는 관측치 수가
    아니라 **군집 수 − 1**이다 (유효 표본은 독립 단위의 수).
    근거: ADR-016. 같은 목적의 대안(Kolari–Pynnönen 보정)과 달리 상관계수를 따로
    추정하지 않고 데이터에서 직접 보정한다."""
    m = ~np.isnan(x)
    x, g = x[m], np.asarray(groups)[m]
    n = len(x)
    if n < 2:
        return n, float("nan"), float("nan"), float("nan"), 0
    mean = float(x.mean())
    dev = x - mean
    _, inv = np.unique(g, return_inverse=True)
    G = int(inv.max()) + 1
    gsum = np.bincount(inv, weights=dev, minlength=G)      # 군집별 편차 합
    if G < 2:
        return n, mean, float("nan"), float("nan"), G
    var = (G / (G - 1)) * float((gsum ** 2).sum()) / (n ** 2)
    se = math.sqrt(var) if var > 0 else float("nan")
    t = mean / se if se and se == se and se > 0 else float("nan")
    return n, mean, t, _p_two_sided(t, G - 1), G


def aar_caar(ar: pd.DataFrame, start: int = 0, end: int = 60,
             cluster: str | None = "event_date") -> pd.DataFrame:
    """날짜별 평균 AR(AAR)과 누적(CAAR), 그리고 검정.

    `cluster`(기본 `event_date` = 공시일)가 ar에 있으면 **군집 보정 t를 함께 돌려준다**.
      t_AAR / p_AAR            독립 가정 횡단면 t — 비교용으로 남긴다
      t_AAR_cl / p_AAR_cl / G  군집 보정 t (**주 검정**, ADR-016)
    우리 표본은 같은 날 공시가 몰려 독립 가정이 깨지므로, 유의성은 `_cl` 쪽으로 말한다.
    둘을 나란히 보고하면 "겹침을 보정하면 t가 얼마나 깎이는가"를 그대로 보여줄 수 있다."""
    wide = ar.pivot_table(index="rcept_no", columns="rel_day", values="ar")
    key = None
    if cluster and cluster in ar.columns:
        key = ar.groupby("rcept_no")[cluster].first().reindex(wide.index).astype(str).to_numpy()
    rows = []
    for d in range(start, end + 1):
        if d not in wide.columns:
            continue
        n, aar, t, p = _cs_test(wide[d].to_numpy())
        cols = [c for c in wide.columns if start <= c <= d]
        car = wide[cols].sum(axis=1, min_count=1).to_numpy()
        n2, caar, t2, p2 = _cs_test(car)
        row = {"rel_day": d, "N": n, "AAR": aar, "t_AAR": t, "p_AAR": p,
               "CAAR": caar, "t_CAAR": t2, "p_CAAR": p2}
        if key is not None:
            _, _, tc, pc, G = _cluster_test(wide[d].to_numpy(), key)
            _, _, tc2, pc2, _ = _cluster_test(car, key)
            row.update(t_AAR_cl=tc, p_AAR_cl=pc, t_CAAR_cl=tc2, p_CAAR_cl=pc2, G=G)
        rows.append(row)
    pre = [c for c in wide.columns if c < start]
    res = pd.DataFrame(rows)
    if pre:   # 공시 전 구간(정보 유출 여부 확인용)
        x = wide[pre].sum(axis=1, min_count=1).to_numpy()
        n, m, t, p = _cs_test(x)
        info = {"window": (min(pre), max(pre)), "N": n, "mean": m, "t": t, "p": p}
        if key is not None:
            _, _, tc, pc, G = _cluster_test(x, key)
            info.update(t_cl=tc, p_cl=pc, G=G)
        res.attrs["pre_event_CAR"] = info
    res.attrs["cluster"] = cluster if key is not None else None
    return res


def _t_crit(conf: float, df: int) -> float:
    """양측 신뢰구간의 t 임계값. scipy가 없으면 정규근사(1.96)로 떨어진다."""
    if df <= 0:
        return float("nan")
    try:
        return float(_st.t.ppf(0.5 + conf / 2, df))
    except Exception:                                  # scipy 없음
        return 1.959963984540054 if abs(conf - 0.95) < 1e-9 else float("nan")


def _cum_wide(ar: pd.DataFrame, start: int, end: int, rebase_at: int | None = None):
    """사건 x 상대일 누적 비정상수익률 표. `rebase_at`을 주면 **그 날을 0으로 맞춘다**.

    왜 기준일을 옮기나: 그림에서 "공시 전날을 0으로 두고 그 뒤 얼마나 움직였나"를
    보여 주려면 각 사건의 경로에서 그날 값을 뺀다. 빼는 것은 **표시 기준을 옮기는
    것이지 추정이 아니다** — 두 날의 차이(예: 0일과 20일)는 그대로다.
    """
    wide = ar.pivot_table(index="rcept_no", columns="rel_day", values="ar")
    cols = sorted(c for c in wide.columns if start <= c <= end)
    cum = wide[cols].cumsum(axis=1)
    if rebase_at is not None and rebase_at in cum.columns:
        cum = cum.sub(cum[rebase_at], axis=0)
    return wide, cum


def caar_quantile_band(ar: pd.DataFrame, start: int = -5, end: int = 20,
                       qs: tuple[float, ...] = (0.1, 0.5, 0.9),
                       rebase_at: int | None = None) -> pd.DataFrame:
    """비교 집단 **개별 사건 경로의 분위수** 띠. 평균의 신뢰구간과 다르다.

    `caar_band`의 띠는 "평균이 어디까지 흔들리는가"이고, 이 띠는 "개별 사건이
    어디까지 흩어지는가"다. 발표에서 "비슷한 공시 10건 중 8건이 이 범위"라고
    말하려면 이쪽이 맞다. **새 추정이 아니라 이미 있는 경로의 분위수**다.

    반환: rel_day · N · q10 · q50 · q90 (qs에 준 분위수 이름으로)
    """
    _, cum = _cum_wide(ar, start, end, rebase_at)
    rows = []
    for d in cum.columns:
        x = cum[d].dropna()
        if len(x) < 2:
            continue
        row = {"rel_day": int(d), "N": int(len(x))}
        for q in qs:
            row[f"q{int(round(q * 100))}"] = float(x.quantile(q))
        rows.append(row)
    res = pd.DataFrame(rows)
    res.attrs["qs"] = qs
    res.attrs["rebase_at"] = rebase_at
    return res


def caar_band(ar: pd.DataFrame, start: int = -5, end: int = 20,
              cluster: str | None = "event_date", conf: float = 0.95,
              rebase_at: int | None = None) -> pd.DataFrame:
    """비교 집단의 **평균 누적 비정상수익률 경로와 신뢰구간**.

    `aar_caar`가 t·p를 주는 것과 달리, 이 함수는 **그림에 그릴 띠**를 준다.
    경로 그림에서 "이 공시가 평균과 얼마나 다른가"를 보이려면 평균선만으로는
    부족하고 **그 평균이 어디까지 흔들릴 수 있는지**를 같이 보여야 한다.

    구간을 두 가지로 돌려준다.
      lo / hi          독립 가정 횡단면 SE (자유도 n−1) — 비교용
      lo_cl / hi_cl    **공시일 군집 보정 SE** (자유도 G−1) — **주 결과**(ADR-016)
    우리 표본은 같은 날 공시가 몰려 독립 가정이 깨지므로 그림에도 `_cl` 쪽을 쓴다.
    군집 보정 띠가 더 넓은 것이 정상이다.

    `start`가 음수면 **사건 전부터 누적을 시작한다** — 사전 구간을 그림에 같이
    보이려는 것이고, 그 경우 0일의 누적값에는 사전 구간이 포함된다. 사건창 CAR과
    맞추려면 `start=0`으로 부른다.

    반환: rel_day · N · CAAR · se · lo · hi · se_cl · lo_cl · hi_cl · G
    """
    wide, cum = _cum_wide(ar, start, end, rebase_at)
    key = None
    if cluster and cluster in ar.columns:
        key = ar.groupby("rcept_no")[cluster].first().reindex(wide.index).astype(str).to_numpy()
    rows = []
    for d in range(start, end + 1):
        if d not in cum.columns:
            continue
        x = cum[d].to_numpy()
        m = ~np.isnan(x)
        xv = x[m]
        n = len(xv)
        if n < 2:
            continue
        mean = float(xv.mean())
        se = float(xv.std(ddof=1) / math.sqrt(n))
        tc = _t_crit(conf, n - 1)
        row = {"rel_day": d, "N": n, "CAAR": mean, "se": se,
               "lo": mean - tc * se, "hi": mean + tc * se,
               "se_cl": float("nan"), "lo_cl": float("nan"), "hi_cl": float("nan"), "G": 0}
        if key is not None:
            g = np.asarray(key)[m]
            dev = xv - mean
            _, inv = np.unique(g, return_inverse=True)
            G = int(inv.max()) + 1
            if G >= 2:
                gsum = np.bincount(inv, weights=dev, minlength=G)
                var = (G / (G - 1)) * float((gsum ** 2).sum()) / (n ** 2)
                se_cl = math.sqrt(var) if var > 0 else float("nan")
                tcl = _t_crit(conf, G - 1)
                row.update(se_cl=se_cl, lo_cl=mean - tcl * se_cl, hi_cl=mean + tcl * se_cl, G=G)
        rows.append(row)
    res = pd.DataFrame(rows)
    res.attrs["conf"] = conf
    res.attrs["cluster"] = cluster if key is not None else None
    res.attrs["start"] = start
    res.attrs["rebase_at"] = rebase_at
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
             q: tuple[float, float] = (0.1, 0.9), min_train: int = 20,
             scale: str | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """예측 범위 검증. 학습 기간(train) 이벤트의 value 분포에서 그룹별 [q_low, q_high] 범위를 만들고,
    검증 기간(test) 이벤트가 그 안에 들어간 비율을 계산한다. 명목 수준은 q_high - q_low (기본 80%).
    학습 표본이 min_train 미만인 그룹은 범위를 만들지 않는다.

    **`scale`을 주면 표준화 범위로 만든다**(권장: `scale="sigma_pre"`). 범위를 value가 아니라
    `value / scale` 분포에서 만들고, 검증 이벤트마다 그 이벤트의 scale을 다시 곱해 원래 단위로
    돌린다. 왜 필요한가: 검증 기간(2026)의 변동성이 학습 기간의 몇 배라 원단위 범위를 그대로
    쓰면 커버리지가 체제 차이 때문에 떨어진다. 변동성으로 나눠 두면 **"평소 변동성의 몇 배까지
    움직였나"**로 비교하게 되어 체제가 달라도 범위가 따라 넓어진다(ADR-017).
    `scale`이 결측이거나 0 이하인 행은 빠진다 — 빠진 수를 attrs['dropped_scale']에 남긴다.

    반환: (그룹별 요약, 이벤트별 판정표)
      요약 열: n_test, coverage, lo/hi(표준화 단위면 z), n_train, lo_med/hi_med(원단위 중앙 범위)"""
    tr_df, te_df = train.dropna(subset=[value]).copy(), test.dropna(subset=[value]).copy()
    col, dropped = value, 0
    if scale:
        n0 = len(tr_df) + len(te_df)
        for d in (tr_df, te_df):
            d[scale] = pd.to_numeric(d[scale], errors="coerce")
        tr_df = tr_df[tr_df[scale] > 0]
        te_df = te_df[te_df[scale] > 0]
        dropped = n0 - len(tr_df) - len(te_df)
        col = f"_z_{value}"
        tr_df[col] = tr_df[value] / tr_df[scale]
        te_df[col] = te_df[value] / te_df[scale]
    tr = tr_df.groupby(by)[col]
    bands = pd.DataFrame({"lo": tr.quantile(q[0]), "hi": tr.quantile(q[1]), "n_train": tr.size()})
    bands = bands[bands["n_train"] >= min_train]
    t = te_df.merge(bands, left_on=by, right_index=True, how="inner")
    t["covered"] = (t[col] >= t["lo"]) & (t[col] <= t["hi"])
    if scale:   # 이벤트별 원단위 범위 — 에이전트·발표에서 "이 공시의 예상 범위"로 쓴다
        t["lo_raw"], t["hi_raw"] = t["lo"] * t[scale], t["hi"] * t[scale]
    summary = t.groupby(by).agg(n_test=("covered", "size"), coverage=("covered", "mean")).join(bands)
    if scale and len(t):
        med = t.groupby(by)[["lo_raw", "hi_raw"]].median()
        summary = summary.join(med.rename(columns={"lo_raw": "lo_med", "hi_raw": "hi_med"}))
    summary.loc["전체"] = [len(t), t["covered"].mean() if len(t) else np.nan,
                          np.nan, np.nan, bands["n_train"].sum()] + ([np.nan, np.nan] if scale and len(t) else [])
    summary.attrs.update(nominal=q[1] - q[0], scale=scale, dropped_scale=dropped, value=value)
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


# ----------------------------------------------------------------------------
# 6. 모형 진단 — 가짜 사건일(플라시보) 검정                         결정 1 / ADR-015
# ----------------------------------------------------------------------------
def placebo_events(events: pd.DataFrame, n_days: int, exclude: int = 20,
                   n_per: int = 1, seed: int = 20261113) -> pd.DataFrame:
    """공시가 **없는** 날을 무작위로 뽑아 가짜 이벤트 테이블을 만든다.

    왜: 모형이 편향됐는지 보는 가장 직접적인 진단이다. 공시가 없는 날에는 비정상수익률의
    기대값이 0이어야 하므로, 가짜 사건일로 계산한 CAR(0,+1) 평균이 0에서 유의하게 벗어나면
    **그 모형이 공시와 무관한 무언가를 재고 있다는 뜻**이다. 모형 선택이 "결과를 보고 고른 것"
    이라는 지적에 객관적 진단으로 답하기 위해 쓴다(ADR-015).

    같은 종목의 실제 공시일에서 `exclude` 거래일 이상 떨어진 날만 뽑는다(공시 반응이 섞이지
    않게). 추정 기간 250일 + 사건창을 확보하려고 앞쪽 260일과 뒤쪽 61일은 뽑지 않는다.
    `n_per` = 실제 이벤트 1건당 가짜 이벤트 수. seed를 고정해 **재현 가능하게** 한다."""
    rng = np.random.default_rng(seed)
    lo, hi = 260, n_days - 61
    rows = []
    for code, g in events[events["event_pos"] >= 0].groupby("stock_code"):
        real = np.sort(g["event_pos"].to_numpy())
        pool = np.arange(lo, max(hi, lo + 1))
        if len(real):
            near = np.abs(pool[:, None] - real[None, :]).min(axis=1)
            pool = pool[near > exclude]
        need = len(g) * n_per
        if len(pool) == 0:
            continue
        pick = rng.choice(pool, size=min(need, len(pool)), replace=False)
        for i, p in enumerate(np.sort(pick)):
            rows.append((f"PLACEBO_{code}_{i:04d}", str(code), int(p)))
    out = pd.DataFrame(rows, columns=["rcept_no", "stock_code", "event_pos"])
    out.attrs["n_real"] = int((events["event_pos"] >= 0).sum())
    return out


def placebo_test(fake: pd.DataFrame, sret: pd.DataFrame, mret: pd.DataFrame | pd.Series,
                 market_of: dict | None = None, models=("market_adj", "market", "market_beta"),
                 win: tuple[int, int] = (0, 1), est: tuple[int, int] = (-250, -30),
                 min_obs: int = 120) -> pd.DataFrame:
    """가짜 사건일 CAR(win) 평균이 0인지 모형별로 검정한다.

    편향 없는 모형은 `mean 약 0`, `|t| < 2`가 나와야 한다. 어느 모형이 0에서 벗어나는지가
    모형 선택의 **사후 선택이 아닌** 근거가 된다. 반환: 모형별 (N, mean, t, p)."""
    rows = []
    for mdl in models:
        ar = abnormal_returns(fake, sret, mret, market_of=market_of, est=est,
                              win=win, model=mdl, min_obs=min_obs)
        if not len(ar):
            rows.append({"model": mdl, "N": 0, "mean": np.nan, "t": np.nan, "p": np.nan})
            continue
        cars = car_table(ar, windows=(win,))
        x = pd.to_numeric(cars[f"CAR_{win[0]}_{win[1]}"], errors="coerce").to_numpy()
        n, mean, t, p = _cs_test(x)
        rows.append({"model": mdl, "N": n, "mean": mean, "t": t, "p": p})
    out = pd.DataFrame(rows)
    out.attrs["window"] = win
    return out


# ----------------------------------------------------------------------------
# 7. 겹침 처리 — 같은 날 묶기와 달력시간 포트폴리오                 결정 2 / ADR-016
# ----------------------------------------------------------------------------
def merge_same_day_events(events: pd.DataFrame, key: str = "corp_code",
                          cat_col: str = "category") -> pd.DataFrame:
    """**같은 기업 · 같은 이벤트일**의 공시를 한 사건으로 묶는다.

    왜: 잠정실적과 배당이 같은 날 나오면 주가 반응을 둘로 나눌 수 없다. 둘을 독립 관측치로
    세면 같은 하루의 반응을 두 번 쓰는 것이 되어 표본 수가 부풀고 t값이 과대평가된다.
    묶으면 "유형이 여러 개인 한 사건"이 되고, 유형별 분석에서는 복합 사건을 따로 볼 수 있다.

    대표 접수번호는 그 날 가장 작은 `rcept_no`(먼저 접수된 것)로 한다. 추가 열:
      event_id   묶음 식별자 (`<key>_<YYYYMMDD>`)
      n_merged   그 날 묶인 공시 수 (1이면 단독 사건)
      categories 묶인 유형을 `|`로 이어 붙인 문자열 (n_merged>1이면 복합 사건)
    근거: ADR-016."""
    ev = events[events["event_pos"] >= 0].copy()
    d = pd.to_datetime(ev["event_date"]).dt.strftime("%Y%m%d")
    ev["event_id"] = ev[key].astype(str) + "_" + d
    agg = {"n_merged": ("rcept_no", "size")}
    if cat_col in ev.columns:
        agg["categories"] = (cat_col, lambda s: "|".join(sorted(set(s.astype(str)))))
    info = ev.groupby("event_id").agg(**agg)
    rep = ev.sort_values("rcept_no").groupby("event_id").first().reset_index()
    out = rep.merge(info, on="event_id", how="left")
    out.attrs["n_before"] = len(ev)
    out.attrs["n_after"] = len(out)
    return out


def _newey_west_t(x: np.ndarray, lags: int = 5) -> tuple[int, float, float, float]:
    """시계열 평균의 Newey-West(HAC) t검정. 자기상관과 불균일분산을 보정한다."""
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    n = len(x)
    if n < 3:
        return n, float("nan"), float("nan"), float("nan")
    mean = float(x.mean())
    e = x - mean
    s = float(e @ e) / n
    for l in range(1, min(lags, n - 1) + 1):
        s += 2 * (1 - l / (lags + 1)) * float(e[l:] @ e[:-l]) / n
    se = math.sqrt(s / n) if s > 0 else float("nan")
    t = mean / se if se == se and se > 0 else float("nan")
    return n, mean, t, _p_two_sided(t, n - 1)


def calendar_time_portfolio(ar: pd.DataFrame, rel: tuple[int, int] = (0, 1),
                            lags: int = 5) -> dict:
    """달력시간 포트폴리오 — 겹침을 피하는 가장 보수적인 검정 (강건성, ADR-016).

    매 거래일마다 그날 사건창 안에 있는 이벤트들의 AR을 **평균 하나로** 묶어 시계열을 만들고,
    그 시계열 평균을 Newey-West t로 검정한다. 같은 날 사건이 몇 건이든 관측치는 하루에 1개라서
    **횡단면 상관 문제가 구조적으로 사라진다.** 대신 사건이 많은 날과 적은 날이 같은 가중을
    받는다(동일가중 — 사건 수 가중은 다시 몰림에 민감해진다).

    반환: n_days(거래일 수), mean_daily_AR, t, p, implied_CAR(= 평균 x 창 길이), series"""
    x = ar[(ar["rel_day"] >= rel[0]) & (ar["rel_day"] <= rel[1])]
    s = x.groupby("date")["ar"].mean().sort_index()
    n, mean, t, p = _newey_west_t(s.to_numpy(), lags=lags)
    L = rel[1] - rel[0] + 1
    return {"window": rel, "n_days": n, "mean_daily_AR": mean, "t": t, "p": p,
            "implied_CAR": mean * L if mean == mean else float("nan"),
            "lags": lags, "series": s}


# ----------------------------------------------------------------------------
# 8. 지속기간 — 가격 경로와 매칭 변동성                            결정 3 / ADR-017
# ----------------------------------------------------------------------------
def car_path_tests(ar: pd.DataFrame, main: tuple[int, int] = (0, 1),
                   paths=((2, 5), (2, 20)), end: int = 20, frac: float = 0.9,
                   cluster: str | None = "event_date") -> dict:
    """**가격 기준 지속기간** — 공시 반응이 주 사건창 뒤에도 이어졌는지 본다.

    변동성 비율은 분모(sigma)가 체제 변화에 오염돼 지속기간을 말할 수 없었다(ADR-015 한계 2).
    가격 경로는 분모가 없어서 그 문제가 없다. 판정 규칙(ADR-017에서 사전 고정):
      · CAR(+2,+5)와 CAR(+2,+20)이 **둘 다 유의하지 않음** -> "1~2일 안에 반영이 끝났다"
      · 유의하고 **부호가 주 사건창과 같음**  -> drift (추세 지속)
      · 유의하고 **부호가 반대**              -> reversal (되돌림)
    `car90_day` = 최종 CAAR(0,end)의 `frac`(기본 90%)에 처음 도달한 뒤 그 수준을 유지한 날.
    **주의**: 분모가 '최종' CAAR이라 사건창 뒤쪽의 잡음이 최종값을 키우면 도달일이 늦게 잡힌다
    (합성 테스트에서 실제 2일 효과가 13일로 나왔다). **상한으로 읽고, 지속 여부 판정은 위
    경로 검정(`verdict`)으로 한다.** car90_day는 "효과가 있었다"가 확인된 뒤 보조로 쓴다.

    검정은 군집 보정(기본 공시일)을 주 결과로 쓴다. 표본은 호출 전에
    `obs_max_rel_day >= end`로 걸러 넣어야 한다 — 이 함수는 부분 관측을 자동으로 빼지 않는다."""
    wide = ar.pivot_table(index="rcept_no", columns="rel_day", values="ar")
    key = (ar.groupby("rcept_no")[cluster].first().reindex(wide.index).astype(str).to_numpy()
           if cluster and cluster in ar.columns else None)

    def win_test(a: int, b: int) -> dict:
        cols = [c for c in wide.columns if a <= c <= b]
        if not cols:
            return {"n": 0, "mean": np.nan, "t": np.nan, "p": np.nan}
        x = wide[cols].sum(axis=1, min_count=1).to_numpy()
        n, mean, t, p = _cs_test(x)
        r = {"n": n, "mean": mean, "t": t, "p": p}
        if key is not None:
            _, _, tc, pc, G = _cluster_test(x, key)
            r.update(t_cl=tc, p_cl=pc, G=G)
        return r

    res = {f"CAR_{main[0]}_{main[1]}": win_test(*main)}
    for a, b in paths:
        res[f"CAR_{a}_{b}"] = win_test(a, b)

    # 판정 — 유의성은 군집 보정 p를 쓴다 (없으면 독립 가정 p)
    def sig(d: dict) -> bool:
        p = d.get("p_cl", d.get("p"))
        return bool(p == p and p < 0.05)

    m = res[f"CAR_{main[0]}_{main[1]}"]
    verdicts = {}
    for a, b in paths:
        d = res[f"CAR_{a}_{b}"]
        if not sig(d):
            verdicts[f"{a}_{b}"] = "추가 움직임 없음"
        elif (d["mean"] > 0) == (m["mean"] > 0):
            verdicts[f"{a}_{b}"] = "drift(추세 지속)"
        else:
            verdicts[f"{a}_{b}"] = "reversal(되돌림)"
    res["verdict"] = verdicts
    res["settled_in_main_window"] = all(v == "추가 움직임 없음" for v in verdicts.values())

    # CAAR 경로에서 frac 도달일
    days = [c for c in sorted(wide.columns) if 0 <= c <= end]
    caar = wide[days].mean().cumsum() if days else pd.Series(dtype=float)
    res[f"car{int(frac * 100)}_day"] = None
    if len(caar) and abs(caar.iloc[-1]) > 1e-12:
        ratio = caar / caar.iloc[-1]          # 부호가 음수면 비율도 같은 방향으로 커진다
        reached = ratio >= frac
        for i, d in enumerate(caar.index):
            if reached.iloc[i:].all():
                res[f"car{int(frac * 100)}_day"] = int(d)
                break
        res["caar_final"] = float(caar.iloc[-1])
        res["caar_target"] = float(frac * caar.iloc[-1])
    res["caar_path"] = caar
    res["main_window"] = main
    res["end"] = end
    return res


def abnormal_panel(sret: pd.DataFrame, mret: pd.DataFrame | pd.Series,
                   market_of: dict | None = None) -> pd.DataFrame:
    """**모든 종목 x 모든 날**의 시장조정 비정상수익률(AR = R - Rm) 표.
    `variance_ratio_matched`의 대조군(공시가 없는 종목)을 만드는 데 쓴다."""
    if isinstance(mret, pd.Series):
        mret = mret.to_frame("MKT")
    mret = mret.reindex(sret.index)
    first = mret.columns[0]
    cols = {}
    for code in sret.columns:
        mcol = (market_of or {}).get(str(code), first)
        cols[code] = sret[code] - mret[mcol]
    return pd.DataFrame(cols, index=sret.index)


def control_denominator(ar: pd.DataFrame, apanel: pd.DataFrame, exclude: int = 2) -> pd.Series:
    """날짜별 **대조군 평균 AR²** — `variance_ratio_matched`의 분모.

    대조군 = 그 날짜에 ±`exclude` 거래일 안의 공시가 없는 종목. 유형별로 여러 번 돌릴 때
    **전체 이벤트로 한 번만 계산해서 넘겨 쓴다**(대조군 정의는 유형과 무관해야 하고,
    날짜 루프가 비싸다). 유형별로 따로 계산하면 다른 유형의 공시일이 대조군에 섞인다."""
    a = ar.assign(date=pd.to_datetime(ar["date"]))
    near = a[(a["rel_day"] >= -exclude) & (a["rel_day"] <= exclude)]
    bad = set(zip(near["date"], near["stock_code"].astype(str)))
    sq = apanel ** 2
    out = {}
    for dt in pd.unique(a["date"]):
        if dt not in sq.index:
            continue
        keep = [c for c in sq.columns if (dt, str(c)) not in bad]
        v = sq.loc[dt, keep].dropna()
        out[dt] = float(v.mean()) if len(v) else np.nan
    s = pd.Series(out, name="control_ar2").sort_index()
    s.attrs["exclude"] = exclude
    return s


def variance_ratio_matched(ar: pd.DataFrame, apanel: pd.DataFrame | None = None, start: int = 0,
                           end: int = 60, tol: float = 0.10, run: int = 5, exclude: int = 2,
                           denom: pd.Series | None = None) -> dict:
    """**매칭 변동성 비율** — 같은 날 공시가 없는 종목을 분모로 쓴다 (결정 3-B / ADR-017).

    기존 `variance_ratio`의 분모는 추정 기간([-250,-30])의 sigma였다. 2026년 변동성이 학습
    기간의 3.35배라(ADR-014) sigma가 구조적으로 작게 잡혀서 **60일이 지나도 비율이 1.8배로
    남았다** — 공시 효과가 아니라 시장 체제 변화를 재고 있었다. 분모를 **같은 날짜의 비공시
    종목**으로 바꾸면 그날의 시장 전체 변동성이 분자와 분모에서 함께 상쇄된다.

      ratio(d) = mean_i[ AR_i,d^2 ]  /  mean_i[ 같은 날짜 대조군 평균 AR^2 ]

    대조군 = 그 날짜에 `+-exclude` 거래일 안의 공시가 없는 종목(기본 +-2거래일 = 주 사건창 범위).
    공시가 8거래일마다 한 건씩 나오는 표본이라 더 넓게 잡으면 대조군이 비어 버린다.

    복귀 판정은 **사전에 고정한 규칙**이다(사후 선택 방지): `1+tol`(기본 1.1배) **이내가 `run`
    (기본 5)거래일 연속**인 첫날 = `normal_day`. 그 뒤로도 계속 유지되는 첫날은
    `normal_day_sustained`로 따로 돌려준다(더 보수적인 읽기)."""
    if denom is None:
        if apanel is None:
            raise ValueError("apanel 또는 denom 중 하나는 있어야 한다")
        denom = control_denominator(ar, apanel, exclude=exclude)
    ctrl = denom
    x = ar[(ar["rel_day"] >= start) & (ar["rel_day"] <= end)].copy()
    x["date"] = pd.to_datetime(x["date"])
    x["denom"] = x["date"].map(ctrl)
    x["num"] = x["ar"] ** 2
    g = x.dropna(subset=["num", "denom"]).groupby("rel_day")
    s = (g["num"].mean() / g["denom"].mean()).rename("variance_ratio")

    normal = normal_sus = None
    for i, d in enumerate(list(s.index)):
        seg = s.iloc[i:i + run]
        if len(seg) == run and (seg <= 1 + tol).all():
            if normal is None:
                normal = int(d)
            if (s.iloc[i:] <= 1 + tol).all():
                normal_sus = int(d)
                break
    return {"by_day": s, "normal_day": normal, "normal_day_sustained": normal_sus,
            "peak_ratio": float(s.max()) if len(s) else float("nan"),
            "peak_day": int(s.idxmax()) if len(s) else None,
            "rule": f"{1 + tol:.1f}배 이내가 {run}거래일 연속", "tol": tol, "run": run,
            "exclude": exclude, "n_control_dates": len(ctrl),
            "n_events": int(x["rcept_no"].nunique())}


def ar_vol_multiple(cars: pd.DataFrame, value: str = "CAR_0_1", date_col: str = "event_date",
                    train_end: str = "2025-12-31", sigma_col: str = "sigma_pre") -> dict:
    """학습/검증 기간의 **AR 변동성 배수**. 커버리지 표와 같은 장에 싣는다(스킬 5절).

    왜 시장 변동성 배수(3.35배, ADR-014)로는 부족한가: 예상 범위는 시장 움직임을 걷어낸
    비정상수익률 분포로 만든다. 그래서 커버리지가 떨어진 이유를 설명하는 숫자는 시장
    변동성이 아니라 **AR 변동성의 배수**다. 시장 배수는 배경 설명으로만 쓴다."""
    d = cars.copy()
    d[date_col] = pd.to_datetime(d[date_col], errors="coerce")
    tr = d[d[date_col] <= pd.Timestamp(train_end)]
    te = d[d[date_col] > pd.Timestamp(train_end)]
    out = {"train_end": train_end, "n_train": int(len(tr)), "n_test": int(len(te))}
    for name, col in (("car_sd", value), ("sigma_pre_mean", sigma_col)):
        if col not in d.columns:
            continue
        a = pd.to_numeric(tr[col], errors="coerce").dropna()
        b = pd.to_numeric(te[col], errors="coerce").dropna()
        f = (lambda s: float(s.std(ddof=1))) if name == "car_sd" else (lambda s: float(s.mean()))
        va, vb = (f(a) if len(a) > 1 else np.nan), (f(b) if len(b) > 1 else np.nan)
        out[f"{name}_train"], out[f"{name}_test"] = va, vb
        out[f"{name}_multiple"] = (vb / va) if va and va == va and va != 0 else np.nan
    return out
