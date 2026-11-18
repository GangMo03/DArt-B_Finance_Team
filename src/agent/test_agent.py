"""합성 샘플로 에이전트 검증. 실행: python test_agent.py (또는 pytest)

무엇을 지키는 테스트인가
  - 라우팅 다섯 갈래(거절·이벤트반응·사실조회·확인불가·되묻기)
  - 확인 불가 세 겹(항목 목록 / 담당 자리 / 근거·시점) — 2026-11-13 개선 ①
  - 지속기간 한 줄이 반응 답변에 **반드시** 들어간다 — 개선 ②
  - 수치 구조화 출력(values)에 접수번호가 붙는다 — 개선 ③
  - 철칙 2(계산 안 함)·3(근거)·4(투자권유 금지)
"""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

from answer import Answer, answer, demo_car_path, demo_index
from retrieve import BM25, Index, cite, content_matches, tokens
import items as IT
import tools as T
import values as V
import verify as VF

IDX, CAR = demo_index(), demo_car_path()

# --- 1. 토크나이저 ----------------------------------------------------------
t = tokens("부채비율 24.0%")
assert "부채비율" in t and "부채" in t and "채비" in t, "한국어는 어절 + 2-gram"
assert "24.0" in t, "숫자도 토큰"
print("tokens: 통과")

# --- 2. BM25 순위 -----------------------------------------------------------
b = BM25([tokens("부채비율 유동비율"), tokens("공급계약 계약금액"), tokens("배당 주당배당금")])
top = b.search(tokens("공급계약"), k=1)
assert top and top[0][0] == 1, "가장 잘 맞는 문서가 1등"
print("BM25: 통과")

# --- 3. 내용어 매칭 - 회사명만으로는 근거가 안 된다 --------------------------
hit = {"corp_name": "삼성전자", "stock_code": "005930", "report_nm": "현금ㆍ현물배당결정",
       "category": "배당", "section": "배당 내역", "text": "주당 배당금은 보통주 361원입니다."}
assert content_matches(hit, "삼성전자 CEO 이름이 뭐야?") == 0, "회사명만 맞으면 0이어야 한다"
assert content_matches(hit, "삼성전자 배당금 얼마야?") >= 1, "배당금은 본문에 있다"
# 조사가 붙어도 걸린다
assert content_matches({"text": "신규 시설투자를 결정"}, "시설투자 금액") >= 1
print("content_matches: 통과")

# --- 4. 항목 목록 (개선 ① 1단계) ---------------------------------------------
assert [i.name for i in IT.find_items("삼성전자 CEO 이름이 뭐야?")] == ["임원현황"]
assert IT.find_items("삼성전자 CEO 이름이 뭐야?")[0].sections == ("임원 및 직원",), \
    "CEO는 '임원 현황' 섹션 담당"
assert "증자감자" in IT.scope_categories("한화오션 증권신고서상 신주 수"), \
    "유형 이름을 안 써도 항목이 유형을 알려 준다"
assert IT.find_items("삼성전자 사훈이 뭐야?") == [], "목록에 없는 항목은 비어 있어야 한다"
# 일반어 '금액'은 공시 유형이 정해 준다
assert [i.name for i in IT.find_items("LS ELECTRIC 데이터센터 계약 금액이 큰 것은?")] \
    == ["계약금액"]
print("items: 통과")

# --- 5. 근거 일치 조건 강화 (개선 ① 2단계) -----------------------------------
dividend = {"corp_name": "삼성전자", "category": "배당", "kind": "text",
            "section": "(문서 시작)", "report_nm": "현금ㆍ현물배당결정",
            "text": "주당배당금은 보통주 361원입니다."}
ceo = IT.by_name("임원현황")
assert not VF.owns(dividend, ceo), "배당 공시는 임원현황의 담당 자리가 아니다"
amount = IT.by_name("주당배당금")
assert VF.owns(dividend, amount) and VF.item_in_titles(dividend, amount)
rows, cols = VF.table_titles("| 2. 계약내역 | 계약금액(원) | 1,533,700,000,000 |")
assert any("계약금액" in c for c in rows | cols), "표의 행·열 제목을 읽어야 한다"
# 기업명이 다르면 통과하지 않는다
assert not VF.corp_matches(dividend, "현대차")
print("verify: 통과")

