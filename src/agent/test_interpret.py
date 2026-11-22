# -*- coding: utf-8 -*-
"""질문 해석(`interpret.py`)과 그 결과로 가는 경로(`agent200._answer_plan`) 테스트.
실행: python src/agent/test_interpret.py   (pytest로도 돈다)

**API 키 없이 돈다.** 모델 호출(`llm.generate`)을 가짜로 바꿔 정해진 JSON을 돌려준다.

보는 것
  1. 목록 밖 값(지어낸 유형·항목·200개 밖 기업)은 버리고, 그 경우 규칙 답으로 떨어진다
  2. 거절(투자 판단·범위 밖)은 모델을 **부르기 전에** 규칙으로 정한다 — 모델이 거절을 풀 수 없다
  3. '기업공시반응'은 이미 계산된 CAR을 고르기만 하고, 근거 접수번호(14자리)가 붙는다
  4. 반응큰순은 기준일 전 1년 안에서만 고르고, 원인이라고 단정하지 않는다는 문장이 붙는다
  5. 모델 응답이 깨져도(JSON 아님·호출 실패) 규칙 답이 나간다
"""
from __future__ import annotations

import os
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ.pop("DARTB_NO_LLM", None)

import agent200 as A  # noqa: E402
import interpret as IP  # noqa: E402
import llm as LLM  # noqa: E402


class FakeLLM:
    """llm.generate 대신. 부른 횟수를 센다."""

    def __init__(self, text: str | Exception):
        self.text, self.calls = text, 0

    def __call__(self, prompt, **kw):
        self.calls += 1
        if isinstance(self.text, Exception):
            raise self.text
        return LLM.LLMResult(text=self.text, provider="fake", model="fake", effort="low")


def ask(question: str, reply) -> tuple:
    fake = FakeLLM(reply)
    orig = LLM.generate
    LLM.generate = fake
    try:
        import plain_answer as PA
        orig_compose, PA.compose = PA.compose, (lambda a, q, **k: None)   # 요약 재작성은 여기서 보지 않는다
        try:
            return A.answer(question, use_llm=True), fake
        finally:
            PA.compose = orig_compose
    finally:
        LLM.generate = orig


RCEPT = re.compile(r"\d{14}")


