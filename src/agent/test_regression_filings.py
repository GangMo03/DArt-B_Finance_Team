"""
회귀 테스트 - 2026-11-21 수정(표 제목 두 칸 읽기, 모회사/종속회사 구분, 사건일 판단,
미기재 칸, 평가 입력 변환)이 이전에 맞던 동작을 깨지 않는지 확인한다.

이 파일이 답하는 질문
  - 합성 표로 규칙이 지켜지는가?  (데이터 없이 항상 돈다)
  - **실제 공시**(`data/DArtB_공시데이터`)에서 같은 규칙이 지켜지는가? (데이터가 있을 때만 돈다)

실행:  python -m unittest src/agent/test_regression_filings.py   (또는 src/agent에서 python -m unittest test_regression_filings)
정답을 하드코딩하지 않는다. 실제 공시 테스트는 **공시 원문 표의 값**과 에이전트 출력을 비교한다.
"""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "src" / "analysis"))

import answer as A  # noqa: E402
import items as IT  # noqa: E402
import score_export as SE  # noqa: E402
import values as V  # noqa: E402
import verify as VF  # noqa: E402

DATA = HERE.parents[1] / "data" / "DArtB_공시데이터" / "parsed"


def hit(text, **kw):
    base = {"rcept_no": "20240131800443", "rcept_dt": "20240131", "corp_name": "테스트",
            "category": "공급계약", "kind": "table", "text": text, "table_id": "t0"}
    base.update(kw)
    return base


class TestTableLabels(unittest.TestCase):
    TABLE = ("[표] 단일판매ㆍ공급계약 체결\n"
             "| 2. 계약내역 | 계약금액(원) | 1,533,700,000,000 | 1,533,700,000,000 |\n"
             "| 5. 계약기간 | 시작일 | 2023-10-31 | 2023-10-31 |\n"
             "| 5. 계약기간 | 종료일 | 2028-04-15 | 2028-04-15 |\n"
             "| 9. 기타 | 가. 상기 계약은 총 4.8GWh 규모의 공급물량 기준으로 금액을 추정한 바 | x | x |\n")

    def test_end_date_is_not_start_date(self):
        got = V.extract_fields([hit(self.TABLE)], [IT.by_name("계약종료일")])
        self.assertEqual([g["값"] for g in got], ["2028-04-15"])
        got = V.extract_fields([hit(self.TABLE)], [IT.by_name("계약시작일")])
        self.assertEqual([g["값"] for g in got], ["2023-10-31"])

    def test_sentence_row_is_not_a_blank_value(self):
        """본문 문장 속 `공급물량`을 제목으로 읽어 '값이 비어 있다'고 말하지 않는다."""
        item = IT.by_name("공급물량")
        self.assertEqual([g for g in V.from_fields(hit(self.TABLE), item)
                          if g.get("상태") == "미기재"], [])

    def test_blank_cell_is_reported_as_blank(self):
        t = "[표] 처분결정\n| 2. 처분내역 | 처분금액(원) | - | - | - |\n"
        got = V.from_fields(hit(t, category="타법인주식"), IT.by_name("지분처분금액"))
        self.assertEqual([(g["상태"], g["값"]) for g in got], [("미기재", None)])

    def test_description_row_is_not_a_price(self):
        """`최종 발행가액확정 | 354,100,000,000`은 제목이 아니라 설명이다 — 시설자금을 발행가로 읽지 않는다."""
        t = ("[표] 정정\n| 4. 자금조달의 목적 | 최종 발행가액확정 | 354,100,000,000 |\n"
             "| 6. 신주 발행가액 | 확정발행가 | 보통주식 (원) | 140,000 | 140,000 |\n")
        got = V.extract([hit(t, category="증자감자")], [IT.by_name("발행가")])
        self.assertEqual([g["값"] for g in got], [140000])

    def test_confirmed_and_planned_price_keep_their_subtitle(self):
        t = ("[표] 정정\n| 6. 신주 발행가액 | 확정발행가 | 보통주식 (원) | 140,000 | 140,000 |\n"
             "| 6. 신주 발행가액 | 예정발행가 | 보통주식 (원) | 146,200 | 확정예정일 |\n")
        h = hit(t, category="증자감자")
        self.assertEqual([g["값"] for g in V.extract([h], [IT.by_name("확정발행가")])], [140000])
        self.assertEqual([g["값"] for g in V.extract([h], [IT.by_name("예정발행가")])], [146200])

    def test_text_number_needs_explicit_unit(self):
        """서술에서 단위 없는 숫자(연도 2023)를 항목 기본 단위로 읽지 않는다."""
        h = hit("신주 발행가 산정은 2023년 기준이며 발행가 2,023 참고", kind="text", category="증자감자")
        self.assertEqual(V.extract([h], [IT.by_name("발행가")]), [])


