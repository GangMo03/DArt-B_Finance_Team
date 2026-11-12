"""합성 데이터로 event_study.py가 알려진 효과를 제대로 잡는지 확인하는 테스트. 실행: python test_event_study.py"""
import sys, numpy as np, pandas as pd
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from event_study import *
rng = np.random.default_rng(7)
dates = pd.bdate_range("2022-07-01", "2026-10-30")
T = len(dates)
mkt = rng.normal(0.0003, 0.01, T)
codes = [f"{i:06d}" for i in range(40)]
betas = rng.uniform(0.6, 1.4, len(codes))
R = {c: 0.0001 + b*mkt + rng.normal(0, 0.015, T) for c, b in zip(codes, betas)}
# 이벤트 80건: 2023~2026 사이, 공시일(=0일)부터 0,1,2일차에 +2%씩 주입 (총 +6%)
ev = []
for k in range(80):
    c = codes[k % 40]
    pos = int(rng.integers(300, T - 80))
    rcept = dates[pos]              # 공시일이 거래일 → lag=0(기본값)이면 pos가 그대로 이벤트일
    for j in range(3):
        R[c][pos + j] += 0.02
    ev.append(dict(rcept_no=f"R{k:04d}", stock_code=c, rcept_dt=rcept.strftime("%Y%m%d"), category="A" if k % 2 else "B"))
# 가격 만들기
prices = pd.concat([pd.DataFrame({"date": dates, "stock_code": c, "close": 10000*np.cumprod(1+R[c])}) for c in codes])
market = pd.DataFrame({"date": dates, "index_code": "KOSPI", "close": 2500*np.cumprod(1+mkt)})
ev = pd.DataFrame(ev)

sret = stock_returns(prices); mret = stock_returns(market, key="index_code")
e = assign_event_dates(ev, sret.index)
assert (e["event_date"] >= pd.to_datetime(e["rcept_dt"])).all()
# 기본값(lag=0): 공시일이 거래일이면 그날이 0일
w0 = assign_event_dates(pd.DataFrame([dict(rcept_no="W", stock_code="000000", rcept_dt="20250314")]), sret.index)  # 금요일
assert w0["event_date"].iloc[0] == pd.Timestamp("2025-03-14"), w0
# 주말 공시 → 다음 거래일 (월요일)
w = assign_event_dates(pd.DataFrame([dict(rcept_no="W", stock_code="000000", rcept_dt="20250315")]), sret.index)  # 토요일
assert w["event_date"].iloc[0] == pd.Timestamp("2025-03-17"), w
# 민감도(lag=1): 거래일 공시도 다음 거래일로 민다
w1 = assign_event_dates(pd.DataFrame([dict(rcept_no="W", stock_code="000000", rcept_dt="20250314")]), sret.index, lag=1)
assert w1["event_date"].iloc[0] == pd.Timestamp("2025-03-17"), w1

ar = abnormal_returns(e, sret, mret, market_of={c: "KOSPI" for c in codes})
assert ar["rcept_no"].nunique() == 80, ar.attrs["dropped"]
b = ar.groupby("rcept_no")["beta"].first().to_numpy()
true_b = np.array([betas[int(c)] for c in e["stock_code"]])
assert np.abs(b - true_b).mean() < 0.12, np.abs(b-true_b).mean()

cars = car_table(ar)
print("CAR means:", cars.drop(columns=["rcept_no", "obs_max_rel_day"]).mean().round(4).to_dict())
assert (cars["obs_max_rel_day"] == 60).all()       # 사후 60거래일이 모두 데이터 안에 있는 표본
# 기본 창이 ADR-004 설정과 같은지 (결과를 보고 창을 바꾸지 않기 위해 테스트로 고정)
assert set(cars.columns) == {"rcept_no", "obs_max_rel_day",
                             "CAR_-5_-1", "CAR_-1_1", "CAR_0_1", "CAR_0_5", "CAR_0_20"}, cars.columns
