# -*- coding: utf-8 -*-
"""쉬운 말 규칙(plain.py) 테스트. 실행: python src/apps/disclosure_report/tests/test_plain.py

보는 것
  - **판정 기준이 상수에 고정돼 있고** 경계에서 라벨이 정확히 갈리는지 (결과를 보고
    바꾸지 않았다는 것을 코드로 보이는 부분이다)
  - 표본이 기준 미만이면 **판정 문장을 쓰지 않는지**
  - 20일 값은 "다른 요인 포함 가능" 문구 **없이는 나오지 않는지**
  - 만든 문장이 금지 표현 검사(철칙 4)를 통과하는지
  - 금액 표기와 조사가 사람이 읽는 꼴인지
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(REPO / "src" / "agent"))
sys.path.insert(0, str(REPO / "src" / "analysis"))

import plain as P  # noqa: E402
import report as RP  # noqa: E402


class ThresholdTests(unittest.TestCase):
    def test_size_bins_are_fixed(self):
        self.assertEqual(P.SIZE_BINS, (0.25, 0.75))        # 바꾸려면 README도 같이 고친다
        self.assertEqual(P.Z_BINS, (1.0, 2.0))

    def test_size_label_boundaries(self):
        lo, hi = P.SIZE_BINS
        self.assertEqual(P.size_label(lo - 1e-9), "작은 편")
        self.assertEqual(P.size_label(lo), "평범한 편")      # 경계는 가운데에 넣는다
        self.assertEqual(P.size_label(hi), "평범한 편")
        self.assertEqual(P.size_label(hi + 1e-9), "큰 편")
        self.assertIsNone(P.size_label(None))

    def test_z_label_boundaries(self):
        self.assertEqual(P.z_label(0.99), "평소 변동 범위 안")
        self.assertEqual(P.z_label(1.0), "평소보다 큰 편")
        self.assertEqual(P.z_label(-1.5), "평소보다 큰 편")   # 부호는 보지 않는다
        self.assertEqual(P.z_label(2.0), "이례적으로 큰")
        self.assertIsNone(P.z_label(None))


class SentenceTests(unittest.TestCase):
    base = dict(corp="한화시스템", event_date="2024-06-18", category="공급계약",
                items=[{"항목": "계약금액", "값": 142062000000, "단위": "원"},
                       {"항목": "매출액대비비율", "값": 5.79, "단위": "%"}],
                car_0_1=0.0446, z=1.85, n_calc=439, pct_rank=0.83, small_sample=False,
                car_0_20=0.0019, car20_in_range=True)

    def test_four_lines_and_content(self):
        lines = P.summary_lines(**self.base)
        self.assertEqual(len(lines), 4)
        self.assertIn("1,420억원", lines[0])               # 원문 수치 1개가 들어간다
        self.assertIn("5.79%", lines[0])
        self.assertIn("+4.46%", lines[1])
        self.assertIn("큰 편", lines[2])
        self.assertIn("439", lines[2])
        self.assertIn("평소보다 큰 편", lines[2])

    def test_20day_always_carries_the_caveat(self):
        for in_range in (True, False, None):
            lines = P.summary_lines(**dict(self.base, car20_in_range=in_range))
            self.assertIn("요인이 섞일 수 있어", lines[3])
            self.assertIn("이 공시만의 효과로 읽지 않습니다", lines[3])
        # 범위 밖이면 그 사실을 한 번 더 적는다
        self.assertIn("벗어났", P.summary_lines(**dict(self.base, car20_in_range=False))[3])

    def test_small_sample_has_no_verdict(self):
        lines = P.summary_lines(**dict(self.base, n_calc=21, small_sample=True, pct_rank=0.9))
        self.assertIn(P.SMALL_SAMPLE, lines[2])
        # **비교 집단 기준 판정을 하지 않는다.** ("평소보다 큰 편"은 비교 집단이 아니라
        # 그 회사의 평소 변동폭 기준이라 표본 수와 무관하게 남긴다 — 다른 축이다)
        self.assertNotIn("견주면 큰 편", lines[2])
        self.assertNotIn("견주면 작은 편", lines[2])
        self.assertNotIn("견주면 평범한 편", lines[2])
        self.assertNotIn("위에서", lines[2])
        self.assertNotIn("아래에서", lines[2])

    def test_no_banned_phrases(self):
        for kw in ({}, {"car20_in_range": False}, {"small_sample": True, "n_calc": 3},
                   {"car_0_1": -0.08, "z": -3.0, "pct_rank": 0.02},
                   {"car_0_20": None}, {"items": []}):
            lines = P.summary_lines(**dict(self.base, **kw))
            self.assertEqual(RP.check_banned(" ".join(lines)), [], (kw, lines))

    def test_rank_text_counts_only(self):
        self.assertEqual(P.rank_text(439, 72),
                         "비슷한 공시 439건 중 이번보다 많이 오른 공시는 72건입니다.")


class FormatTests(unittest.TestCase):
    def test_money(self):
        self.assertEqual(P.money(142062000000), "1,420억원")
        self.assertEqual(P.money(2889036000000), "2조 8,890억원")
        self.assertEqual(P.money(50000094000), "500억원")    # 끝자리 9만원은 버린다
        self.assertEqual(P.money(9500), "9,500원")
        self.assertEqual(P.money(None), "—")

    def test_particles(self):
        self.assertEqual(P.particle("한화시스템", "이", "가"), "이")
        self.assertEqual(P.particle("삼성전기", "이", "가"), "가")
        self.assertEqual(P.particle("공급계약 체결", "을", "를"), "을")

    def test_plain_words_cover_demo_types(self):
        for cat in ("공급계약", "자기주식", "실적", "증자감자"):
            self.assertNotEqual(P.plain_category(cat), cat)   # 쉬운 말로 바뀐다
        self.assertEqual(P.plain_debt_q("상(높은위험)"), "빚 부담이 높은 편")
        self.assertEqual(P.plain_level("사건 가족"), "비슷한 성격의 공시")


if __name__ == "__main__":
    unittest.main(verbosity=2)
