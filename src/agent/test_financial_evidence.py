"""합성 표의 수치와 근거 검증 회귀 테스트; 실제 공시 검증은 별도다."""
import unittest

import items
import values
import answer
import verify
from retrieve import Index


def hit(text, category="사채발행"):
    return {"rcept_no": "20260101000001", "table_id": "test_table", "corp_name": "테스트회사",
            "category": category, "kind": "table", "section": "(문서 시작)",
            "report_nm": "테스트 공시", "text": text}


class FinancialEvidence(unittest.TestCase):
    def test_specific_dates_and_prices(self):
        for q, name in [("계약시작일", "계약시작일"), ("계약종료일", "계약종료일"),
                        ("납기", "납기"), ("예정발행가", "예정발행가"),
                        ("확정발행가", "확정발행가")]:
            with self.subTest(q=q):
                self.assertEqual([x.name for x in items.find_items(q)], [name])

    def test_zero_and_matching_row(self):
        h = hit("[표]\n| 구분 | 표면이자율(%) | 0 |\n| 구분 | 만기이자율(%) | 2 |")
        for name, expected in [("표면이자율", 0), ("만기이자율", 2)]:
            result = values.extract([h], [items.by_name(name)])
            self.assertEqual([(v["값"], v["단위"], v["열번호"]) for v in result], [(expected, "%", 3)])
            self.assertEqual(result[0]["rcept_no"], h["rcept_no"])

    def test_ambiguous_columns_and_missing_receipt(self):
        h = hit("[표]\n| 항목 | 당기 | 전기 |\n| 표면이자율 | 1 | 2 |")
        self.assertEqual(values.extract([h], [items.by_name("표면이자율")]), [])

    def test_repeated_merged_cells_from_real_disclosure(self):
        # 접수번호 20230405800944의 공급계약 표 행.
        h = hit("[표] 단일판매ㆍ공급계약 체결\n"
                "| 1. 판매ㆍ공급계약 구분 | 1. 판매ㆍ공급계약 구분 | 공사수주 | 공사수주 |\n"
                "| 2. 계약내역 | 계약금액(원) | 266,799,300,000 | 266,799,300,000 |",
                "공급계약")
        h["rcept_no"] = "20230405800944"
        h["table_id"] = "20230405800944_00_t0003"
        result = values.extract([h], [items.by_name("계약금액")])
        self.assertEqual([(x["값"], x["단위"]) for x in result], [(266799300000, "원")])
        self.assertEqual((result[0]["행번호"], result[0]["열번호"]), (2, 3))
        h = hit("[표]\n| 표면이자율 | 1 |")
        h["rcept_no"] = ""
        self.assertEqual(values.extract([h], [items.by_name("표면이자율")]), [])

    def test_text_does_not_take_later_amount(self):
        h = hit("표면이자율 0.0%, 만기이자율 2.0%, 운영자금 200억원")
        h["kind"] = "text"
        v = values.extract([h], [items.by_name("표면이자율")])
        self.assertEqual([(x["값"], x["단위"]) for x in v], [(0, "%")])

    def test_disclosed_rate_range_is_not_a_single_rate(self):
        # 접수번호 20230711800473의 sections.jsonl에서 확인한 문구.
        h = hit("본 사채의 표면이자율은 연 0.75% ~ 1.25%, 만기이자율은 연 0.75% ~ 1.25%")
        h["kind"] = "text"
        h["rcept_no"] = "20230711800473"
        self.assertEqual(values.extract([h], [items.by_name("표면이자율")]), [])

    def test_answer_refuses_ambiguous_numeric_row(self):
        h = hit("[표]\n| 항목 | 당기 | 전기 |\n| 표면이자율 | 1 | 2 |")
        idx = Index.from_chunks([h])
        result = answer.answer("테스트회사 표면이자율은?", index=idx)
        self.assertEqual(result.kind, "확인불가")
        self.assertEqual(result.values, [])

    def test_specific_filing_date_excludes_later_disclosure(self):
        earlier = hit("[표]\n| 처분금액(원) | - |", "타법인주식")
        later = hit("[표]\n| 처분금액(원) | 1,856,757,000,000 |", "타법인주식")
        earlier["rcept_dt"] = "20250930"
        later["rcept_dt"] = "20251014"
        kept, verdict = verify.screen("2025-09-30 지분 처분 금액은?", [earlier, later])
        self.assertFalse(verdict.ok)
        self.assertEqual(kept, [])

    def test_two_dates_require_evidence_for_both(self):
        h = hit("[표]\n| 표면이자율(%) | 1 |")
        h["rcept_dt"] = "20250930"
        kept, verdict = verify.screen("2025-09-30과 2025-10-14 표면이자율 비교", [h])
        self.assertFalse(verdict.ok)
        self.assertEqual(kept, [])


if __name__ == "__main__":
    unittest.main()
