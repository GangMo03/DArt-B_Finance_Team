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
# 이벤트 80건: 2023~2026 사이, 공시일 다음 거래일부터 0,1,2일차에 +2%씩 주입 (총 +6%)
ev = []
for k in range(80):
    c = codes[k % 40]
    pos = int(rng.integers(300, T - 80))
    rcept = dates[pos - 1]          # 공시일 = 이벤트일 전 거래일 → lag=1이면 pos가 이벤트일
    for j in range(3):
        R[c][pos + j] += 0.02
    ev.append(dict(rcept_no=f"R{k:04d}", stock_code=c, rcept_dt=rcept.strftime("%Y%m%d"), category="A" if k % 2 else "B"))
# 가격 만들기
prices = pd.concat([pd.DataFrame({"date": dates, "stock_code": c, "close": 10000*np.cumprod(1+R[c])}) for c in codes])
market = pd.DataFrame({"date": dates, "index_code": "KOSPI", "close": 2500*np.cumprod(1+mkt)})
ev = pd.DataFrame(ev)

sret = stock_returns(prices); mret = stock_returns(market, key="index_code")
e = assign_event_dates(ev, sret.index)
assert (e["event_date"] > pd.to_datetime(e["rcept_dt"])).all()
# 주말 공시 → 다음 거래일 (월요일)
w = assign_event_dates(pd.DataFrame([dict(rcept_no="W", stock_code="000000", rcept_dt="20250315")]), sret.index)  # 토요일
assert w["event_date"].iloc[0] == pd.Timestamp("2025-03-17"), w
w0 = assign_event_dates(pd.DataFrame([dict(rcept_no="W", stock_code="000000", rcept_dt="20250314")]), sret.index, lag=0)
assert w0["event_date"].iloc[0] == pd.Timestamp("2025-03-14")

ar = abnormal_returns(e, sret, mret, market_of={c: "KOSPI" for c in codes})
assert ar["rcept_no"].nunique() == 80, ar.attrs["dropped"]
b = ar.groupby("rcept_no")["beta"].first().to_numpy()
true_b = np.array([betas[int(c)] for c in e["stock_code"]])
assert np.abs(b - true_b).mean() < 0.12, np.abs(b-true_b).mean()

cars = car_table(ar)
print("CAR means:", cars.drop(columns="rcept_no").mean().round(4).to_dict())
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
    evd.append(dict(rcept_no=f"D{k}", stock_code=c, rcept_dt=dates[pos-1].strftime("%Y%m%d")))
p2 = pd.concat([pd.DataFrame({"date": dates, "stock_code": c, "close": 10000*np.cumprod(1+R2[c])}) for c in codes])
ard = abnormal_returns(assign_event_dates(pd.DataFrame(evd), dates), stock_returns(p2), mret)
sdd = settle_day(ard, end=60); print("drift settle:", sdd["settle_day"], "CAR_total", round(sdd["CAR_total"],3))
assert 15 <= sdd["settle_day"] <= 26, sdd   # 실제 19일, 잡음 때문에 몇 일 늦게 잡히는 정도는 정상
print("DRIFT TEST PASSED")
