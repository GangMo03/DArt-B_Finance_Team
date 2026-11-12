#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dart_parse.py 회귀 테스트 — 2026-11-12에 찾은 파싱 버그들이 되살아나지 않게 막는다.

실행: python src/pipeline/test_dart_parse.py
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dart_parse import (  # noqa: E402
    detect_unit, to_number, match_account, statement_basis, extract_key_figures,
)

FIN = "III. 재무에 관한 사항 > 1. 요약재무정보"


def table(tid, cells, caption="", section_path=FIN, unit_mult=1e6, header_rows=1):
    return {"table_id": tid, "cells": cells, "caption": caption,
            "section_path": section_path, "unit_mult": unit_mult, "header_rows": header_rows}


class 단위읽기(unittest.TestCase):
    def test_긴_이름을_먼저_본다(self):
        """'천억원'이 '억원'에 먼저 걸려 1000배 작게 읽히던 버그."""
        for s, want in [("단위 : 천억원", 1e11), ("단위: 백억원", 1e10), ("단위 : 십만원", 1e5),
                        ("단위: 십억원", 1e9), ("단위 : 백만원", 1e6), ("단위: 천만원", 1e7),
                        ("단위 : 억원", 1e8), ("단위: 조원", 1e12), ("단위 : 만원", 1e4),
                        ("단위: 천원", 1e3), ("단위 : 원", 1.0)]:
            with self.subTest(s=s):
                self.assertEqual(detect_unit(s)[1], want)

    def test_배수없는_단위는_None(self):
        for s in ("단위 : %", "단위: 주", "(단위: 천주)", "단위 : 명", "단위: 배"):
            with self.subTest(s=s):
                self.assertIsNone(detect_unit(s)[1])


class 숫자읽기(unittest.TestCase):
    def test_주석과_단위꼬리를_떼고_읽는다(self):
        for s, want in [("1,234 (주1)", 1234.0), ("1,234원", 1234.0), ("＊1,234", 1234.0),
                        ("※1,234", 1234.0), ("1,234 (주석2)", 1234.0)]:
            with self.subTest(s=s):
                self.assertEqual(to_number(s), want)

    def test_음수표기(self):
        for s in ("(1,234)", "△1,234", "-1,234", "▲1,234"):
            with self.subTest(s=s):
                self.assertEqual(to_number(s), -1234.0)

    def test_숫자가_아니면_None(self):
        for s in ("", "-", "N/A", "12.3%", "해당사항없음", "1.234.567", None):
            with self.subTest(s=s):
                self.assertIsNone(to_number(s))


class 계정이름매칭(unittest.TestCase):
    def test_연결_접두어를_인정한다(self):
        """요약 연결재무정보는 '연결당기순이익'으로 쓴다."""
        for lab in ("연결당기순이익", "연결총당기순이익", "총당기순이익", "당기순이익",
                    "당기순이익(손실)", "분기순이익", "순이익"):
            with self.subTest(lab=lab):
                self.assertEqual(match_account(lab), "당기순이익")
        self.assertEqual(match_account("연결영업이익"), "영업이익")
        self.assertEqual(match_account("연결자산총계"), "자산총계")

    def test_총당기순이익이_아닌_것은_안_잡는다(self):
        """지배주주 귀속분을 총 당기순이익으로 읽으면 안 된다."""
        for lab in ("지배기업소유주지분순이익", "비지배지분순이익", "지배주주순이익",
                    "법인세비용차감전순이익", "기본주당순이익(원)", "주당순이익",
                    "계속영업이익", "중단영업이익(손실)", "희석주당순이익"):
            with self.subTest(lab=lab):
                self.assertIsNone(match_account(lab))


class 연결별도판정(unittest.TestCase):
    def test_캡션이_섹션경로보다_우선(self):
        self.assertEqual(statement_basis("III. 재무에 관한 사항 > 2. 연결재무제표", "2) 요약 별도 재무정보"), "별도")
        self.assertEqual(statement_basis(FIN, "가. 요약 연결재무정보"), "연결")
        # '나. 요약 재무정보'는 요약재무정보 양식 규칙에 따라 별도로 본다 (아래 요약재무정보_양식 참고)
        self.assertEqual(statement_basis(FIN, "나. 요약 재무정보"), "별도")
        self.assertEqual(statement_basis("III. 재무에 관한 사항", ""), "불명")
        self.assertEqual(statement_basis("III. 재무에 관한 사항 > 2. 연결재무제표", ""), "연결")


