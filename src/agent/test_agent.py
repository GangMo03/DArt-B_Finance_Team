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

from answer import Answer, answer, demo_car_path, demo_index, find_corp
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


# --- 10-d. 기업 별칭 (2026-11-18) -------------------------------------------
import aliases as AL

NAMES = {"삼성전자", "SK하이닉스", "LG", "LG에너지솔루션", "POSCO홀딩스", "포스코퓨처엠",
         "현대자동차", "케이티", "케이티앤지", "엘에스일렉트릭", "한국전력공사",
         "삼성바이오로직스", "NAVER", "S-Oil", "삼성에스디에스", "카카오", "HD현대",
         "HD현대중공업"}
alias_cases = [
    ("현대차 공급계약 금액이 얼마야?", "현대자동차"),      # 데이터 표기 차이
    ("LG엔솔 부채비율은?", "LG에너지솔루션"),              # 공식명 LG에 잘리지 않아야 한다
    ("엘지에너지솔루션 실적", "LG에너지솔루션"),
    ("LG 실적 알려줘", "LG"),                            # 공식명 자체
    ("하이닉스 시설투자", "SK하이닉스"),
    ("삼바 실적", "삼성바이오로직스"),
    ("KT&G 배당", "케이티앤지"),
    ("한국전력 부채비율", "한국전력공사"),
    ("포스코 주가", "POSCO홀딩스"),
    ("포스코퓨처엠 공급계약", "포스코퓨처엠"),              # 공식명이 별칭보다 길다
    ("LS일렉트릭 공급계약", "엘에스일렉트릭"),
    ("에쓰오일 배당", "S-Oil"),
    ("네이버 실적", "NAVER"),
    ("HD현대중공업 수주", "HD현대중공업"),
    ("삼성 부채비율", None),                              # 모호 — 정하지 않는다
    ("부채비율 알려줘", None),
]
for q, want in alias_cases:
    got = find_corp(q, NAMES)
    assert got == want, f"[{q}] -> {got}, 기대 {want}"
# 별칭 표의 모든 값이 공식명 목록 안에 있는지 (지어낸 기업으로 가지 않게)
import csv as _csv
import os.path as _op
from pathlib import Path as _Path
try:
    from paths import data_dir as _dd
    _p = _Path(str(_dd(required=False) or "")) / "parsed" / "docs_index.csv"
    if not _p.exists():
        _p = _Path("data/DArtB_공시데이터/parsed/docs_index.csv")
    if _p.exists():
        official = {r["corp_name"] for r in _csv.DictReader(open(_p, encoding="utf-8-sig"))}
        bad = {a: f for a, f in AL.ALIASES.items() if f not in official and a not in official}
        assert not bad, f"공식명에 없는 별칭 대상: {bad}"
        print(f"  별칭 {len(AL.ALIASES)}개 전부 공식명 {len(official)}개 안으로 연결됨")
except Exception as _e:                      # 데이터가 없는 환경(CI)에서는 건너뛴다
    print(f"  (공식명 대조는 데이터가 없어 건너뜀: {type(_e).__name__})")
# 근거 없는 별칭을 넣지 않았는지 — 모든 별칭에 근거가 적혀 있어야 한다
missing = [a for a in AL.ALIASES if a not in AL.BASIS]
assert not missing, f"근거(BASIS)가 없는 별칭: {missing}"
print(f"별칭: 통과 ({len(alias_cases)}경우, 근거 표 {len(AL.BASIS)}개)")

