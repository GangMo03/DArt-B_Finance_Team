"""200개 기업 최종 공시 데이터셋(result.csv)을 분리 파이프라인 입력 형식으로 바꾼다.

입력: result.csv(접수번호·공시제목·상태·근거·엑셀 서식·원본 …), market_of_200.csv(stock_code·name·corp_code)
출력: <out>/공시목록_200.csv (접수번호·접수일·기업·서식·공시 제목·규칙·자회사 공시)
      <out>/본문필요_목록_200.csv (본문으로 방향을 정해야 하는 공시)

판정 규칙(팀 확정본을 그대로 따른다)
  상태 '포함'           → R9(분석 대상)
  상태 '이동 예정'       → 근거의 첫 R코드(R1~R8) → 통제 셀
  상태 '대표공시 보존'    → R2(지분 보고 대표 접수번호) → 통제 셀
  상태 '엑셀 서식 미일치' → 'X' → CTL_UNMATCHED(팀이 포함하지 않았으므로 결과로 보고하지 않고 겹침 통제에만 쓴다)
"""
import re
import sys
from pathlib import Path

import pandas as pd

src, mof, out, types = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
out.mkdir(parents=True, exist_ok=True)
d = pd.read_csv(src, dtype=str, encoding="utf-8-sig")
mo = pd.read_csv(mof, dtype=str)
corp2name = dict(zip(mo["corp_code"], mo["name"]))
d["corp_code"] = d["원본"].str.extract(r"\((\d{8})\)")[0]
d["기업"] = d["corp_code"].map(corp2name)
d["접수일"] = pd.to_datetime(d["접수번호"].str[:8], format="%Y%m%d").dt.strftime("%Y-%m-%d")


def rule(r):
    if r["상태"] == "포함":
        return "R9"
    if r["상태"] == "대표공시 보존":
        return "R2"
    if r["상태"] == "엑셀 서식 미일치":
        return "X"
    m = re.match(r"(R\d)", str(r["근거"]))
    return m.group(1) if m else "X"


d["규칙"] = d.apply(rule, axis=1)
title = d["공시제목"].fillna("")
form = d["엑셀 서식"].fillna("")
# 서식이 비어 있으면 공시제목에서 괄호 꼬리를 떼어 서식으로 쓴다
alt = title.str.replace(r"\(.*?\)", "", regex=True).str.replace(r"\s", "", regex=True)
d["서식"] = form.where(form.ne(""), alt)
d["자회사 공시"] = title.str.contains("자회사의 주요경영사항|자회사의주요경영사항").map({True: "True", False: "False"})
L = d[["접수번호", "접수일", "기업", "서식", "공시제목", "규칙", "자회사 공시", "corp_code"]].rename(columns={"공시제목": "공시 제목"})
miss = L["기업"].isna().sum()
assert miss == 0, f"기업명 매핑 실패 {miss}건"
L.to_csv(out / "공시목록_200.csv", index=False, encoding="utf-8-sig")

# 본문 필요 목록: 유형표에서 방향 판정이 '본문'인 기본유형의 R9 본인 공시
t = pd.read_csv(types, dtype=str).fillna("")
body_bases = set(t.loc[t["방향판정"].str.startswith("본문"), "기본유형"]) | {"RUMOR", "INQUIRY"}
f2b = {}
for _, r in t.iterrows():
    for f in filter(None, (x.strip() for x in r["서식"].split(";"))):
        f2b[f] = r["기본유형"]
L["base"] = L["서식"].str.replace(r"\s*\(자율공시\)\s*$", "", regex=True).str.strip().map(f2b)
need = L[L["규칙"].eq("R9") & L["자회사 공시"].eq("False") & L["base"].isin(body_bases) & (L["접수일"] <= "2026-09-30")]
need = need.rename(columns={"접수번호": "rcept_no", "기업": "firm", "접수일": "date", "서식": "form"})[["rcept_no", "firm", "date", "form", "base"]]
need.to_csv(out / "본문필요_목록_200.csv", index=False, encoding="utf-8-sig")
print(f"공시 {len(L):,} · 규칙 {L['규칙'].value_counts().to_dict()}")
print(f"본문 필요 {len(need):,}건 · {need['base'].value_counts().to_dict()}")
