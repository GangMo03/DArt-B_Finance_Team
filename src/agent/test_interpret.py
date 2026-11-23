# -*- coding: utf-8 -*-
"""질문 해석(`interpret.py`, 모델이 먼저 읽는다)과 그 결과로 가는 경로(`agent200._answer_plan`) 테스트.
실행: python src/agent/test_interpret.py   (pytest로도 돈다)

**API 키 없이 돈다.** 모델 호출(`llm.generate`)을 가짜로 바꿔 정해진 JSON을 돌려준다.
실제 모델이 질문을 이 JSON처럼 해석하는지는 키가 있는 PC에서 `python src/agent/interpret.py "질문"`으로 본다.

보는 것
  1. 목록 밖 값(지어낸 유형·항목·200개 밖 기업)은 버리고, 그 경우 규칙 답으로 떨어진다
  2. 거절(투자 판단·미래 예측·범위 밖)은 모델을 **부르기 전에** 규칙으로 정한다 — 모델이 거절을 풀 수 없다
  3. 날짜·기간은 모델이 아니라 원래 질문에서 읽는다
  4. '기업공시반응'은 이미 계산된 CAR을 고르기만 하고, 근거 접수번호(14자리)가 붙는다
  5. 모델 응답이 깨져도(JSON 아님·호출 실패) 규칙 답이 나간다
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import agent200 as A  # noqa: E402
import interpret as IP  # noqa: E402
import plain_answer as PA  # noqa: E402

RCEPT = re.compile(r"\d{14}")


def ask(question: str, reply):
    """첫 호출(해석)에 reply를 돌려주고, 쉬운 말 해설은 끈다."""
    side = reply if isinstance(reply, Exception) else None
    ret = None if side else SimpleNamespace(text=reply, provider="fake", served_by=None, model="fake")
    with patch.object(PA.LLM, "generate", return_value=ret, side_effect=side) as gen, \
            patch.object(PA, "compose", return_value=None):
        return A.answer(question, use_llm=True), gen


class Interpret(unittest.TestCase):
    def test_목록_밖_값은_버린다(self):
        p = IP.validate({"intent": "항목조회", "company": "현대차", "type": "지어낸유형", "field": "지어낸항목",
                         "sector": "우주", "n": 999, "order": "아무순"})
        self.assertIsNone(p["type"])
        self.assertIsNone(p["field"])
        self.assertIsNone(p["sector"])
        self.assertEqual(p["n"], 20)
        self.assertEqual(p["order"], "최근순")
        self.assertIsNone(IP.validate({"intent": "주가예측", "company": "현대차"}))

    def test_모델은_기업과_기간을_바꿀_수_없다(self):
        replacement = IP.validate({"intent": "재무위험", "company": "삼성전자"})
        self.assertIsNone(A._answer_plan("아시아나항공 유동비율 알려줘", replacement))
        cash = IP.validate({"intent": "재무위험", "company": "아시아나항공"})
        self.assertIsNone(A._answer_plan("아시아나항공 2025-02-30 기준 유동비율", cash))
        self.assertIsNone(IP.validate({"intent": ["재무위험"]}))

    def test_코드블록_JSON도_읽는다(self):
        self.assertEqual(IP.parse('```json\n{"intent": "재무위험"}\n```'), {"intent": "재무위험"})
        self.assertIsNone(IP.parse("모르겠습니다"))

    def test_최근_공시_반응(self):
        a, gen = ask("현대차 관련 공시에서 car 보여줄 수 있는 최근 공시 1개 알려주고 car 보여줘",
                     '{"intent": "기업공시반응", "company": "현대차", "n": 1, "order": "최근순"}')
        self.assertEqual(gen.call_count, 1)
        rows = a.stats["firm_reactions"]
        self.assertEqual(len(rows), 1)
        self.assertTrue(RCEPT.fullmatch(a.evidence[0]["rcept_no"]))
        self.assertLessEqual(rows[0]["event_date"], A.AS_OF)            # 기준일 이후 사건 없음(철칙 1)
        self.assertIn("이 기업의 공시별 주가 반응", a.stats["interpreted_question"])
        self.assertNotIn("기업공시반응", a.stats["interpreted_question"])  # 내부 이름을 보이지 않는다

    def test_긍정적이었던_공시는_오른_순(self):
        a, _ = ask("현대차 작년 공시 중 시장이 제일 반긴 거 3개",
                   '{"intent": "기업공시반응", "company": "현대차", "n": 3, "order": "상승큰순"}')
        cars = [r["car_shown"] for r in a.stats["firm_reactions"]]
        self.assertTrue(all(c > 0 for c in cars))
        self.assertEqual(cars, sorted(cars, reverse=True))
        self.assertIn("원인이라고 단정하지 않아요", a.text)

    def test_유형_세부로_좁힌다(self):
        self.assertEqual(A.cells_for("분할", "인적")[1], ["SPIN_PERS"])
        self.assertEqual(A.cells_for("유상증자", "주주배정")[1], ["SEO_RIGHTS"])
        a, _ = ask("주주한테 돈 받는 증자하면 주가 어땠어",
                   '{"intent": "이벤트반응", "type": "유상증자", "detail": "주주배정"}')
        self.assertEqual(a.kind, "이벤트반응")
        self.assertEqual(a.scope["cells"], ["SEO_RIGHTS"])

    def test_기간은_원래_질문에서(self):
        a, _ = ask("아시아나항공 2025년 돈 갚을 체력", '{"intent": "재무위험", "company": "아시아나항공"}')
        self.assertEqual(a.kind, "재무위험")
        self.assertEqual(a.stats["ratio_year"], "2025")

    def test_건수_질문(self):
        a, _ = ask("완성차 쪽 회사들 공시 얼마나 냈어", '{"intent": "데이터현황", "sector": "자동차"}')
        self.assertIn("자동차 업종", a.text)
        self.assertTrue(a.stats["table"])

    def test_투자판단_미래는_모델을_부르지_않고_거절(self):
        for q in ("현대차 지금 사도 돼?", "현대차 앞으로 가장 긍정적인 영향을 미칠 소식이 뭐야?",
                  "카카오뱅크 재무 현황 알려줘"):
            a, gen = ask(q, '{"intent": "기업공시반응", "company": "현대차"}')
            self.assertEqual(gen.call_count, 0, q)
            self.assertEqual(a.kind, "거절", q)

    def test_없는_기능(self):
        a, _ = ask("삼성전자 새 공시 뜨면 카톡으로 보내줄 수 있어?", '{"intent": "지원안함", "company": "삼성전자"}')
        self.assertEqual(a.kind, "확인불가")
        self.assertIn("알림", a.text)

    def test_200개_밖_기업이면_규칙_답(self):
        a, gen = ask("테슬라 최근 공시 반응", '{"intent": "기업공시반응", "company": "테슬라"}')
        self.assertNotIn("firm_reactions", a.stats or {})
        self.assertNotIn("interpreted_by", a.stats or {})

    def test_모델이_깨져도_규칙_답(self):
        for reply in ("JSON이 아닙니다", TimeoutError("network")):
            a, _ = ask("아시아나항공 재무 상태 어때?", reply)
            self.assertEqual(a.kind, "재무위험")


if __name__ == "__main__":
    unittest.main(verbosity=2)