class 계정추출(unittest.TestCase):
    def test_삼성물산_연결표를_고른다(self):
        """실제 사례: 20230309000761. 예전에는 별도 값 1,461,808이 들어갔다."""
        연결 = table("t0103", [["구 분", "제59기", "제58기"],
                             ["연결당기순이익", "2,544,957", "1,829,084"]],
                    caption="가. 요약 연결재무정보")
        별도 = table("t0104", [["구 분", "제59기", "제58기"],
                             ["당기순이익", "1,461,808", "1,916,891"]],
                    caption="나. 요약 재무정보")
        got = extract_key_figures([연결, 별도])
        self.assertIn("당기순이익", got)
        self.assertEqual(got["당기순이익"][0], 2_544_957 * 1e6)
        self.assertEqual(got["당기순이익"][1], "t0103")

    def test_연결표에_계정이_없으면_별도에서_채우지_않는다(self):
        """빈칸으로 두는 것이 틀린 값을 넣는 것보다 낫다."""
        연결 = table("t1", [["구 분", "제59기"], ["연결매출액", "100"]], caption="가. 요약 연결재무정보")
        별도 = table("t2", [["구 분", "제59기"], ["당기순이익", "999"]], caption="나. 요약 재무정보")
        got = extract_key_figures([연결, 별도])
        self.assertIn("매출액", got)
        self.assertNotIn("당기순이익", got)

    def test_별도표만_있으면_쓰지_않는다(self):
        별도 = table("t1", [["구 분", "제59기"], ["당기순이익", "999"]],
                   caption="2) 요약 별도 재무정보")
        self.assertEqual(extract_key_figures([별도]), {})

    def test_주주섹션_표는_제외한다(self):
        """실제 사례: 현대건설 20230315001104 t0538이 'VII. 주주에 관한 사항'에서 통과했다."""
        t = table("t0538", [["구 분", "값"], ["당기순이익", "7,983,614"]],
                  caption="연결재무제표 기준", section_path="VII. 주주에 관한 사항")
        self.assertEqual(extract_key_figures([t]), {})

    def test_단위를_모르면_값을_쓰지_않는다(self):
        t = table("t1", [["구 분", "제59기"], ["연결당기순이익", "123"]],
                  caption="가. 요약 연결재무정보", unit_mult=None)
        self.assertEqual(extract_key_figures([t]), {})

    def test_주석표는_제외한다(self):
        t = table("t1", [["구 분", "제59기"], ["연결당기순이익", "123"]],
                  caption="주석 12. 연결재무제표", section_path=FIN + " > 주석")
        self.assertEqual(extract_key_figures([t]), {})

class 요약재무정보_양식(unittest.TestCase):
    """사업보고서 III.1은 '가. 요약 연결재무정보' / '나. 요약 재무정보(=별도)' 양식이다."""

    def test_나_요약재무정보는_별도다(self):
        self.assertEqual(statement_basis(FIN, "나. 요약 재무정보"), "별도")
        self.assertEqual(statement_basis(FIN, "나. 요약 재무정보 (단위: 백만원)"), "별도")
        self.assertEqual(statement_basis(FIN, "가. 요약 연결재무정보"), "연결")

    def test_카카오_반기_별도표를_쓰지_않는다(self):
        """실제 사례: 20260819000055. 새 로직이 한때 별도 482,854를 집었다."""
        별도 = table("t0097", [["구 분", "제32기 반기", "제31기"],
                             ["당기순이익(손실)", "482,854", "234,192"]],
                    caption="나. 요약 재무정보 (단위: 백만원)")
        self.assertEqual(extract_key_figures([별도]), {})

class 각주캡션(unittest.TestCase):
    """표 바로 위의 각주가 caption으로 잡히면 기준 판정에 쓰지 않는다.

    실제 사례: POSCO홀딩스 별도 요약재무정보 표 위에
    '* 상기 연결에 포함된 회사수...' 각주가 붙어 별도 표를 연결로 오판했다
    (2026-11-12 재파싱에서 확인).
    """

    각주 = "* 상기 연결에 포함된 회사수는 전기 대비 2개 증가하였습니다."

    def test_각주_캡션은_연결로_읽지_않는다(self):
        self.assertEqual(statement_basis(FIN, self.각주), "불명")
        self.assertEqual(statement_basis(FIN, "※ 상기 금액은 연결 기준입니다"), "불명")
        self.assertEqual(statement_basis(FIN, "주1) 연결 범위 변동"), "불명")

    def test_각주를_버려도_섹션경로는_살린다(self):
        """caption만 무효가 된다. 섹션 경로가 연결이면 그대로 연결이다."""
        self.assertEqual(
            statement_basis("III. 재무에 관한 사항 > 2. 연결재무제표", self.각주), "연결")

    def test_정상_캡션은_그대로_읽는다(self):
        self.assertEqual(statement_basis(FIN, "가. 요약 연결재무정보"), "연결")
        self.assertEqual(statement_basis(FIN, "나. 요약 재무정보"), "별도")

    def test_각주달린_별도표를_연결로_쓰지_않는다(self):
        """POSCO홀딩스 사례. 각주 때문에 별도표가 연결로 뽑혀 별도 값이 들어갔다."""
        연결 = table("t0100", [["구 분", "제57기", "제56기"],
                             ["연결당기순이익", "1,847,000", "3,566,000"]],
                    caption="가. 요약 연결재무정보")
        별도 = table("t0101", [["구 분", "제57기", "제56기"],
                             ["당기순이익", "923,000", "1,200,000"]],
                    caption=self.각주)
        got = extract_key_figures([연결, 별도])
        self.assertEqual(got["당기순이익"][1], "t0100")
        self.assertEqual(got["당기순이익"][0], 1_847_000 * 1e6)

    def test_각주달린_별도표만_있으면_쓰지_않는다(self):
        별도 = table("t0101", [["구 분", "제57기"], ["당기순이익", "923,000"]],
                   caption=self.각주, section_path="III. 재무에 관한 사항 > 3. 재무제표")
        self.assertEqual(extract_key_figures([별도]), {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
