"""
3차 회귀 테스트 — 같은 기업의 서로 다른 공시 사건이 섞이지 않는가.

이 파일이 답하는 질문
  - 증자 사건을 증자방식·결의일로 가르고 정정 공시를 근거로만 연결하는가?
  - 질문의 한정어(제3자배정)가 표 값과 서술 추출까지 유지되는가?
  - 날짜 없는 질문에서 후보 사건이 둘 이상이면 임의로 고르지 않는가?
  - 같은 날 접수된 정정 공시가 다른 건의 정정이면 섞지 않는가?
  - 한 칸에 몰린 값은 열 대응을 입증할 때만 읽는가?

특정 회사·날짜·정답을 코드에 넣지 않았다. 합성 케이스는 공시에서 흔한 꼴이고, 실제 공시 테스트는 원문
행에서 독립적으로 읽은 값과 비교한다.   실행: python -m unittest test_round3   (src/agent에서)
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
import capital_events as CE  # noqa: E402
import extractors as EX  # noqa: E402
from retrieve import Index  # noqa: E402

DATA = HERE.parents[1] / "data" / "DArtB_공시데이터" / "parsed"


def chunk(rcept, dt, nm, text, corp="가기업", cat="증자감자", n=0):
    return {"rcept_no": rcept, "rcept_dt": dt, "report_nm": nm, "corp_name": corp, "corp_code": "00000001",
            "category": cat, "kind": "table", "text": text, "table_id": f"{rcept}_t{n}", "chunk_id": f"{rcept}_c{n}"}


def table(method, decision, payment, shares="1,000", extra=""):
    return ("[표] 유상증자결정\n"
            f"| 1. 신주의 종류와 수 | 보통주식 (주) | {shares} |\n"
            f"| 5. 증자방식 | 5. 증자방식 | {method} |\n"
            f"| 12. 납입일 | 12. 납입일 | {payment} |\n"
            f"| 19. 이사회결의일(결정일) | 19. 이사회결의일(결정일) | {decision} |\n" + extra)


def index_of(chunks, corp="가기업"):
    idx = Index.from_chunks(chunks, corp_names={corp})
    return idx


def scope_of(corp, events, cats=("증자감자",)):
    return {"corp": corp, "corps": [corp], "events": events, "categories": list(cats),
            "said_categories": list(cats), "sections": [], "items": []}


class TestCapitalEventClustering(unittest.TestCase):
    def _f(self, rno, dt, nm, method, dates):
        return CE.Filing(rno, dt, nm, method, set(dates), correction=nm.startswith("[기재정정]"))

    def test_two_methods_same_year_are_two_events(self):
        fs = [self._f("1", "20250320", "주요사항보고서(유상증자결정)", "주주배정후실권주일반공모", ["2025-03-20"]),
              self._f("2", "20250418", "주요사항보고서(유상증자결정)", "제3자배정증자", ["2025-04-18"]),
              self._f("3", "20250418", "[기재정정]주요사항보고서(유상증자결정)", "주주배정후실권주일반공모", ["2025-03-20", "2025-04-08"])]
        ev = CE.cluster(fs)
        groups = sorted(sorted(f.rcept_no for f in e.filings) for e in ev)
        self.assertEqual(groups, [["1", "3"], ["2"]])      # 같은 날 접수된 3과 2는 묶이지 않는다

    def test_chain_of_corrections_stays_connected(self):
        fs = [self._f("1", "20250320", "주요사항보고서(유상증자결정)", "주주배정", ["2025-03-20"]),
              self._f("2", "20250408", "[기재정정]주요사항보고서(유상증자결정)", "주주배정", ["2025-03-20", "2025-04-08"]),
              self._f("3", "20250430", "[기재정정]주요사항보고서(유상증자결정)", "주주배정", ["2025-04-08", "2025-04-30"])]
        self.assertEqual(len(CE.cluster(fs)), 1)

    def test_correction_without_date_overlap_is_not_linked(self):
        fs = [self._f("1", "20250320", "주요사항보고서(유상증자결정)", "주주배정", ["2025-03-20"]),
              self._f("2", "20250408", "[기재정정]주요사항보고서(유상증자결정)", "주주배정", ["2025-06-01"])]
        self.assertEqual(len(CE.cluster(fs)), 2)          # 근거가 없으면 같은 사건으로 보지 않는다

    def test_two_originals_never_merge(self):
        fs = [self._f("1", "20250320", "주요사항보고서(유상증자결정)", "주주배정", ["2025-03-20"]),
              self._f("2", "20250321", "주요사항보고서(유상증자결정)", "주주배정", ["2025-03-20"])]
        self.assertEqual(len(CE.cluster(fs)), 2)

    def test_subsidiary_reports_are_excluded(self):
        f = self._f("1", "20250320", "유상증자결정(종속회사의주요경영사항)", "주주배정", ["2025-03-20"])
        f.subsidiary = True
        self.assertEqual(CE.cluster([f]), [])

    def test_qualifier_match(self):
        self.assertTrue(CE.method_matches("제3자배정증자", {"제3자배정"}))
        self.assertFalse(CE.method_matches("주주배정후실권주일반공모", {"제3자배정"}))
        self.assertEqual(CE.qualifiers_in("제3자 배정 유상증자의 납입일"), {"제3자배정"})


class TestQualifierSurvivesExtraction(unittest.TestCase):
    PROSE = ("당사는 제3자배정 유상증자에 참여하는 계획을 2025년 04월 18일 이사회결의를 통해 결정하였으며, "
             "2025년 04월 28일자로 납입이 완료되었습니다. 이에 따라, 당사의 발행주식총수는 1,000주에서 1,200주로 변경되었습니다.")

    def _answer(self, q, chunks, events):
        idx = index_of(chunks)
        return A.answer(q, index=idx, scope=scope_of("가기업", events))

    def test_table_of_other_method_is_not_used_prose_is(self):
        """주주배정 정정 공시의 표(납입일 07-09)가 제3자배정 질문의 답이 되지 않는다."""
        cs = [chunk("A1", "20250430", "[기재정정]주요사항보고서(유상증자결정)",
                    table("주주배정후실권주일반공모", "2025년 04월 08일", "2025년 07월 09일")),
              chunk("A1", "20250430", "[기재정정]주요사항보고서(유상증자결정)", self.PROSE, n=1)]
        cs[1]["kind"] = "text"
        r = self._answer("가기업의 2025-04-30 제3자배정 납입 완료일과 발행주식총수 변화는?", cs,
                         [{"corp": "가기업", "date": "20250430", "rcepts": ["A1"]}])
        self.assertEqual(r.kind, "사실조회")
        got = {(v["항목"], str(v["값"])) for v in r.values + r.fields}
        self.assertIn(("납입일", "2025-04-28"), got)
        self.assertIn(("발행주식총수", "1000"), got)
        self.assertIn(("발행주식총수", "1200"), got)
        self.assertNotIn("2025-07-09", r.text)

    def test_table_of_matching_method_is_used(self):
        cs = [chunk("B1", "20250418", "주요사항보고서(유상증자결정)", table("제3자배정증자", "2025년 04월 18일", "2025년 04월 28일"))]
        r = self._answer("가기업의 2025-04-18 제3자배정 납입일은?", cs,
                         [{"corp": "가기업", "date": "20250418", "rcepts": ["B1"]}])
        self.assertIn("2025년 04월 28일", [f["값"] for f in r.fields])

    def test_no_matching_filing_means_unknown_not_other_events_value(self):
        cs = [chunk("A1", "20250430", "주요사항보고서(유상증자결정)", table("주주배정", "2025년 03월 20일", "2025년 06월 12일"))]
        r = self._answer("가기업의 2025-04-30 제3자배정 납입일은?", cs,
                         [{"corp": "가기업", "date": "20250430", "rcepts": ["A1"]}])
        self.assertEqual(r.kind, "확인불가")
        self.assertNotIn("06월 12일", r.text)


class TestDatelessCapitalQuestions(unittest.TestCase):
    def _chunks(self):
        planned = ("[표] 유상증자결정\n| 6. 신주 발행가액 | 확정발행가 | 보통주식 (원) | - | - | - |\n"
                   "| 6. 신주 발행가액 | 예정발행가 | 보통주식 (원) | 22,350 | 확정예정일 | 2023년 11월 03일 |\n")
        fixed = "[표] 유상증자결정\n| 6. 신주 발행가액 | 보통주식 (원) | 27,467 | 27,467 |\n"
        return [chunk("P1", "20230823", "주요사항보고서(유상증자결정)", table("주주배정후실권주일반공모", "2023년 08월 23일", "2023년 11월 28일") + planned),
                chunk("T1", "20230523", "주요사항보고서(유상증자결정)", table("제3자배정증자", "2023년 05월 23일", "2023년 05월 30일") + fixed, n=1)]

    def test_two_events_without_stage_terms_ask_back(self):
        idx = index_of(self._chunks())
        r = A.answer("가기업의 2023년 유상증자 발행가는?", index=idx, scope=scope_of("가기업", []))
        self.assertEqual((r.kind, r.stage), ("되묻기", "사건특정불가"))
        self.assertIn("P1", r.text)
        self.assertIn("T1", r.text)

    def test_stage_terms_pick_the_event_that_has_those_rows(self):
        idx = index_of(self._chunks())
        r = A.answer("가기업의 2023년 유상증자 예정발행가는?", index=idx, scope=scope_of("가기업", []))
        self.assertEqual(r.kind, "사실조회")
        self.assertIn(22350, [v["값"] for v in r.values])
        self.assertNotIn(27467, [v["값"] for v in r.values])    # 다른 증자 사건의 발행가는 섞지 않는다

    def test_qualifier_picks_event_by_method(self):
        idx = index_of(self._chunks())
        r = A.answer("가기업의 2023년 제3자배정 유상증자 발행가는?", index=idx, scope=scope_of("가기업", []))
        self.assertEqual(r.kind, "사실조회")
        self.assertIn(27467, [v["값"] for v in r.values])
        self.assertNotIn(22350, [v["값"] for v in r.values])


class TestCorrectionRelations(unittest.TestCase):
    ORIG = ("[표] 단일판매ㆍ공급계약 체결\n| - 체결계약명 | - 체결계약명 | 프로젝트 가 |\n"
            "| 2. 계약내역 | 계약금액(원) | 1,000 |\n")

    def _corr(self, target, name):
        return ("[표] 정정신고(보고)\n| 정정일자 | 2025-12-01 |\n| 2. 정정관련 공시서류제출일 | " + target + " | " + target + " |\n"
                "| 3. 정정사유 | 계약금액 변경 | 계약금액 변경 |\n| 정정항목 | 정정전 | 정정후 |\n"
                "| 2. 계약 내역 계약금액(원) | 1,000 | 1,500 |\n"
                "계약금액 변경 공시입니다.\n"
                f"| - 체결계약명 | - 체결계약명 | {name} |\n| 2. 계약내역 | 계약금액(원) | 1,500 |\n")

    def test_correction_of_other_filing_is_not_mixed_with_same_day_original(self):
        cs = [chunk("O1", "20260910", "단일판매ㆍ공급계약체결", self.ORIG, cat="공급계약"),
              chunk("C1", "20260910", "[기재정정]단일판매ㆍ공급계약체결", self._corr("2018-04-30", "프로젝트 나"), cat="공급계약")]
        r = A.answer("가기업의 2026-09-10 공급계약 계약금액은?", index=index_of(cs),
                     scope=scope_of("가기업", [{"corp": "가기업", "date": "20260910", "rcepts": ["O1", "C1"]}], ("공급계약",)))
        self.assertEqual([v["값"] for v in r.values], [1000])
        self.assertEqual([h["rcept_no"] for h in r.evidence], ["O1"])

    def test_correction_kept_when_question_mentions_correction_with_its_target(self):
        cs = [chunk("O1", "20251110", "단일판매ㆍ공급계약체결", self.ORIG, cat="공급계약"),
              chunk("C1", "20251201", "[기재정정]단일판매ㆍ공급계약체결", self._corr("2025-11-10", "프로젝트 가"), cat="공급계약")]
        r = A.answer("가기업의 2025-11-10 계약과 12-01 변경의 관계를 설명해 줘.", index=index_of(cs),
                     scope=scope_of("가기업", [{"corp": "가기업", "date": "20251110", "rcepts": ["O1"]},
                                               {"corp": "가기업", "date": "20251201", "rcepts": ["C1"]}], ("공급계약",)))
        txt = r.text
        self.assertIn("C1은 O1(접수일 2025-11-10)의 정정 공시", txt)
        self.assertIn("1,000 → 1,500", txt)

    def test_same_target_date_but_different_contract_name_is_not_linked(self):
        cs = [chunk("O1", "20251110", "단일판매ㆍ공급계약체결", self.ORIG, cat="공급계약"),
              chunk("C1", "20251201", "[기재정정]단일판매ㆍ공급계약체결", self._corr("2025-11-10", "프로젝트 다"), cat="공급계약")]
        r = A.answer("가기업의 2025-11-10 계약과 12-01 변경의 관계를 설명해 줘.", index=index_of(cs),
                     scope=scope_of("가기업", [{"corp": "가기업", "date": "20251110", "rcepts": ["O1"]},
                                               {"corp": "가기업", "date": "20251201", "rcepts": ["C1"]}], ("공급계약",)))
        self.assertIn("같은 건으로 단정하지 않음", r.text)
        self.assertNotIn("의 정정 공시 —", r.text)

    def test_unrelated_contract_is_reported_as_separate(self):
        other = ("[표] 단일판매ㆍ공급계약 체결\n| - 체결계약명 | - 체결계약명 | 프로젝트 라 |\n| 2. 계약내역 | 계약금액(원) | 7 |\n")
        cs = [chunk("O1", "20251110", "단일판매ㆍ공급계약체결", self.ORIG, cat="공급계약"),
              chunk("O2", "20251126", "단일판매ㆍ공급계약체결", other, cat="공급계약"),
              chunk("C1", "20251201", "[기재정정]단일판매ㆍ공급계약체결", self._corr("2025-11-10", "프로젝트 가"), cat="공급계약")]
        r = A.answer("가기업의 2025-11-10, 11-26 계약과 12-01 변경의 관계를 설명해 줘.", index=index_of(cs),
                     scope=scope_of("가기업", [{"corp": "가기업", "date": "20251110", "rcepts": ["O1"]},
                                               {"corp": "가기업", "date": "20251126", "rcepts": ["O2"]},
                                               {"corp": "가기업", "date": "20251201", "rcepts": ["C1"]}], ("공급계약",)))
        self.assertIn("O2은 질문 범위의 정정 공시들의 정정 대상으로 확인되지 않음", r.text)


class TestSlashCellPrice(unittest.TestCase):
    ROW = ("| 6. 신주 발행가액 | 확정발행가 / 예정발행가 | 보통주식 (원) / 기타주식 (원) / 보통주식 (원) / 기타주식 (원) | "
           "- / {n} / - | - / 확정예정일 | - / 2023년 11월 03일 / - |")

    def test_unproven_alignment_is_not_asserted(self):
        sp = EX.slash_price(["[표] 증자\n" + self.ROW.format(n="22,350")])
        self.assertEqual((sp["값"], sp["role"]), (22350, None))

    def test_alignment_proven_by_named_column_statement_in_same_filing(self):
        t = ("[표] 증자\n" + self.ROW.format(n="21,850") + "\n"
             "| 6. 신주 발행가액 | 정정 | 예정발행가 보통주식 (원) 22,350 기타주식 (원) - | 예정발행가 보통주식 (원) 21,850 기타주식 (원) - |")
        sp = EX.slash_price([t])
        self.assertEqual((sp["값"], sp["role"]), (21850, "예정발행가"))

    def test_two_numbers_in_cell_are_not_read(self):
        self.assertIsNone(EX.slash_price(["| 6. 신주 발행가액 | 확정발행가 / 예정발행가 | a / b | 100 / 200 / - |"]))


class TestQualifiedProse(unittest.TestCase):
    def test_reads_only_near_the_qualifier(self):
        t = ("2025년 06월 12일자로 납입이 완료되었습니다. " + "무관한 문장입니다. " * 80 +
             "제3자배정 유상증자는 2025년 04월 28일자로 납입이 완료되었습니다.")
        got = EX.qualified_prose_facts(t, {"제3자배정"})
        self.assertEqual([g["값"] for g in got if g["항목"] == "납입일"], ["2025-04-28"])

    def test_no_qualifier_no_facts(self):
        self.assertEqual(EX.qualified_prose_facts("2025년 04월 28일자로 납입이 완료되었습니다.", {"제3자배정"}), [])


class TestSentenceGuards(unittest.TestCase):
    """서술 문장에서 값을 읽을 때 다른 수량·다른 단위를 항목 값으로 읽지 않는다."""

    def _read(self, sentence, item_name, category="공급계약"):
        import items as IT
        import values as V
        h = {"rcept_no": "20250101000001", "rcept_dt": "20250101", "corp_name": "가기업", "category": category,
             "kind": "text", "text": sentence, "table_id": ""}
        return V.extract([h], [IT.by_name(item_name)])

    def test_percent_of_sales_is_not_contract_amount(self):
        t = "상기 2항의 계약금액은 최근매출액의 2.5%를 초과하며, 공시의무사항에 해당함"
        self.assertEqual(self._read(t, "계약금액"), [])

    def test_other_quantity_between_name_and_number(self):
        t = "해지금액은 당초 계약금액에서 이행금액 106,652,403,658원을 제외한 금액입니다."
        self.assertEqual(self._read(t, "계약금액"), [])

    def test_plain_sentence_with_matching_unit_still_read(self):
        t = "본 계약의 계약금액은 1,200억원입니다."
        got = self._read(t, "계약금액")
        self.assertEqual([g["값"] for g in got], [120_000_000_000])


class TestRound4StatusAndIdentity(unittest.TestCase):
    """공개·확정 상태 판정은 공시가 직접 적은 근거로만, 정정 연결은 식별 정보가 있을 때만."""

    SUPPLY = ("[표] 단일판매ㆍ공급계약 체결\n| 3. 계약상대 | 3. 계약상대 | 유럽 소재 제약사 |\n"
              "| 2. 계약내역 | 계약금액(원) | - |\n"
              "| 8. 공시유보 관련내용 | 유보사유 | 경영상 비밀유지 |\n| 8. 공시유보 관련내용 | 유보기한 | 2033-12-31 |\n")
    NOTE = "\n- 계약상대는 경영상 비밀유지 사유로 2033년 12월 31일 공개될 예정이며, 해당 일자 이후 공시함."

    def _ask(self, q, text, cat="공급계약"):
        cs = [chunk("S1", "20260910", "단일판매ㆍ공급계약체결", text, cat=cat)]
        return A.answer(q, index=index_of(cs), scope=scope_of("가기업", [{"corp": "가기업", "date": "20260910", "rcepts": ["S1"]}], (cat,)))

    def test_counterparty_nondisclosure_needs_direct_sentence(self):
        r = self._ask("가기업의 2026-09-10 공급계약 계약상대방 실명은 공개됐는가?", self.SUPPLY + self.NOTE)
        self.assertIn("실명 비공개", r.text)
        self.assertIn("2033-12-31", r.text)

    def test_reserve_row_without_counterparty_sentence_is_not_asserted(self):
        r = self._ask("가기업의 2026-09-10 공급계약 계약상대방 실명은 공개됐는가?", self.SUPPLY)
        self.assertNotIn("실명 비공개", r.text)
        self.assertIn("단정하지 않음", r.text)

    def test_keyword_elsewhere_does_not_make_counterparty_private(self):
        t = ("[표] 단일판매ㆍ공급계약 체결\n| 3. 계약상대 | 3. 계약상대 | 나이스회사 |\n"
             "- 계약금액은 경영상 비밀유지 사유로 유보함")
        r = self._ask("가기업의 2026-09-10 공급계약 계약상대방은 공개됐는가?", t)
        self.assertNotIn("실명 비공개", r.text)

    def test_amount_blank_with_reserve_is_nondisclosed(self):
        r = self._ask("가기업의 2026-09-10 공급계약 금액이 공개됐는가?", self.SUPPLY)
        self.assertIn("비공개(공시유보)", r.text)

    def test_blank_without_evidence_is_not_classified(self):
        t = "[표] 타법인 처분결정\n| 2. 처분내역 | 처분금액(원) | - | - |\n"
        r = self._ask("가기업의 2026-09-10 지분처분 처분금액은 확정됐는가?", t, cat="타법인주식")
        self.assertNotIn("미확정:", r.text)
        self.assertNotIn("비공개(공시유보)", r.text)
        self.assertIn("판정하지 않음", r.text)

    def test_decision_word_adds_resolution_date_only_with_qualifier(self):
        prose = ("당사는 제3자배정 유상증자에 참여하는 계획을 2025년 04월 18일 이사회결의를 통해 결정하였으며, "
                 "2025년 04월 28일자로 납입이 완료되었습니다.")
        c = chunk("A1", "20250430", "[기재정정]주요사항보고서(유상증자결정)", prose)
        c["kind"] = "text"
        cs = [chunk("A1", "20250430", "[기재정정]주요사항보고서(유상증자결정)", table("주주배정", "2025년 04월 08일", "2025년 07월 09일")), c]
        r = A.answer("가기업의 2025-04-30 제3자배정 결정·납입 완료일은?", index=index_of(cs),
                     scope=scope_of("가기업", [{"corp": "가기업", "date": "20250430", "rcepts": ["A1"]}]))
        got = {(f["항목"], f["값"]) for f in r.fields}
        self.assertIn(("이사회결의일", "2025-04-18"), got)
        self.assertNotIn("2025-04-08", r.text)
        self.assertNotIn("2025-07-09", r.text)

    def test_text_value_is_dropped_when_table_value_exists(self):
        """정관 조항 속 `발행주식수 ... 1주`가 표의 신주 수와 함께 답으로 나오지 않는다."""
        import items as IT
        import values as V
        table_hit = chunk("N1", "20260727", "주요사항보고서(유상증자결정)",
                          "[표] 유상증자결정\n| 1. 신주의 종류와 수 | 보통주식 (주) | 7,241,564 |\n")
        text_hit = chunk("N1", "20260727", "주요사항보고서(유상증자결정)",
                         "정관 제10조 신주인수권 발행주식수의 100분의 20 이내에서 발행주식수 1주당 배정", n=1)
        text_hit["kind"] = "text"
        got = V.extract([table_hit, text_hit], [IT.by_name("신주수")])
        self.assertEqual([g["값"] for g in got], [7241564])

    def _disposal(self, rno, dt, issuer, corr=False, target=""):
        head = (f"[표] 정정\n| 정정일자 | {dt} |\n| 2. 정정관련 공시서류제출일 | {target} | {target} |\n"
                "| 3. 정정사유 | 처분금액 확정 | 처분금액 확정 |\n| 정정항목 | 정정전 | 정정후 |\n"
                "| 2. 처분내역_처분금액(원) | - | 500 |\n") if corr else "[표] 처분결정\n"
        body = (f"| 1. 발행회사 | 회사명 / 국적 | {issuer} / 인도 |\n| 2. 처분내역 | 처분금액(원) | "
                + ("500" if corr else "-") + " |\n")
        return chunk(rno, dt.replace("-", ""), ("[기재정정]" if corr else "") + "타법인주식및출자증권처분결정",
                     head + body, cat="타법인주식")

    def test_correction_with_same_issuer_is_linked(self):
        cs = [self._disposal("D1", "2025-09-30", "ALPHA LTD"),
              self._disposal("D2", "2025-10-01", "ALPHA LTD", True, "2025-09-30")]
        r = A.answer("가기업의 2025-09-30 지분처분의 정정 후 확정 처분금액은?", index=index_of(cs),
                     scope=scope_of("가기업", [{"corp": "가기업", "date": "20250930", "rcepts": ["D1"]}], ("타법인주식",)))
        self.assertIn("D2", [h["rcept_no"] for h in r.evidence])

    def test_correction_with_other_issuer_is_not_linked(self):
        cs = [self._disposal("D1", "2025-09-30", "ALPHA LTD"),
              self._disposal("D2", "2025-10-01", "BETA LTD", True, "2025-09-30")]
        r = A.answer("가기업의 2025-09-30 지분처분의 정정 후 확정 처분금액은?", index=index_of(cs),
                     scope=scope_of("가기업", [{"corp": "가기업", "date": "20250930", "rcepts": ["D1"]}], ("타법인주식",)))
        self.assertNotIn("D2", [h["rcept_no"] for h in r.evidence])
        self.assertIn("같은 건의 정정으로 확인되지 않아", r.text)


@unittest.skipUnless((DATA / "chunks.offsets.json").exists(), "실제 공시 데이터/오프셋 색인이 없다")
class TestRealFilingsRound3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from retrieve import read_docs_index
        cls.meta = read_docs_index(DATA / "docs_index.csv")

    def ask(self, q):
        idx = A.scoped_index(q, DATA / "chunks.jsonl", self.meta, verbose=False)
        return A.answer(q, index=idx)

    def test_third_party_question_does_not_return_shareholder_allocation_dates(self):
        r = self.ask("한화에어로스페이스의 2025-04-30 증권신고서가 기록한 제3자배정 결정·납입 완료일과 그 전후 발행주식총수 변화를 설명해 줘.")
        text = r.text
        self.assertNotIn("2025년 07월 09일", text)
        self.assertNotIn("2025-07-09", text)
        got = {(v["항목"], str(v["값"])) for v in r.values + r.fields}
        self.assertIn(("납입일", "2025-04-28"), got)
        self.assertIn(("발행주식총수", "45581161"), got)
        self.assertIn(("발행주식총수", "47296201"), got)

    def test_dateless_question_stays_inside_one_event(self):
        r = self.ask("한화오션 2023년 증자의 예정·중간·최종 발행가 변화와 각 공개일을 설명해 줘.")
        self.assertEqual(r.kind, "사실조회")
        allowed = {"20230823000265", "20230907000281", "20230921000008", "20231106000001"}   # 같은 사건의 접수번호 사슬
        self.assertTrue(set(r.citations()) <= allowed, r.citations())
        self.assertNotIn(19150, [v["값"] for v in r.values])
        self.assertNotIn(27467, [v["값"] for v in r.values])

    def test_same_day_correction_of_other_contract_is_not_mixed(self):
        r = self.ask("삼성바이오로직스의 2026-09-10 유럽 제약사 CMO 계약 상대방 실명은 공개됐는가?")
        self.assertEqual(r.citations(), ["20260910800388"])

    def test_original_and_correction_relation_is_evidence_based(self):
        r = self.ask("LS ELECTRIC 2025-11-10 데이터센터 계약과 12-01 변경, 11-26 신재생 계약의 관계를 설명해 줘.")
        self.assertIn("20251201800009은 20251110800106(접수일 2025-11-10)의 정정 공시", r.text)
        self.assertIn("20251126800086은 질문 범위의 정정 공시들의 정정 대상으로 확인되지 않음", r.text)
        self.assertIn("132,910,198,720 → 190,477,893,840", r.text)

    def test_one_cell_price_is_not_guessed_for_original_filing(self):
        r = self.ask("한화오션의 2023-08-23 증권신고서상 신주 수와 22,350원 발행가의 상태는?")
        prices = [v for v in r.values if v["항목"] in ("발행가", "예정발행가", "확정발행가")]
        self.assertEqual(prices, [])
        self.assertTrue(any(f.get("상태") == "불확실" for f in r.fields))

    def test_chain_of_corrections_in_real_data(self):
        r = self.ask("LG전자 인도법인 IPO 지분처분의 2025-09-30 결정부터 10-01 조건 확정, 10-14 KIND 게재 정정까지 공개 단계와 날짜를 순서대로 나열해 줘.")
        self.assertIn("20251014800001은 20251001800092(접수일 2025-10-01)의 정정 공시", r.text)

    def test_corrected_question_follows_the_chain_to_the_latest_filing(self):
        r = self.ask("LG전자의 2025-09-30 지분처분의 정정 후 확정 처분금액은?")
        got = [v["값"] for v in r.values if v["항목"] == "지분처분금액"]
        self.assertEqual(got, [1_856_757_000_000])        # 10-01 정정 값이 아니라 사슬의 마지막(10-14) 값

    def test_initial_question_keeps_the_decision_stage(self):
        r = self.ask("LG전자 인도법인 IPO의 2025-09-30 지분처분 결정 단계에서 매각대금은 확정됐는가?")
        self.assertEqual(r.citations(), ["20250930800083"])
        self.assertEqual(r.values, [])

    def test_tender_offer_price_before_and_after_correction(self):
        r = self.ask("고려아연의 2024-10-02 대비 10-11 자기주식 공개매수가를 비교하면?")
        got = {v["사건"].split()[-1]: v["값"] for v in r.values if v["항목"] == "공개매수가"}
        self.assertEqual(got, {"2024-10-02": 830_000, "2024-10-11": 890_000})

    def test_parent_subsidiary_merger_still_separated(self):
        r = self.ask("SK이노베이션의 2024-07-17 합병 결의상 존속회사와 소멸회사는?")
        self.assertEqual(r.citations(), ["20240717000415"])

    def test_trust_contract_period_not_mixed_with_other_start_dates(self):
        r = self.ask("KT의 2026-02-10 자기주식 신탁계약 결정상 계약 개시일은?")
        self.assertEqual(r.citations(), ["20260210000397"])
        self.assertTrue(all(f["항목"] == "신탁계약기간" for f in r.fields))
    def test_status_questions_on_real_filings(self):
        r = self.ask("삼성바이오로직스의 2026-09-10 유럽 제약사 CMO 계약 상대방 실명은 공개됐는가?")
        self.assertIn("실명 비공개", r.text)
        self.assertIn("2033-12-31", r.text)
        r = self.ask("LG에너지솔루션의 2024-05-17 한화큐셀 ESS 계약에서 금액 공개 상태와 물량은?")
        self.assertIn("비공개(공시유보)", r.text)
        self.assertEqual([(v["값"], v["단위"]) for v in r.values if v["항목"] == "공급물량"], [(4.8, "GWh")])
        r = self.ask("LG전자 인도법인 IPO의 2025-09-30 지분처분 결정 단계에서 매각대금은 확정됐는가?")
        self.assertIn("판정하지 않음", r.text)
        self.assertEqual(r.values, [])

    def test_third_party_resolution_date_is_read(self):
        r = self.ask("한화에어로스페이스의 2025-04-30 증권신고서가 기록한 제3자배정 결정·납입 완료일과 그 전후 발행주식총수 변화를 설명해 줘.")
        got = {(f["항목"], f["값"]) for f in r.fields}
        self.assertIn(("이사회결의일", "2025-04-18"), got)
        self.assertIn(("납입일", "2025-04-28"), got)
        self.assertNotIn("2025-04-08", r.text)

if __name__ == "__main__":
    unittest.main(verbosity=2)
