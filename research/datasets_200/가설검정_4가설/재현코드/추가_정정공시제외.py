"""강건성(사후 추가, 판정은 바꾸지 않음) — v2 판에서 새로 '포함'된 공시가 가설 1~3 결론을 바꿨나?

이 스크립트가 답하는 질문
  - v2 공시 목록에서 새로 분석 대상이 된 `[기재정정]` 공시가 든 사건을 빼도 가설 1~3 결론이 같은가?
  - 직전 판(17,528건) 공시로만 된 사건으로 한정해도 같은가?

입력(모두 리포 안): ../결과/사건_4가설.csv · ../공시목록_변환/최종200_공시목록_원본.csv · ../공시목록_변환/v2_새로포함된_공시.csv
출력: ../결과/강건성_정정공시제외.csv (주 결과와 같은 함수 f4.compare_types 사용)
실행(리포 루트): python research/datasets_200/가설검정_4가설/재현코드/추가_정정공시제외.py
"""
import importlib.util
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
spec = importlib.util.spec_from_file_location("f4", HERE / "검정_4가설.py")
f4 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f4)

E = pd.read_csv(BASE / "결과" / "사건_4가설.csv", dtype={"stock_code": str, "rcept_nos": str})
for c in ("clean", "clean_any", "clean_w2"):
    if E[c].dtype == object:
        E[c] = E[c].eq("True")
L = pd.read_csv(BASE / "공시목록_변환" / "최종200_공시목록_원본.csv", dtype=str)
NEW = set(pd.read_csv(BASE / "공시목록_변환" / "v2_새로포함된_공시.csv", dtype=str)["rcept_no"])
corr = set(L.loc[L["title"].str.contains(r"^\s*\[", regex=True), "rcept_no"])
ids = E["rcept_nos"].fillna("").str.split(";")
has_corr = ids.map(lambda x: any(i in corr for i in x))
all_old = ids.map(lambda x: not any(i in NEW for i in x))
rows = []
for name, sub in [("기본(v3 전체)", E), ("[기재정정] 공시가 든 사건 제외", E[~has_corr]), ("최종200판(17,528건) 공시로만 된 사건", E[all_old])]:
    row = {"변형": name, "사건": len(sub)}
    for h, y, tw in (("가설1", "XV", False), ("가설2", "UP", False), ("가설3", "DRIFT", True)):
        r, _ = f4.compare_types(sub, y, two_way_main=tw, binary=(y == "UP"), rank=False)
        row[f"{h}_유형수"] = r["유형수"]
        row[f"{h}_p"] = r.get("p")
    rows.append(row)
out = pd.DataFrame(rows)
print(out.to_string(index=False))
print("정정 공시가 든 사건", int(has_corr.sum()), "· 새 공시가 든 사건", int((~all_old).sum()))
out.to_csv(BASE / "결과" / "강건성_정정공시제외.csv", index=False, encoding="utf-8-sig")
