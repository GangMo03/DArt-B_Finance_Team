"""합성 주가 CSV로 panel.py 검증. 실행: python test_panel.py"""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# 출력이 파일·파이프로 가면 윈도우 기본 인코딩(CP949)이 한글 밖 문자를 못 써서 터진다
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass
import numpy as np, pandas as pd
from panel import (ANALYSIS_END, PricePanel, check_join, code_health,
                   load_price_panel, load_standard_panel, load_universe,
                   normalize_code)

# --- 1. normalize_code: 깨진 티커 복구 --------------------------------------
s = pd.Series(["150", "270", "5930", "005930", "00088K", "88K", "150.0", "150.00", None, ""])
r = normalize_code(s)
assert list(r[:8]) == ["000150", "000270", "005930", "005930", "00088K", "00088K", "000150", "000150"]
assert r.isna().sum() == 2, "빈값은 복구하지 않고 NA로 둔다"
# 숫자로 들어와도 복구된다 (엑셀이 정수로 저장한 경우)
assert list(normalize_code(pd.Series([150, 5930]))) == ["000150", "005930"]
# 자릿수를 넘으면 복구가 아니라 다른 문제다 → 멈춘다
try:
    normalize_code(pd.Series(["1234567"]))
    raise AssertionError("7자리 값에서 예외가 나와야 한다")
except ValueError as e:
    assert "복구로 고칠 수 없" in str(e)
print("normalize_code: 통과")

h = code_health(pd.Series(["150", "005930", "4170"]))
assert h["손상행"] == 2 and h["자릿수분포"] == {3: 1, 4: 1, 6: 1}
print("code_health: 통과")

# --- 2. 합성 패널 만들기 -----------------------------------------------------
# 승문님 파일과 같은 모양: 한글 열 이름 + 티커 앞자리 0 손실 + 지수 열 inline
DAYS = pd.bdate_range("2021-11-01", periods=60)
TRUE = ["000150", "000270", "005930"]          # 두산·기아·삼성전자
BROKEN = {"000150": "150", "000270": "270", "005930": "5930"}  # 저장될 때 깨진 모습
rng = np.random.default_rng(0)

rows = []
for i, d in enumerate(DAYS):
    kospi, kosdaq = 2900 + i * 2, 980 + i
    for c in TRUE:
        rows.append({"날짜": d.strftime("%Y-%m-%d"), "티커": BROKEN[c], "종목명": f"회사{c}",
                     "종가": str(10000 + i * 100 + int(c[-1]) * 7), "거래량": "1000",
                     "코스피_종가": f"{kospi:.2f}", "코스닥_종가": f"{kosdaq:.2f}"})
PANEL = pd.DataFrame(rows)

tmp = tempfile.mkdtemp()
PRICE = os.path.join(tmp, "주가.csv")
PANEL.to_csv(PRICE, index=False, encoding="utf-8-sig")

UNIV = os.path.join(tmp, "기업.csv")
pd.DataFrame([{"순위": str(i + 1), "티커": c, "종목명": f"회사{c}", "시가총액": "1",
               "다트고유번호": f"{i + 1:08d}"} for i, c in enumerate(TRUE)]
             ).to_csv(UNIV, index=False, encoding="utf-8-sig")

# --- 3. load_universe --------------------------------------------------------
u = load_universe(UNIV, expect_n=3)
assert list(u["stock_code"]) == TRUE and list(u["corp_code"]) == ["00000001", "00000002", "00000003"]
print("load_universe: 통과")

# --- 4. load_price_panel: 복구 + 유니버스 대조 --------------------------------
p = load_price_panel(PRICE, expect_n=3, expect_codes=u["stock_code"])
assert isinstance(p, PricePanel)
assert p.codes == TRUE, f"복구 후 종목코드가 6자리여야 한다: {p.codes}"
assert list(p.sret.columns) == TRUE and p.sret.shape[0] == len(DAYS)
assert list(p.mret.columns) == ["KOSPI", "KOSDAQ"]
assert p.sret.iloc[0].isna().all(), "첫날 수익률은 NaN"
assert len(p.calendar) == len(DAYS)
# 지수는 날짜당 하나로 접혀야 한다 (종목 수만큼 중복되어 있었다)
assert p.mret.index.is_unique and not p.mret["KOSPI"].iloc[1:].isna().any()
assert abs(p.mret["KOSPI"].iloc[1] - (2902 / 2900 - 1)) < 1e-12
print("load_price_panel 기본: 통과")
print("  " + p.report.replace("\n", "\n  "))