assert abs(cars["CAR_-5_-1"].mean()) < 0.01        # 효과를 안 넣은 사전 구간은 0 근처
assert abs(cars["CAR_-1_1"].mean() - 0.04) < 0.012  # −1일엔 효과 없음 → CAR(0,1)과 비슷해야 한다
assert abs(cars["CAR_0_1"].mean() - 0.04) < 0.01 and abs(cars["CAR_0_5"].mean() - 0.06) < 0.012
st = aar_caar(ar, 0, 60)
assert st.loc[st.rel_day == 2, "p_AAR"].iloc[0] < 0.001 and abs(st.loc[st.rel_day == 2, "CAAR"].iloc[0] - 0.06) < 0.01
print("pre-event:", {k: (round(v,4) if isinstance(v,float) else v) for k,v in st.attrs["pre_event_CAR"].items()})
sd = settle_day(ar, end=60)
print("settle:", sd)
assert sd["effect_detected"] and sd["settle_day"] == 2, sd
bh = bhar_table(ar); assert abs(bh["BHAR_0_20"].mean() - 0.06) < 0.03
vr = variance_ratio(ar, 0, 60)
print("var ratio day0..3:", vr["by_day"].iloc[:4].round(2).to_list(), "normal_day:", vr["normal_day"])
assert vr["by_day"].iloc[0] > 2 and vr["normal_day"] is not None and vr["normal_day"] <= 5

# 효과 없는 경우: 같은 데이터에 효과 없는 무작위 날짜 이벤트
ev2 = pd.DataFrame([dict(rcept_no=f"N{k}", stock_code=codes[k%40], rcept_dt=dates[int(rng.integers(300,T-80))].strftime("%Y%m%d"), category="C") for k in range(80)])
ar2 = abnormal_returns(assign_event_dates(ev2, sret.index), sret, mret)
sd2 = settle_day(ar2, end=60); print("null settle:", sd2)
assert sd2["p_CAR_total"] > 0.01

# 겹침
e3 = assign_event_dates(pd.DataFrame([dict(rcept_no="a", stock_code="000001", rcept_dt="20250102"),
                                      dict(rcept_no="b", stock_code="000001", rcept_dt="20250110"),
                                      dict(rcept_no="c", stock_code="000001", rcept_dt="20250601"),
                                      dict(rcept_no="d", stock_code="000002", rcept_dt="20250103")]), sret.index)
assert overlap_flags(e3).tolist() == [True, True, False, False]

# 추정 기간 부족 → 제외
e4 = assign_event_dates(pd.DataFrame([dict(rcept_no="early", stock_code="000001", rcept_dt="20220801")]), sret.index)
ar4 = abnormal_returns(e4, sret, mret)
assert ar4.empty and ar4.attrs["dropped"][0][0] == "early"

# 커버리지: 같은 분포에서 나온 train/test면 명목 80% 근처
cars = cars.merge(ev[["rcept_no","category"]], on="rcept_no")
big = pd.DataFrame({"category": ["A"]*2000, "CAR": rng.normal(0.02, 0.05, 2000)})
summ, detail = coverage(big.iloc[:1500], big.iloc[1500:], "CAR")
print(summ)
assert 0.74 < summ.loc["A","coverage"] < 0.86
summ2, _ = coverage(cars, cars, "CAR_0_5", min_train=20)
assert set(summ2.index) >= {"A","B","전체"}
print("ALL EVENT STUDY TESTS PASSED")

# 천천히 쌓이는 효과(drift): 0~19일 매일 +0.4% → 지속기간이 길게 나와야 함
R2 = {c: 0.0001 + b*mkt + rng.normal(0, 0.015, T) for c, b in zip(codes, betas)}
evd = []
for k in range(150):
    c = codes[k % 40]; pos = int(rng.integers(300, T - 80))
    for j in range(20): R2[c][pos + j] += 0.004
    evd.append(dict(rcept_no=f"D{k}", stock_code=c, rcept_dt=dates[pos].strftime("%Y%m%d")))