class Interpret(unittest.TestCase):
    def test_목록_밖_값은_버린다(self):
        p = IP.validate({"intent": "항목조회", "company": "현대차", "type": "지어낸유형", "field": "지어낸항목",
                         "year": 1999, "n": 999, "order": "아무순"})
        self.assertIsNone(p["type"])
        self.assertIsNone(p["field"])
        self.assertIsNone(p["year"])
        self.assertEqual(p["n"], 20)
        self.assertEqual(p["order"], "최근순")
        self.assertIsNone(IP.validate({"intent": "주가예측", "company": "현대차"}))

    def test_코드블록_JSON도_읽는다(self):
        self.assertEqual(IP.parse('```json\n{"intent": "재무위험"}\n```'), {"intent": "재무위험"})
        self.assertIsNone(IP.parse("모르겠습니다"))

    def test_최근_공시_반응(self):
        a, fake = ask("현대차 관련 공시에서 car 보여줄 수 있는 최근 공시 1개 알려주고 car 보여줘",
                      '{"intent": "기업공시반응", "company": "현대차", "n": 1, "order": "최근순"}')
        self.assertEqual(fake.calls, 1)
        rows = a.stats["firm_reactions"]
        self.assertEqual(len(rows), 1)
        self.assertIn("코스피 대비 반응", a.text)
        self.assertTrue(RCEPT.fullmatch(a.evidence[0]["rcept_no"]))
        self.assertLessEqual(rows[0]["event_date"], A.AS_OF)            # 기준일 이후 사건 없음(철칙 1)
        self.assertIn("질문을 이렇게 이해했어요", a.note)

    def test_반응_큰_순은_최근_1년이고_원인을_단정하지_않는다(self):
        a, _ = ask("현대차 주가에 영향 줄 만한 최근 중요한 공시 1개 알려줘",
                   '{"intent": "기업공시반응", "company": "현대차", "n": 3, "order": "반응큰순"}')
        rows = a.stats["firm_reactions"]
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r["event_date"] > "2025-10-30" for r in rows))
        cars = [abs(r["car_shown"]) for r in rows]
        self.assertEqual(cars, sorted(cars, reverse=True))
        self.assertIn("원인이라고 단정하지 않습니다", a.text)

    def test_유형_세부로_좁힌다(self):
        a, _ = ask("현대차 실적 나빴을 때 주가 어땠어",
                   '{"intent": "이벤트반응", "company": "현대차", "type": "잠정실적", "detail": "감소"}')
        self.assertEqual(a.kind, "이벤트반응")
        self.assertEqual(a.scope["cells"], ["EARN_DN"])

    def test_투자판단은_모델을_부르지_않고_거절(self):
        a, fake = ask("현대차 지금 사도 돼?", '{"intent": "기업공시반응", "company": "현대차"}')
        self.assertEqual(fake.calls, 0)
        self.assertEqual(a.kind, "거절")

    def test_금융업은_모델을_부르지_않고_거절(self):
        a, fake = ask("카카오뱅크 재무 현황 알려줘", '{"intent": "재무위험", "company": "카카오뱅크"}')
        self.assertEqual(fake.calls, 0)
        self.assertEqual(a.kind, "거절")

    def test_200개_밖_기업이면_규칙_답(self):
        a, fake = ask("에이비씨전자 최근 공시 반응", '{"intent": "기업공시반응", "company": "에이비씨전자"}')
        self.assertEqual(fake.calls, 1)
        self.assertNotIn("firm_reactions", a.stats or {})

    # ── 2026-11-22 실사용에서 어긋난 질문들 (회귀) ─────────────────────────────
    def test_미래_호재_질문은_모델_전에_거절(self):
        for q in ("현대차 앞으로 공시중 가장 긍정적인 영향을 미칠 소식이 뭐야?",
                  "삼성전자 호재가 될 공시 뭐야?"):
            a, fake = ask(q, '{"intent": "기업공시반응", "company": "현대차", "order": "반응큰순"}')
            self.assertEqual(fake.calls, 0, q)
            self.assertEqual(a.kind, "거절", q)

    def test_긍정적이었던_공시는_오른_순(self):
        a, _ = ask("현대차 최근 1년 공시 중 주가에 가장 좋았던 공시 3개",
                   '{"intent": "기업공시반응", "company": "현대차", "n": 3, "order": "상승큰순"}')
        cars = [r["car_shown"] for r in a.stats["firm_reactions"]]
        self.assertTrue(all(c > 0 for c in cars))
        self.assertEqual(cars, sorted(cars, reverse=True))

    def test_건수_질문(self):
        a, _ = ask("200개 기업 분석대상 공시에서는 몇개야? 그리고 자동차와 연결된 공시는 몇개야",
                   '{"intent": "데이터현황", "sector": "자동차"}')
        self.assertIn("자동차 업종", a.text)
        self.assertIn("참고로 200개 기업 전체", a.text)
        self.assertTrue(a.stats["table"])

    def test_건수_질문_규칙만으로도(self):
        r = A._answer_rules("분석대상 전체 공시에서는 몇개야?")
        self.assertEqual(r.kind, "사실조회")
        self.assertIn("200개 기업 전체", r.text)
        r = A._answer_rules("삼성전자 공시 몇 건이야?")
        self.assertIn("삼성전자", r.text)
        self.assertNotIn("업종", r.text)                     # '전자'를 업종으로 읽지 않는다

    def test_없는_기능은_없다고(self):
        a, _ = ask("삼성전자 공시 나오면 나한테 자동으로 알림 및 내용요약 줄 수 있어?",
                   '{"intent": "지원안함", "company": "삼성전자"}')
        self.assertIn("알림", a.text)
        self.assertEqual(a.kind, "확인불가")

    def test_해석_문장은_쉬운_말(self):
        a, _ = ask("현대차 최근 공시 CAR 1개", '{"intent": "기업공시반응", "company": "현대차", "n": 1}')
        self.assertNotIn("기업공시반응", a.note)
        self.assertIn("공시별 주가 반응", a.note)

    def test_모델이_깨져도_규칙_답(self):
        for reply in ("JSON이 아닙니다", RuntimeError("network")):
            a, _ = ask("아시아나항공 재무 상태 어때?", reply)
            self.assertEqual(a.kind, "재무위험")


if __name__ == "__main__":
    unittest.main(verbosity=2)