# --- 5. 조용한 실패를 멈추는지 ------------------------------------------------
try:                                     # 기대 종목 수가 다르면 멈춘다
    load_price_panel(PRICE, expect_n=50)
    raise AssertionError("expect_n 불일치에서 예외가 나와야 한다")
except ValueError as e:
    assert "기대 50개" in str(e) and "조용히 탈락" in str(e)

try:                                     # 유니버스에 없는 종목이 섞이면 멈춘다
    load_price_panel(PRICE, expect_codes=["000150", "000270", "999999"])
    raise AssertionError("유니버스 불일치에서 예외가 나와야 한다")
except ValueError as e:
    assert "어긋납니다" in str(e)
print("멈춤 장치: 통과")

# --- 6. 구간 자르기 (ADR-003 상한) -------------------------------------------
cut = DAYS[30].strftime("%Y-%m-%d")
p2 = load_price_panel(PRICE, expect_n=3, end=cut)
assert p2.calendar.max() == DAYS[30] and len(p2.calendar) == 31
p3 = load_price_panel(PRICE, expect_n=3, start=cut)
assert p3.calendar.min() == DAYS[30]
assert ANALYSIS_END == "2026-10-31"
print("구간 자르기: 통과")

# --- 7. market_of 매핑 -------------------------------------------------------
p4 = load_price_panel(PRICE, expect_n=3, market_of={"150": "KOSPI", "270": "KOSPI", "5930": "KOSPI"})
assert p4.market_of == {c: "KOSPI" for c in TRUE}, "market_of의 키도 복구되어야 한다"
try:
    load_price_panel(PRICE, expect_n=3, market_of={"000150": "KOSPI"})
    raise AssertionError("market_of 누락에서 예외가 나와야 한다")
except ValueError as e:
    assert "market_of에 없는 종목" in str(e)
print("market_of: 통과")

# --- 8. check_join -----------------------------------------------------------
j = check_join(["150", "270"], ["000150", "000270"], left_name="주가", right_name="유니버스")
assert j["매칭"] == 2 and not j["주가만"] and not j["유니버스만"]
j2 = check_join(["150"], ["000150", "000270"], raise_on_miss=False, left_name="주가", right_name="유니버스")
assert j2["매칭"] == 1 and j2["유니버스만"] == ["000270"]
try:
    check_join(["150"], ["000270"])
    raise AssertionError("키 불일치에서 예외가 나와야 한다")
except ValueError as e:
    assert "키가 어긋납니다" in str(e)
print("check_join: 통과")

# --- 9. 복구한 패널이 event_study에 그대로 들어가는지 -------------------------
from event_study import abnormal_returns, assign_event_dates, car_table

ev = pd.DataFrame([{"rcept_no": "20211215000001", "corp_code": "00000001",
                    "stock_code": "000150", "rcept_dt": DAYS[40].strftime("%Y-%m-%d"),
                    "category": "공급계약"}])
ev = assign_event_dates(ev, p.calendar, lag=0)
assert ev.loc[0, "event_pos"] == 40, "공시일이 거래일이면 그날이 0일 (ADR-004)"
ar = abnormal_returns(ev, p.sret, p.mret, est=(-30, -5), win=(-2, 5), min_obs=20)
assert not ar.empty, "복구한 패널로 AR이 계산되어야 한다"
cars = car_table(ar, windows=((0, 1),))
assert len(cars) == 1 and "obs_max_rel_day" in cars.columns
print("event_study 연결: 통과")