p2 = pd.concat([pd.DataFrame({"date": dates, "stock_code": c, "close": 10000*np.cumprod(1+R2[c])}) for c in codes])
ard = abnormal_returns(assign_event_dates(pd.DataFrame(evd), dates), stock_returns(p2), mret)
sdd = settle_day(ard, end=60); print("drift settle:", sdd["settle_day"], "CAR_total", round(sdd["CAR_total"],3))
assert 15 <= sdd["settle_day"] <= 26, sdd   # 실제 19일, 잡음 때문에 몇 일 늦게 잡히는 정도는 정상
print("DRIFT TEST PASSED")

# ---------------------------------------------------------------------------
# 추정 기간이 데이터 시작에 걸린 이벤트: 통째로 버리지 않고 줄여서 추정 (표본 초기 공시 보존)
# ---------------------------------------------------------------------------
e5 = assign_event_dates(pd.DataFrame([dict(rcept_no="trunc", stock_code="000001",
                                           rcept_dt=dates[179].strftime("%Y%m%d"))]), sret.index)
ar5 = abnormal_returns(e5, sret, mret)
assert not ar5.empty, ar5.attrs["dropped"]                  # 전에는 통째로 탈락했던 구간
assert bool(ar5["est_truncated"].all())
assert 120 <= ar5["n_est"].iloc[0] <= 160, ar5["n_est"].iloc[0]
assert not bool(ar.iloc[:1]["est_truncated"].any())         # 기간이 충분한 이벤트는 줄이지 않는다
# 줄여도 min_obs를 못 채우면 그대로 제외 (사유에 원인 표시)
e6 = assign_event_dates(pd.DataFrame([dict(rcept_no="tooearly", stock_code="000001",
                                           rcept_dt=dates[99].strftime("%Y%m%d"))]), sret.index)
ar6 = abnormal_returns(e6, sret, mret)
assert ar6.empty and "데이터 시작에 걸림" in ar6.attrs["dropped"][0][1], ar6.attrs["dropped"]
print("TRUNCATED ESTIMATION TEST PASSED")

# ---------------------------------------------------------------------------
# 사후 관측이 덜 끝난 최근 공시: 짧은 창만 계산하고 긴 창은 NaN (조용한 과소평가 방지)
# 예) 2026년 반기보고서는 공시가 8월이라 60거래일 뒤가 아직 없다
# ---------------------------------------------------------------------------
recent = assign_event_dates(pd.DataFrame([dict(rcept_no="recent", stock_code="000001",
                                               rcept_dt=dates[T - 56].strftime("%Y%m%d"))]), sret.index)
ar_r = abnormal_returns(recent, sret, mret)
obs_max = int(ar_r["rel_day"].max())
assert 20 <= obs_max < 60, obs_max
cr = car_table(ar_r, windows=((0, 20), (0, 60)))      # 60일 창을 명시해 절단 동작을 본다
br = bhar_table(ar_r)
assert car_table(ar_r)["obs_max_rel_day"].iloc[0] == obs_max
assert pd.notna(cr["CAR_0_20"].iloc[0]) and pd.isna(cr["CAR_0_60"].iloc[0]), cr.to_dict("records")
assert pd.notna(br["BHAR_0_20"].iloc[0]) and pd.isna(br["BHAR_0_60"].iloc[0]), br.to_dict("records")
print(f"RECENT EVENT WINDOW TEST PASSED (관측 {obs_max}일 → 0~20 계산, 0~60 NaN)")

