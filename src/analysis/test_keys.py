"""합성 CSV로 keys.py 검증 (ADR-013 조인 키 규약). 실행: python test_keys.py"""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass
import pandas as pd
from keys import add_corp_code, add_stock_code, load_code_map, read_table

tmp = tempfile.mkdtemp()


def write(name, text):
    p = os.path.join(tmp, name)
    with open(p, "w", encoding="utf-8-sig") as f:   # BOM 포함 — 실제 파일과 같은 모양
        f.write(text)
    return p


# --- 1. read_table: BOM 제거 + 앞자리 0 복구 + stock_code 버리기 ---------------
fil = write("filings.csv",
            "corp_code,corp_name,stock_code,rcept_no,rcept_dt\n"
            "126380,삼성전자,5930,20240101000001,20240101\n"     # 앞자리 0이 사라진 모습
            "00164742,현대차,005380,20240102000002,20240102\n")
df = read_table(fil)
assert list(df.columns) == ["corp_code", "corp_name", "rcept_no", "rcept_dt"], "BOM이 남거나 stock_code가 남았다"
assert list(df.corp_code) == ["00126380", "00164742"]
assert read_table(fil, keep_stock_code=True).stock_code.tolist() == ["005930", "005380"]
print("read_table: 통과")

# 주가처럼 stock_code만 있으면 남긴다
px = write("prices.csv", "date,stock_code,close\n2024-01-02,5930,100\n2024-01-02,005380,200\n")
assert read_table(px).stock_code.tolist() == ["005930", "005380"]

# --- 2. load_code_map: 1:1 확인 -----------------------------------------------
mo = write("market_of.csv",
           "stock_code,name,market,index_code,corp_code\n"
           "5930,삼성전자,KOSPI,KS11,126380\n"
           "005380,현대차,KOSPI,KS11,00164742\n")
cmap = load_code_map(mo)
assert len(cmap) == 2 and set(cmap.stock_code) == {"005930", "005380"}

bad = write("bad_map.csv", "stock_code,corp_code\n005930,00126380\n005935,00126380\n")
try:
    load_code_map(bad)
    raise AssertionError("corp_code 하나에 stock_code 둘이면 예외가 나야 한다")
except ValueError as e:
    assert "1:1이 아닙니다" in str(e)
print("load_code_map: 통과")

# --- 3. add_stock_code / add_corp_code ----------------------------------------
ev = add_stock_code(df, cmap)
assert ev.stock_code.tolist() == ["005930", "005380"] and len(ev) == 2

p = add_corp_code(read_table(px), cmap)
assert p.corp_code.tolist() == ["00126380", "00164742"]
# 주가를 corp_code로 붙이면 공시와 바로 조인된다
j = df.merge(p, on="corp_code")
assert len(j) == 2

# 매핑 밖 기업: 기본은 예외, drop이면 버리고 개수 보고
out = write("events.csv", "corp_code,rcept_no\n00126380,20240101000001\n99999999,20240103000003\n")
e2 = read_table(out)
try:
    add_stock_code(e2, cmap)
    raise AssertionError("매핑 밖 corp_code에서 예외가 나야 한다")
except ValueError as e:
    assert "99999999" in str(e)
d = add_stock_code(e2, cmap, on_missing="drop")
assert len(d) == 1 and d.attrs["dropped_keys"] == ["99999999"] and d.attrs["dropped_rows"] == 1

# 이미 stock_code가 있어도 매핑 값으로 덮어써 키가 하나의 출처에서만 온다
stale = df.assign(stock_code=["000000", "000001"])
assert add_stock_code(stale, cmap).stock_code.tolist() == ["005930", "005380"]
print("add_stock_code / add_corp_code: 통과")

print("\n모두 통과")