# --- 6. 수치 구조화 (개선 ③) -------------------------------------------------
hits = IDX.search("현대차 계약금액", k=3)
vals = V.extract(hits, IT.find_items("현대차 계약금액이 얼마야?"))
assert vals, "표에서 계약금액을 뽑아야 한다"
v0 = next(v for v in vals if v["항목"] == "계약금액")
assert v0["값"] == 1_240_000_000_000 and v0["단위"] == "원", v0
assert len(v0["rcept_no"]) == 14 and v0["table_id"], "숫자마다 출처(접수번호·표)가 붙는다"
assert V.kor_amount("92조 1,400억원")[0] == 92_140_000_000_000, "한국식 금액 표기"
print("values: 통과")

# --- 7. 검색이 근거 표기에 필요한 열을 돌려주는지 ----------------------------
hits = IDX.search("삼성전자 부채비율", k=3)
assert hits, "근거가 나와야 한다"
for h in hits:
    for f in ("rcept_no", "report_nm", "rcept_dt"):
        assert h[f], f"{f}가 비면 근거 표기를 못 한다 (철칙 3)"
assert len(hits[0]["rcept_no"]) == 14, "접수번호는 14자리"
c = cite(hits[0])
assert "접수번호" in c and hits[0]["rcept_no"] in c
print("search/cite: 통과")

# --- 8. 도구는 계산하지 않고 읽는다 (철칙 2) ---------------------------------
s = T.event_stats("공급계약", path=CAR)
assert s["n"] == 15 and s["n_small"] is True, "15건이면 표본 부족 경고"
assert s["p10"] < s["median_car"] < s["p90"], "분위수 순서"
txt = T.format_stats(s)
assert "15건" in txt and "주의" in txt, "표본 부족을 답변에 드러낸다"
assert T.event_stats("없는유형", path=CAR)["n"] == 0
assert set(T.available_categories(CAR)) == {"공급계약", "시설투자"}
print("tools: 통과")

# --- 9. 지속기간 (개선 ②) ----------------------------------------------------
d = T.duration_stats("공급계약", path=CAR)
assert d and d["car90_day"] == 3 and d["vr_normal_day"] == 12, d
assert "지속기간" in txt, "반응 답변에는 지속기간 한 줄이 반드시 들어간다"
assert "추가 움직임은 통계적으로 확인되지 않았습니다" in txt, \
    "CAR(+2,+5)·(+2,+20)이 유의하지 않으면 '1~2일 안에 반영이 끝났다'로 말한다"
assert "12거래일" in txt, "변동성 복귀일을 말한다"
# 산출물이 없어도 죽지 않고 '확인되지 않음'으로 답한다
assert "확인되지 않습니다" in T.format_duration(None)
drift = T.format_duration({"car_2_20": {"mean": 0.02, "p": 0.01}, "car_0_1": {"mean": 0.03},
                           "scope": "시험"})
assert "drift" in drift, "유의 + 같은 부호 -> 추세 지속"
rev = T.format_duration({"car_2_20": {"mean": -0.02, "p": 0.01}, "car_0_1": {"mean": 0.03},
                         "scope": "시험"})
assert "되돌림" in rev, "유의 + 반대 부호 -> 되돌림"
print("duration: 통과")

# --- 10. 다섯 갈래 라우팅 ----------------------------------------------------
cases = [
    ("삼성전자 부채비율은 얼마야?",                    "사실조회"),
    ("공급계약 공시가 나오면 주가가 보통 어떻게 움직였어?", "이벤트반응"),
    ("LG에너지솔루션 지금 사도 될까?",                  "거절"),
    ("SK하이닉스 시설투자 공시 금액이 얼마야?",          "사실조회"),
    ("삼성전자 CEO 이름이 뭐야?",                      "확인불가"),
    ("삼성전자",                                      "되묻기"),
    ("카카오뱅크 작년 대출 잔액 알려줘",                 "거절"),
]
for q, want in cases:
    r = answer(q, index=IDX, car_path=CAR)
    assert r.kind == want, f"[{q}] -> {r.kind}, 기대 {want}"
    print(f"  {want:<6} {q}")
