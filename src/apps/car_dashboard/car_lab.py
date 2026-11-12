"""OLS market model, CAR, past-only window comparison. No actual events supplied."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import product
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats

VERSION = "1.0.0"


@dataclass
class OLSFit:
    alpha: float
    beta: float
    nobs: int
    r_squared: float
    residual_std: float
    durbin_watson: float
    coefficients: pd.DataFrame

    def predict(self, market_return):
        return self.alpha + self.beta * market_return


@dataclass
class CARResult:
    summary: dict
    coefficients: pd.DataFrame
    training: pd.DataFrame
    event_table: pd.DataFrame
    fit: OLSFit


@dataclass
class ValidationResult:
    scores: pd.DataFrame
    folds: pd.DataFrame


def _dated_table(path):
    d = pd.read_csv(path, encoding="utf-8-sig")
    if "날짜" not in d or d.empty:
        raise ValueError("날짜 열이 있는 비어 있지 않은 CSV가 필요합니다.")
    date = pd.to_datetime(d.pop("날짜"), errors="raise")
    if date.isna().any() or date.duplicated().any():
        raise ValueError("날짜 결측 또는 중복이 있습니다.")
    if not date.eq(date.dt.normalize()).all():
        raise ValueError("시각이 아닌 일별 날짜가 필요합니다.")
    d.index = pd.DatetimeIndex(date, name="date")
    return d.sort_index()


def prepare_returns(price_path, index_path, stock="삼성전자", market="코스피지수"):
    """Read the supplied wide stock-price CSV and separate index CSV."""
    prices, indices = _dated_table(price_path), _dated_table(index_path)
    if stock not in prices or market not in indices:
        raise ValueError(f"종목/지수 열을 확인하세요: stock={stock}, market={market}")
    if not prices.index.difference(indices.index).empty:
        raise ValueError("지수에 없는 주가 날짜가 있습니다. 달력·수집 범위를 먼저 확인하세요.")
    d = pd.DataFrame(index=indices.index)
    d["stock_price"] = pd.to_numeric(prices[stock], errors="raise").reindex(d.index)
    d["market_level"] = pd.to_numeric(indices[market], errors="raise")
    for col in ["stock_price", "market_level"]:
        if np.isinf(d[col]).any() or d[col].le(0).any():
            raise ValueError(f"{col}: 0·음수·무한대 가격은 사용할 수 없습니다.")
    # Never fill prices or remove a missing market session before returns.
    d["stock_return"] = d["stock_price"] / d["stock_price"].shift(1) - 1
    d["market_return"] = d["market_level"] / d["market_level"].shift(1) - 1
    d.attrs.update(stock=stock, market=market, price_basis="unverified",
                   calendar_source="dates_observed_in_index_csv")
    return d


def fit_ols(stock_return, market_return):
    """OLS with an explicit intercept. HC3 covariance uses the sandwich formula."""
    y, x = np.asarray(stock_return, float), np.asarray(market_return, float)
    if y.ndim != 1 or x.ndim != 1 or len(x) != len(y) or len(y) < 3:
        raise ValueError("길이가 같은 1차원 수익률 3개 이상이 필요합니다.")
    if not (np.isfinite(x).all() and np.isfinite(y).all()):
        raise ValueError("회귀 구간에 결측/무한대 수익률이 있습니다.")
    X = np.column_stack([np.ones(len(x)), x])
    coef, _, rank, _ = np.linalg.lstsq(X, y, rcond=None)
    if rank != 2:
        raise ValueError("시장 수익률 변동이 없어 beta를 추정할 수 없습니다.")
    inv = np.linalg.inv(X.T @ X)
    error = y-X@coef
    ssr = float(error@error)
    sigma2 = ssr/(len(x)-2)
    ols_se = np.sqrt(np.maximum(np.diag(sigma2*inv), 0))
    leverage = np.einsum("ij,jk,ik->i", X, inv, X)
    if np.any(1-leverage <= 1e-10):
        raise ValueError("과도한 레버리지 때문에 HC3 표준오차를 안정적으로 구할 수 없습니다.")
    adjusted_sq_error = (error/(1-leverage))**2
    hc3_cov = inv @ (X.T @ (X*adjusted_sq_error[:, None])) @ inv
    hc3_se = np.sqrt(np.maximum(np.diag(hc3_cov), 0))
    classic_q = stats.t.ppf(.975, df=len(x)-2)
    robust_q = stats.norm.ppf(.975)
    table = pd.DataFrame({
        "estimate": coef, "se_ols": ols_se,
        "ci95_ols_low": coef-classic_q*ols_se,
        "ci95_ols_high": coef+classic_q*ols_se,
        "se_hc3": hc3_se,
        "ci95_hc3_low": coef-robust_q*hc3_se,
        "ci95_hc3_high": coef+robust_q*hc3_se,
    }, index=pd.Index(["alpha", "beta"], name="parameter"))
    tss = float(((y-y.mean())**2).sum())
    r2 = 1-ssr/tss if tss > 1e-25 else np.nan
    dw = float(np.diff(error)@np.diff(error)/ssr) if ssr > 1e-25 else np.nan
    return OLSFit(float(coef[0]), float(coef[1]), len(x), r2,
                  float(np.sqrt(sigma2)), dw, table)


def _validate_data(d):
    if not isinstance(d.index, pd.DatetimeIndex) or d.empty:
        raise ValueError("비어 있지 않은 DatetimeIndex 데이터가 필요합니다.")
    if d.index.has_duplicates or not d.index.is_monotonic_increasing:
        raise ValueError("날짜는 중복 없이 오름차순이어야 합니다.")
    if not {"stock_return", "market_return"}.issubset(d.columns):
        raise ValueError("stock_return과 market_return 열이 필요합니다.")


def _window(value):
    if len(value) != 2 or any(isinstance(x, bool) or not isinstance(x, (int, np.integer)) for x in value):
        raise ValueError("구간은 정수 두 개의 튜플이어야 합니다.")
    a, b = map(int, value)
    if a > b:
        raise ValueError("구간 시작은 끝보다 클 수 없습니다.")
    return a, b


def _reference_pos(d, reference_date, date_policy="next"):
    _validate_data(d)
    date = pd.Timestamp(reference_date)
    if pd.isna(date) or date.tzinfo is not None or date != date.normalize():
        raise ValueError("기준일은 시간대·시각 없는 날짜로 입력하세요.")
    if date_policy not in ["next", "strict"]:
        raise ValueError("date_policy는 next 또는 strict입니다.")
    if date < d.index[0] or date > d.index[-1]:
        raise ValueError("기준일이 데이터 범위 밖입니다.")
    pos = int(d.index.searchsorted(date))
    if date_policy == "strict" and d.index[pos] != date:
        raise ValueError("기준일이 관측 거래일이 아닙니다.")
    return pos


def _slice(d, lo, hi):
    if lo < 0 or hi >= len(d):
        raise ValueError("요청한 과거/이후 거래일 구간이 데이터 범위를 벗어납니다.")
    result = d.iloc[lo:hi+1].copy()
    if not np.isfinite(result[["stock_return", "market_return"]].to_numpy(float)).all():
        raise ValueError("요청 구간에 결측/무한대 수익률이 있습니다. 일부 행만 사용하지 않습니다.")
    return result


def analyze_car(data, reference_date, estimation_window=(-150,-21),
                event_window=(-1,1), date_policy="next", reference_kind="practice"):
    """The reference date is a chosen reaction session, not an automatic filing-time parser."""
    pos = _reference_pos(data, reference_date, date_policy)
    es, ee = _window(estimation_window)
    a, b = _window(event_window)
    if ee >= 0 or ee >= a or ee-es+1 < 3:
        raise ValueError("추정 구간은 기준일 이전이며 반응 구간보다 먼저 끝나야 합니다.")
    train = _slice(data, pos+es, pos+ee)
    fit = fit_ols(train.stock_return, train.market_return)
    train["expected_return"] = fit.predict(train.market_return)
    train["residual"] = train.stock_return-train.expected_return
    event = _slice(data, pos+a, pos+b)
    event.insert(0, "event_day", np.arange(a,b+1))
    event["expected_return"] = fit.predict(event.market_return)
    event["AR"] = event.stock_return-event.expected_return
    event["CAR"] = event.AR.cumsum()
    summary = {
        "stock": data.attrs.get("stock", "not_provided"),
        "market": data.attrs.get("market", "not_provided"),
        "requested_reference_date": str(pd.Timestamp(reference_date).date()),
        "reference_date": str(data.index[pos].date()),
        "reference_kind": reference_kind,
        "estimation_start": es, "estimation_end": ee,
        "event_start": a, "event_end": b,
        "training_first_date": str(train.index[0].date()),
        "training_last_date": str(train.index[-1].date()),
        "n_train": fit.nobs, "alpha": fit.alpha, "beta": fit.beta,
        "r_squared": fit.r_squared, "residual_std": fit.residual_std,
        "durbin_watson": fit.durbin_watson, "CAR": float(event.AR.sum()),
        "price_basis": data.attrs.get("price_basis", "unverified"),
        "note": "기준일·모형에 따른 관찰값. 계수 신뢰구간은 CAR 신뢰구간이 아님.",
    }
    return CARResult(summary, fit.coefficients.copy(), train, event, fit)


def make_candidate_windows(lengths=(60,120,130,180,240), gaps=(20,)):
    """gap=20 -> end=-21; length=130 -> start=-150."""
    result = []
    for length, gap in product(lengths, gaps):
        if isinstance(length,bool) or isinstance(gap,bool) or not isinstance(length,(int,np.integer)) or not isinstance(gap,(int,np.integer)) or length < 3 or gap < 0:
            raise ValueError("length는 3 이상, gap은 0 이상의 정수입니다.")
        result.append((-int(length)-int(gap), -int(gap)-1))
    return list(dict.fromkeys(result))


def compare_estimation_windows(data, reference_date, candidates=None,
                               n_folds=4, validation_size=20, validation_end=-31,
                               event_window=(-1,1), date_policy="next"):
    """Same past holdout dates for every candidate; no actual event-window outcomes."""
    pos = _reference_pos(data, reference_date, date_policy)
    candidates = make_candidate_windows() if candidates is None else candidates
    if n_folds < 2 or validation_size < 1 or not isinstance(validation_end,int):
        raise ValueError("검증은 2개 이상 구간, 1일 이상 길이를 사용하세요.")
    event_a, _ = _window(event_window)
    if validation_end >= min(0,event_a):
        raise ValueError("기간 선택의 검증 끝은 기준일과 반응 구간보다 모두 앞서야 합니다.")
    specs = []
    for j in range(n_folds):
        end = pos+validation_end-(n_folds-1-j)*validation_size
        start = end-validation_size+1
        _slice(data,start,end)  # Validate common target dates before comparisons.
        specs.append((start,end))
    scores, details = [], []
    items = [("market_model", *_window(w)) for w in candidates]
    items.append(("market_adjusted",None,None))
    for model, es, ee in items:
        if model == "market_model" and (ee >= 0 or ee >= event_a or ee-es+1 < 3):
            raise ValueError("후보 추정 구간이 반응 구간과 겹치거나 잘못 지정됐습니다.")
        all_errors, betas, r2s = [], [], []
        reason = ""
        for fold_no,(start,end) in enumerate(specs,1):
            valid = _slice(data,start,end)
            try:
                if model == "market_model":
                    train = _slice(data,start+es,start+ee)
                    fit = fit_ols(train.stock_return,train.market_return)
                    pred = fit.predict(valid.market_return)
                    alpha,beta,r2 = fit.alpha,fit.beta,fit.r_squared
                    train_start,train_end = train.index[0],train.index[-1]
                else:
                    pred = valid.market_return
                    alpha,beta,r2 = 0.,1.,np.nan
                    train_start,train_end = pd.NaT,pd.NaT
                errors = (valid.stock_return-pred).to_numpy()
                all_errors.extend(errors.tolist());betas.append(beta);r2s.append(r2)
                details.append({"model":model,"est_start":es,"est_end":ee,"fold":fold_no,
                                "train_first_date":train_start,"train_last_date":train_end,
                                "validation_first_date":valid.index[0],"validation_last_date":valid.index[-1],
                                "n_validation":len(valid),"alpha":alpha,"beta":beta,
                                "rmse":float(np.sqrt(np.mean(errors**2))),
                                "mae":float(np.mean(np.abs(errors)))})
            except ValueError as exc:
                reason = str(exc)
                break
        complete = len(betas)==n_folds
        errors = np.asarray(all_errors)
        scores.append({"model":model,"est_start":es,"est_end":ee,
                       "length":ee-es+1 if es is not None else np.nan,
                       "gap":-ee-1 if ee is not None else np.nan,
                       "status":"ok" if complete else "unavailable",
                       "n_complete_folds":len(betas),
                       "n_validation":len(errors) if complete else 0,
                       "cv_rmse":float(np.sqrt(np.mean(errors**2))) if complete else np.nan,
                       "cv_mae":float(np.mean(np.abs(errors))) if complete else np.nan,
                       "beta_mean":float(np.mean(betas)) if complete else np.nan,
                       "beta_sd_across_folds":float(np.std(betas,ddof=1)) if complete else np.nan,
                       "mean_train_r2":float(np.mean(r2s)) if complete and model=="market_model" else np.nan,
                       "reason":reason})
    return ValidationResult(pd.DataFrame(scores),pd.DataFrame(details))


def choose_window(validation):
    """An exploratory candidate by past RMSE; not proof of optimal future behavior."""
    ok=validation.scores.query("model == 'market_model' and status == 'ok'")
    if ok.empty:
        raise ValueError("공통 검증 구간을 모두 완료한 후보가 없습니다.")
    best=ok.sort_values(["cv_rmse","length"],kind="stable").iloc[0]
    return int(best.est_start),int(best.est_end)


def sensitivity_analysis(data, reference_date, candidates=None,
                         event_windows=((-1,1),(0,1),(0,5)), **kwargs):
    candidates = make_candidate_windows() if candidates is None else candidates
    rows=[]
    for est,event in product(candidates,event_windows):
        try:
            result=analyze_car(data,reference_date,est,event,**kwargs)
            rows.append({**result.summary,"status":"ok","reason":""})
        except ValueError as exc:
            rows.append({"estimation_start":est[0],"estimation_end":est[1],
                         "event_start":event[0],"event_end":event[1],
                         "CAR":np.nan,"status":"unavailable","reason":str(exc)})
    return pd.DataFrame(rows)


def rolling_coefficients(data, reference_date, window=60, end=-21):
    pos=_reference_pos(data,reference_date)
    if window < 3 or end >= 0 or pos+end < 0:
        raise ValueError("롤링 기간은 3 이상, 관찰 끝은 기준일 이전이어야 합니다.")
    d=data.iloc[:pos+end+1]
    y,x=d.stock_return,d.market_return
    variance=x.rolling(window,min_periods=window).var(ddof=1)
    beta=y.rolling(window,min_periods=window).cov(x)/variance.where(variance>1e-20)
    alpha=y.rolling(window,min_periods=window).mean()-beta*x.rolling(window,min_periods=window).mean()
    return pd.DataFrame({"alpha":alpha,"beta":beta}).dropna()


def plot_analysis(result):
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    train,event=result.training,result.event_table
    fig,ax=plt.subplots(2,2,figsize=(11,7.5),constrained_layout=True)
    x=train.market_return.to_numpy()*100
    ax[0,0].scatter(x,train.stock_return*100,s=14,alpha=.55,color="#087E83")
    grid=np.linspace(x.min(),x.max(),100)
    ax[0,0].plot(grid,result.fit.predict(grid/100)*100,color="#D77735")
    ax[0,0].set(title="Training: market model",xlabel="Market return (%)",ylabel="Stock return (%)")
    ax[0,1].plot(train.index,train.residual*100,lw=.9,color="#12354A")
    ax[0,1].axhline(0,color="gray",lw=.7)
    ax[0,1].set(title="Training residuals",ylabel="Residual (%)")
    locator=mdates.AutoDateLocator(minticks=3,maxticks=5)
    ax[0,1].xaxis.set_major_locator(locator)
    ax[0,1].xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))
    ax[1,0].bar(event.event_day,event.AR*100,color="#087E83")
    ax[1,0].axhline(0,color="gray",lw=.7)
    ax[1,0].set(title="Abnormal return by event day",xlabel="Trading day relative to reference",ylabel="AR (%)")
    ax[1,1].plot(event.event_day,event.CAR*100,marker="o",color="#087E83")
    ax[1,1].axhline(0,color="gray",lw=.7)
    ax[1,1].set(title="Cumulative abnormal return",xlabel="Trading day relative to reference",ylabel="CAR (%)")
    if len(event)<=15:
        ax[1,0].set_xticks(event.event_day)
        ax[1,1].set_xticks(event.event_day)
    fig.suptitle(f"{result.summary['reference_kind'].upper()} | reference {result.summary['reference_date']}")
    for a in ax.flat:a.grid(alpha=.2)
    return fig


def plot_rolling(rolling):
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    fig,ax=plt.subplots(figsize=(10,3.5),constrained_layout=True)
    ax.plot(rolling.index,rolling.beta,color="#087E83")
    ax.axhline(1,color="gray",ls="--",lw=.7)
    ax.set(title="Rolling beta using pre-reference observations only",ylabel="Beta")
    locator=mdates.AutoDateLocator(minticks=4,maxticks=7)
    ax.xaxis.set_major_locator(locator)
    ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))
    ax.grid(alpha=.2)
    return fig
