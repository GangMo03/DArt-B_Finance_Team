"""공시그널 단일 화면과 최종 Drive 자료의 키·표본·수치를 확인한다."""
from __future__ import annotations

import gzip
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from openpyxl import Workbook
from streamlit.testing.v1 import AppTest

HERE = Path(__file__).resolve().parent
PAGE = HERE.parent / "app.py"
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO / "src" / "agent"))
sys.path.insert(0, str(REPO / "eval"))

import final_agent as A
from final_data import CAR_HEADER, CLASSIFIED_HEADER, CLASSIFIED_WORKBOOK, FULL_REPORT, WORKBOOK, FinalDataError, load
from run_agent200_predictions import numbers_of

Q_TYPE = "공급계약 공시 뒤 주가가 어땠어?"
SELECTED = "20250401000002"
CATALOG_ONLY = "20250401000004"
FUTURE = "20261031000005"


def fixture(root: Path) -> None:
    catalog = []
    book = Workbook()
    sheet = book.active
    sheet.title = "④ CAR 공시별"
    classified = Workbook()
    latest = classified.active
    latest.title = sheet.title
    for _ in range(5):
        sheet.append(["자료 설명"])
        latest.append(["자료 설명"])
    sheet.append(CAR_HEADER)
    latest.append(CLASSIFIED_HEADER)
    for i in range(31):
        day = datetime(2025, 4, 1) + timedelta(days=i)
        receipt = f"{day:%Y%m%d}000002"
        title = "단일판매ㆍ공급계약체결"
        catalog.append([receipt, day.strftime("%Y%m%d"), "00126380", "005930", "삼성전자", "반도체",
                        title, "B", "0", "downloaded", "Y"])
        # 모든 CAR의 값은 소수다. 당일은 +1%p, 다음 거래일은 -2%p로 고정한다.
        row = [receipt, day, "005930", "삼성전자", "R05", "계약·투자·구조개편", "공급·서비스 계약", "본인",
               title, day, .01, .03, None, None, None, 100, "계산 완료",
               day + timedelta(days=1), -.02, -.04, None, None, None, 101, "계산 완료"]
        latest.append([*row[:4], "COMMERCIAL_CONTRACT", "B", "공급·용역·수주·기술 계약", *row[7:]])
        row[11] = .50  # 이전 엑셀은 집계 그룹만 참조한다.
        sheet.append(row)
    for receipt, name, title in ((CATALOG_ONLY, "삼성전자", "사업보고서"), (FUTURE, "삼성전자", "풍문 해명")):
        catalog.append([receipt, receipt[:8], "00126380", "005930", name, "반도체",
                        title, "A", "0", "downloaded", "Y"])
    book.save(root / WORKBOOK)
    classified.save(root / CLASSIFIED_WORKBOOK)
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
        self.assertIn("+3.00%p", text)                 # 기본 창 = [0,+1] 공시 당일~다음 날(2026-11-23부터)
        self.assertIn("[0,+1]", text)
        self.assertIn("다른 공시도 1건", text)
        self.assertEqual([chart.key for chart in at.get("plotly_chart")], ["windows_1"])
        a = A.answer(f"{SELECTED} 공시 뒤 주가 [-1,+1]", use_llm=False, root=self.root)   # 질문에 적은 창은 그대로
        self.assertIn("+1.00%p", a.text)
        self.assertEqual(a.citations(), [SELECTED])

    def test_평소_대비_순위와_복귀_그래프는_같은_사건을_본다(self):
        calendar = pd.date_range("2024-01-01", "2025-05-20", freq="D")
        stock = "005930"
        ar = pd.DataFrame(.002, columns=[stock], index=calendar)
        ar.loc["2025-05-01", stock] = .04
        ar.loc["2025-05-02", stock] = .003
        vol = pd.DataFrame(.01, columns=[stock], index=calendar)
        volume = pd.DataFrame(100, columns=[stock], index=calendar)
        market = A.reaction_context.Market(ar, vol, pd.Series(.01, index=calendar), volume)
        query = "삼성전자 2025년 공시 중 평소보다 가장 크게 움직인 공시 1건"
        with patch.object(A.reaction_context, "load_market", return_value=market):
            ranked = self.page(query)
            ranked_text = self.text(ranked)
            self.assertIn("평소 변동성 대비 3.04배", ranked_text)
            self.assertIn("2025-05-01", ranked_text)
            self.assertEqual(A.answer(query, use_llm=False, root=self.root).citations(), ["20250501000002"])
            # 전 거래일 공시가 있어 순위 수치와 별개로 복귀를 유보한다.
            self.assertIn("직전 거래일에도 다른 공시", ranked_text)
            single = self.data.catalog[self.data.catalog["receipt"].eq("20250501000002")].copy()
            same_car = self.data.car[self.data.car["receipt"].isin(single["receipt"])]
            focused = self.page("20250501000002 공시 뒤 주가가 언제 정상화됐어?",
                                data=A.Dataset(single, same_car, self.data.companies))
            self.assertIn("4거래일째", self.text(focused))
            self.assertIn("거래량은 공시 전 평소 거래량을 1배", self.text(focused))
            self.assertIn("recovery_path_1", [chart.key for chart in focused.get("plotly_chart")])

    def test_계약규모_비교는_앞서_공개된_같은_근거만_포함한다(self):
        date = pd.Timestamp("2025-04-01")
        dates = list(pd.date_range(end=date, periods=32)) + [date + pd.Timedelta(days=1)]
        catalog = pd.DataFrame({"date": dates, "receipt": [f"{d:%Y%m%d}000001" for d in dates],
                                "corp_code": "00126380", "stock": "005930"})
        rows = list(catalog.itertuples(index=False))
        records = {row.receipt: {"rcept_no": row.receipt, "corp_code": row.corp_code, "stock_code": row.stock,
                                 "rcept_date": row.date.date().isoformat(), "group_code": "H04"} for row in rows}
        records[rows[0].receipt]["corp_code"] = "00000000"
        table = pd.DataFrame({"reported_sales_ratio_pct": ["9"] * 31 + ["2.5", "1"],
                              "is_termination": False}, index=catalog["receipt"])
        parsed = A.parsed_source.Parsed(records, {}, table)
        result = A.parsed_source.contract_context(parsed, rows[-2], catalog)
        self.assertEqual((result["ratio"], result["n"], result["at_least"]), (2.5, 30, 30))
        table.loc[rows[-2].receipt, "is_termination"] = True
        self.assertIsNone(A.parsed_source.contract_context(parsed, rows[-2], catalog))

    def test_재무비율은_같은_날과_다른_기업의_보고서를_제외한다(self):
        finance = A.final_financials
        catalog = self.data.catalog.copy()
        older = catalog.loc[catalog["receipt"].eq(SELECTED)].copy()
        older["receipt"] = "20250331000001"
        older["date"] = pd.Timestamp("2025-03-31")
        catalog = pd.concat([catalog, older], ignore_index=True)
        detail = pd.DataFrame({"receipt": [older.iloc[0]["receipt"], SELECTED, CATALOG_ONLY],
                               "corp_code": ["00126380", "00126380", "00000000"], "stock": "005930",
                               "year": [2023, 2024, 2025], "period": "연간", "basis": "CFS",
                               **{name: [1., 2., 3.] for name in finance.RATIOS}})
        with patch.object(finance, "_load", return_value=detail):
            data = A.Dataset(catalog, self.data.car, self.data.companies)
            at = self.page(f"{SELECTED} 공시 당시 재무상태", data=data)
            self.assertIn("2023년 연간", self.text(at))
            self.assertIn("20250331000001", self.text(at))
            with patch.object(A, "load", return_value=data):
                dated = A.answer("삼성전자 2025-04-01 당시 재무상태", use_llm=False)
                self.assertEqual(dated.citations(), ["20250331000001"])
            as_of_later = finance.snapshot(catalog, "005930", pd.Timestamp("2025-04-02"))
            self.assertEqual(as_of_later["year"], 2024)
            self.assertEqual(as_of_later["source"]["rcept_no"], SELECTED)

    def test_재무이력은_공개한_뒤부터_쓰고_이전_분기_정정으로_되돌리지_않는다(self):
        finance = A.final_financials
        rows = [
            ("20221114001832", "2022-11-14", "2022-09-30", "분기보고서 (2022.09)", "분기", 300),
            ("20230307000542", "2023-03-07", "2022-12-31", "사업보고서 (2022.12)", "사업", 400),
            ("20230401000001", "2023-04-01", "2022-09-30", "[기재정정]분기보고서 (2022.09)", "분기", 500),
        ]
        history = pd.DataFrame(rows, columns=["receipt", "published", "period_end", "title", "form", "total_liabilities"])
        history = history.assign(corp_code="00126380", stock="005930", total_assets=1000, basis="CFS")
        catalog = history[["receipt", "corp_code", "stock", "title"]].assign(date=pd.to_datetime(history["published"]))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / finance.HISTORY_FILE
            history.to_csv(path, index=False)
            before = finance.snapshot(catalog, "005930", pd.Timestamp("2023-03-07"), history_path=path)
            after = finance.snapshot(catalog, "005930", pd.Timestamp("2023-04-03"), history_path=path)
            self.assertEqual(before["ratios"], {"부채/총자산": 30})
            self.assertEqual(after["ratios"], {"부채/총자산": 40})
            self.assertEqual(after["source"]["rcept_no"], "20230307000542")

    def test_33개_유형_검토는_같은_공시의_검증된_내용만_보여준다(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data = A.Dataset(self.data.catalog, self.data.car, self.data.companies, root=root)
            path = root / A.reviewed_evidence.RELATIVE_PATH
            path.parent.mkdir()
            record = {
                "rcept_no": SELECTED, "corp_code": "00126380", "stock_code": "005930",
                "rcept_date": "2025-04-01", "report_title": "단일판매ㆍ공급계약체결",
                "label_status": "assigned", "verification": "verified",
                "parser_family": "COMMERCIAL_CONTRACT", "event_subtype": "agreement",
                "review_quote": {"text": "제품을 공급하는 계약을 체결했습니다.",
                                 "document_member": "filing.xml", "source_sha256": "a" * 64},
            }
            pending = {**record, "rcept_no": CATALOG_ONLY, "report_title": "사업보고서", "verification": "review"}
            other_issuer = {**record, "rcept_no": "20250402000002", "rcept_date": "2025-04-02", "stock_code": "000000"}
            with gzip.open(path, "wt", encoding="utf-8") as handle:
                for row in (record, pending, other_issuer):
                    handle.write(json.dumps(row) + "\n")
            at = self.page(f"{SELECTED} 공시 내용과 주가 반응", f"{CATALOG_ONLY} 공시 유형", data=data)
            self.assertIn("제품을 공급하는 계약을 체결했습니다.", self.text(at))
            self.assertIn("+3.0%", self.text(at))
            self.assertIn("유형을 검토 중", self.text(at))
            with patch.object(A, "load", return_value=data):
                answer = A.answer(f"{CATALOG_ONLY} 공시 내용", use_llm=False)
                self.assertEqual(answer.kind, "확인불가")
                self.assertNotIn(record["review_quote"]["text"], answer.text)
                self.assertEqual(answer.citations(), [CATALOG_ONLY])
                another = A.answer("20250402000002 공시 내용", use_llm=False)
                self.assertNotIn(record["review_quote"]["text"], another.text)

    def test_유형_통계는_선별_표본에만_그리고_반복_질문도_동작한다(self):
        at = self.page(Q_TYPE, Q_TYPE)
        text = self.text(at)
        # ADR-033: 같은 날 다른 공시가 없던 단독 공시가 30건 이상이면 그것이 주 값, 전체 값은 함께 적는다
        self.assertIn("31건 중 같은 날 다른 공시가 없던 30건", text)
        self.assertIn("전체 31건", text)
        self.assertIn("같은 공시 30건", text)                    # 사건일 기준 비교도 단독 공시로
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

    def test_파싱값과_car는_같은_접수번호를_쓰고_후속질문도_연결한다(self):
        fields = [
            {"field_id": "contract_amount", "value": "91975189750", "unit": "KRW", "snapshot_role": "current",
             "context": {}, "evidence": {"field_key": "first", "table": "2", "row": "6", "column": "3"}},
            {"field_id": "contract_end", "value": "2028-11-30", "unit": "date", "snapshot_role": "current",
             "context": {}, "evidence": {"field_key": "second", "table": "2", "row": "8", "column": "3"}},
        ]
        record = {"rcept_no": SELECTED, "corp_code": "00126380", "stock_code": "005930", "rcept_date": "2025-04-01",
                  "group_code": "H04", "group_name": "공급계약", "parse_status": "structured", "fields": fields}
        parsed = A.parsed_source.Parsed({SELECTED: record}, {"H04": {"core": ["contract_amount"]}}, pd.DataFrame())
        with patch.object(A.parsed_source, "load", return_value=parsed):
            at = self.page(f"{SELECTED} 공급계약 금액과 주가 반응", "그 공시 언제 끝나?")
            text = self.text(at)
            for wanted in ("91,975,189,750 원", "+3.00%p", "2028-11-30"):
                self.assertIn(wanted, text)
            self.assertIn("같은 공시의 시장 반응", [e.label for e in at.expander])
            self.assertIn("항목별 원문 위치", [e.label for e in at.expander])
            self.assertIn(SELECTED, text)
            answer = A.answer(f"{SELECTED} 공급계약 금액과 종료일", use_llm=False, root=self.root)
            self.assertEqual([v["value"] for v in answer.values], ["91975189750"])
            self.assertEqual([f["value"] for f in answer.fields], ["2028-11-30"])
            self.assertEqual(answer.citations(), [SELECTED])
            self.assertIn("91,975,189,750 원", str(answer))
            self.assertIn("2028-11-30", str(answer))
            self.assertEqual(numbers_of(answer), {"contract_amount|005930|2025-04-01": {"value": 91975189750, "unit": "원"}})
            answer.values.append({**answer.values[0], "값": 1})  # 같은 채점 키에 값이 다르면 확정하지 않는다
            self.assertEqual(numbers_of(answer), {})
            record["stock_code"] = "000660"
            mismatch = A.answer(f"{SELECTED} 계약금액", use_llm=False, root=self.root)
            self.assertEqual(mismatch.kind, "확인불가")
            self.assertFalse(mismatch.values)

    def test_깃허브_파싱파일의_기간과_정정_맥락을_보존한다(self):
        parsed = A.parsed_source.load()
        self.assertEqual({r["group_code"] for r in parsed.records.values()}, set(parsed.definitions))
        record = parsed.records["20251030800331"]
        result = A.parsed_source.select_fields(record, "전년 동기 분기 영업이익", {"operating_profit"}, report_period="2025Q3")
        self.assertEqual({f["context"]["comparison"] for f in result}, {"prior_year"})
        self.assertTrue(any(f["value"] == "3580900000000" and f["unit"] == "KRW" for f in result))
        amend = {"fields": [{"snapshot_role": role, "field_id": "contract_amount", "context": {}}
                             for role in ("before", "current")]}
        self.assertEqual(len(A.parsed_source.select_fields(amend, "정정 전후 계약금액", {"contract_amount"})), 2)

    def test_같은_대화에서는_기업_이름을_이어_쓴다(self):
        at = self.page("삼성전자 공급계약 공시 뒤 주가가 어땠어?", "최근 공시 알려줘")
        last = at.session_state["final_messages"][-1]
        self.assertEqual(last["context"], "삼성전자")
        self.assertIn("삼성전자", last["answer"].summary or last["answer"].text)
        self.assertIn("전체 기업 기준으로 다시 보기", [b.label for b in at.button])
        at.chat_input[0].set_value("전체 공시 건수 알려줘").run()             # '전체'가 있으면 이어 쓰지 않는다
        self.assertIsNone(at.session_state["final_messages"][-1]["context"])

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
            self.assertEqual(A.answer("비공개 계약금액을 추측해 줘", use_llm=False).kind, "거절")

    def test_연도를_생략한_두번째_공시일을_버리지_않는다(self):
        result = A.answer("삼성전자 2025-04-01과 04-02의 공급계약 금액 비교", use_llm=False, root=self.root)
        self.assertEqual(result.kind, "되묻기")
        self.assertFalse(result.citations())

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