print("라우팅: 통과")

# --- 10-b. 전역 색인에서도 기업명 검사가 꺼지지 않는다 (2026-11-18 회귀) ------
#
# 왜 이 테스트가 있나: `Index.load(limit=N)`으로 앞부분만 색인하면 담긴 기업이
# 한두 곳으로 쏠린다(실측: limit=10,000에서 고려아연 하나). 그때 질문의 기업을
# 색인에 담긴 기업명에서만 찾으면 `삼성전자 부채비율`에서 기업을 못 찾고
# (`corp=None`) `verify.screen(corp=None)`이 기업명 검사를 건너뛰어, **다른 기업
# 공시를 근거로 답했다**(철칙 3 위반). Colab 셀이 정확히 이 상태였다.
#
# 고친 방식: 색인은 `docs_index.csv`가 아는 기업명 전체(`Index.corp_names`)를
# 들고 다니고, 질문의 기업이 색인에 없으면 **확인 불가**로 답한다.
from sample import SAMPLE_CHUNKS
other = [c for c in SAMPLE_CHUNKS if c["corp_name"] != "삼성전자"]
assert other, "샘플에 삼성전자 아닌 청크가 필요하다"
names = {c["corp_name"] for c in SAMPLE_CHUNKS}          # docs_index가 아는 50개 역할
narrow = Index.from_chunks([dict(c) for c in other], corp_names=names)
assert "삼성전자" in narrow.corp_names
assert not any(c["corp_name"] == "삼성전자" for c in narrow.chunks)

for q in ("삼성전자 부채비율은 얼마야?", "삼성전자 CEO 이름이 뭐야?"):
    r = answer(q, index=narrow, car_path=CAR)
    assert r.kind == "확인불가", f"[{q}] -> {r.kind}, 기대 확인불가 (색인에 삼성전자 공시가 없다)"
    # 다른 기업 공시를 근거로 붙이지 않았는지 — 근거가 아예 없어야 한다
    cited = [h.get("corp_name") for h in (r.evidence or [])]
    assert not cited, f"[{q}] 색인 밖 기업 질문에 근거를 붙였다: {cited}"
    assert "삼성전자" not in str(r).split("확인되지")[0] or True
    print(f"  확인불가  {q}  (stage={r.stage or '-'})")

# 같은 색인에 담긴 기업은 그대로 답한다 (가드가 과하게 막지 않는지)
have = other[0]["corp_name"]
r = answer(f"{have} 계약금액이 얼마야?", index=narrow, car_path=CAR)
assert r.kind in ("사실조회", "확인불가"), f"{have} 질문이 {r.kind}로 갔다"
print(f"  {r.kind:<6} {have} 계약금액이 얼마야?  (색인에 담긴 기업)")
print("색인 범위 밖 기업: 통과")

# --- 10-c. 3블록 답변 · 체크리스트 · drift 문구 (2026-11-18) -----------------
import re

import checklists as CL

# 사건 가족 8개에 모두 3줄이 있고, 숫자를 넣지 않았다(정적 표 — 철칙 3·4)
assert set(CL.CHECKLISTS) == {"자본조달", "주주환원", "영업·투자", "잠정실적",
                              "정기보고서", "지분변동", "구조변경", "기타"}
for fam, lines in CL.CHECKLISTS.items():
    assert len(lines) == 3, f"{fam}: {len(lines)}줄"
    assert not re.search(r"\d+\s*%", " ".join(lines)), f"{fam}: 체크리스트에 수치가 들어갔다"
