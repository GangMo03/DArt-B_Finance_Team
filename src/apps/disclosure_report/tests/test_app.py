# -*- coding: utf-8 -*-
"""공시그널 화면(앱의 유일한 진입점) 테스트 — 200개 기업판(ADR-031).
실행: python src/apps/disclosure_report/tests/test_app.py

**드라이브 데이터 없이 돈다.** 화면이 쓰는 `agent200.py`는 리포의 `research/datasets_200/`
(유형별 반응·사례·재무비율)만으로 이벤트반응·재무위험·거절 답을 만든다. 50개 기업 데이터를
일부러 없는 경로(`DARTB_DATA`)로 가려 두고 돌린다 — 화면이 그 데이터를 찾으면 여기서 깨진다.

보는 것
  - 유형 질문에 **요약·핵심 숫자 3개·분포·대표 사례**가 뜨는지
  - 화면 숫자가 `agent200.answer()`가 돌려준 값과 **같은지** (화면에서 계산하지 않는다)
  - 예측 요구·범위 밖 기업을 거절하는지 (철칙 4), 금지 표현이 없는지
  - 재무위험 질문에 비율 6개가 뜨는지
  - 같은 질문을 두 번 물어도 화면이 멈추지 않는지 (자동 ID 충돌)
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAGE = HERE.parent / "app.py"
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO / "src" / "agent"))
sys.path.insert(0, str(REPO / "src" / "analysis"))

Q_TYPE = "자기주식 취득 공시가 나오면 주가가 과거에 어떻게 반응했어?"
BANNED = re.compile(r"(사세요|파세요|매수하세요|매도하세요|오를 것|내릴 것|오르겠|떨어지겠|추천합니다)")


class AgentPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        os.environ["DARTB_DATA"] = cls._tmp.name          # 50개 데이터·data_parsed 없음
        os.environ["DARTB_NO_LLM"] = "1"                   # 해설 모델 호출 없이 규칙 문장으로
        from streamlit.testing.v1 import AppTest     # noqa: PLC0415
        cls.AppTest = AppTest

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def ask(self, question: str):
        at = self.AppTest.from_file(str(PAGE), default_timeout=180).run()
        self.assertFalse(at.exception, at.exception)
        at.chat_input[0].set_value(question).run()
        self.assertFalse(at.exception, at.exception)
        self.assertEqual(len(at.chat_message), 2)
        return at

    @staticmethod
    def text_of(at) -> str:
        parts = [m.value for m in at.markdown] + [c.value for c in at.caption]
        parts += [t.value for t in at.text] + [w.value for w in at.warning]
        parts += [i.value for i in at.info] + [e.value for e in at.error]
        return "\n".join(str(p) for p in parts)

    def test_유형_질문에_요약과_숫자가_뜬다(self):
        import agent200 as A                          # noqa: PLC0415
        at = self.ask(Q_TYPE)
        s = A.answer(Q_TYPE).stats
        html = self.html_of(at)
        for lab in ("비교한 과거 사례", "사례의 가운데 값", "코스피보다 더 오른 사례"):
            self.assertIn(lab, html)
        self.assertIn(f"{s['n_calc']:,}건", html)                 # 화면 숫자 = 에이전트 숫자
        self.assertIn(f"{s['median_car'] * 100:+.2f}%p", html)
        self.assertIn("금융감독원 공시 원문", self.text_of(at))
        self.assertTrue(at.get("plotly_chart"), "분포 히스토그램이 없다")
        summ = next(str(m.value) for m in at.markdown if '<div class="gs-summary">' in str(m.value))
        self.assertIn(f"{s['median_car'] * 100:+.2f}%p", summ)        # 요약 숫자 = 카드 숫자 (평균과 섞지 않는다)
        self.assertNotIn("+2.13%p", summ)                              # 평균(③효과)은 연구용 상세에만
        self.assertIn("코스피 대비 움직임은 +1%p", self.text_of(at))
        self.assertIn("gs-term", html)                                # 용어집 풀이 한 줄
        self.assertIn("투자 권유가 아니에요", html)                     # 고정 고지 (철칙 4)

    def test_본문은_질문한_회사와_보고기간의_원문에_연결한다(self):
        import agent200 as A
        from unittest.mock import patch

        corp = A.find_corp("삼성전자")
        other = A.find_corp("현대차")
        receipts = ("20260310000001", "20260901000002", "20261110000003", "20250311000004")
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"DARTB_DATA": directory}):
            root = Path(directory)
            (root / "data_parsed").mkdir()
            (root / "parsed_200").mkdir()
            (root / "data_parsed/filings.csv").write_text(
                "rcept_no,corp_code,published_date,report_nm\n"
                f"{receipts[0]},{corp},2026-03-10,사업보고서 (2025.12)\n"
                f"{receipts[1]},{other},2026-09-01,사업보고서 (2025.12)\n"
                f"{receipts[2]},{corp},2026-11-10,사업보고서 (2025.12)\n"
                f"{receipts[3]},{corp},2025-03-11,사업보고서 (2024.12)\n", encoding="utf-8")
            offsets = {}
            with (root / "parsed_200/chunks.jsonl").open("wb") as handle:
                for rn, subject in zip(receipts, ("반도체 제조", "타사 전용", "기준일 이후", "전년도 사업")):
                    offsets[rn] = [handle.tell()]
                    row = {"rcept_no": rn, "kind": "text", "section_path": "사업의 내용 > 사업의 개요",
                           "text": f"주요 사업은 {subject}입니다. 당사는 국내외 고객에게 제품을 판매합니다."}
                    handle.write((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
            offsets[receipts[0]].insert(0, offsets[receipts[1]][0])  # 다른 공시를 가리키는 잘못된 오프셋
            (root / "parsed_200/offsets.json").write_text(json.dumps(offsets), encoding="utf-8")

            at = self.ask("삼성전자의 2025년 사업보고서에 주요 사업은 뭐라고 나와?")
            text = self.text_of(at)
            self.assertIn("반도체 제조", text)
            self.assertIn(receipts[0], text)
            for term in ("타사 전용", "기준일 이후", "전년도 사업", *receipts[1:]):
                self.assertNotIn(term, text)
            self.assertFalse(at.get("plotly_chart"))
            self.assertEqual(A.answer(f"{receipts[2]} 공시 원문 보여줘", use_llm=False).kind, "확인불가")
            self.assertEqual(A.answer(f"{receipts[0]} 공시 본문 보여줘", use_llm=False).citations(), [receipts[0]])
            no_hit = A.answer("삼성전자 사업보고서에 직원 통근버스 노선이 있어?", use_llm=False)
            self.assertEqual(no_hit.kind, "확인불가")
            self.assertIn("맞는 근거를 찾지 못했어요", no_hit.note)
            (root / "parsed_200/offsets.json").unlink()
            at = self.ask("삼성전자 사업보고서 주요 사업 알려줘")
            self.assertIn("본문 검색 자료가 없어", self.text_of(at))
            self.assertIn(receipts[0], self.text_of(at))

    def test_단일_사례에는_분포_그래프를_그리지_않는다(self):
        at = self.ask("현대차 2025-10-30 잠정실적 공시 주가 반응")
        self.assertIn("코스피와 비교한 주가 움직임", self.html_of(at))
        self.assertEqual([c.key for c in at.get("plotly_chart")], ["context_path_1"])
        self.assertIn("이 움직임은 평소보다 컸나요?", self.text_of(at))
        self.assertIn("이전 단독 공시와 비교", self.text_of(at))

    @staticmethod
    def html_of(at) -> str:
        return "\n".join(str(m.value) for m in at.markdown)

    def test_최근_공시_해석은_시장과_동시_공시를_보여준다(self):
        at = self.ask("삼성전자 최근 공시는 긍정적이야?")
        text = self.text_of(at)
        self.assertIn("이틀 동안의 실제 등락", text)
        self.assertIn("공시 내용의 의미와 발표 뒤 시장 반응을 따로", text)
        self.assertIn("같은 접수일에 이 회사의 다른 공시가", text)
        self.assertIn("조회된 공시 목록과 원문", [e.label for e in at.expander])

    def test_공급계약은_반응_크기와_방향을_비교한다(self):
        at = self.ask("공급계약 공시가 나오면 주가 반응이 어땠어?")
        charts = [x.key for x in at.get("plotly_chart")]
        self.assertIn("study_magnitude_pp_1", charts)
        self.assertIn("study_positive_1", charts)
        self.assertIn("겹치지 않은 같은 유형 공시", self.text_of(at))

    def test_기업_질문은_기업_사례가_먼저_전부_나온다(self):
        import agent200 as A                          # noqa: PLC0415
        q = "현대차 실적 공시가 나오면 주가가 어떻게 됐어?"
        at = self.ask(q)
        fs = A.answer(q, use_llm=False).stats["firm_summary"]
        html = self.html_of(at)
        self.assertLess(html.index("코스피보다 더 오른 사례"), html.index("200개 기업 전체와 비교"))   # 기업이 먼저
        self.assertIn("비교한 과거 사례", html)          # 사례가 많은 200개 전체도 큰 카드로 (작게 숨기지 않는다)
        if fs["n"] < A.MIN_CASES:                       # 30건 미만 기업 카드는 색·화살표 없이 (구조로 판정을 막는다)
            firm_grid = html[html.index("질문한 기업"):html.index("200개 기업 전체와 비교")]
            self.assertNotIn("▲", firm_grid); self.assertNotIn("▼", firm_grid)
            self.assertIn("참고용", firm_grid)
        self.assertIn("기업 사례와 DART 원문", "\n".join(e.label for e in at.expander))  # 사례 표는 접어 둔다
        self.assertIn(f"{fs['n']}건 중 {fs['up']}건", html)
        self.assertIn("다른 공시 영향을 감안한 값", html)
        self.assertTrue(any("주가가 내려도 코스피보다 덜 내리면" in c.value for c in at.caption))
        summ = next(str(m.value) for m in at.markdown if '<div class="gs-summary">' in str(m.value))
        self.assertIn(f"{fs['median'] * 100:+.2f}%p", summ)                            # 요약 숫자 = 카드 숫자
        self.assertGreaterEqual(len(at.get("plotly_chart")), 1)                     # 패턴 점 그림이 카드 바로 아래
        self.assertTrue(at.button, "후속 질문 버튼이 없다")
        self.assertIn("코스피 대비 움직임은 +1%p", self.text_of(at))
        self.assertNotIn("SIGNAL", html)                                              # 라벨은 한국어
        self.assertIn("통계 모형으로 조정한 값", self.text_of(at))
        cells = next(d.value for d in at.dataframe if "가운데 값 (코스피 대비, %p)" in list(getattr(d.value, "data", d.value).columns))
        cells = getattr(cells, "data", cells)
        self.assertNotIn("이 평균을 믿을 만한가", list(cells.columns))              # 판정 문구는 연구용 상세로
        firm_tbl = at.dataframe[0].value
        if hasattr(firm_tbl, "data"):                                               # Styler면 원표
            firm_tbl = firm_tbl.data
        self.assertEqual(len(firm_tbl), fs["n"])                          # 잘라 내지 않는다
        earn_col = next(c for c in firm_tbl.columns if c.startswith("영업이익"))
        self.assertNotIn("전년 같은 분기 대비", "".join(firm_tbl[earn_col]))           # 기준은 열 제목에만
        text = self.text_of(at)
        self.assertIn("200개 기업 전체", text)
        self.assertNotIn("0과 구분", "\n".join(str(m.value) for m in at.main.markdown))

    def test_금지_표현이_없다(self):
        for q in (Q_TYPE, "유상증자 하면 주가 떨어질까?", "아시아나항공 재무위험 어때?"):
            at = self.ask(q)
            made = "\n".join(str(m.value) for m in at.main.markdown)
            made += "\n" + "\n".join(str(t.value) for t in at.main.text)
            self.assertIsNone(BANNED.search(made), (q, BANNED.search(made)))

    def test_예측_요구를_거절한다(self):
        at = self.ask("유상증자 하면 주가 떨어질까?")
        self.assertIn("투자 판단·주가 예측은 답변하지 않습니다", self.text_of(at))

    def test_범위_밖_기업을_거절한다(self):
        at = self.ask("카카오뱅크 작년 대출 잔액 알려줘")
        self.assertIn("분석 범위 밖", self.text_of(at))

    def test_재무위험에_비율이_뜬다(self):
        at = self.ask("아시아나항공 재무위험 어때?")
        # 비율은 st.metric(좁은 폭에서 '9…'로 잘림) 대신 카드 격자 + 연도별 표로 보여 준다
        text = self.text_of(at)
        for lab in ("부채/총자산", "유동비율", "영업이익률"):
            self.assertIn(lab, text)
        self.assertTrue(at.dataframe, "연도별 추이 표가 없다")
        self.assertIn("영업이익률", list(at.dataframe[0].value.columns))
        self.assertNotIn("1위", self.text_of(at))
        self.assertIn("gs-bar", self.html_of(at))                     # 비교 기업 중 위치 막대
        self.assertIn("위험 신호가 큰 쪽", self.text_of(at))
        first = next(m.value for m in at.markdown if "금융감독원 공시 원문" in m.value)
        self.assertIn("2026 반기", first)

    def test_용어와_답변_범위를_표시한다(self):
        term = self.ask("자사주 소각이 뭐야?")
        self.assertIn("회사가 보유한 자사주를 없애는", self.text_of(term))
        dated = self.ask("현대차 2025-10-30 잠정실적 공시 주가 반응")
        self.assertIn("관측 기간 2025-10-30~2025-10-31", self.text_of(dated))
        self.assertIn("공시 1건", self.text_of(dated))
        self.assertIn("20251030800331", self.text_of(dated))
        self.assertNotIn("유형별 검정 기간", self.text_of(dated))

    def test_용어_비교와_검증된_해설을_기본_화면에_보여준다(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        import plain_answer as P

        result = SimpleNamespace(text="주식을 받을 때 새로 돈을 내는지를 살펴보세요.",
                                 provider="fixture", served_by=None, model="fixture")
        with patch.object(P, "enabled", return_value=True), patch.object(P.LLM, "generate", return_value=result) as call:
            at = self.ask("유상증자랑 무상증자는 뭐가 달라?")
        self.assertIn("유상증자는 회사가", self.text_of(at))
        self.assertIn("무상증자는 회사가", self.text_of(at))
        self.assertTrue(any(x.value == "유상증자와 무상증자" for x in at.subheader))
        self.assertIn("쉽게 읽는 법", self.text_of(at))
        self.assertIn(result.text, self.text_of(at))
        # 질문 해석(interpret.py, 모델이 먼저 읽는다) 1번 + 쉬운 말 해설 1번. 마지막 호출이 해설이다
        self.assertEqual(call.call_count, 2)
        self.assertEqual(call.call_args.kwargs["timeout"], P.TIMEOUT)
        self.assertNotIn("삼성전자", call.call_args.args[0])

    def test_계약_후속_질문의_접수번호를_이어간다(self):
        from unittest.mock import patch

        import agent200 as A

        receipt = "20260420800684"
        first = A.Answer(kind="사실조회", text="공시의 계약 정보예요.",
                         evidence=[{"rcept_no": receipt, "report_nm": "공급계약", "rcept_dt": "2026-04-20"}])
        second = A.Answer(kind="사실조회", text="계약 종료일은 2028-11-30이에요.")
        with patch.object(A, "answer", side_effect=[first, second]) as answer:
            at = self.ask("한화시스템이 누구랑 맺었어?")
            at.chat_input[0].set_value("그럼 언제 끝나요?").run()
        self.assertFalse(at.exception, at.exception)
        self.assertEqual(answer.call_args.args[0], f"{receipt} 계약 종료일 알려줘")
        self.assertIn("공급계약 기준으로 확인했어요", self.text_of(at))

    def test_후속_질문에서_회사_맥락을_이어간다(self):
        at = self.ask("현대차 실적 발표 나오면 주가 어땠어?")
        at.chat_input[0].set_value("그 회사 재무 상태는?").run()
        self.assertFalse(at.exception, at.exception)
        self.assertIn("현대차 기준으로 확인했어요", self.text_of(at))
        self.assertIn("금융감독원 공시 원문", self.text_of(at))

    def test_사이드바가_200개_기준이다(self):
        at = self.AppTest.from_file(str(PAGE), default_timeout=180).run()
        side = "\n".join(str(m.value) for m in at.sidebar.markdown)
        self.assertIn("200개", side)
        self.assertIn("2026년 10월 30일", side)
        self.assertNotIn("50개", side)

    def test_같은_질문을_두_번_물어도_멈추지_않는다(self):
        at = self.ask(Q_TYPE)
        at.chat_input[0].set_value(Q_TYPE).run()
        self.assertFalse(at.exception, at.exception)
        self.assertEqual(len(at.get("plotly_chart")), 2)

    def test_사이드바에_개발용_정보가_없다(self):
        at = self.AppTest.from_file(str(PAGE), default_timeout=180).run()
        side = "\n".join(str(m.value) for m in at.sidebar.markdown) + "\n".join(b.label for b in at.sidebar.button)
        for dev in ("research/", ".csv", "승문", "(거절합니다)", "(유형 전체)", "(기업 사례)"):
            self.assertNotIn(dev, side)
        self.assertTrue(any(b.label == "자사주가 뭐예요?" for b in at.button))   # 버튼 글자 = 실제 질문
        at.button(key="start_용어").click().run()
        self.assertFalse(at.exception, at.exception)
        self.assertEqual(at.chat_message[0].markdown[0].value, "자사주가 뭐예요?")
        self.assertIn("자기주식", self.text_of(at))                    # 예전에는 KeyError로 멈췄다
        self.assertTrue(any(b.label == "공시가 뭐예요?" for b in at.button))

    def test_호재_질문에서_과거_자료를_바로_판정으로_꺼내지_않는다(self):
        at = self.ask("유상증자는 호재야?")
        self.assertFalse(at.get("plotly_chart"))
        self.assertTrue(any("과거에 어떻게 움직였어?" in button.label for button in at.button))

    def test_모르는_분모와_확인한_지표를_구별한다(self):
        at = self.ask("아시아나항공 부채비율이 얼마야?")
        self.assertIn("부채를 자본으로 나눈 값", self.text_of(at))
        self.assertNotIn("98.2%", self.text_of(at))
        self.assertTrue(any("부채/총자산" in button.label for button in at.button))


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                                  # noqa: BLE001
        pass
    unittest.main(verbosity=2)
