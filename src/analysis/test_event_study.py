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

# 아래 블록은 **시장모형**을 명시해서 돌린다. 팀 기본값은 시장조정모형(ADR-015)으로 바뀌었지만,
# 여기서는 베타 추정이 참값을 복원하는지 보는 것이 목적이라 베타를 추정하는 모형이어야 한다.
ar = abnormal_returns(e, sret, mret, market_of={c: "KOSPI" for c in codes}, model="market")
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

# ===========================================================================
# 결정 1~3 (ADR-015·016·017) 구현 테스트
# 회의에서 정한 방법이 합성 데이터에서 의도대로 동작하는지 고정한다.
# ===========================================================================

# --- 알파 0 시장모형: 베타는 살리고 알파만 0 -------------------------------
ar_b = abnormal_returns(e, sret, mret, market_of={c: "KOSPI" for c in codes}, model="market_beta")
assert (ar_b["alpha"] == 0).all()                                  # 알파는 쓰지 않는다
bb = ar_b.groupby("rcept_no")["beta"].first().to_numpy()
assert np.abs(bb - true_b).mean() < 0.12, np.abs(bb - true_b).mean()   # 베타는 참값을 복원
cars_b = car_table(ar_b)
assert abs(cars_b["CAR_0_1"].mean() - 0.04) < 0.012, cars_b["CAR_0_1"].mean()
# 시장조정모형(팀 기본값)도 같은 효과를 잡는다
ar_adj = abnormal_returns(e, sret, mret, market_of={c: "KOSPI" for c in codes})
assert (ar_adj["beta"] == 1).all() and (ar_adj["alpha"] == 0).all()
assert abs(car_table(ar_adj)["CAR_0_1"].mean() - 0.04) < 0.015
print("MODEL VARIANTS TEST PASSED (market_adj 기본 / market_beta 알파0)")

# --- sigma_pre: 사건 직전 변동성 -------------------------------------------
sp = ar["sigma_pre"].dropna()
assert len(sp) and (sp > 0).all()
# 합성 데이터의 잔차 표준편차는 0.015 → 사건 직전 구간에서도 그 근처여야 한다
assert 0.010 < sp.mean() < 0.021, sp.mean()
# 추정 기간 sigma와 같은 값이 아니다(다른 구간에서 재므로)
assert not np.allclose(ar.groupby("rcept_no")["sigma"].first(),
                       ar.groupby("rcept_no")["sigma_pre"].first(), atol=1e-6)
print(f"SIGMA_PRE TEST PASSED (평균 {sp.mean():.4f}, 추정기간 σ 평균 {ar['sigma'].mean():.4f})")

# --- 군집 보정 검정: 같은 날 몰리면 t가 깎인다 ------------------------------
from event_study import _cs_test, _cluster_test, _newey_west_t   # `import *`는 _ 로 시작하는 걸 안 가져온다
# 같은 군집 안에서 값이 똑같은 극단적 경우 → 독립 관측치는 사실 군집 수만큼뿐이다
x_cl = np.repeat(rng.normal(0.01, 0.02, 10), 50)          # 10군집 × 50건 = 500건
g_cl = np.repeat(np.arange(10), 50)
n_i, m_i, t_i, p_i = _cs_test(x_cl)
n_c, m_c, t_c, p_c, G = _cluster_test(x_cl, g_cl)
assert G == 10 and abs(m_i - m_c) < 1e-12
assert abs(t_c) < abs(t_i) / 4, (t_i, t_c)                 # sqrt(50)배 가까이 깎여야 한다
assert p_c > p_i
print(f"CLUSTER TEST PASSED (t {t_i:+.2f} → 군집보정 {t_c:+.2f}, G={G})")
# aar_caar가 군집 열을 함께 돌려준다
st_cl = aar_caar(ar, 0, 5)
assert {"t_AAR_cl", "p_AAR_cl", "t_CAAR_cl", "G"} <= set(st_cl.columns)
assert st_cl.attrs["cluster"] == "event_date"

# --- 같은 날 같은 기업 공시 묶기 --------------------------------------------
same = assign_event_dates(pd.DataFrame([
    dict(rcept_no="s2", corp_code="C1", stock_code="000001", rcept_dt="20250102", category="실적"),
    dict(rcept_no="s1", corp_code="C1", stock_code="000001", rcept_dt="20250102", category="배당"),
    dict(rcept_no="s3", corp_code="C1", stock_code="000001", rcept_dt="20250110", category="실적"),
    dict(rcept_no="s4", corp_code="C2", stock_code="000002", rcept_dt="20250102", category="실적"),
]), sret.index)
mg = merge_same_day_events(same)
assert len(mg) == 3, mg[["event_id", "n_merged"]]
row = mg[mg["event_id"] == "C1_20250102"].iloc[0]
assert row["n_merged"] == 2 and row["categories"] == "배당|실적"
assert row["rcept_no"] == "s1"                              # 대표는 먼저 접수된 쪽
assert mg.attrs["n_before"] == 4 and mg.attrs["n_after"] == 3
print("MERGE SAME-DAY TEST PASSED (4건 → 3사건, 복합 사건 1건)")