# ---------------------------------------------------------------------------
# 조건별 회귀: 계수 복원 + 기업 단위 군집 표준오차
# ---------------------------------------------------------------------------
n_firm, per = 30, 20
firm_level = rng.normal(0, 1.0, n_firm)          # 기업 규모(공시 규모와 상관) — 군집 내 상관의 원천
firm_eff = rng.normal(0, 0.03, n_firm)           # 기업 고유 잔차 → 무시하면 표준오차가 작게 나온다
reg = []
for f in range(n_firm):
    for k in range(per):
        size = firm_level[f] + rng.normal(0, 0.3)
        risk = rng.normal(0, 1.0)
        yr = 2023 + (k % 3)
        y = (0.01 + 0.5 * size - 0.3 * risk + firm_eff[f]
             + {2023: 0.0, 2024: 0.02, 2025: -0.01}[yr] + rng.normal(0, 0.02))
        reg.append(dict(rcept_no=f"G{f}_{k}", corp_code=f"{f:08d}", event_date=f"{yr}-06-15",
                        CAR_0_5=y, size=size, risk=risk))
reg = pd.DataFrame(reg)

r = cross_section_regression(reg, "CAR_0_5", ["size", "risk"])     # fe=("year",) 는 event_date에서 파생
print("regression:", r.loc[["size", "risk"], ["coef", "se", "t", "p"]].round(4).to_dict("index"))
print("  attrs:", {k: r.attrs[k] for k in ("N", "K", "n_clusters", "dof", "cov_type")},
      "r2", round(r.attrs["r2"], 3), "joint p", f"{r.attrs['joint_x']['p']:.2e}")
assert r.attrs["N"] == n_firm * per and r.attrs["n_clusters"] == {"corp_code": n_firm}
assert r.attrs["dof"] == n_firm - 1, r.attrs["dof"]      # 유효 표본은 관측치 600이 아니라 기업 30
assert abs(r.loc["size", "coef"] - 0.5) < 0.08, r.loc["size", "coef"]
assert abs(r.loc["risk", "coef"] + 0.3) < 0.08, r.loc["risk", "coef"]
assert r.loc["risk", "p"] < 0.01                               # 진짜 효과는 군집 보정 후에도 유의
assert (r["term_type"] == "fe").sum() == 2, r                   # 연도 3개 → 더미 2개
assert set(r.index) >= {"const", "size", "risk", "year_2024", "year_2025"}
assert (r.loc["size", "ci_low"] < 0.5 < r.loc["size", "ci_high"])      # 95% 신뢰구간이 참값을 덮는다
assert r.attrs["joint_x"]["p"] < 0.001 and r.attrs["joint_x"]["terms"] == ["size", "risk"]
assert "OLS Regression Results" in str(r.attrs["fit"].summary())        # 발표 부록용 표


def crve_oracle(y, X, groups):
    """군집 표준오차를 numpy로 직접 계산 — statsmodels 결과를 독립적으로 검증하기 위한 대조군.
    V = (X'X)^-1 (Σ_g X_g'u_g u_g'X_g) (X'X)^-1 × G/(G-1) × (N-1)/(N-K)"""
    Xv, yv, g = X.to_numpy(float), np.asarray(y, float), np.asarray(groups)
    N, K = Xv.shape
    XtX_inv = np.linalg.pinv(Xv.T @ Xv)
    beta = XtX_inv @ Xv.T @ yv
    u = yv - Xv @ beta
    meat = np.zeros((K, K))
    for gr in np.unique(g):
        s = Xv[g == gr].T @ u[g == gr]
        meat += np.outer(s, s)
    G = len(np.unique(g))
    V = XtX_inv @ meat @ XtX_inv * (G / (G - 1)) * ((N - 1) / (N - K))
    return beta, np.sqrt(np.diag(V))


X_or = pd.get_dummies(pd.to_datetime(reg["event_date"]).dt.year.astype(str),
                      prefix="year", drop_first=True, dtype=float)