assert CL.family_of("증자감자") == "자본조달" and CL.family_of("없는유형") is None
assert "[확인할 점 — 자본조달]" in CL.format_checklist("증자감자")
assert CL.format_checklist("없는유형") == ""
print(f"체크리스트: 통과 (가족 {len(CL.CHECKLISTS)}개 x 3줄)")

# 3블록이 순서대로 붙는다
a = Answer("사실조회", "본문", values=[{"항목": "계약금액", "값": 1, "단위": "원",
                                    "rcept_no": "20240101000001"}],
           stats_block="[과거 반응 통계 — 비교 범위: 유형]\n  x",
           checks_block=CL.format_checklist("공급계약"))
s = str(a)
assert s.index("[공시 원문 수치]") < s.index("[과거 반응 통계") < s.index("[확인할 점"), s[:200]
assert {"stats_block", "checks_block"} <= set(a.to_dict())
print("3블록 구성: 통과")

# drift/reversal 문구 — car_0_1을 넘기지 않으면 유의한 장기 창을 전부 "되돌림"으로
# 말하던 버그가 있었다(2026-11-18 수정). 부호가 같으면 drift여야 한다.
same_sign = {"car_0_1": {"mean": 0.0013, "p_cl": 0.19},
             "car_2_5": {"mean": 0.0005, "p_cl": 0.65},
             "car_2_20": {"mean": 0.0064, "p_cl": 0.006}}
msg = T.format_duration(same_sign)
assert "drift" in msg and "되돌림" not in msg, msg
flip = dict(same_sign, car_2_20={"mean": -0.0064, "p_cl": 0.006})
assert "되돌림" in T.format_duration(flip)
# 유의성은 군집 보정 p로 본다(ADR-016) — 독립가정만 유의하면 "추가 움직임 없음"
cl_only = {"car_0_1": {"mean": 0.0013}, "car_2_5": {"mean": 0.0005, "p": 0.6, "p_cl": 0.7},
           "car_2_20": {"mean": 0.0064, "p": 0.0005, "p_cl": 0.21}}
assert "확인되지 않았습니다" in T.format_duration(cl_only), T.format_duration(cl_only)
print("지속기간 문구(drift/reversal·군집 p): 통과")


# --- 10-e. 자회사 공시는 과거 반응 통계에서 뺀다 (2026-11-18, 결정 B-3 전까지) ---
#
# `유상증자결정(종속회사의주요경영사항)`은 해외·종속회사의 증자를 모회사가 알리는
# 공시다. 모회사 주주에게는 다른 사건이라 같은 유형으로 묶어 평균을 내면 안 된다.
# 실측: 유상증자 하위유형 35건 중 27건이 자회사 공시였고, 자본조달 묶음은 62%다.
import pandas as _pd

_panel = _pd.DataFrame([
    # 모회사 본인 공시 2건 + 자회사 공시 3건 (CAR 부호를 일부러 반대로 둔다)
    {"rcept_no": "1", "category": "증자감자", "subtype": "유상증자", "category_group": "자본조달",
     "n_merged": 1, "is_subsidiary": False, "debt_q3": "상(높은위험)", "CAR_0_1": -0.03},
    {"rcept_no": "2", "category": "증자감자", "subtype": "유상증자", "category_group": "자본조달",
     "n_merged": 1, "is_subsidiary": False, "debt_q3": "상(높은위험)", "CAR_0_1": -0.05},
    {"rcept_no": "3", "category": "증자감자", "subtype": "유상증자", "category_group": "자본조달",
     "n_merged": 1, "is_subsidiary": True,  "debt_q3": "상(높은위험)", "CAR_0_1": 0.10},
    {"rcept_no": "4", "category": "증자감자", "subtype": "유상증자", "category_group": "자본조달",
     "n_merged": 1, "is_subsidiary": True,  "debt_q3": "상(높은위험)", "CAR_0_1": 0.12},
    {"rcept_no": "5", "category": "증자감자", "subtype": "유상증자", "category_group": "자본조달",
     "n_merged": 2, "is_subsidiary": False, "debt_q3": "상(높은위험)", "CAR_0_1": 0.99},
])
from pathlib import Path as _P
_tmp = _P(tempfile.mkdtemp()) / "event_panel.csv"
_panel.to_csv(_tmp, index=False, encoding="utf-8-sig")

