#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""고도화 분석(E·F)의 단위 테스트. **드라이브 데이터 없이** 돈다.

이 테스트가 지키는 것
  1. 상투 문구(boilerplate)를 신호로 세지 않는다 — `소각` 판정
  2. 머리글 + 다음 행 꼴의 타겟 문단을 놓치지 않는다 (배당 352건이 여기 걸렸었다)
  3. DP 가점표가 ADR-021 그대로이고 [-1,+1]로 잘린다
  4. BH FDR이 알려진 값과 맞는다
  5. 에이전트가 **표본이 모자라면 판정하지 않는다**
  6. 원문 미제공(`no_doc`)과 "추출 대상 아님"을 구분한다

쓰는 법
    python src/analysis/advanced/test_advanced.py
"""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "agent"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import common as C  # noqa: E402
import e8_agent_line as E8  # noqa: E402
import f2_extract as F2  # noqa: E402
import g2_economic as G2  # noqa: E402


class 표파싱(unittest.TestCase):
    def test_머리글_다음행이_본문인_표를_읽는다(self):
        """DART 양식은 `11. 기타 투자판단...`이 머리글이고 본문은 **다음 행**이다.
        마지막 칸만 보면 라벨이 그대로 나와 본문을 놓친다 — 배당 352건 전부가 이 꼴이었다."""
        md = ("| 11. 기타 투자판단과 관련한 중요사항 | 11. 기타 투자판단과 관련한 중요사항 |\n"
              "| - 상기 내용은 주주총회 승인과정에서 변경될 수 있습니다. 배당성향은 60%입니다. |\n"
              "| ※ 관련공시 | 2023-02-02 수시공시 |")
        got = F2.extract_paragraphs(md)
        self.assertTrue(any("주주총회 승인과정" in g for g in got), got)
        self.assertFalse(any("관련공시" in g for g in got), "※ 행에서 멈춰야 한다")

    def test_한_행에_라벨과_본문이_같이_있는_꼴도_읽는다(self):
        md = ("| 11. 기타 투자판단과 관련한 중요사항 | 11. 기타 투자판단과 관련한 중요사항 "
              "| 1) 상기 주식소각은 상법 제343조에 따른 소각입니다. 발행주식총수가 줄어듭니다. |")
        got = F2.extract_paragraphs(md)
        self.assertTrue(any("상법 제343조" in g for g in got), got)

    def test_구분선과_열머리글은_행으로_세지_않는다(self):
        md = "| 열1 | 열2 |\n|---|---|\n| 1. 신주의 종류와 수 | 1,045,430 |"
        rows = F2.cells_of(md)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "1. 신주의 종류와 수")


class 소각판정(unittest.TestCase):
    """키워드 한 개로 세면 553건 중 398건(72%)이 양성이 된다. 그중 295건이 표 머리글이다."""

    def _run(self, md: str, report_nm: str = "주요사항보고서(자기주식취득결정)"):
        out = F2.parse_tables({"R": [md]}, {"R": "자기주식"}, {"R": report_nm})
        return out["R"]

    def test_보유현황_표의_머리글은_소각이_아니다(self):
        md = ("| 취득방법 | 취득방법 | 주식의 종류 | 기초수량 | 변동 수량 / 취득(+) "
              "| 변동 수량 / 소각(-) | 기말수량 |")
        self.assertFalse(self._run(md)["소각포함"])

    def test_취득목적에_소각이_있으면_양성(self):
        md = "| 5. 취득목적 | 5. 취득목적 | 주주가치 제고 및 주식소각 |"
        self.assertTrue(self._run(md)["소각포함"])

    def test_보고서명이_주식소각결정이면_양성(self):
        self.assertTrue(self._run("| 1. 소각할 주식의 종류 | 보통주 |",
                                  report_nm="주식소각결정")["소각포함"])


class DP지수(unittest.TestCase):
    """가점표는 ADR-021 2-3에 고정돼 있다. 숫자를 바꾸면 이 테스트가 깨져야 한다."""

    def test_채무상환_주주배정_할인발행은_양수로_쌓인다(self):
        dp, miss = F2.dp_index({"자금조달목적_최대": "채무상환", "증자방식": "주주배정",
                                "할인율": 10.0, "리픽싱": False})
        self.assertAlmostEqual(dp, 0.4 + 0.3 + 0.2, places=6)
        self.assertEqual(miss, 0)

    def test_시설투자_제3자배정은_음수쪽(self):
        dp, _ = F2.dp_index({"자금조달목적_최대": "시설", "증자방식": "제3자배정",
                             "할인율": np.nan, "리픽싱": False})
        self.assertAlmostEqual(dp, -0.2 + -0.2, places=6)

    def test_범위를_벗어나면_잘린다(self):
        dp, _ = F2.dp_index({"자금조달목적_최대": "채무상환", "증자방식": "주주배정",
                             "할인율": 10.0, "리픽싱": True})
        self.assertEqual(dp, 1.0)          # 0.4+0.3+0.2+0.3 = 1.2 -> 1.0

    def test_못_뽑은_항은_0점이고_결측으로_센다(self):
        dp, miss = F2.dp_index({"자금조달목적_최대": "", "증자방식": "", "할인율": np.nan,
                                "리픽싱": False})
        self.assertEqual((dp, miss), (0.0, 3))


class 어조점수(unittest.TestCase):
    def test_짧은_문단은_점수를_주지_않는다(self):
        self.assertTrue(np.isnan(F2.tone_score("변동 가능성 있음")["TONE"]))

    def test_불확실_부정_어휘를_센다(self):
        text = ("변동 가능성이 있으며 전망은 불확실합니다 손실 소송 " + "기타 " * 30)
        got = F2.tone_score(text)
        self.assertGreater(got["TONE_불확실"], 0)
        self.assertGreater(got["TONE_부정"], 0)


class 다중검정(unittest.TestCase):
    def test_BH가_알려진_값과_맞는다(self):
        rej, adj = C.bh_fdr(np.array([0.001, 0.02, 0.04, 0.3, 0.6]), q=0.05)
        self.assertTrue(rej[0] and rej[1])
        self.assertAlmostEqual(adj[0], 0.005, places=6)
        self.assertAlmostEqual(adj[1], 0.05, places=6)

    def test_결측은_족에서_빠진다(self):
        rej, adj = C.bh_fdr(np.array([0.01, np.nan]), q=0.05)
        self.assertTrue(rej[0])
        self.assertFalse(rej[1])
        self.assertTrue(np.isnan(adj[1]))


class 에이전트문장(unittest.TestCase):
    """ADR-020 9절·ADR-021 F4-2 — **표본이 모자라면 판정하지 않는다**."""

    TBL = {"창": "CAR_0_1", "구간": "기업 군집 부트스트랩 95%", "표본": "단독 사건",
           "판정보류_조건": {"최소_표본": 30, "최소_기업수": 10, "BH_q": 0.05},
           "칸": {
               "주주환원|하(낮은위험)": {"가족": "주주환원", "분위": "하(낮은위험)", "n": 221,
                                 "기업수": 17, "평균": 0.002, "중앙값": 0.001,
                                 "ci_lo": -0.0026, "ci_hi": 0.006, "p_군집": 0.4,
                                 "N_eff": 14.2, "상위3사": 0.31,
                                 "p10": -0.031, "p25": -0.012, "p75": 0.016,
                                 "표본충분": True, "p_BH": 0.8, "BH_유의": False},
               "자본조달|상(높은위험)": {"가족": "자본조달", "분위": "상(높은위험)", "n": 24,
                                 "기업수": 6, "평균": -0.02, "중앙값": -0.01,
                                 "ci_lo": -0.04, "ci_hi": 0.002, "p_군집": 0.1,
                                 "N_eff": 4.1, "상위3사": 0.88,
                                 "p10": -0.06, "p25": -0.03, "p75": 0.01,
                                 "표본충분": False, "p_BH": None, "BH_유의": False}}}

    def test_표본이_모자라면_범위를_주지_않는다(self):
        r = E8.conditional_line(self.TBL, "자본조달", 1.9)
        self.assertFalse(r["판정가능"])
        self.assertIn("조건부 비교를 하지 않습니다", r["문장"])

    def test_평균이_아니라_중앙값_사분위_꼬리를_말한다(self):
        """ADR-025 4절 — 평균은 E3에서 0과 구분되지 않았다. 기술 통계만 말한다."""
        r = E8.conditional_line(self.TBL, "주주환원", 0.5)
        self.assertIn("중앙값", r["문장"])
        self.assertIn("25~75%", r["문장"])
        self.assertIn("하위 10%", r["문장"])
        self.assertNotIn("평균", r["문장"])

    def test_비유의면_방향_판단을_유보한다(self):
        r = E8.conditional_line(self.TBL, "주주환원", 0.5)
        self.assertEqual(r["유보"], E8.HOLD)
        self.assertFalse(r["판정가능"])

    def test_N_eff가_작으면_집중_경고와_유보가_나온다(self):
        """자회사-공급계약처럼 n은 커도 기업 몇 곳의 반복인 유형 (ADR-025 2절)."""
        tbl = json.loads(json.dumps(self.TBL))
        c = tbl["칸"]["자본조달|상(높은위험)"]
        c.update({"n": 117, "기업수": 6, "N_eff": 2.4, "상위3사": 0.94,
                  "표본충분": True, "BH_유의": True})
        r = E8.conditional_line(tbl, "자본조달", 1.9)
        self.assertEqual(r["유보"], E8.HOLD)
        self.assertFalse(r["판정가능"])
        self.assertIn("N_eff", r["문장"])
        self.assertIn("상위 3개사", r["문장"])

    def test_표본신뢰도를_문장_안에_적는다(self):
        r = E8.conditional_line(self.TBL, "주주환원", 0.5)
        self.assertIn("N_eff", r["문장"])
        self.assertIn("상위 3개사", r["문장"])

    def test_재무수치가_없으면_비교하지_않는다(self):
        r = E8.conditional_line(self.TBL, "주주환원", None)
        self.assertFalse(r["판정가능"])
        self.assertIn("재무 수치가 없어", r["문장"])

    def test_어떤_경우에도_방향_예측_문구가_없다(self):
        """ADR-025 4절 금지 목록. 2026 검증에서 어떤 모형도 기준선을 못 넘었다."""
        금지 = ("예상됩니다", "전망입니다", "오를", "내릴", "매수", "매도", "목표가",
              "상승할", "하락할", "가능성이 높", "것으로 보입니다", "추천")
        for fam, dr in (("주주환원", 0.5), ("자본조달", 1.9), ("주주환원", None)):
            s = E8.conditional_line(self.TBL, fam, dr)["문장"]
            for w in 금지:
                self.assertNotIn(w, s)

    def test_분위_경계는_ADR018_기준선을_쓴다(self):
        self.assertEqual(E8.tertile(0.79), "하(낮은위험)")
        self.assertEqual(E8.tertile(1.0), "중")
        self.assertEqual(E8.tertile(2.0), "상(높은위험)")
        self.assertIsNone(E8.tertile(None))


class 세부조건문장(unittest.TestCase):
    DET = {"창": "CAR_0_1", "조건키": E8.DETAIL_KEY, "최소표본": E8.MIN_DETAIL_N,
           "칸": {"주주환원|1.0|전체": {"가족": "주주환원", "조건": "1.0", "분위": "전체",
                                "n": 75, "기업수": 23, "p25": -0.0127, "p50": 0.0028,
                                "p75": 0.0343},
                 "자본조달|시설|전체": {"가족": "자본조달", "조건": "시설", "분위": "전체",
                                 "n": 20, "기업수": 11, "p25": -0.0284, "p50": -0.0119,
                                 "p75": 0.0025}}}

    def test_소각포함이면_같은_조건_범위를_준다(self):
        r = E8.detail_line(self.DET, {"소각포함": "True", "취득처분구분": "소각"},
                           "주주환원", 0.5)
        self.assertIn("자기주식 소각 포함", r["조건요약"])
        self.assertIn("~", r["범위문장"])

    def test_표본_30건_미만이면_참고용이라고_문장_안에_적는다(self):
        r = E8.detail_line(self.DET, {"자금조달목적_최대": "시설"}, "자본조달", 1.0)
        self.assertIn("참고용", r["범위문장"])

    def test_조건을_못_뽑으면_비교하지_않는다(self):
        r = E8.detail_line(self.DET, {"자금조달목적_최대": ""}, "자본조달", 1.0)
        self.assertIn("추출하지 못해", r["범위문장"])


class 원문미제공(unittest.TestCase):
    """`no_doc`(DART가 원문을 안 줌)과 "추출 대상 아님"을 섞어 쓰지 않는다."""

    def test_docs_index에_없으면_원문미제공이다(self):
        import report as RP
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "parsed").mkdir()
            pd.DataFrame({"rcept_no": ["111", "222"]}).to_csv(
                root / "parsed" / "docs_index.csv", index=False, encoding="utf-8-sig")
            RP._docs_index.cache_clear()
            self.assertFalse(RP.doc_missing("111", root))
            self.assertTrue(RP.doc_missing("999", root))
            RP._docs_index.cache_clear()

    def test_색인이_없으면_단정하지_않는다(self):
        import report as RP
        with tempfile.TemporaryDirectory() as td:
            RP._docs_index.cache_clear()
            self.assertFalse(RP.doc_missing("999", Path(td)))
            RP._docs_index.cache_clear()


class 실적방향(unittest.TestCase):
    """ADR-024 3-2 — **수준 부호를 먼저** 보고 그다음 크기. 임계 30%는 DART 공시 의무 기준."""

    def test_흑자전환_적자전환은_증감률보다_먼저다(self):
        self.assertEqual(G2.earnings_direction(100, -50)[0], "흑자전환")
        self.assertEqual(G2.earnings_direction(-30, 200)[0], "적자전환")

    def test_적자지속은_확대와_축소를_가른다(self):
        self.assertEqual(G2.earnings_direction(-200, -100)[0], "적자확대")
        self.assertEqual(G2.earnings_direction(-50, -100)[0], "적자축소")

    def test_30퍼센트_경계(self):
        self.assertEqual(G2.earnings_direction(130, 100)[0], "대폭증가")
        self.assertEqual(G2.earnings_direction(129, 100)[0], "소폭증가")
        self.assertEqual(G2.earnings_direction(70, 100)[0], "대폭감소")
        self.assertEqual(G2.earnings_direction(71, 100)[0], "소폭감소")

    def test_값이_없으면_판정불가(self):
        self.assertEqual(G2.earnings_direction(None, 100)[0], "판정불가")
        self.assertEqual(G2.earnings_direction(100, None)[0], "판정불가")


class 소표본보정(unittest.TestCase):
    def test_귀무가_참이면_기각률이_명목수준_이하다(self):
        """**한 번 뽑아 p를 보는 것은 검사가 아니다** — 우연히 0.04가 나올 수 있다.
        의미 있는 성질은 기각률이다: 귀무가 참인 자료를 여러 번 만들어
        5% 검정의 기각률이 명목 수준을 넘지 않는지 본다. 군집 상관을 일부러 넣는다."""
        rej = 0
        N = 40
        for sd in range(N):
            rng = np.random.default_rng(1000 + sd)
            firms = np.repeat(np.arange(25), 12)
            y = rng.normal(0, 1, 25)[firms] * 0.8 + rng.normal(0, 1, 300)
            r = G2.wild_cluster_t(y, np.ones((300, 1)), firms, 0, B=199, seed=sd)
            rej += r["p_wild"] < 0.05
        self.assertLessEqual(rej / N, 0.15, f"기각률 {rej / N:.0%} — 명목 5%보다 과도")

    def test_군집_수를_올바로_센다(self):
        firms = np.repeat(np.arange(25), 12)
        r = G2.wild_cluster_t(np.random.default_rng(0).normal(0, 1, 300),
                              np.ones((300, 1)), firms, 0, B=99)
        self.assertEqual(r["G"], 25)
        self.assertEqual(r["n"], 300)

    def test_효과가_크면_기각한다(self):
        rng = np.random.default_rng(7)
        y = rng.normal(2.0, 1, 300)
        firms = np.repeat(np.arange(25), 12)
        r = G2.wild_cluster_t(y, np.ones((300, 1)), firms, 0, B=199)
        self.assertLess(r["p_wild"], 0.05)

    def test_p값은_0이_될_수_없다(self):
        """(cnt+1)/(B+1) 꼴이라 0이 나오지 않는다 — 0이면 로그·보정에서 터진다."""
        rng = np.random.default_rng(1)
        y = rng.normal(50, 0.1, 100)
        firms = np.repeat(np.arange(20), 5)
        r = G2.wild_cluster_t(y, np.ones((100, 1)), firms, 0, B=99)
        self.assertGreater(r["p_wild"], 0.0)


class Holm보정(unittest.TestCase):
    def test_단조이고_개별p보다_작지_않다(self):
        p = np.array([0.001, 0.02, 0.04, 0.3])
        adj = G2.holm(p)
        self.assertTrue(np.all(adj >= p - 1e-12))
        self.assertAlmostEqual(adj[0], 0.004, places=6)
        self.assertTrue(np.all(np.diff(adj[np.argsort(p)]) >= -1e-12))


class 삼층구조(unittest.TestCase):
    """ADR-026 P3 — 사실 / 모형의 말 / 경고를 **섞지 않는다**."""

    TBL = {"창": "CAR_0_1", "구간": "기업 군집 부트스트랩 95%", "표본": "단독 사건",
           "전역_중앙값": -0.001, "전역_n": 3000, "ICC": 0.0036,
           "판정보류_조건": {"최소_표본": 30, "최소_기업수": 10, "BH_q": 0.05},
           "칸": {"주주환원|중": {"가족": "주주환원", "분위": "중", "n": 120, "기업수": 18,
                            "N_eff": 14.0, "상위3사": 0.30, "평균": 0.001,
                            "중앙값": 0.002, "p10": -0.03, "p25": -0.012, "p75": 0.016,
                            "ci_lo": -0.004, "ci_hi": 0.007, "p_군집": 0.4,
                            "표본충분": True, "BH_유의": False,
                            "LOFO_최대변동": 0.001, "LOFO_부호역전": False,
                            "LOFO_유의역전": False, "주의수준": "보통",
                            "P_하락3%": 0.28, "꼬리위험": "높음"}}}

    def test_세_층이_분리돼_나온다(self):
        r = E8.three_layer(self.TBL, "주주환원", 1.0)
        self.assertIn("중앙값", r["1층"])
        self.assertIsNotNone(r["2층"])
        self.assertIn("ICC", r["2층"])
        self.assertEqual(r["3층"], E8.HOLD)

    def test_ICC가_작으면_수축_정도를_숨기지_않고_말한다(self):
        """ICC 0.36%면 계층 모형이 칸 정보를 거의 못 쓴다 — 몇 % 끌어당겼는지 적는다.
        n=120·ICC=0.0036이면 가중치 w = 120/(120+276.8) ≈ 30%다."""
        r = E8.three_layer(self.TBL, "주주환원", 1.0)
        self.assertIn("끌어당겨졌습니다", r["2층"])
        self.assertIn("ICC", r["2층"])

    def test_표본이_작으면_모형_불확실성을_근거에_넣는다(self):
        """w < 10%면 모형이 칸 정보를 거의 안 쓰는 것이라 근거에 명시한다."""
        tbl = json.loads(json.dumps(self.TBL))
        tbl["칸"]["주주환원|중"]["n"] = 30          # w = 30/(30+276.8) ≈ 10%
        tbl["ICC"] = 0.001                          # ratio 999 -> w ≈ 2.9%
        r = E8.three_layer(tbl, "주주환원", 1.0)
        self.assertTrue(any("모형 불확실성" in x for x in r["근거"]), r["근거"])

    def test_유보_근거를_항목별로_나열한다(self):
        r = E8.three_layer(self.TBL, "주주환원", 1.0)
        self.assertTrue(len(r["근거"]) >= 1)
        self.assertTrue(any("다중검정 보정" in x for x in r["근거"]))

    def test_표본부족이면_2층을_그리지_않는다(self):
        tbl = json.loads(json.dumps(self.TBL))
        tbl["칸"]["주주환원|중"]["표본충분"] = False
        r = E8.three_layer(tbl, "주주환원", 1.0)
        self.assertIsNone(r["2층"])
        self.assertEqual(r["주의수준"], "높음")

    def test_어느_층에도_방향_예측_문구가_없다(self):
        금지 = ("상승할", "하락할", "가능성이 높", "오를", "내릴", "매수", "매도", "추천")
        r = E8.three_layer(self.TBL, "주주환원", 1.0)
        for layer in ("1층", "2층", "3층"):
            for w in 금지:
                self.assertNotIn(w, str(r.get(layer) or ""))


class 등가성과진단(unittest.TestCase):
    def test_TOST는_두_단측이_모두_유의해야_등가다(self):
        import i1_hierarchical as I1
        rng = np.random.default_rng(3)
        firms = np.repeat(np.arange(30), 10)
        tight = rng.normal(0, 0.001, 300)          # 허용범위 안에 꽉 찬 자료
        wide = rng.normal(0, 0.05, 300)            # 구간이 넓은 자료
        self.assertTrue(I1.tost(tight, firms, 0.005)["등가"])
        self.assertFalse(I1.tost(wide, firms, 0.005)["등가"])

    def test_Webb_가중치는_6개_값을_쓴다(self):
        import i1_hierarchical as I1
        self.assertEqual(len(I1.WEBB), 6)
        self.assertAlmostEqual(float(np.mean(I1.WEBB)), 0.0, places=9)
        self.assertAlmostEqual(float(np.mean(I1.WEBB ** 2)), 1.0, places=9)

    def test_주의수준_채점표가_ADR026과_같다(self):
        import i1_hierarchical as I1
        ind = {"N_eff": 25.0, "상위3사": 0.2, "LOFO_최대변동": 0.0001,
               "LOFO_부호역전": False, "LOFO_유의역전": False, "평균": 0.01}
        self.assertEqual(I1.caution(ind, (0.002, 0.02), [1, 1])["주의수준"], "낮음")
        ind2 = dict(ind, N_eff=5.0, 상위3사=0.9, LOFO_부호역전=True)
        self.assertEqual(I1.caution(ind2, (-0.01, 0.02), [1, -1])["주의수준"], "높음")


class 꼬리위험경고(unittest.TestCase):
    """ADR-028 STEP 4 — **방향 등급을 쓰지 않고** 꼬리위험만 경고한다."""

    def test_1층에_하방_꼬리_확률을_적는다(self):
        r = E8.three_layer(삼층구조.TBL, "주주환원", 1.0)
        self.assertIn("3% 넘게 빠진", r["1층"])

    def test_LOFO_최대변동을_표본신뢰도에_적는다(self):
        r = E8.three_layer(삼층구조.TBL, "주주환원", 1.0)
        self.assertIn("LOFO", r["1층"])

    def test_꼬리위험_높음이면_방향무관_경고를_낸다(self):
        r = E8.three_layer(삼층구조.TBL, "주주환원", 1.0)
        self.assertIsNotNone(r["꼬리경고"])
        self.assertIn("방향과 무관한 경고", r["꼬리경고"])
        self.assertIn("28%", r["꼬리경고"])

    def test_꼬리위험_보통이면_경고가_없다(self):
        tbl = json.loads(json.dumps(삼층구조.TBL))
        tbl["칸"]["주주환원|중"]["꼬리위험"] = "보통"
        self.assertIsNone(E8.three_layer(tbl, "주주환원", 1.0)["꼬리경고"])

    def test_방향_등급_표현이_사라졌다(self):
        """A/B/C 방향 등급은 ADR-028에서 제거됐다."""
        r = E8.three_layer(삼층구조.TBL, "주주환원", 1.0)
        self.assertNotIn("등급", r.get("꼬리위험", ""))
        blob = " ".join(str(r.get(k) or "") for k in ("1층", "2층", "3층", "꼬리경고"))
        for bad in ("판단 가능", "제한적 판단", "A등급", "B등급", "C등급"):
            self.assertNotIn(bad, blob)

    def test_방향_예측을_하지_않는다는_근거를_항상_넣는다(self):
        r = E8.three_layer(삼층구조.TBL, "주주환원", 1.0)
        self.assertTrue(any("방향 예측은 하지 않습니다" in x for x in r["근거"]))


# ---------------------------------------------------------------- ADR-029 (m1·m2·m2a)
class TestADR029(unittest.TestCase):
    """사전등록(ADR-029)한 계산이 명세대로 동작하는가 — 합성 데이터만 쓴다."""

    def test_scar_bmp_kp(self):
        """SCAR·BMP·KP와 r̄가 사전등록대로 동작하는가 — 합성 데이터로만 (드라이브 불필요)."""
        import numpy as np, pandas as pd
        import m1_scar as M1

        # SCAR = CAR/(sigma_pre*sqrt(L))
        d = pd.DataFrame({"CAR_0_1": [0.02, -0.01], "CAR_0_5": [0.03, -0.02],
                          "sigma_pre": [0.02, 0.01], "n_est": [200, 200]})
        out = M1.add_scar(d)
        assert abs(out["SCAR_0_1"].iloc[0] - 0.02 / (0.02 * np.sqrt(2))) < 1e-12
        # sigma_pre 관측 부족이면 NaN
        d2 = d.assign(n_est=[5, 5])
        assert M1.add_scar(d2)["SCAR_0_1"].isna().all()

        # KP: r̄ <= 0이면 보정하지 않는다 (ADR-029 1-2절)
        x = np.array([0.5, 0.3, -0.1, 0.2, 0.4, 0.1])
        assert M1.bmp_kp(x, -0.3)["kp_factor"] == 1.0
        assert M1.bmp_kp(x, float("nan"))["kp_factor"] == 1.0
        r = M1.bmp_kp(x, 0.1)
        assert 0 < r["kp_factor"] < 1 and abs(r["t_kp"]) < abs(r["t_bmp"])

        # 겹치지 않는 사건 쌍은 r̄에 0으로 들어간다
        cm = pd.DataFrame([[1.0, 0.6], [0.6, 1.0]], index=["000001", "000002"],
                          columns=["000001", "000002"])
        g = pd.DataFrame({"stock_code": ["000001", "000002"],
                          "event_date": pd.to_datetime(["2024-01-02", "2024-06-03"]),
                          "event_pos": [0, 100]})
        r_ev, k_ov, k_tot = M1.rbar_events(g, {2024: cm}, L=2)
        assert k_ov == 0 and k_tot == 1 and r_ev == 0.0
        g2 = g.assign(event_pos=[0, 1], event_date=pd.to_datetime(["2024-01-02", "2024-01-03"]))
        r2, k2, t2 = M1.rbar_events(g2, {2024: cm}, L=2)
        assert k2 == 1 and abs(r2 - 0.6) < 1e-12
        print("  [OK] ADR-029 SCAR·BMP·KP·r̄")


    def test_axes_helpers(self):
        """축 c·d의 보조 계산 — 절사평균, pinball, overlap 불린 처리."""
        import numpy as np, pandas as pd
        import common as C
        import m2_axes as M2

        assert abs(M2.trimmed_mean(np.array([-100.0, 1, 2, 3, 4, 5, 6, 7, 8, 100.0]), 0.1) - 4.5) < 1e-9
        # overlap_*은 불린으로 읽어야 한다 (NUMERIC에 있으면 전부 NaN이 된다)
        assert "overlap_2" in C.BOOLS and "overlap_2" not in C.NUMERIC

        # pinball: 완벽한 예측이면 0에 가깝고, 치우친 예측이면 커진다
        n = 400
        rng = np.random.default_rng(0)
        d = pd.DataFrame({
            "CAR_0_1": rng.normal(0, 0.02, n), "sigma_pre": 0.02,
            "corp_code": ["a"] * n, "sub_g1": ["x"] * n,
            "event_date": pd.to_datetime(["2024-06-01"] * (n // 2) + ["2026-03-01"] * (n // 2)),
        })
        r = M2.pinball(d, "sub_g1")
        assert r["n"] == n // 2 and r["pinball"] > 0 and 0 <= r["커버리지"] <= 1
        print("  [OK] ADR-029 축 보조 계산")




if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    unittest.main(verbosity=2)