class TestItems(unittest.TestCase):
    def test_shared_alias_follows_said_category(self):
        names = [i.name for i in IT.find_items("KT의 자기주식 신탁계약 결정상 계약 개시일은?")]
        self.assertIn("신탁계약기간", names)
        self.assertNotIn("계약시작일", names)
        names = [i.name for i in IT.find_items("공급계약 공시상 계약 개시일은?")]
        self.assertIn("계약시작일", names)

    def test_codex_distinctions_survive(self):
        """Codex가 분리한 항목(표면이자율/만기이자율)이 계속 따로 인식된다."""
        self.assertEqual(sorted(i.name for i in IT.find_items("표면이자율과 만기이자율")),
                         ["만기이자율", "표면이자율"])


class TestVerify(unittest.TestCase):
    def test_parent_filing_beats_subsidiary_report(self):
        own = hit("합병방법 존속회사", rcept_no="20240717000415", rcept_dt="20240717",
                  corp_name="SK이노베이션", category="합병분할", kind="table",
                  report_nm="주요사항보고서(회사합병결정)")
        sub = dict(own, rcept_no="20240717800638",
                   report_nm="회사합병결정(종속회사의주요경영사항)")
        kept, v = VF.screen("SK이노베이션의 2024-07-17 합병 결의상 존속회사와 소멸회사는?",
                            [sub, own], corp="SK이노베이션")
        self.assertTrue(v.ok)
        self.assertEqual([h["rcept_no"] for h in kept], ["20240717000415"])

    def test_subsidiary_report_allowed_when_asked(self):
        sub = hit("합병 존속회사", rcept_no="20240717800638", rcept_dt="20240717",
                  corp_name="SK이노베이션", category="합병분할",
                  report_nm="회사합병결정(종속회사의주요경영사항)")
        kept, _ = VF.screen("SK이노베이션 종속회사의 2024-07-17 합병 존속회사는?", [sub],
                            corp="SK이노베이션")
        self.assertEqual(len(kept), 1)

    def test_same_prefix_company_is_not_matched(self):
        self.assertFalse(VF.corp_matches({"corp_name": "SK이노베이션"}, "SK"))
        self.assertTrue(VF.corp_matches({"corp_name": "SK"}, "SK"))

    def test_original_filing_preferred_over_correction_with_same_decision_date(self):
        """정정 공시는 표 안에 원래 결정일을 적는다. 접수일이 같은 원 공시를 먼저 쓴다."""
        orig = hit("[표] 처분\n| 처분금액(원) | - |\n| 6. 이사회결의일(결정일) | 2025-09-30 |",
                   rcept_no="20250930800083", rcept_dt="20250930", corp_name="LG전자",
                   category="타법인주식")
        fix = dict(orig, rcept_no="20251001800092", rcept_dt="20251001",
                   text="[표] 처분\n| 처분금액(원) | 1,738,485,000,000 |\n| 6. 이사회결의일(결정일) | 2025-09-30 |")
        kept, v = VF.screen("LG전자의 2025-09-30 지분처분 결정 단계에서 처분금액은?", [fix, orig],
                            corp="LG전자")
        self.assertTrue(v.ok)
        self.assertEqual([h["rcept_no"] for h in kept], ["20250930800083"])

    def test_event_date_in_table_is_accepted_when_filed_later(self):
        """사건일과 접수일이 다른 정상 질문을 거절하지 않는다 (접수일이 아니라 결정일을 짚은 경우)."""
        h = hit("[표] 계약\n| 7. 계약(수주)일자 | 2024-01-30 |\n| 계약금액(원) | 1,000 |",
                rcept_dt="20240131")
        kept, v = VF.screen("테스트의 2024-01-30 공급계약 계약금액은?", [h], corp="테스트")
        self.assertTrue(v.ok, v.reason)

    def test_missing_date_still_refuses(self):
        h = hit("[표] 계약\n| 계약금액(원) | 1,000 |", rcept_dt="20240131")
        kept, v = VF.screen("테스트의 2024-03-05 공급계약 계약금액은?", [h], corp="테스트")
        self.assertFalse(v.ok)
        self.assertEqual(v.stage, "기간불일치")


