"""공시그널 단일 화면과 최종 Drive 자료의 키·표본·수치를 확인한다."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook
from streamlit.testing.v1 import AppTest

HERE = Path(__file__).resolve().parent
PAGE = HERE.parent / "app.py"
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO / "src" / "agent"))

import final_agent as A
from final_data import CAR_HEADER, FULL_REPORT, WORKBOOK, FinalDataError, load

Q_TYPE = "공급계약 공시 뒤 주가가 어땠어?"
SELECTED = "20250401000002"
CATALOG_ONLY = "20250401000004"
FUTURE = "20261031000005"


def fixture(root: Path) -> None:
    catalog = []
    book = Workbook()
    sheet = book.active
    sheet.title = "④ CAR 공시별"
    for _ in range(5):
        sheet.append(["자료 설명"])
    sheet.append(CAR_HEADER)
    for i in range(31):
        day = datetime(2025, 4, 1) + timedelta(days=i)
        receipt = f"{day:%Y%m%d}000002"
        title = "단일판매ㆍ공급계약체결"
        catalog.append([receipt, day.strftime("%Y%m%d"), "00126380", "005930", "삼성전자", "반도체",
                        title, "B", "0", "downloaded", "Y"])
        # 모든 CAR의 값은 소수다. 당일은 +1%p, 다음 거래일은 -2%p로 고정한다.
        sheet.append([receipt, day, "005930", "삼성전자", "R05", "계약·투자·구조개편", "공급·서비스 계약", "본인",
                      title, day, .01, .03, None, None, None, 100, "계산 완료",
                      day + timedelta(days=1), -.02, -.04, None, None, None, 101, "계산 완료"])
    for receipt, name, title in ((CATALOG_ONLY, "삼성전자", "사업보고서"), (FUTURE, "삼성전자", "풍문 해명")):
        catalog.append([receipt, receipt[:8], "00126380", "005930", name, "반도체",
                        title, "A", "0", "downloaded", "Y"])
    book.save(root / WORKBOOK)
    (root / FULL_REPORT).write_text('<script id="car-eda-data" type="application/json">'
                                    + json.dumps({"master": catalog}) + '</script>', encoding="utf-8")


class AgentPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        fixture(cls.root)
        cls.data = load(cls.root)

    def page(self, *questions, data=None):
        with (patch.object(A, "load", return_value=self.data if data is None else data),
              patch.dict("os.environ", {"DARTB_DATA": "/unused-legacy", "DARTB_NO_LLM": "1"})):
            at = AppTest.from_file(str(PAGE), default_timeout=45).run()
            self.assertFalse(at.exception)
            for question in questions:
                at.chat_input[0].set_value(question).run()
                self.assertFalse(at.exception)
            return at

    @staticmethod
    def text(at):
        return "\n".join(str(e.value) for e in (*at.markdown, *at.caption, *at.info, *at.code))

    def test_공시는_엑셀_수치와_사건일_기준을_함께_보여준다(self):
        at = self.page(f"{SELECTED} 공시 뒤 주가 반응")
        text = self.text(at)
        self.assertIn("+1.00%p", text)
        self.assertIn("[-1,+1]", text)
        self.assertIn("다른 공시도 1건", text)
        self.assertEqual([chart.key for chart in at.get("plotly_chart")], ["windows_1"])
        a = A.answer(f"{SELECTED} 공시 뒤 주가 [0,+1]", use_llm=False, root=self.root)
        self.assertIn("+3.00%p", a.text)
        self.assertEqual(a.citations(), [SELECTED])

    def test_유형_통계는_선별_표본에만_그리고_반복_질문도_동작한다(self):
        at = self.page(Q_TYPE, Q_TYPE)
        text = self.text(at)
        self.assertIn("31건 중 31건의 CAR", text)
        self.assertIn("같은 공시 31건", text)
        self.assertIn("플러스였던 공시", text)
        self.assertEqual([chart.key for chart in at.get("plotly_chart")], ["hist_1", "hist_3"])

    def test_전체_목록과_선별_표본_범위를_지킨다(self):
        def respond(question):
            return A.answer(question, use_llm=False, root=self.root)
        self.assertIn("32건", respond("전체 공시 건수 알려줘").text)
        self.assertIn("31건", respond("공급계약 공시 건수 알려줘").text)
        self.assertIn("선별 표본 밖", respond(f"{CATALOG_ONLY} 공시 뒤 주가 반응").text)
        self.assertEqual(respond(f"{CATALOG_ONLY} 공시 원문 보여줘").citations(), [CATALOG_ONLY])
        self.assertFalse(respond(f"{FUTURE} 공시 원문 보여줘").citations())
        self.assertEqual(respond("큰 공급계약, 작은 공급계약은 주가 반응이 달라?").kind, "확인불가")

    def test_누락_자료에는_새_다운로드_안내가_뜬다(self):
        with patch.object(A, "load", side_effect=FinalDataError("최종 자료 없음")):
            at = AppTest.from_file(str(PAGE), default_timeout=45).run()
            self.assertIn("fetch_final_data.py", self.text(at))
            at.chat_input[0].set_value(Q_TYPE).run()
            self.assertIn("fetch_final_data.py", self.text(at))
            self.assertFalse(at.get("plotly_chart"))
            self.assertNotIn("event_panel.csv", self.text(at))

    def test_용어집과_거절은_최종_파일이_없어도_작동한다(self):
        with patch.object(A, "load", side_effect=FinalDataError("자료 없음")):
            self.assertEqual(A.answer("자사주가 뭐예요?", use_llm=False).kind, "용어설명")
            self.assertEqual(A.answer("삼성전자 앞으로 오를까?", use_llm=False).kind, "거절")

    def test_이전_화면의_세션_형식이_남아_있어도_채팅이_열린다(self):
        with patch.object(A, "load", return_value=self.data):
            at = AppTest.from_file(str(PAGE), default_timeout=45)
            at.session_state["messages"] = [{"role": "assistant", "answer": {"route": "이벤트반응"}}]
            at.run()
            self.assertFalse(at.exception)
            self.assertTrue(at.chat_input)

    def test_서로_다른_판본이_섞이면_숫자를_내지_않는다(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture(root)
            report = root / FULL_REPORT
            report.write_text(report.read_text(encoding="utf-8").replace(SELECTED, "20250401000003"), encoding="utf-8")
            with self.assertRaisesRegex(FinalDataError, "키 또는 접수일"):
                load(root)


if __name__ == "__main__":
    unittest.main()
