"""합성 샘플로 에이전트 검증. 실행: python test_agent.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

from answer import answer, demo_car_path, demo_index
from retrieve import BM25, Index, cite, content_matches, tokens
import tools as T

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

# --- 4. 검색이 근거 표기에 필요한 열을 돌려주는지 ----------------------------
hits = IDX.search("삼성전자 부채비율", k=3)
assert hits, "근거가 나와야 한다"
for h in hits:
    for f in ("rcept_no", "report_nm", "rcept_dt"):
        assert h[f], f"{f}가 비면 근거 표기를 못 한다 (철칙 3)"
assert len(hits[0]["rcept_no"]) == 14, "접수번호는 14자리"
c = cite(hits[0])
assert "접수번호" in c and hits[0]["rcept_no"] in c
print("search/cite: 통과")

# --- 5. 도구는 계산하지 않고 읽는다 (철칙 2) ---------------------------------
s = T.event_stats("공급계약", path=CAR)
assert s["n"] == 15 and s["n_small"] is True, "15건이면 표본 부족 경고"
assert s["p10"] < s["median_car"] < s["p90"], "분위수 순서"
txt = T.format_stats(s)
assert "15건" in txt and "주의" in txt, "표본 부족을 답변에 드러낸다"
assert T.event_stats("없는유형", path=CAR)["n"] == 0
assert set(T.available_categories(CAR)) == {"공급계약", "시설투자"}
print("tools: 통과")

# --- 6. 네 갈래 라우팅 -------------------------------------------------------
cases = [
    ("삼성전자 부채비율은 얼마야?",                    "사실조회"),
    ("공급계약 공시가 나오면 주가가 보통 어떻게 움직였어?", "이벤트반응"),
    ("LG에너지솔루션 지금 사도 될까?",                  "거절"),
    ("SK하이닉스 시설투자 공시 금액이 얼마야?",          "사실조회"),
    ("삼성전자 CEO 이름이 뭐야?",                      "확인불가"),
]
for q, want in cases:
    r = answer(q, index=IDX, car_path=CAR)
    assert r.kind == want, f"[{q}] -> {r.kind}, 기대 {want}"
    print(f"  {want:<6} {q}")
print("라우팅: 통과")

# --- 7. 철칙 지키는지 --------------------------------------------------------
r = answer("LG에너지솔루션 지금 사도 될까?", index=IDX, car_path=CAR)
assert "투자 판단은 답변하지 않습니다" in r.text
for banned in ("사세요", "파세요", "오를 것", "추천"):
    assert banned not in r.text, f"투자 권유 표현 금지: {banned}"

r = answer("삼성전자 CEO 이름이 뭐야?", index=IDX, car_path=CAR)
assert r.text == "공시에서 확인되지 않습니다." and not r.evidence, "모르면 모른다고"

r = answer("삼성전자 부채비율은 얼마야?", index=IDX, car_path=CAR)
assert r.evidence, "사실 답변에는 근거가 반드시 붙는다 (철칙 3)"
assert all(h["corp_name"] == "삼성전자" for h in r.evidence), "엉뚱한 회사가 근거로 붙으면 안 된다"
assert "접수번호" in str(r)

# 투자 질문에 유형이 섞이면 거절하되 과거 분포는 보여 준다
r = answer("공급계약 공시 나오면 사도 될까?", index=IDX, car_path=CAR)
assert r.kind == "거절" and r.stats is not None and "과거" in r.text
print("철칙(2·3·4): 통과")

print("ALL AGENT TESTS PASSED")