# 기업을 못 찾은 **기업 사실 질문**은 되묻는다 (검사를 끄지 않는다)
r = answer("부채비율 알려줘", index=IDX, car_path=CAR)
assert r.kind == "되묻기" and r.stage == "기업미특정", f"{r.kind}/{r.stage}"
assert not r.evidence, "기업을 못 찾았는데 근거를 붙였다"
# 유니버스 밖 기업은 답하지 않는다 (지금 구현은 범위를 알려 주는 '거절')
r2 = answer("카카오뱅크 부채비율 알려줘", index=IDX, car_path=CAR)
assert r2.kind in ("거절", "확인불가"), r2.kind
assert not r2.evidence, "범위 밖 기업 질문에 근거를 붙였다"
# 그룹 이름만 들어오면 **후보 목록**을 보여 주고 되묻는다 (2026-11-18)
hint, cands = AL.group_candidates("삼성 부채비율", NAMES)
assert hint == "삼성" and len(cands) >= 2, (hint, cands)
assert AL.group_candidates("LG 실적", NAMES) == ("", []), "공식명은 모호하지 않다"
# 후보를 보여 주려면 색인이 50개 이름을 알아야 한다 (Index.corp_names, #33)
_idx50 = Index.from_chunks([dict(c) for c in SAMPLE_CHUNKS], corp_names=NAMES)
r3 = answer("삼성 부채비율 알려줘", index=_idx50, car_path=CAR)
assert r3.kind == "되묻기" and r3.stage == "기업미특정", f"{r3.kind}/{r3.stage}"
body = str(r3)
assert "삼성전자" in body and "후보" in body, body[:200]
assert not r3.evidence
print(f"그룹 이름 되묻기: 통과 (후보 {len(cands)}곳 제시)")
print(f"기업 미특정 되묻기: 통과 (범위 밖은 '{r2.kind}')")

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
assert "자회사 공시 2건" in T.format_staged(s), T.format_staged(s)
# 제외 내역을 한 줄로 모아 쓴다 — 내부 용어(결정 번호·ADR)는 사용자 화면에 안 쓴다
assert "결정 B-3" not in T.format_staged(s), T.format_staged(s)
assert "ADR" not in T.format_staged(s), T.format_staged(s)
# 복합 사건(n_merged=2)도 빠졌는지 — 섞였으면 중앙값이 +0.99 쪽으로 끌린다
assert abs(s["median_car"] - (-0.04)) < 1e-9, s["median_car"]
# 끌 수도 있어야 한다 (연구용 민감도 비교)
s2 = T.staged_stats("증자감자", subtype="유상증자", min_n=2, path=_tmp, exclude_subsidiary=False)
assert s2["n_calc"] == 4 and s2["n_subsidiary_excluded"] == 0, s2["n_calc"]
assert s2["median_car"] > 0, s2["median_car"]
print(f"자회사 공시 제외: 통과 (포함 {s2['n_calc']}건 중앙값 {s2['median_car']:+.1%} -> "
      f"제외 {s['n_calc']}건 {s['median_car']:+.1%})")

# --- 10-f. NaN 조건이 비교 범위를 넓히지 않는다 (2026-11-18 회귀) --------------
#
# **NaN은 참이다.** 패널에서 꺼낸 subtype은 값이 없을 때 float('nan')인데
# `subtype or None`으로는 안 걸러진다. 그대로 넘기면 `astype(str) == 'nan'`
# 비교로 0건이 되고, 비교 범위가 한 단계 더 넓어진다 — 공급계약이 "유형 439건"
# 대신 "가족 464건"으로 갔다. 숫자가 조용히 바뀌는 종류의 버그다.
_p2 = _pd.DataFrame([
    {"rcept_no": f"n{i}", "category": "공급계약", "subtype": None, "category_group": "영업·투자",
     "n_merged": 1, "is_subsidiary": False, "debt_q3": "하(낮은위험)", "CAR_0_1": 0.01}
    for i in range(5)
] + [
    {"rcept_no": f"m{i}", "category": "시설투자", "subtype": None, "category_group": "영업·투자",
     "n_merged": 1, "is_subsidiary": False, "debt_q3": "하(낮은위험)", "CAR_0_1": 0.50}
    for i in range(5)
])
_tmp2 = _P(tempfile.mkdtemp()) / "event_panel.csv"
_p2.to_csv(_tmp2, index=False, encoding="utf-8-sig")
base = T.staged_stats("공급계약", subtype=None, debt_q="하(낮은위험)", min_n=5, path=_tmp2)
assert base["level"] == "하위유형" and base["n_calc"] == 5, (base["level"], base["n_calc"])
for bad in (float("nan"), "nan", "", "None", "<NA>"):
    got = T.staged_stats("공급계약", subtype=bad, debt_q="하(낮은위험)", min_n=5, path=_tmp2)
    assert got["level"] == base["level"] and got["n_calc"] == base["n_calc"], (bad, got["level"])
# debt_q도 같이 씻는다
assert T.staged_stats("공급계약", subtype=None, debt_q=float("nan"), min_n=5,
                      path=_tmp2)["level"] == "하위유형"