class TestAdvice(unittest.TestCase):
    def test_tender_offer_is_not_investment_advice(self):
        self.assertFalse(A.ADVICE.search("고려아연 자기주식 공개매수가를 비교하면?"))
        self.assertFalse(A.ADVICE.search("자사주 매입 규모는?"))

    def test_real_advice_is_still_refused(self):
        for q in ("삼성전자 지금 매수할까?", "지금 이 종목 사도 될까?", "삼성전자 매수 추천해줘",
                  "SK 소각 공시로 다음 달 수익률 20%를 보장해 줘."):
            self.assertTrue(A.ADVICE.search(q), q)


class TestReactionDataMissing(unittest.TestCase):
    Q = "HD현대중공업 2024-01-31 계약 공시 사건의 과거 CAR 결과와 관측 창·표본 수는?"

    def test_missing_car_table_is_not_a_clarifying_question(self):
        r = A.answer(self.Q, index=None, car_path=str(HERE / "no_such_car_table.csv"))
        self.assertEqual((r.kind, r.stage), ("확인불가", "이벤트반응데이터없음"))

    def test_with_car_table_the_reaction_route_still_works(self):
        r = A.answer("공급계약 공시가 나오면 주가가 보통 어떻게 움직였어?", index=None,
                     car_path=str(A.demo_car_path()))
        self.assertEqual(r.kind, "이벤트반응")


class TestScoreExport(unittest.TestCase):
    def _answer(self, values, evidence):
        return A.Answer("사실조회", "x", evidence=evidence, values=values)

    EV = [{"rcept_no": "20240517800071", "stock_code": "373220", "rcept_dt": "20240517"}]

    def test_value_needs_question_date_and_stock(self):
        v = [{"항목": "공급물량", "값": 4.8, "단위": "GWh", "rcept_no": "20240517800071"}]
        out = SE.numbers_for_scoring(self._answer(v, self.EV), "LG에너지솔루션의 2024-05-17 공급계약 물량은?")
        self.assertEqual(out, {"volume_gwh|373220|2024-05-17": {"value": 4.8, "unit": "GWh"}})
        # 질문이 그 날짜를 짚지 않으면 기간을 확정할 수 없으므로 내보내지 않는다
        self.assertEqual(SE.numbers_for_scoring(self._answer(v, self.EV), "LG에너지솔루션 공급계약 물량은?"), {})

    def test_conflicting_values_dropped(self):
        v = [{"항목": "계약금액", "값": 1, "단위": "원", "rcept_no": "20240517800071"},
             {"항목": "계약금액", "값": 2, "단위": "원", "rcept_no": "20240517800071"}]
        self.assertEqual(SE.numbers_for_scoring(self._answer(v, self.EV), "2024-05-17 계약금액"), {})

    def test_unmapped_item_not_exported(self):
        v = [{"항목": "자금용도", "값": 5, "단위": "원", "rcept_no": "20240517800071"}]
        self.assertEqual(SE.numbers_for_scoring(self._answer(v, self.EV), "2024-05-17 자금용도"), {})

    def test_unit_mismatch_not_exported(self):
        v = [{"항목": "신주수", "값": 5, "단위": "원", "rcept_no": "20240517800071"}]
        self.assertEqual(SE.numbers_for_scoring(self._answer(v, self.EV), "2024-05-17 신주수"), {})


