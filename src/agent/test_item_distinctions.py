"""질문별 항목 구분 회귀 검사. 공시 원문 추출 검증을 대체하지 않는다."""
import unittest

import items


class ItemDistinctions(unittest.TestCase):
    def test_specific_and_combined_questions(self):
        pairs = [
            ("표면이자율", "만기이자율", "표면이자율", "만기이자율"),
            ("주당배당금", "배당금총액", "주당배당금", "배당금총액"),
            ("존속회사", "소멸회사", "존속회사", "소멸회사"),
            ("합병비율", "분할비율", "합병비율", "분할비율"),
            ("취득지분율", "보유지분율", "취득지분율", "보유지분율"),
            ("직원 수", "평균급여", "직원현황", "1인평균급여액"),
            ("소송", "소송가액", "소송내역", "소송가액"),
            ("정정사유", "제출이력", "정정사유", "제출이력"),
        ]
        for left, right, left_name, right_name in pairs:
            with self.subTest(left=left, right=right):
                names = lambda q: {item.name for item in items.find_items(q)}
                self.assertEqual(names(left), {left_name})
                self.assertEqual(names(right), {right_name})
                self.assertEqual(names(left + " 및 " + right), {left_name, right_name})

    def test_ambiguous_standalone_terms(self):
        for question in ("이자율", "지분율", "1인당 평균"):
            with self.subTest(question=question):
                self.assertEqual(items.find_items(question), [])

    def test_ambiguous_category_and_generic_words(self):
        for question in ("IPO", "공개매수", "신탁", "소각", "계약", "지배구조보고서", "증권신고서"):
            with self.subTest(question=question):
                self.assertEqual(items.find_categories(question), ())
        for question in ("증자 금액", "배당 금액", "타법인주식 금액", "자기주식 가격", "자기주식 기간"):
            with self.subTest(question=question):
                self.assertEqual(items.find_items(question), [])


if __name__ == "__main__":
    unittest.main()