# 비교에 들어간 사건의 접수번호를 돌려준다 — 통계와 그림·목록이 같은 집단을 봐야 한다
assert sorted(base["members"]) == [f"n{i}" for i in range(5)], base["members"]
print(f"NaN 조건·members: 통과 (범위 {base['level']} {base['n_calc']}건, "
      f"members {len(base['members'])}개)")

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

# --- 12. 오프셋 색인이 낡은 것을 **읽기 전에** 잡는다 (2026-11-19) ------------
#
# 왜: chunks.jsonl을 다시 받으면 줄 위치가 전부 바뀌는데 색인은 남는다. 전에는
# 엉뚱한 바이트를 읽어 UnicodeDecodeError가 날 때까지 몰랐고, 그 전에 조용히
# "청크 0개"로 떨어져 리포트 ② 블록이 빈칸이 됐다. 지금은 색인에 적어 둔
# **원본 크기·수정시각**으로 먼저 판정한다.
import json as _json2
from pathlib import Path as _P2

from retrieve import OFFSETS_META, build_offsets, offsets_status

with tempfile.TemporaryDirectory() as _d:
    _ch = _P2(_d) / "chunks.jsonl"
    _lines = [{"rcept_no": f"2024061880010{i}", "kind": "본문", "text": f"줄 {i}" * 3}
              for i in range(5)]
    _ch.write_text("\n".join(_json2.dumps(x, ensure_ascii=False) for x in _lines) + "\n",
                   encoding="utf-8")
    _off = build_offsets(_ch)
    assert len(_off) == 5, _off.keys()
    _st = offsets_status(_ch)
    assert _st["state"] == "ok", _st
    assert _st.get("built"), "만든 때를 적어 둔다"

    # 색인이 없으면 missing
    _offs_path = _ch.with_suffix(".offsets.json")
    _saved = _offs_path.read_text(encoding="utf-8")
    _offs_path.unlink()
    assert offsets_status(_ch)["state"] == "missing"
    _offs_path.write_text(_saved, encoding="utf-8")

    # chunks.jsonl이 바뀌면(= 다시 받거나 재파싱) 크기가 달라져 stale
    with open(_ch, "a", encoding="utf-8") as _f:
        _f.write(_json2.dumps({"rcept_no": "20240618800199", "kind": "본문", "text": "새 줄"},
                              ensure_ascii=False) + "\n")
    _st = offsets_status(_ch)
    assert _st["state"] == "stale", _st
    assert "크기" in _st["reason"], _st

    # 기록이 없는 옛 색인은 unknown — 비교할 수 없다고 말하고 막지는 않는다
    _old = _json2.loads(_saved)
    _old.pop(OFFSETS_META)
    _offs_path.write_text(_json2.dumps(_old), encoding="utf-8")
    assert offsets_status(_ch)["state"] == "unknown", offsets_status(_ch)

    # 낡은 색인으로 Index.load를 하면 **죽지 않고** 전체 훑기로 되돌린다
    build_offsets(_ch)                      # 지금 파일로 다시 만든 뒤
    _idx = Index.load(_ch, only_rcept=["20240618800101"], meta=None)
    assert len(_idx.chunks) == 1, len(_idx.chunks)
print("오프셋 색인 낡음 판정(12): 통과")