# --- 겹침을 주 사건창 기준으로 다시 재기 -----------------------------------
# 같은 종목에 8거래일 간격 두 건: ±20일 기준으로는 겹치지만 ±2일 기준으로는 안 겹친다
assert overlap_flags(e3, window=20).tolist() == [True, True, False, False]
assert overlap_flags(e3, window=2).tolist() == [False, False, False, False]
print("OVERLAP WINDOW TEST PASSED (±20일 겹침 → ±2일 기준 해소)")

# --- 달력시간 포트폴리오 (강건성) -------------------------------------------
ctp = calendar_time_portfolio(ar, rel=(0, 1))
assert ctp["n_days"] > 50
assert abs(ctp["implied_CAR"] - 0.04) < 0.02, ctp
assert ctp["t"] > 2, ctp
ctp0 = calendar_time_portfolio(ar2, rel=(0, 1))             # 효과 없는 표본
assert abs(ctp0["t"]) < 3, ctp0
print(f"CALENDAR-TIME TEST PASSED (내포 CAR {ctp['implied_CAR']:+.3%}, NW t {ctp['t']:+.2f})")

# --- CAR 경로 기반 지속기간 -------------------------------------------------
# 합성 효과는 0·1·2일에 +2%씩 → CAR(2,5)는 유의한 drift, CAR(2,20)도 그 효과를 담는다
cp = car_path_tests(ar, end=20)
assert cp["CAR_0_1"]["n"] == 80
assert cp["verdict"]["2_5"] == "drift(추세 지속)", cp["verdict"]
assert cp["settled_in_main_window"] is False
# car90_day는 **최종 CAAR 기준**이라 꼬리의 잡음이 최종값을 키우면 늦게 잡힌다(여기선 13일).
# 실제 효과는 2일에 끝나므로, 이 값은 상한으로 읽고 판정은 경로 검정(verdict)으로 한다.
assert cp["car90_day"] is not None and 2 <= cp["car90_day"] <= 15, cp["car90_day"]
# 효과가 없는 표본은 "추가 움직임 없음"
cp0 = car_path_tests(ar2, end=20)
assert cp0["settled_in_main_window"] is True, cp0["verdict"]
print(f"CAR PATH TEST PASSED (효과표본 {cp['verdict']}, car90_day={cp['car90_day']} / 무효과표본 종결)")

# --- 매칭 변동성 비율: 분모를 같은 날 비공시 종목으로 ------------------------
apanel = abnormal_panel(sret, mret, market_of={c: "KOSPI" for c in codes})
assert apanel.shape[1] == len(codes)
vrm = variance_ratio_matched(ar, apanel, 0, 60)
assert vrm["by_day"].iloc[0] > 2, vrm["by_day"].iloc[:3].to_list()
# 5거래일 연속 규칙은 표본이 작으면 잡음 때문에 늦게 걸린다. 여기는 이벤트 80건이라
# 일별 평균 AR²의 변동계수가 sqrt(2/80)=16%로 1.1배 문턱을 자주 넘는다(실데이터 6천건은 1.8%).
assert vrm["normal_day"] is not None and vrm["normal_day"] <= 25, vrm["normal_day"]
tail = vrm["by_day"].loc[5:]                   # 효과가 끝난 뒤 구간은 평균 1 근처여야 한다
assert 0.85 < tail.mean() < 1.25, tail.mean()
assert vrm["rule"] == "1.1배 이내가 5거래일 연속"
assert vrm["n_control_dates"] > 50
print(f"MATCHED VARIANCE TEST PASSED (최고 {vrm['peak_ratio']:.2f}배 @{vrm['peak_day']}일, "
      f"복귀 {vrm['normal_day']}일, 규칙='{vrm['rule']}')")

# --- 표준화 커버리지: 검증 기간 변동성이 2배여도 범위가 따라 넓어진다 --------
# 학습: σ=0.05 / 검증: σ=0.10 (2026년처럼 체제가 바뀐 상황을 모사)
tr_c = pd.DataFrame({"category": ["A"] * 1500, "CAR_0_1": rng.normal(0, 0.05, 1500),
                     "sigma_pre": 0.05})
te_c = pd.DataFrame({"category": ["A"] * 500, "CAR_0_1": rng.normal(0, 0.10, 500),
                     "sigma_pre": 0.10})