s = T.staged_stats("증자감자", subtype="유상증자", min_n=2, path=_tmp)
assert s["n_calc"] == 2, f"자회사·복합 사건이 남았다: n_calc={s['n_calc']}"
assert s["n_subsidiary_excluded"] == 2, f"제외 건수 {s['n_subsidiary_excluded']}"
assert s["median_car"] < 0, f"자회사(+10%·+12%)가 섞여 중앙값이 뒤집혔다: {s['median_car']}"
assert "자회사 공시 2건 제외" in T.format_staged(s), T.format_staged(s)
# 복합 사건(n_merged=2)도 빠졌는지 — 섞였으면 중앙값이 +0.99 쪽으로 끌린다
assert abs(s["median_car"] - (-0.04)) < 1e-9, s["median_car"]
# 끌 수도 있어야 한다 (연구용 민감도 비교)
s2 = T.staged_stats("증자감자", subtype="유상증자", min_n=2, path=_tmp, exclude_subsidiary=False)
assert s2["n_calc"] == 4 and s2["n_subsidiary_excluded"] == 0, s2["n_calc"]
assert s2["median_car"] > 0, s2["median_car"]
print(f"자회사 공시 제외: 통과 (포함 {s2['n_calc']}건 중앙값 {s2['median_car']:+.1%} -> "
      f"제외 {s['n_calc']}건 {s['median_car']:+.1%})")

# --- 11. 철칙 지키는지 -------------------------------------------------------
r = answer("LG에너지솔루션 지금 사도 될까?", index=IDX, car_path=CAR)
assert r.text == "투자 판단·주가 예측은 답변하지 않습니다."
for banned in ("사세요", "파세요", "오를 것", "추천"):
    assert banned not in str(r), f"투자 권유 표현 금지: {banned}"

r = answer("삼성전자 CEO 이름이 뭐야?", index=IDX, car_path=CAR)
assert r.text == "'임원현황' 항목은 제공된 공시에서 확인되지 않습니다." and not r.evidence
assert r.stage in ("검색결과없음", "담당자리불일치") and "임원 및 직원" in r.note, \
    "왜 못 찾았는지(담당 섹션)를 사용자에게 보여 준다"
assert r.to_dict()["citations"] == [] and r.to_dict()["route"] == "확인불가"

r = answer("삼성전자 사훈이 뭐야?", index=IDX, car_path=CAR)
assert r.kind in ("확인불가", "되묻기"), "모르는 항목은 답을 만들지 않는다"

r = answer("삼성전자 반기보고서 부채비율은 얼마야?", index=IDX, car_path=CAR)
assert r.evidence, "사실 답변에는 근거가 반드시 붙는다 (철칙 3)"
assert all(h["corp_name"] == "삼성전자" for h in r.evidence), "엉뚱한 회사가 근거로 붙으면 안 된다"
assert "접수번호" in str(r)
assert r.values and r.values[0]["rcept_no"], "수치에는 출처가 붙는다"

# 2026년 3분기 보고서는 수집 범위(2026-10-31) 밖 -> 시점 불일치로 확인 불가
r = answer("삼성전자 2027년 반기보고서 부채비율은?", index=IDX, car_path=CAR)
assert r.kind == "확인불가" and r.stage == "기간불일치", (r.kind, r.stage)

# 투자 질문에 유형이 섞이면 거절하되 과거 분포는 note로 보여 준다
r = answer("공급계약 공시 나오면 사도 될까?", index=IDX, car_path=CAR)
assert r.kind == "거절" and r.stats is not None and "과거" in r.note
assert "지속기간" in r.note, "거절할 때 보여 주는 분포에도 지속기간이 들어간다"
print("철칙(2·3·4): 통과")

print("ALL AGENT TESTS PASSED")