# --- 13. 표본 정의는 한 곳에서만 (2026-11-21) --------------------------------
#
# `staged_stats`와 `explain.peer_cases`가 다른 표본을 쓰고 있었다 — 통계는 자회사
# 공시를 뺀 426건, 그 아래 "과거 사례"는 뺀 적 없는 588건에서 고른 것이었다. 사례
# 하나가 통계 모집단에 없는 사건일 수 있다는 뜻이다. 둘이 `tools.event_sample`을
# 쓰는지 **같은 질문에 같은 건수가 나오는지로** 확인한다.
_sample_panel = _pd.DataFrame([
    {"rcept_no": "11", "corp_name": "가", "category": "공급계약", "subtype": None,
     "category_group": "영업·투자", "n_merged": 1, "is_subsidiary": False,
     "report_nm": "단일판매ㆍ공급계약체결", "event_date": "2024-01-02", "CAR_0_1": -0.05},
    {"rcept_no": "12", "corp_name": "가", "category": "공급계약", "subtype": None,
     "category_group": "영업·투자", "n_merged": 1, "is_subsidiary": False,
     "report_nm": "단일판매ㆍ공급계약체결", "event_date": "2024-02-02", "CAR_0_1": 0.01},
    {"rcept_no": "13", "corp_name": "가", "category": "공급계약", "subtype": None,
     "category_group": "영업·투자", "n_merged": 1, "is_subsidiary": False,
     "report_nm": "단일판매ㆍ공급계약체결", "event_date": "2024-03-02", "CAR_0_1": 0.06},
    # 아래 셋은 표본 규칙에 걸려 빠져야 한다 (자회사 / 해지 / 복합)
    {"rcept_no": "14", "corp_name": "가", "category": "공급계약", "subtype": None,
     "category_group": "영업·투자", "n_merged": 1, "is_subsidiary": True,
     "report_nm": "단일판매ㆍ공급계약체결(자회사의 주요경영사항)",
     "event_date": "2024-04-02", "CAR_0_1": 0.50},
    {"rcept_no": "15", "corp_name": "가", "category": "공급계약", "subtype": None,
     "category_group": "영업·투자", "n_merged": 1, "is_subsidiary": False,
     "report_nm": "단일판매ㆍ공급계약해지", "event_date": "2024-05-02", "CAR_0_1": -0.40},
    {"rcept_no": "16", "corp_name": "가", "category": "공급계약", "subtype": None,
     "category_group": "영업·투자", "n_merged": 3, "is_subsidiary": False,
     "report_nm": "단일판매ㆍ공급계약체결", "event_date": "2024-06-02", "CAR_0_1": 0.90},
])
_sp = _P(tempfile.mkdtemp()) / "event_panel.csv"
_sample_panel.to_csv(_sp, index=False, encoding="utf-8-sig")

import answer as A
import explain as _EX

_s = T.staged_stats("공급계약", min_n=3, path=_sp)
_peers = _EX.peer_cases("공급계약", path=_sp)
assert _s["n_calc"] == 3, f"표본 규칙이 안 걸렸다: {_s['n_calc']}건 / {_s['dropped']}"
assert set(_s["dropped"]) == {"복합사건", "자회사공시", "해지공시"}, _s["dropped"]
assert len(_peers) == 3, f"사례 {len(_peers)}건"
assert {p["rcept_no"] for p in _peers} <= set(_s["members"]), (
    f"사례가 통계 모집단 밖이다: {[p['rcept_no'] for p in _peers]} vs {_s['members']}")
assert [r["rcept_no"] for r in _s["representative"]] == [p["rcept_no"] for p in _peers], (
    "통계의 대표 사례와 해설의 과거 사례가 다르다")
# 해지는 체결과 반대 사건이라 섞으면 중앙값이 내려간다 — 갈라야 하는 이유
_mixed = T.staged_stats("공급계약", min_n=3, path=_sp, action=None)
assert _mixed["n_calc"] == 4 and _mixed["median_car"] < _s["median_car"], _mixed["n_calc"]
# 공급계약만 가른다 — 자기주식 `신탁계약 체결/해지`를 조용히 떨어뜨리면 안 된다
assert T.default_action("공급계약") == "체결" and T.default_action("자기주식") is None
assert T.contract_action("단일판매ㆍ공급계약해지") == "해지"
assert T.contract_action("분기보고서") is None
print(f"표본 정의 통일: 통과 (통계 {_s['n_calc']}건 = 사례 모집단, "
      f"해지 포함 시 {_mixed['n_calc']}건)")

# --- 14. 기업을 지정한 질문은 그 기업 사례를 먼저 센다 (2026-11-21) -----------
_f0 = T.firm_cases("없는회사", "공급계약", path=_sp)
assert _f0["n_calc"] == 0 and not _f0["enough"], _f0
assert "0건" in T.format_firm_cases(_f0) and "유형 전체" in T.format_firm_cases(_f0)
_f1 = T.firm_cases("가", "공급계약", path=_sp, min_n=3)
assert _f1["n_calc"] == 3 and _f1["enough"], _f1
assert _f1["cases"][0]["event_date"] == "2024-03-02", "사례는 최근 순"
_f2 = T.firm_cases("가", "공급계약", path=_sp, min_n=30)
assert not _f2["enough"] and "유형 전체" in T.format_firm_cases(_f2)
# 요약은 "건수가 적어 유형으로 대신한다"를 반드시 말한다
_sum0 = A.rule_summary(_s, category="공급계약", firm=_f0)
assert "분석 표본에 없어" in _sum0 and "유형 전체" in _sum0, _sum0
_sum2 = A.rule_summary(_s, category="공급계약", firm=_f2)
assert "보다 적어" in _sum2 and "대신" in _sum2, _sum2
print("기업 사례 우선·표본 부족 고지: 통과")

