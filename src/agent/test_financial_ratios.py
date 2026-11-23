# -*- coding: utf-8 -*-
"""재무비율 로더(financial_ratios.py) 테스트. 실행: python src/agent/test_financial_ratios.py

리포의 재무비율 엑셀(_workspace/200개기업_재무비율_위험점수_최종.xlsx)만 쓴다 — 최종 공시 자료 없이 돈다.
보는 것: 값은 엑셀 그대로 · 공시일에 아직 안 나온 보고서의 비율은 쓰지 않음(누수 금지) · 쉬운 말 위치 · 순위
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import financial_ratios as F  # noqa: E402

HAS = F.available()
# 삼성전자 정기보고서 접수일(최종 목록과 같은 값) — 이 날부터 그 기간 비율을 쓸 수 있다
CATALOG = pd.DataFrame({"stock": ["005930"] * 4,
                        "date": pd.to_datetime(["2025-03-11", "2025-08-14", "2026-03-10", "2026-08-14"]),
                        "title": ["사업보고서 (2024.12)", "반기보고서 (2025.06)", "사업보고서 (2025.12)", "반기보고서 (2026.06)"]})


@unittest.skipUnless(HAS, "재무비율 엑셀 없음 — git pull")
class Ratios(unittest.TestCase):
    def test_엑셀_값_그대로(self):
        d = F.table()
        row = d[d["종목코드"].eq("005930") & d["분석연도"].eq(2025)].iloc[0]
        snap = F.as_of("005930", "2026-03-11", CATALOG)
        self.assertEqual(snap.label, "2025년 연간")
        self.assertAlmostEqual(snap.values["영업이익률"], float(row["영업이익률"]))
        self.assertAlmostEqual(snap.score, float(row["재무위험상대점수"]))

    def test_공시일_뒤에_나온_보고서는_쓰지_않는다(self):
        self.assertEqual(F.as_of("005930", "2026-03-10", CATALOG).label, "2024년 연간")   # 2025 사업보고서 접수 당일은 아직 아님
        self.assertEqual(F.as_of("005930", "2026-03-11", CATALOG).label, "2025년 연간")
        self.assertEqual(F.as_of("005930", "2026-08-14", CATALOG).label, "2025년 연간")   # 반기보고서 접수 당일
        self.assertEqual(F.as_of("005930", "2026-10-29", CATALOG).label, "2026년 상반기")
        self.assertIsNone(F.as_of("005930", "2023-01-02", CATALOG.iloc[0:0]))           # 목록 없으면 늦게 잡음

    def test_목록에_없으면_늦게_잡는다(self):
        snaps = {s.label: s.available for s in F.history("005930")}
        self.assertEqual(snaps["2025년 연간"], "2026-04-01")
        self.assertEqual(snaps["2026년 상반기"], "2026-09-01")

    def test_산식과_좋은_방향은_엑셀_설명_시트와_같다(self):
        sheet = pd.read_excel(F.source(), sheet_name="읽는 방법과 산식", header=None, dtype=str)
        rows = {r[1]: (r[2], r[3]) for r in sheet.itertuples(index=False) if str(r[1]) in {x.col for x in F.RATIOS}}
        for x in F.RATIOS:
            formula, high = rows[x.col]
            self.assertEqual(x.formula, formula, x.col)
            # 엑셀 '높을수록' 칸이 부담·주의를 말하면 낮을수록 좋은 지표
            self.assertEqual(x.better, "낮을수록" if "부담 큼" in high else "높을수록", x.col)

    def test_쉬운_말과_순위(self):
        self.assertEqual(F.level(10), "위험 신호 낮은 편")
        self.assertEqual(F.level(50), "중간")
        self.assertEqual(F.level(90), "위험 신호 높은 편")
        line = F.one_line(F.as_of("005930", "2026-10-29", CATALOG))
        self.assertIn("2026년 상반기 기준", line)
        self.assertNotRegex(line, r"좋은|나쁜|사세요|파세요")
        label, top = F.ranking(top=3)
        self.assertEqual(label, "2026년 상반기")
        scores = pd.to_numeric(top["재무위험상대점수"]).tolist()
        self.assertEqual(scores, sorted(scores, reverse=True))


if __name__ == "__main__":
    unittest.main(verbosity=2)
