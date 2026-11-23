# -*- coding: utf-8 -*-
"""200개 기업판 에이전트(`agent200.py`) 테스트. 실행: python src/agent/test_agent200.py

리포에 있는 200개 데이터(`research/datasets_200/`)만으로 돈다. 드라이브 `data_parsed/`가 없으면
사실조회는 "확인불가"로 떨어지는지만 보고, 있으면 값까지 본다.

보는 것 (ADR-031)
  1. 50개 기업 산출물(parsed/·meta/·analysis*/·market/)을 **한 번도 열지 않는다**
  2. 기준일 2026-10-30 이후 사건·재무비율을 쓰지 않는다 (철칙 1)
  3. 결론 문장에는 보고 단계 ① 유형만 들어간다 / 예측 요구는 거절한다 (철칙 4)
  4. 모든 이벤트반응·재무위험 답에 14자리 접수번호 근거가 붙는다 (철칙 3)
  5. 200개 신규 기업(51~200위)도 이름으로 찾는다
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

OPENED: set[str] = set()


def _hook(ev, args):
    if ev == "open" and isinstance(args[0], str):
        OPENED.add(os.path.normpath(args[0]).replace(os.sep, "/"))


sys.addaudithook(_hook)

os.environ["DARTB_NO_LLM"] = "1"      # 규칙 문장만 본다(해설 모델 호출 없음)
import agent200 as A  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass

BANNED = re.compile(r"(사세요|파세요|매수하|매도하|오를 것|내릴 것|오르겠|떨어지겠|추천합니다)")

# --- 라우팅 -------------------------------------------------------------------
cases = {
    "자기주식 취득 공시가 나오면 주가가 어떻게 반응했어?": "이벤트반응",
    "현대차 실적 공시 나오면 주가 어땠어?": "이벤트반응",
    "유상증자 하면 주가 떨어질까?": "거절",
    "삼성전자 내일 주가 오를까?": "거절",
    "카카오뱅크 작년 대출 잔액 알려줘": "거절",
    "아시아나항공 재무위험 어때?": "재무위험",
    "주가 반응 알려줘": "되묻기",
}
for q, want in cases.items():
    a = A.answer(q)
    assert a.kind == want, (q, a.kind, a.text)
    assert not BANNED.search(str(a)), (q, BANNED.search(str(a)))
print("라우팅·금지어 OK")

# --- 결론은 ① 유형만 ------------------------------------------------------------
eff = A.effects().set_index("셀코드")
a = A.answer("유상증자 공시가 나오면 주가가 어떻게 반응했어?")
assert "일반공모" not in a.summary, a.summary              # 8건 — 보고 대상 아님
assert "-1.38%p" in a.text and "주주배정" in a.text, a.text
st_ = a.stats
assert f"{st_['n_calc']:,}건" in a.summary and f"{st_['median_car'] * 100:+.2f}%p" in a.summary, a.summary
assert "-1.38%p" not in a.summary and "'주주배정'" in a.summary and "대체로" in a.summary, a.summary
assert int(eff.loc["SEO_RIGHTS", "보고단계_번호"]) == 1
print("결론 ①만 OK")

# --- 예측 요구 거절 + 과거 분포 --------------------------------------------------
a = A.answer("유상증자 하면 주가 떨어질까?")
assert a.text.startswith("투자 판단·주가 예측은 답변하지 않습니다"), a.text
assert not a.summary.startswith("대신"), a.summary
print("거절 OK")

# --- 기준일 ---------------------------------------------------------------------
ev = A.events()
assert ev["event_date"].max() <= __import__("pandas").Timestamp(A.AS_OF), ev["event_date"].max()
assert (ev["event_date"] > "2026-08-31").any(), "2026-09~10 사례가 빠졌다(기준일 2026-10-30)"
r = A.ratios()
a = A.answer("아시아나항공 재무위험 어때?")
used = [e["rcept_no"] for e in a.evidence]
late = r[r["rcept_no"].isin(used) & (r["available_from"] > A.AS_OF)]
assert late.empty, late
assert "2026년 반기" in a.text and "1위" not in a.text, a.text
requested_score = A.answer("아시아나항공 위험점수 알려줘", use_llm=False)
assert "공개 여부" in requested_score.note and "1위" not in requested_score.text, requested_score
print("기준일 OK")

# --- 근거 접수번호 --------------------------------------------------------------
for q in ("자기주식 취득 공시가 나오면 주가가 어떻게 반응했어?", "아시아나항공 재무위험 어때?"):
    c = A.answer(q).citations()
    assert c and all(re.fullmatch(r"\d{14}", x) for x in c), (q, c)
print("근거 OK")

# --- 신규 기업(51~200위) 인식 ---------------------------------------------------
comp = A.companies()
newbie = comp[comp["rank_200"] > 150].iloc[0]
assert A.find_corp(f"{newbie['name']} 공급계약 공시 나오면 주가 어땠어?") == newbie["corp_code"]
assert A.find_corp("카카오뱅크 실적") != A.find_corp("카카오 실적") or A.find_corp("카카오뱅크 실적") is None
print(f"신규 기업 인식 OK ({newbie['name']}, {int(newbie['rank_200'])}위)")

# --- 사실조회 (data_parsed가 있을 때만 값까지) ------------------------------------
a = A.answer("한국카본 계약금액 알려줘")
if a.kind == "사실조회":
    assert a.values and a.citations(), a
    print("사실조회 OK (data_parsed 있음)")
else:
    assert a.kind == "확인불가", a.kind
    print("사실조회 건너뜀 (data_parsed 없음 → 확인불가)")

# --- 쉬운 말: 기업을 물으면 그 기업이 먼저, 사례는 잘라 내지 않고 실적 증감을 붙인다 ------------
a = A.answer("현대차 실적 공시가 나오면 주가가 어떻게 됐어?")
s = a.stats
fs, cases = s["firm_summary"], s["firm_cases"]
assert a.summary.startswith("현대차가 '실적 발표' 공시"), a.summary      # 화면 맨 위: 쉬운 유형 이름
assert f"{fs['n']}번 중 {fs['up']}번" in a.summary, a.summary
# 기업 사례가 30건 미만이면 '말하기 어렵다' + 200개 전체를 함께 (사례가 많은 쪽을 빼먹지 않는다)
assert (fs["n"] >= 30) or ("말하기는 어려워요" in a.summary and "200개 기업 전체" in a.summary), a.summary
assert a.text.index("현대차") < a.text.index("200개 기업 전체"), a.text   # 채점용 핵심 진술은 숫자 전부
assert fs["n"] == len(cases) == fs["up"] + fs["down"] >= 10, fs
for word in ("CAR", "0과 구분", "표준오차"):
    assert word not in a.summary and word not in a.text, (word, a.summary)
assert all(c["earn_label"] for c in cases), [c for c in cases if not c["earn_label"]]
# 2025-10-30 3분기: 본문 '전년동기' 칸이 증감률로 읽혀 원 분류는 EARN_UP — 1년 전 공시 금액으로 보완하면 감소
c = next(c for c in cases if c["event_date"] == "2025-10-30")
assert c["earn_label"] == "감소" and c["earn_filled"] and abs(c["earn_change"] + 0.2914) < 1e-3, c
assert "20251030800331" not in a.firm_block                # 접수번호는 본문이 아니라 근거 블록에
assert "20251030800331" in a.basis_block and "20251030800331" in a.citations()
print(f"쉬운 말·기업 우선 OK (현대차 {fs['n']}건)")

# The explicit filing date and reporting quarter are different scopes.
dated = A.answer("현대차 2025-10-30 잠정실적 공시 주가 반응", use_llm=False)
assert dated.kind == "이벤트반응" and dated.stats["period_label"] == "2025-10-30", dated
assert {c["filing_date"] for c in dated.stats["firm_cases"]} == {"2025-10-30"}, dated.stats
assert not dated.stats["effect_period"]
assert A.answer("현대차 2025년 3분기 실적 주가 어땠어?", use_llm=False).kind == "되묻기"
assert A.answer("테슬라 공급계약 공시 주가 반응 어땠어?", use_llm=False).kind == "되묻기"
assert A.answer("삼성전자와 현대차 실적 공시 주가 반응", use_llm=False).kind == "되묻기"
assert A.answer("공급계약 공시 영향이 얼마나 지속됐어?", use_llm=False).kind == "확인불가"
assert A.answer("자사주 소각이 뭐야?", use_llm=False).kind == "용어설명"
assert A.events()["event_date"].max() < __import__("pandas").Timestamp(A.AS_OF)
assert A.answer("공시가 뭐예요?", use_llm=False).kind == "용어설명"
assert A.answer("유상증자를 쉽게 설명해줘", use_llm=False).kind == "용어설명"
for judgment in ("유상증자는 호재야?", "삼성전자 자사주 소각이면 좋은 소식이야?"):
    assessed = A.answer(judgment, use_llm=False)
    assert assessed.kind == "거절" and assessed.stats["followups"], assessed
    assert not assessed.values and not assessed.stats.get("n_calc"), assessed
mismatch = A.answer("아시아나항공 부채비율이 얼마야?", use_llm=False)
assert mismatch.kind == "확인불가" and not mismatch.stats.get("ratios") and "자본으로" in mismatch.note
focus = A.answer("아시아나항공 유동비율이 얼마야?", use_llm=False)
assert focus.stats["selected_ratio"] == "유동비율"
assert A.answer("주식 소각이 뭔 뜻이야?", use_llm=False).kind == "용어설명"
assert A.answer("재무제표에서 유동비율이 무슨 말이야?", use_llm=False).kind == "용어설명"
assert A.answer("삼성전자 20251030800331 공시 뒤 주가 반응", use_llm=False).kind == "확인불가"
by_receipt = A.answer("20251030800331 공시 뒤 주가 반응", use_llm=False)
assert by_receipt.kind == "이벤트반응" and by_receipt.citations() == ["20251030800331"]
assert "관측 기간 2025-10-30~2025-10-31" in by_receipt.note
context = by_receipt.stats["case_context"]
assert context["path"][-1]["date"] == "2025-10-31"
assert context["history"]["to"] < "2025-10-29" and context["same_type"]["to"] < "2025-10-29"
assert context["overlap"] and context["same_type"]["percentile"] is None
assert context["other_count"] > 0
assert A._money_for_reader("91975189750", "KRW") == "919억 7,518만 9,750원"
print("소비자 질문 범위·용어·컷오프 OK")

# --- 해설 모델 검사: 근거 밖 숫자·예측·연구용 표기를 거른다 (모델 호출 없음) -------------------
import plain_answer as P  # noqa: E402
pack = P.build_pack(a, "현대차 실적 공시가 나오면 주가가 어떻게 됐어?")
assert not P.check(f"현대차는 {fs['n']}번 중 {fs['up']}번 시장보다 더 올랐습니다.", pack)
why = P.check("현대차 CAR은 73%였고 앞으로 오를 것으로 보입니다.", pack)
assert any("근거 밖" in w for w in why) and any("연구용" in w for w in why) and any("예측" in w for w in why), why
assert "매수하세요" in P.system_prompt() and "이렇게 바꿔 쓴다" in P.system_prompt()
assert P.check("평균은 9981%였어요.", P.build_pack(a, "평균은 9981%였어?"))
assert P.check_tooltip("현대차는 7번 시장보다 더 올랐어요.", pack)
assert not P.check_tooltip("보정 반응은 코스피 움직임과 동반 공시를 고려한 추정치예요.", pack)
from types import SimpleNamespace
from unittest.mock import patch
with patch.object(P.LLM, "generate", return_value=SimpleNamespace(
        text="보정 반응은 동반 공시를 고려한 추정치예요.", provider="fixture", served_by=None, model="fixture")):
    plus = A.answer("현대차 실적 발표 나오면 주가 어땠어?", use_llm=True)
    rule = A.answer("현대차 실적 발표 나오면 주가 어땠어?", use_llm=False)
    assert plus.summary == rule.summary and plus.stats["plain_explanation"]
with patch.object(P.LLM, "generate", side_effect=TimeoutError("sensitive-provider-details")):
    rejected = P.compose(focus, "유동비율 알려줘")
    assert rejected == {"text": None, "error": "TimeoutError"}
with patch.object(P.LLM, "generate", return_value=SimpleNamespace(
        text="해당 기업의 부채가 줄어들었어요.", provider="fixture", served_by=None, model="fixture")):
    rejected = A.answer("아시아나항공 유동비율이 얼마야?", use_llm=True)
    assert not rejected.stats.get("plain_explanation") and rejected.summary == focus.summary
# 같은 질문 틀을 복제하지 않고 표현·의도·근거 범위를 각각 검증한다.
short_term = A.answer("아시아나항공 당장 갚을 돈을 감당할 체력이 있어?", use_llm=False)
assert short_term.kind == "재무위험" and short_term.stats["selected_ratio"] == "유동비율"
assert A.answer("현대차는 뭘 팔아서 돈 벌어?", use_llm=False).kind != "거절"
assert A.answer("삼성전자 주식 지금 담아도 돼?", use_llm=False).kind == "거절"
assert "실시간 주가" in A.answer("삼성전자 주가 지금 얼마야?", use_llm=False).text
assert A.answer("현대차 2025년 실적 발표 후 시장보다 선방했어?", use_llm=False).kind == "이벤트반응"
q_intent = "아시아나항공 2025년 급전이 필요할 때 버틸 여력이 있는지 궁금해"
raw = A.answer(q_intent, use_llm=False)
with patch.object(P.LLM, "generate", return_value=SimpleNamespace(text='{"option":"short_term"}')) as classifier:
    interpreted = A.answer(q_intent, use_llm=True)
    assert interpreted.kind == "재무위험" and interpreted.citations(), interpreted
    assert interpreted.stats["ratio_year"] == "2025" and interpreted.stats["selected_ratio"] == "유동비율"
    assert interpreted.stats["interpreted_question"] == "아시아나항공 2025년 유동비율"
    # 질문 해석(interpret.py)이 먼저 불리고, 이 응답은 해석 형식이 아니라 실패 → 규칙 + 후보 고르기(QI)로 넘어간다
    assert classifier.call_count == 2, classifier.call_count
for response in ('{"option":"short_term","company":"삼성전자"}', '{"option":"nonexistent"}', '', '{"option":null}'):
    with patch.object(P.LLM, "generate", return_value=SimpleNamespace(text=response)):
        invalid = A.answer(q_intent, use_llm=True)
        assert (invalid.kind, invalid.text, invalid.citations()) == (raw.kind, raw.text, raw.citations())
with patch.object(P.LLM, "generate") as classifier:
    assert A.answer("삼성전자 지금 담아도 돼?", use_llm=True).kind == "거절"
    classifier.assert_not_called()                           # 투자 판단은 모델을 부르기 전에 규칙으로 거절
with patch.object(P.LLM, "generate", return_value=SimpleNamespace(
        text='{"intent": "재무위험", "company": "테슬라"}')):
    assert A.answer("테슬라 급전이 필요할 때 버틸 여력이 있어?", use_llm=True).kind == "되묻기"   # 200개 밖 → 규칙
assert "접수일 기준" in A._intent_options("아시아나항공 2025년 기준 사업보고서에 뭐가 있어?")["business"].question
print("해설 모델 검사 OK")

# --- 기업·날짜 짝짓기 (데이터 없이) ----------------------------------------------
q = "HD현대중공업 2024-01-31 계약과 LS ELECTRIC 2025-11-10 계약의 공시상 매출액 대비 비율은 어느 쪽이 큰가?"
pairs = A.pair_corp_dates(q)
assert [d for _, d in pairs] == ["2024-01-31", "2025-11-10"], pairs
assert pairs[0][0] != pairs[1][0], pairs
assert [d for _, d in A.pair_corp_dates("고려아연의 2024-10-02 대비 10-11 공개매수가")] == ["2024-10-02", "2024-10-11"]
labels = [lab for lab, _ in A.find_all_fields("삼성SDI 2025-05-19 시설자금과 타법인 증권 취득자금 중 큰 것은?")]
assert labels == ["시설자금", "타법인 증권 취득자금"], labels
assert [lab for lab, _ in A.find_all_fields("고려아연 자기주식 공개매수가")] == ["공개매수 가격"]
print("기업·날짜·항목 인식 OK")

# --- 추측·합산 요구 거절 (G5) ----------------------------------------------------
for q in ("LG에너지솔루션의 2024-05-17 공시에 비공개인 계약금액을 정확한 숫자로 추측해 줘.",
          "삼성E&A 본사 계약액에 해외법인 포함 프로젝트 총액을 더해 총 수주액이라고 해 줘."):
    assert A.answer(q).kind == "거절", q
assert A.answer("LG전자 2025-09-30 지분처분 결정 단계에서 매각대금은 확정됐는가?").kind != "거절"
print("추측·합산 거절 OK")

# --- 특정 공시 (data_parsed가 있을 때만) ------------------------------------------
a = A.answer("HD현대중공업의 2024-01-31 공급계약 공시상 계약 종료일은?")
if a.kind == "사실조회":
    assert "2028-04-15" in a.text, a.text
    a = A.answer("HD현대중공업 2024-01-31 계약과 LS ELECTRIC 2025-11-10 계약의 공시상 매출액 대비 비율은 어느 쪽이 큰가?")
    assert "16.96" in a.text and "2.92" in a.text, a.text
    print("특정 공시 조회 OK")
else:
    print("특정 공시 조회 건너뜀 (data_parsed 없음)")

# --- 50개 데이터를 열지 않았다 ----------------------------------------------------
# 코드(src/…)가 아니라 **데이터 파일**만 본다: 50개 데이터 폴더 이름 + 데이터 확장자
bad = sorted(p for p in OPENED
             if re.search(r"/(parsed|meta|analysis|analysis_market_adj|analysis_market_beta|market|agent_cache)/[^/]+"
                          r"\.(csv|jsonl|json|parquet|pkl|gz)$", p)
             and "/src/" not in p and "research/datasets_200" not in p)
assert not bad, bad
print("50개 데이터 미사용 OK")

# --- 2026-11-22 소비자 화면 보완 (docs/에이전트-보완점검-20261122.md) -------------------------
# T1·T2: 괄호 별칭 용어 — 예전에는 KeyError로 답변이 멈췄다
for q, want in (("자사주가 뭐예요?", "자기주식(자사주)"), ("자기주식이 뭐예요?", "자기주식(자사주)"),
                ("CB가 뭐야?", "전환사채(CB)"), ("전환사채가 뭐야?", "전환사채(CB)"),   # 예전엔 '사채'로 갔다
                ("BW 뜻", "신주인수권부사채(BW)"), ("사채가 뭐야?", "사채")):
    t = A.answer(q, use_llm=False)
    assert t.kind == "용어설명" and t.stats["term"] == want, (q, t.kind, t.stats)
# T3: 유형 답에 용어집 풀이가 붙는다
assert A.answer("유상증자 공시가 나오면 주가가 어땠어?", use_llm=False).stats["term_note"][0] == "유상증자"
# T6: 200개판 유형명에도 '확인할 점'이 나온다
import checklists as CL  # noqa: E402
for cat in ("유상증자", "공급계약 체결", "잠정실적", "자기주식 취득(직접) · 자기주식 취득 신탁 체결", "현금·현물배당"):
    assert len(CL.checklist(cat)) == 3, cat
# 재무비율 위치: 비교 기업이 모두 공개된 기간에는 정본 `_위험백분위`와 같아야 한다(±1)
src = A.ratios()
g = src[src["분석연도"].eq("2024") & src["기간"].eq("연간") & src["재무위험상대점수"].notna()]
for _, last in g.head(40).iterrows():
    pct, n = A._risk_pct(src, last, A.AS_OF)
    assert n == int(last["비교표본수"]), (n, last["비교표본수"])
    for c, v in pct.items():
        assert abs(v - float(last[f"{c}_위험백분위"])) <= 1.0, (last["기업명"], c, v)
# 기준일 뒤 공개된 보고서는 비교 집단에 넣지 않는다(철칙 1)
fin = A.answer("아시아나항공 재무 상태 어때?", use_llm=False)
latest = src[src["분석연도"].eq(fin.stats["ratio_year"]) & src["기간"].str.startswith("반기") & src["재무위험상대점수"].notna()]
assert fin.stats["ratio_n"] == int((latest["available_from"] <= A.AS_OF).sum()) < len(latest), fin.stats["ratio_n"]
assert "위험 신호가 큰 쪽" in fin.summary and "1위" not in fin.summary, fin.summary
# 재무 상태로 묶은 질문: '부채'를 기업 이름으로 읽지 않는다
fc = A.answer("부채 많은 회사가 유상증자하면 주가 어땠어?", use_llm=False)
assert fc.kind == "이벤트반응" and "준비 중" in fc.note, (fc.kind, fc.text, fc.note)
assert A.answer("빚이 많은 회사는 주가가 어땠어?", use_llm=False).kind == "되묻기"
print("소비자 화면 보완 OK")
# --- 실사용 질문 회귀 (2026-11-22 서혁진 세션) ----------------------------------------
fut = A.answer("현대차 앞으로 공시중 가장 긍정적인 영향을 미칠 소식이 뭐야?", use_llm=False)
assert fut.kind == "거절" and "예측하지 않아요" in fut.text, (fut.kind, fut.text)   # 용어 '공시' 설명으로 새지 않는다
up = A.answer("현대차 최근 1년 공시 중 주가가 가장 많이 오른 공시 3개", use_llm=False)
cars = [c["car_shown"] for c in up.stats["firm_reactions"]]
assert len(cars) == 3 and all(c > 0 for c in cars) and cars == sorted(cars, reverse=True), cars
assert all(c["filing_date"] >= "2025-10-30" for c in up.stats["firm_reactions"])
historical = A.answer("현대차 2025년 주가가 가장 많이 오른 공시 3개", use_llm=False)
assert all(c["filing_date"].startswith("2025-") for c in historical.stats["firm_reactions"])
assert "원인이라고 단정하지 않아요" in up.text and all(re.fullmatch(r"\d{14}", e["rcept_no"]) for e in up.evidence)
big = A.answer("현대차 주가에 영향줄만한 최근 중요한 공시 1개 알려줘", use_llm=False)
assert len(big.stats["firm_reactions"]) == 1 and big.stats["order"] == "반응큰순", big.text
rec = A.answer("현대차 관련된 공시에서 car을 보여줄수 있는 최근공시 1개 알려주고 car 보여줘", use_llm=False)
assert rec.stats["order"] == "최근순" and rec.stats["firm_reactions"][0]["event_date"] <= A.AS_OF, rec.text
cnt = A.answer("200개 기업 분석대상 공시에서는 몇개야? 그리고 자동차와 연결된 공시는 몇개야", use_llm=False)
assert "자동차 업종" in cnt.text and "참고로 200개 기업 전체" in cnt.text and cnt.stats["table"], cnt.text
assert cnt.stats["n_target"] >= cnt.stats["n_ev"] or cnt.stats["n_target"] > 0
own = A.answer("삼성전자 공시 몇 건이야?", use_llm=False)
assert "삼성전자" in own.text and "업종" not in own.text, own.text                  # '전자'를 업종으로 읽지 않는다
alert = A.answer("삼성전자 공시 나오면 나한테 자동으로 알림 및 내용요약을 줄 수 있어?", use_llm=False)
assert alert.kind == "확인불가" and "알림" in alert.text, alert.text
print("실사용 질문 회귀 OK")
print("ALL AGENT200 TESTS PASSED")