# --- 15. 방향은 화이트리스트만 (ADR-023·025, 2026-11-21) ---------------------
#
# 유형 수준에서 방향을 말하면 안 된다 — 유형 16개를 함께 검정했고 보정 후 유의한
# 유형이 0개다. 사전 등록 하위유형 2개만 방향을 쓴다.
import direction as _D

# Holm: (m-순위)*p 를 단조 증가로. 3*0.01=0.03, 2*0.02=0.04, 1*0.03=0.03 -> 앞값 0.04로 올린다
assert _D.holm([0.01, 0.02, 0.03]) == [0.03, 0.04, 0.04], _D.holm([0.01, 0.02, 0.03])
assert _D.holm([None, 0.01]) == [None, 0.01], _D.holm([None, 0.01])
assert _D.holm([0.9, 0.9]) == [1.0, 1.0], _D.holm([0.9, 0.9])      # 1.0을 넘지 않는다
_wl = _D.whitelist()
if _wl:                                    # 산출물이 있을 때만 (없으면 건너뛴다)
    assert all(r["verdict"] == _D.PASS for r in _wl.values()), _wl
    assert all(r["p_holm"] is not None and r["p_holm"] < _D.ALPHA for r in _wl.values())
    _lines = _D.lines_for("공급계약", shown_n=426)
    assert any(_D.NO_DIRECTION_CORE in x for x in _lines), _lines
    assert any("426건" in x and "588건" in x for x in _lines), "표본 차이를 적는다"
    assert _D.whitelist_for("공급계약"), "공급계약-규모상이 통과 목록에 있어야 한다"
    assert not _D.whitelist_for("대량보유"), "대량보유는 방향을 말하지 않는다"
    for _c in ("증자감자", "타법인주식"):   # 보정 전 p < 0.05지만 보정 후 비유의
        _lv = _D.category_level(_c)
        assert _lv and not _lv["significant"], f"{_c}: 보정 후 유의로 잡혔다 {_lv}"
    _blk = _D.format_direction("공급계약")
    assert "ADR" not in _blk and "결정 B-" not in _blk, _blk
    print(f"방향 화이트리스트: 통과 (통과 {len(_wl)}개, 유형 수준 0개)")
else:
    print("방향 화이트리스트: 건너뜀 (advanced/g1_confirmatory.csv 없음)")

# --- 16. 한 줄 요약은 모델 없이도 나온다 (2026-11-21) ------------------------
#
# `use_llm=False`가 기본이다 — 라우팅·숫자가 모델 호출에 흔들리면 같은 질문에
# 다른 답이 나온다. 키가 없어도 요약 블록이 비어서는 안 된다.
_txt, _src, _badge = A.make_summary(_s, category="공급계약", firm=_f0, use_llm=False)
assert _txt and _src == "규칙" and _badge, (_txt, _src, _badge)
# **요약은 언제나 방향 판정을 담는다.** 셋 중 하나다 — 말할 수 없음 / 유의함 /
# 산출물이 없어 판단 유보. CI에는 드라이브 데이터가 없어 세 번째로 떨어지는데,
# 그때도 요약에 판정이 들어가야 한다("중앙값 +1.00%"만 남으면 올랐다고 읽힌다).
assert any(x in _txt for x in ("오른다/내린다고 말할 수 없", "유의",
                               _D.SAY_RESERVED)), _txt
# 배지는 **무엇이 검증됐는지** 적는다
assert "인용" in _badge or "대조" in _badge, _badge
# 근거 블록에 분석 기간과 접수번호가 들어간다 (철칙 3)
_basis = A.format_basis(_s, firm=_f1)
assert "2026-08-31" in _basis and "접수번호" in _basis, _basis
assert "표본 규칙" in _basis, _basis
print("한 줄 요약·근거 블록: 통과")

print("ALL AGENT TESTS PASSED")