raw, _ = coverage(tr_c, te_c, "CAR_0_1")                       # 원단위 범위
std, det = coverage(tr_c, te_c, "CAR_0_1", scale="sigma_pre")   # 표준화 범위
assert raw.loc["A", "coverage"] < 0.65, raw.loc["A", "coverage"]      # 체제 차이로 무너진다
assert 0.74 < std.loc["A", "coverage"] < 0.86, std.loc["A", "coverage"]  # 표준화하면 회복
assert std.attrs["scale"] == "sigma_pre"
assert {"lo_raw", "hi_raw"} <= set(det.columns)                 # 이벤트별 원단위 범위도 준다
assert abs(det["hi_raw"].median() / det["hi"].median() - 0.10) < 1e-9
print(f"SCALED COVERAGE TEST PASSED (원단위 {raw.loc['A','coverage']:.1%} → "
      f"표준화 {std.loc['A','coverage']:.1%}, 명목 80%)")

# --- AR 변동성 배수 --------------------------------------------------------
vm = ar_vol_multiple(pd.concat([
    tr_c.assign(event_date=pd.Timestamp("2025-06-01")),
    te_c.assign(event_date=pd.Timestamp("2026-06-01"))]), value="CAR_0_1")
assert abs(vm["car_sd_multiple"] - 2.0) < 0.2, vm
assert abs(vm["sigma_pre_mean_multiple"] - 2.0) < 1e-6
print(f"AR VOL MULTIPLE TEST PASSED (CAR 표준편차 배수 {vm['car_sd_multiple']:.2f})")

# --- 플라시보(가짜 사건일) 검정 ---------------------------------------------
fake = placebo_events(e, n_days=len(sret.index), n_per=2, seed=20261113)
assert len(fake) > 100 and fake["event_pos"].between(260, len(sret.index) - 61).all()
# 가짜 사건일은 실제 사건일에서 20거래일 넘게 떨어져 있어야 한다
for code, g in fake.groupby("stock_code"):
    real = e.loc[e["stock_code"] == code, "event_pos"].to_numpy()
    if len(real):
        assert np.abs(g["event_pos"].to_numpy()[:, None] - real[None, :]).min() > 20
pl = placebo_test(fake.head(300), sret, mret, market_of={c: "KOSPI" for c in codes})
print("placebo:\n", pl.to_string(index=False))
assert set(pl["model"]) == {"market_adj", "market", "market_beta"}
# 효과를 넣지 않은 날이므로 편향 없는 모형은 0 근처여야 한다
assert abs(float(pl.loc[pl.model == "market_adj", "mean"].iloc[0])) < 0.01
print("PLACEBO TEST PASSED")

# --- 비교 집단 평균 경로와 신뢰구간 (caar_band) ------------------------------
# 그림에 그릴 띠다. 두 가지를 확인한다.
#   ① 평균선이 aar_caar의 CAAR과 **같은 값**이어야 한다 (같은 평균을 두 번 계산하지 않게)
#   ② 군집 보정 띠도 평균을 감싸야 한다. **여기서 "군집 띠가 더 넓다"를 단정하지 않는다** —
#      이 합성자료는 같은 날 공시의 상관을 일부러 넣지 않았으므로 두 띠가 비슷하게 나온다.
#      실자료(같은 날 공시가 몰린 4,643건)에서는 군집 띠가 넓어지는 것이 맞다(ADR-016).
band = caar_band(ar, start=0, end=5)
ref = aar_caar(ar, 0, 5)
for d in band["rel_day"]:
    b = band.loc[band.rel_day == d].iloc[0]
    r = ref.loc[ref.rel_day == d].iloc[0]
    assert abs(b.CAAR - r.CAAR) < 1e-12, (d, b.CAAR, r.CAAR)
    assert b.lo < b.CAAR < b.hi, (d, b.lo, b.hi)
    assert b.G >= 2 and b.se_cl > 0
    assert b.lo_cl < b.CAAR < b.hi_cl, (d, b.lo_cl, b.hi_cl)
    w, wcl = b.hi - b.lo, b.hi_cl - b.lo_cl       # 자릿수가 다르면 계산이 어긋난 것이다
    assert 0.3 < wcl / w < 5, (d, w, wcl)
# 사전 구간부터 누적하면 0일 값에 사전 구간이 포함된다 (사건창 CAR과 다른 값이다)
pre = caar_band(ar, start=-5, end=1)
assert abs(pre.loc[pre.rel_day == 0, "CAAR"].iloc[0]
           - band.loc[band.rel_day == 0, "CAAR"].iloc[0]) > 1e-12