# --- 10. load_standard_panel: 표준 형식 정본 로더 (ADR-011) -------------------
# market_convert.py / market_collect.py build 가 만드는 형태를 합성한다
MKT = os.path.join(tmp, "market")
os.makedirs(MKT, exist_ok=True)
std = PANEL.rename(columns={"날짜": "date", "티커": "stock_code", "종가": "close"})
std["stock_code"] = std["stock_code"].str.zfill(6)
std[["date", "stock_code", "close"]].to_csv(
    os.path.join(MKT, "prices.csv"), index=False, encoding="utf-8-sig")

ix = []
for code, col in (("KOSPI", "코스피_종가"), ("KOSDAQ", "코스닥_종가")):
    s = PANEL[["날짜", col]].drop_duplicates("날짜").rename(columns={"날짜": "date", col: "close"})
    s.insert(1, "index_code", code)
    ix.append(s)
pd.concat(ix, ignore_index=True).to_csv(
    os.path.join(MKT, "indices.csv"), index=False, encoding="utf-8-sig")

pd.DataFrame([{"stock_code": c, "name": f"회사{c}", "market": "KOSPI",
               "index_code": "KOSPI", "corp_code": f"{i + 1:08d}"}
              for i, c in enumerate(TRUE)]).to_csv(
    os.path.join(MKT, "market_of.csv"), index=False, encoding="utf-8-sig")

sp = load_standard_panel(MKT, expect_n=3, expect_codes=TRUE)
assert list(sp.sret.columns) == TRUE, "종목이 복구된 6자리로 들어와야 한다"
assert sp.market_of == {c: "KOSPI" for c in TRUE}, "market_of.csv에서 시장 구분을 읽어야 한다"
assert list(sp.mret.columns) == ["KOSDAQ", "KOSPI"], f"지수 2종: {list(sp.mret.columns)}"
print("load_standard_panel 기본: 통과")
print("  " + sp.report.replace("\n", "\n  "))

# 같은 원본에서 나온 두 경로가 같은 값을 줘야 한다 (경로 A vs 경로 B)
base = load_price_panel(PRICE, expect_n=3, expect_codes=TRUE, end=None)
assert list(sp.sret.index) == list(base.sret.index), "거래일이 같아야 한다"
diff = (sp.sret - base.sret).abs().max().max()
assert diff == 0 or diff < 1e-15, f"두 경로의 수익률이 다릅니다: 최대 {diff:.3e}"
assert np.nanmax((sp.mret[["KOSPI", "KOSDAQ"]] - base.mret[["KOSPI", "KOSDAQ"]]).abs().values) < 1e-15
print("두 경로 일치: 통과")

# 멈춤 장치가 정본 로더에도 있어야 한다
for kw, why in [(dict(expect_n=2), "종목 수가 다르면 멈춘다"),
                (dict(expect_codes=TRUE + ["999999"]), "유니버스와 어긋나면 멈춘다")]:
    try:
        load_standard_panel(MKT, **kw)
        raise AssertionError(f"예외가 나와야 한다: {why}")
    except ValueError:
        pass

# 분석 상한이 기본으로 걸린다 (ADR-003)
import shutil
LATE = os.path.join(tmp, "market_late")
shutil.copytree(MKT, LATE)
late = std[["date", "stock_code", "close"]].copy()
late["date"] = "2026-11-05"          # 상한 밖 날짜를 섞는다
pd.concat([std[["date", "stock_code", "close"]], late]).to_csv(
    os.path.join(LATE, "prices.csv"), index=False, encoding="utf-8-sig")
lp = load_standard_panel(LATE, expect_n=3)
assert str(lp.calendar.max().date()) <= ANALYSIS_END, \
    f"기본 end가 ANALYSIS_END여야 한다: {lp.calendar.max().date()}"
assert "2026-11-05" not in [str(d.date()) for d in lp.calendar], "상한 밖 날짜가 남았다"
print(f"분석 상한 기본 적용: 통과 (상한 밖 날짜 제거, 최대 {lp.calendar.max().date()})")

# 파일이 없으면 분명하게 알려준다
try:
    load_standard_panel(os.path.join(tmp, "없는폴더"))
    raise AssertionError("FileNotFoundError가 나와야 한다")
except FileNotFoundError as e:
    assert "prices.csv" in str(e)
print("누락 파일 안내: 통과")

print("ALL PANEL TESTS PASSED")