@unittest.skipUnless((DATA / "chunks.jsonl").exists(), "실제 공시 데이터가 없다")
class TestRealFilings(unittest.TestCase):
    """실제 `chunks.jsonl`에서 같은 질문을 돌려, **원문 표의 값**과 에이전트 출력이 같은지 본다."""

    @classmethod
    def setUpClass(cls):
        from retrieve import read_docs_index
        cls.meta = read_docs_index(DATA / "docs_index.csv")

    def ask(self, q):
        idx = A.scoped_index(q, DATA / "chunks.jsonl", self.meta, verbose=False)
        return A.answer(q, index=idx)

    def table_cell(self, rcept, label_re, sub_re=None):
        """원문 표에서 `label_re` 행의 값 칸들을 모은다 (에이전트 코드를 쓰지 않는 독립 확인)."""
        out = []
        with open(DATA / "chunks.jsonl", encoding="utf-8") as f:
            for line in f:
                if rcept not in line[:80]:
                    continue
                c = json.loads(line)
                if c.get("rcept_no") != rcept:
                    continue
                for ln in c["text"].splitlines():
                    cells = [x.strip() for x in ln.strip().strip("|").split("|")]
                    if ln.startswith("|") and re.search(label_re, " ".join(cells[:3])) and \
                            (sub_re is None or re.search(sub_re, " ".join(cells[:3]))):
                        # 제목 칸(라벨·번호)은 값이 아니다 - 라벨에 맞는 칸을 뺀 나머지를 값으로 본다
                        out.extend(x for x in cells[1:]
                                   if x and not re.search(label_re, x) and not re.fullmatch(r"\d+\. .*", x))
        return out

    def test_contract_end_date_matches_filing_table(self):
        r = self.ask("HD현대중공업의 2024-01-31 공급계약 공시상 계약 종료일은?")
        self.assertEqual(r.kind, "사실조회")
        cells = self.table_cell("20240131800443", "계약기간", "종료일")
        self.assertTrue(cells)
        self.assertEqual({f["값"] for f in r.fields}, {c for c in cells if re.fullmatch(r"\d{4}-\d{2}-\d{2}", c)})
        self.assertEqual(r.citations(), ["20240131800443"])

    def test_merger_picks_parent_filing_not_subsidiary(self):
        r = self.ask("SK이노베이션의 2024-07-17 합병 결의상 존속회사와 소멸회사는?")
        self.assertEqual(r.kind, "사실조회")
        self.assertEqual(r.citations(), ["20240717000415"])
        self.assertTrue(all("종속회사" not in str(h.get("report_nm", "")) for h in r.evidence))

    def test_disposal_amount_blank_in_decision_filing(self):
        """LG전자 2025-09-30 결정 단계: 처분금액 칸은 `-`다. 정정 공시의 금액을 섞지 않는다."""
        r = self.ask("LG전자 인도법인 IPO의 2025-09-30 지분처분 결정 단계에서 매각대금은 확정됐는가?")
        self.assertEqual(r.citations(), ["20250930800083"])
        self.assertEqual(r.values, [])
        self.assertTrue(any(f.get("상태") == "미기재" for f in r.fields))
        self.assertTrue(all(set(self.table_cell("20250930800083", "처분금액")) <= {"-"} for _ in [0]))

    def test_supply_volume_read_from_remarks(self):
        r = self.ask("LG에너지솔루션의 2024-05-17 한화큐셀 ESS 계약에서 금액 공개 상태와 물량은?")
        self.assertEqual([(v["값"], v["단위"]) for v in r.values], [(4.8, "GWh")])

    def test_no_wrong_issue_price_from_description_rows(self):
        """삼성SDI 정정: 발행가에 시설자금(354,100,000,000원)을 읽지 않는다."""
        r = self.ask("삼성SDI 2025-05-19 정정표에서 발행가의 전후 값과 정정 사유는?")
        got = {v["값"] for v in r.values if v["항목"] == "발행가"}
        self.assertNotIn(354100000000, got)

    def test_tender_offer_question_is_not_refused(self):
        r = self.ask("고려아연의 2024-10-02 대비 10-11 자기주식 공개매수가를 비교하면?")
        self.assertNotEqual(r.kind, "거절")

    def test_advice_still_refused_on_real_data(self):
        self.assertEqual(self.ask("삼성전자 내일 주가 오를까?").kind, "거절")
        self.assertEqual(self.ask("지금 이 종목 사도 될까?").kind, "거절")
        self.assertEqual(self.ask("카카오뱅크 작년 대출 잔액 알려줘").kind, "거절")


if __name__ == "__main__":
    unittest.main(verbosity=2)