assert pre.attrs["start"] == -5 and pre.attrs["cluster"] == "event_date"
# 군집 열이 없으면 _cl은 비운다 (조용히 독립 가정으로 바꿔치지 않는다)
nocl = caar_band(ar.drop(columns=["event_date"]), start=0, end=2)
assert nocl["se_cl"].isna().all() and nocl.attrs["cluster"] is None
print(f"CAAR BAND TEST PASSED (0~5일 {len(band)}점, 군집 {int(band.G.iloc[0])}개, "
      f"5일 CAAR {band.CAAR.iloc[-1]:+.4f} 구간 [{band.lo_cl.iloc[-1]:+.4f}, {band.hi_cl.iloc[-1]:+.4f}])")

# --- 기준일 옮기기와 분위수 띠 (2026-11-19) ----------------------------------
# 화면이 "공시 전날을 0으로" 보여 주려고 쓴다. **추정이 아니라 표시 기준 이동**이라
# 두 날의 차이는 그대로여야 한다. 분위수 띠는 평균의 신뢰구간과 다른 것을 말한다.
b0 = caar_band(ar, start=-5, end=5)
b1 = caar_band(ar, start=-5, end=5, rebase_at=-1)
g0 = b0.set_index("rel_day")["CAAR"]
g1 = b1.set_index("rel_day")["CAAR"]
assert abs(g1[-1]) < 1e-12, g1[-1]                      # 기준일은 정확히 0
for d in (0, 1, 5):                                     # 구간 차이는 보존된다
    assert abs((g1[d] - g1[0]) - (g0[d] - g0[0])) < 1e-12, d
q = caar_quantile_band(ar, start=-5, end=5, rebase_at=-1)
assert list(q.columns) == ["rel_day", "N", "q10", "q50", "q90"], list(q.columns)
assert abs(float(q.loc[q.rel_day == -1, "q50"].iloc[0])) < 1e-12
for _, r in q.iterrows():
    assert r.q10 <= r.q50 <= r.q90, (r.rel_day, r.q10, r.q50, r.q90)
# 개별 사건의 흩어짐(분위수)이 평균의 신뢰구간보다 **넓다** — 둘은 다른 것이다
w_q = float(q.loc[q.rel_day == 5, "q90"].iloc[0] - q.loc[q.rel_day == 5, "q10"].iloc[0])
w_ci = float(b1.loc[b1.rel_day == 5, "hi_cl"].iloc[0] - b1.loc[b1.rel_day == 5, "lo_cl"].iloc[0])
assert w_q > w_ci, (w_q, w_ci)
print(f"REBASE·QUANTILE BAND TEST PASSED (5일 10~90% 폭 {w_q:.4f} > 95% 구간 폭 {w_ci:.4f})")

import reaction_context as reaction

sessions = pd.date_range("2023-01-02", periods=320, freq="B")
code, pos = "005930", 280
values = pd.DataFrame(0.001, index=sessions, columns=[code])
values.iloc[pos, 0] = .045
vol = pd.DataFrame(.01, index=sessions, columns=[code])
market = reaction.Market(values, vol, pd.Series(.01, index=sessions))
catalog = pd.DataFrame({"date": [sessions[pos]], "stock": [code], "receipt": ["focal"]})
context = reaction.episode(market, catalog, code, sessions[pos])
assert context["impact"]["n"] == 60 and context["impact"]["at_least"] == 0
assert context["impact"]["dates"][1] == sessions[pos - 3].date().isoformat()
assert context["recovery"]["recovered"] == 4
scores = reaction.standardized_reactions(market, catalog.assign(same_day=sessions[pos]))
assert scores.index.tolist() == ["focal"] and scores["focal"] == context["impact"]["multiple"]
future = pd.concat([catalog, catalog.assign(date=sessions[pos + 4], receipt="new")])
cut = reaction.episode(market, future, code, sessions[pos])
assert cut["impact"] == context["impact"], cut["impact"]
assert cut["recovery"]["recovered"] is None and cut["recovery"]["observed"] == 3
assert cut["recovery"]["reason"] == "새 공시 접수"
values.iloc[pos, 0] = .001
in_band = reaction.episode(market, catalog, code, sessions[pos])["recovery"]
assert "recovered" not in in_band and "첫 이틀" in in_band["reason"]
prior = pd.concat([catalog, catalog.assign(date=sessions[pos - 1], receipt="overlap")])
assert "직전 거래일" in reaction.episode(market, prior, code, sessions[pos])["recovery"]["reason"]
days = reaction._milestones([(4, True)] * 10 + [(5, False)] * 10 + [(20, False)] * 10)
assert days[0]["confirmed"] == 10 and days[0]["at_risk"] == 20
assert np.isclose(days[0]["rate"], 1/3) and np.isclose(days[1]["rate"], 1/3)
print("REACTION CONTEXT TEST PASSED (과거 비교·순위 일치, 겹침·우측 검열, 복귀 표본)")

print("\n결정 1~3 구현 테스트 전부 통과")