X_or.insert(0, "risk", reg["risk"]); X_or.insert(0, "size", reg["size"]); X_or.insert(0, "const", 1.0)
b_or, se_or = crve_oracle(reg["CAR_0_5"], X_or, reg["corp_code"])
assert abs(b_or[1] - r.loc["size", "coef"]) < 1e-10, (b_or[1], r.loc["size", "coef"])
assert abs(se_or[1] - r.loc["size", "se"]) < 1e-10, (se_or[1], r.loc["size", "se"])
print(f"  numpy 대조군 일치: se(size) {se_or[1]:.6f} vs statsmodels {r.loc['size','se']:.6f}")

r_hc = cross_section_regression(reg, "CAR_0_5", ["size", "risk"], cluster=None)   # cov_type 기본 HC1
# 같은 기업 공시가 여러 건이고 기업 고유 잔차가 있으면 군집 표준오차가 더 크다 (= 유의성을 덜 과장한다)
print(f"  se(size): cluster {r.loc['size','se']:.4f} vs HC1 {r_hc.loc['size','se']:.4f}")
assert r_hc.attrs["cov_type"] == "HC1" and r.loc["size", "se"] > 1.3 * r_hc.loc["size", "se"]
assert any("군집 보정 없음" in w for w in r_hc.attrs["warnings"])

# 이중 군집(기업 + 이벤트일): 같은 날 몰린 공시의 횡단면 상관까지 반영
r2w = cross_section_regression(reg, "CAR_0_5", ["size", "risk"], cluster=["corp_code", "event_date"])
print(f"  이중 군집 se(size): {r2w.loc['size','se']:.4f} (군집 수 {r2w.attrs['n_clusters']})")
assert r2w.attrs["n_clusters"] == {"corp_code": n_firm, "event_date": 3}
assert any("event_date=3" in w for w in r2w.attrs["warnings"])      # 날짜 군집이 3개뿐 → 경고
assert r2w.loc["size", "se"] > 0

small = cross_section_regression(reg[reg["corp_code"] < "00000010"], "CAR_0_5", ["size", "risk"])
assert small.attrs["n_clusters"] == {"corp_code": 10}
assert any("군집 수 corp_code=10" in w for w in small.attrs["warnings"]), small.attrs["warnings"]
print("REGRESSION TEST PASSED")

# ---------------------------------------------------------------------------
# 거래정지: 종가가 고정된 날은 수익률 0이 아니라 결측이다
# (0으로 두면 시장모형에서 -beta*Rm 만큼 가짜 비정상수익률이 매일 쌓인다)
# ---------------------------------------------------------------------------
hp = prices[prices["stock_code"] == "000001"].copy().sort_values("date").reset_index(drop=True)
hp["volume"] = 1_000_000
halt_i = list(range(500, 515))                       # 15거래일 정지
hp.loc[halt_i, "volume"] = 0
hp.loc[halt_i, "close"] = hp.loc[halt_i[0] - 1, "close"]      # 정지 구간 종가 고정
r_halt = stock_returns(hp)                                     # volume 있음 → 정지 처리
r_plain = stock_returns(hp.drop(columns="volume"))             # 기존 동작(종가만)
h = r_halt["000001"]; q = r_plain["000001"]
assert h.iloc[halt_i].isna().all(), "정지일 수익률이 NaN이 아니다"
assert h.iloc[halt_i[-1] + 1] != h.iloc[halt_i[-1] + 1] , "정지 해제 첫날도 NaN이어야 한다"
assert (q.iloc[halt_i] == 0).all(), "기존 동작에서는 정지일이 수익률 0으로 들어간다(이것이 문제)"
assert r_halt.attrs["halt_days"] == len(halt_i) + 1, r_halt.attrs["halt_days"]
# 정지 구간 밖은 두 방식이 같아야 한다
ok = ~h.index.isin(h.index[halt_i + [halt_i[-1] + 1]])
assert (h[ok].fillna(-9) == q[ok].fillna(-9)).all(), "정지 구간 밖 수익률이 달라졌다"
print(f"HALT TEST PASSED (정지 {len(halt_i)}일 + 해제일 1일 = {r_halt.attrs['halt_days']}일 결측 처리)")
