#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dart_parse.py 회귀 테스트 — 2026-11-12에 찾은 파싱 버그들이 되살아나지 않게 막는다.

실행: python src/pipeline/test_dart_parse.py
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dart_parse import (  # noqa: E402
    detect_unit, to_number, match_account, statement_basis, extract_key_figures,
    comma_groups_ok, caption_title, first_period_value,
    is_correction_table, API_SPEC,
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


class 잘린숫자(unittest.TestCase):
    """쉼표 묶음이 깨진 숫자는 원문이 잘린 것이다 — 쉼표를 떼면 자릿수가 틀린다.

    실제 사례: 대한항공 20250814004301 요약연결재무정보의 자본총계가
    '11,531,36'(마지막 자리 누락, 공시 자체의 오타)이었다.
    """

    def test_쉼표묶음_검사(self):
        for s in ("11,531,367", "1,234", "1234567", "123", "1,234,567.89", "(1,234)", "△1,234"):
            self.assertTrue(comma_groups_ok(s), s)
        for s in ("11,531,36", "12,34", "1,2", "1,2345"):
            self.assertFalse(comma_groups_ok(s), s)

    def test_잘린숫자는_읽지_않는다(self):
        self.assertIsNone(to_number("11,531,36"))
        self.assertEqual(to_number("11,531,367"), 11_531_367)

    def test_쉼표없는_숫자는_검사하지_않는다(self):
        """판단 근거가 없다. 쉼표가 없으면 그대로 읽는다."""
        self.assertEqual(to_number("1153136"), 1_153_136)

    def test_숫자_안쪽_줄바꿈은_붙인다(self):
        """실제 사례: 한화오션 20240813001552의 부채총계 셀이 '11,890,72\\n5'였다.

        원문 HTML이 긴 숫자를 줄바꿈으로 끊어 놓았다. 못 읽어서 전기 값
        9,632,616이 당기 값으로 들어갔다.
        """
        self.assertEqual(to_number("11,890,72\n5"), 11_890_725)
        self.assertEqual(to_number("1 234 567"), 1_234_567)

    def test_한_칸에_숫자_둘이면_쓰지_않는다(self):
        """줄바꿈을 붙이다 두 숫자가 합쳐지는 경우는 쉼표 묶음 검사가 잡는다."""
        self.assertIsNone(to_number("1,234\n5,678"))


class 당기값선택(unittest.TestCase):
    """계정명 다음 첫 숫자 칸이 당기다. 못 읽으면 다음 칸으로 넘어가지 않는다."""

    def test_빈칸은_건너뛴다(self):
        self.assertEqual(first_period_value(["", "  ", "1,234", "5,678"]), 1234)

    def test_깨진칸에서_멈춘다(self):
        """넘어가면 전기 값이 당기 값으로 들어간다."""
        self.assertIsNone(first_period_value(["11,531,36", "10,963,192", "9,815,208"]))

    def test_대한항공_자본총계는_비운다(self):
        """실제 사례: 20250814004301. 전기 10,963,192가 당기로 들어갔다."""
        t = table("t0090", [["구 분", "제64기 반기", "제63기", "제62기"],
                            ["자산총계", "47,337,999", "47,012,066", "30,391,776"],
                            ["자본총계", "11,531,36", "10,963,192", "9,815,208"]],
                  caption="가. 요약연결재무정보")
        got = extract_key_figures([t])
        self.assertEqual(got["자산총계"][0], 47_337_999 * 1e6)
        self.assertNotIn("자본총계", got)


class 괄호낀_계정명(unittest.TestCase):
    def test_당분기순이익을_인정한다(self):
        """실제 사례: 현대건설 20260515002899_00_t0045의 '당(분)기순이익'."""
        self.assertEqual(match_account("당(분)기순이익"), "당기순이익")
        self.assertEqual(match_account("당(반)기순이익"), "당기순이익")
        self.assertEqual(match_account("영업이익(손실)"), "영업이익")

    def test_지배지분_표기는_인정하지_않는다(self):
        """괄호 안을 아무거나 떼면 총 순이익으로 오인한다."""
        for lab in ("당기순이익(지배)", "지배주주지분순이익", "비지배주주지분순이익",
                    "지배기업소유주지분순이익"):
            self.assertIsNone(match_account(lab), lab)


class 캡션제목(unittest.TestCase):
    """캡션에 앞 표의 각주 본문이 끌려 들어온다. 진짜 제목은 마지막 줄이다."""

    효성 = ("익은 연결재무제표상 지배기업 소유주지분 기준 당기순이익을 연결그룹이 매입하여 "
          "자기주식으로 보유하고 있는 보통주를 제외한 당기의 가중 평균 유통보통주식수로 "
          "나누어 산정하였습니다.\n(2) 요약재무정보(별도재무제표 기준)")

    def test_마지막_줄을_제목으로_쓴다(self):
        self.assertEqual(caption_title(self.효성), "(2) 요약재무정보(별도재무제표 기준)")

    def test_마지막_줄도_문장이면_버린다(self):
        self.assertEqual(caption_title("가" * 80), "")
        self.assertEqual(caption_title(""), "")

    def test_단위표기_줄은_제목이_아니다(self):
        """실제 사례: LIG디펜스앤에어로스페이스 20230515000336_00_t0048.

        '가. 요약연결재무정보\\n(단위 : 백만원)'에서 마지막 줄만 쓰면 '연결' 신호가
        사라져, 짝이 되는 별도 표도 걸러지지 않고 단위가 틀린 본 재무제표 표가
        뽑혀 값이 10⁶배로 튀었다.
        """
        self.assertEqual(caption_title("가. 요약연결재무정보\n(단위 : 백만원)"), "가. 요약연결재무정보")
        self.assertEqual(statement_basis(FIN, "가. 요약연결재무정보\n(단위 : 백만원)"), "연결")
        self.assertEqual(statement_basis(FIN, "나. 요약별도재무정보\n(단위 : 백만원)"), "별도")
        self.assertEqual(caption_title("(단위 : 원)"), "")
        self.assertEqual(caption_title("다. 별도요약재무정보 (단위 : 원)"), "다. 별도요약재무정보 (단위 : 원)")

    def test_LIG_단위폭발을_막는다(self):
        요약 = table("t0048", [["구분", "제?기 1분기", "제?기", "제?기"],
                             ["자산총계", "3,034,394", "3,012,727", "2,576,847"]],
                    caption="가. 요약연결재무정보\n(단위 : 백만원)")
        본표 = table("t0051", [["구분", "당분기말", "전기말"],
                             ["자산총계", "3,034,393,978,096", "3,012,727,223,129"]],
                    caption="나. 요약별도재무정보\n(단위 : 백만원)",
                    section_path="III. 재무에 관한 사항 > 2. 연결재무제표")
        got = extract_key_figures([요약, 본표])
        self.assertEqual(got["자산총계"][1], "t0048")
        self.assertEqual(got["자산총계"][0], 3_034_394 * 1e6)

    def test_효성중공업_별도표를_별도로_읽는다(self):
        """실제 사례: 20230308000776_00_t0063. '혼재'로 판정돼 영업이익이 거기서 채워졌다."""
        self.assertEqual(statement_basis(FIN, self.효성), "별도")

    def test_연결표에_없으면_별도에서_채우지_않는다(self):
        연결 = table("t0062", [["구분", "제5기말"], ["매출액", "3,510,143,917,637"]],
                    caption="(1) 요약연결재무정보", unit_mult=1.0)
        별도 = table("t0063", [["구 분", "제5기말"], ["영업이익", "125,375,720,517"]],
                   caption=self.효성, unit_mult=1.0)
        got = extract_key_figures([연결, 별도])
        self.assertIn("매출액", got)
        self.assertNotIn("영업이익", got)


class 짝규칙(unittest.TestCase):
    """같은 섹션에 연결 표가 있으면 '불명' 표는 짝이 되는 별도 표로 본다.

    단, 짝으로 세는 연결 표는 **계정 행이 실제로 있는 표**만이다.
    """

    def test_비재무_연결표는_짝으로_세지_않는다(self):
        """실제 사례: 포스코퓨처엠 20240315000859. '1. 요약재무정보' 섹션의
        '나. 연결재무제표의 연결에 포함된 회사'(종속회사 목록)가 연결로 판정돼
        정작 수치가 든 표가 전량 탈락했다."""
        목록 = table("t0060", [["회사명", "소재지"], ["포스코필바라리튬솔루션", "한국"]],
                   caption="나. 연결재무제표의 연결에 포함된 회사")
        수치 = table("t0059", [["구분", "제?기", "제?기"],
                             ["자산총계", "6,334,593,297,871", "4,637,476,140,189"]],
                   caption="(단위 : 원)", unit_mult=1.0)
        got = extract_key_figures([목록, 수치])
        self.assertEqual(got["자산총계"][0], 6_334_593_297_871)
        self.assertEqual(got["자산총계"][1], "t0059")

    def test_계정행이_있는_연결표는_짝으로_센다(self):
        연결 = table("t1", [["구분", "제?기"], ["연결당기순이익", "100"]],
                    caption="가. 요약 연결재무정보")
        불명 = table("t2", [["구분", "제?기"], ["당기순이익", "999"]], caption="(단위 : 백만원)")
        got = extract_key_figures([연결, 불명])
        self.assertEqual(got["당기순이익"][1], "t1")


class 조정내역표(unittest.TestCase):
    """소급적용 조정 표는 '소급적용전 | 조정 | 소급적용후' 열이라 첫 숫자가 재작성 전 값이다."""

    def test_조정내역_캡션은_제외한다(self):
        """실제 사례: 현대건설 20260515002899_00_t0552. 2025년 연간값이 2026년 1분기로 들어갔다."""
        t = table("t0552", [["구분", "소급적용전", "조정", "소급적용후"],
                            ["당기순이익", "559,068", "9,867", "568,935"]],
                  caption="- 2025년 1월 1일에서 2025년 12월 31일까지 연결포괄손익계산서 조정내역",
                  section_path="III. 재무에 관한 사항 > 8. 기타 재무에 관한 사항")
        self.assertEqual(extract_key_figures([t]), {})

    def test_기타_재무에_관한_사항_섹션을_제외한다(self):
        t = table("t1", [["구분", "값"], ["연결당기순이익", "559,068"]],
                  caption="연결포괄손익계산서",
                  section_path="III. 재무에 관한 사항 > 8. 기타 재무에 관한 사항")
        self.assertEqual(extract_key_figures([t]), {})

    def test_현대건설_요약표를_고른다(self):
        요약 = table("t0045", [["구 분", "제77기 1분기", "제76기", "제75기"],
                             ["당(분)기순이익", "206,753", "568,935", "(751,347)"],
                             ["지배주주지분순이익", "173,503", "380,777", "(152,550)"]],
                    caption="가. 연결요약재무제표")
        조정 = table("t0552", [["구분", "소급적용전", "조정", "소급적용후"],
                             ["당기순이익", "559,068", "9,867", "568,935"]],
                    caption="- 2025년 1월 1일에서 2025년 12월 31일까지 연결포괄손익계산서 조정내역",
                    section_path="III. 재무에 관한 사항 > 8. 기타 재무에 관한 사항")
        got = extract_key_figures([요약, 조정])
        self.assertEqual(got["당기순이익"][0], 206_753 * 1e6)
        self.assertEqual(got["당기순이익"][1], "t0045")


class 기재정정_비교표(unittest.TestCase):
    """[기재정정] '정정 전 | 정정 후' 비교표는 재무 수치 추출 대상이 아니다 (ADR-019).

    왜: 계정명 오른쪽 첫 숫자를 집으면 **정정 전 값**이 들어온다. 두산에너빌리티
    20240327001230에서 당기순이익에 정정 전 2017년 값이 들어갔다(기열·혁진 2026-11-19).
    """

    def test_캡션이_정정사항이면_제외(self):
        t = table("t1", [["구분", "정정 전", "정정 후"], ["자산총계", "1,000", "1,200"]],
                  caption="가. 정정사항")
        self.assertTrue(is_correction_table(t))
        self.assertEqual(extract_key_figures([t]), {})

    def test_머리행이_정정전후면_제외(self):
        """캡션이 비어 있고 열 머리글만 '정정 전 | 정정 후'인 표가 있다."""
        t = table("t2", [["구 분", "정정전", "정정후"], ["부채총계", "900", "950"]],
                  caption="연결 재무상태표")
        self.assertTrue(is_correction_table(t))
        self.assertEqual(extract_key_figures([t]), {})

    def test_오류수정_재작성표는_머리행으로_걸린다(self):
        """실제 사례: 삼성물산 20241220000371_00_t0266.

        캡션은 `(2) 오류수정의 영향을 받는 재무제표1) 연결재무상태표`이고 열이
        `이전 보고금액 | 정정금액 | 재작성 금액`이다. 첫 숫자를 집으면 정정 전 값이다.
        부채총계는 21,892,979 → +200,205 → 22,093,184로 바뀌었다.
        """
        t = table("t0266", [["과 목", "이전 보고금액", "정정금액", "재작성 금액"],
                            ["부채총계", "21,892,979", "200,205", "22,093,184"]],
                  caption="(2) 오류수정의 영향을 받는 재무제표1) 연결재무상태표",
                  header_rows=1)
        self.assertTrue(is_correction_table(t))
        self.assertEqual(extract_key_figures([t]), {})

    def test_정정신고_공시_자체는_거르지_않는다(self):
        """'정정신고'는 공시 종류를 가리키는 말이다. 이걸 걸면 기재정정 공시의
        **본 재무제표까지 통째로** 빠진다 — 그래서 '전/후' 짝과 '정정사항'만 본다."""
        t = table("t3", [["구 분", "제36기", "제35기"], ["자산총계", "1,000", "900"]],
                  caption="가. 요약 연결재무정보",
                  section_path="정정신고(보고) > III. 재무에 관한 사항 > 1. 요약재무정보")
        self.assertFalse(is_correction_table(t))
        self.assertEqual(extract_key_figures([t])["자산총계"][0], 1_000 * 1e6)


class 자산총계_별칭(unittest.TestCase):
    """자산 합계를 '자산총계'로 쓰지 않는 양식 (ADR-019).

    `자산총액`은 케이티앤지 정기보고서 요약연결재무정보 14건의 실제 표기다.
    `부채와자본총계` 계열은 재무상태표 항등식(자산 = 부채 + 자본)상 같은 값이다.
    """

    def test_별칭들이_자산총계로_매칭된다(self):
        for label in ("자산총액", "자산총계", "연결자산총계", "부채와자본총계",
                      "자본과부채총계", "부채및자본총계", "자본및부채총계"):
            self.assertEqual(match_account(label), "자산총계", label)

    def test_케이티앤지_요약표(self):
        """실제 사례: 20230320001005_00_t0046. 부채·자본은 '총계', 자산만 '총액'이다."""
        t = table("t0046", [["구 분", "제36기", "제35기"],
                            ["자산총액", "12,301,716", "11,637,271"],
                            ["부채총계", "2,943,136", "2,428,409"],
                            ["자본총계", "9,358,580", "9,208,862"]],
                  caption="가. 요약연결재무정보")
        got = extract_key_figures([t])
        self.assertEqual(got["자산총계"][0], 12_301_716 * 1e6)
        self.assertEqual(got["부채총계"][0], 2_943_136 * 1e6)

    def test_자산총계가_아닌_말은_걸리지_않는다(self):
        for label in ("유동자산총계", "자산총액계산근거", "비유동자산"):
            self.assertNotEqual(match_account(label), "자산총계", label)


class API계정_기준(unittest.TestCase):
    """검증이 보는 API 계정 기준은 **계산 모듈과 같은 것**이어야 한다 (ADR-019).

    두 곳에 갈라지면 "검증은 통과했는데 지표는 다른 값"이 된다.
    """

    def test_여섯_계정이_모두_연결돼_있다(self):
        self.assertEqual(set(API_SPEC), {"자산총계", "부채총계", "자본총계",
                                         "매출액", "영업이익", "당기순이익"})
        self.assertTrue(all(v is not None for v in API_SPEC.values()))

    def test_당기순이익은_총액_id로_고르고_손익계산서만_본다(self):
        _, sj, ids, _ = API_SPEC["당기순이익"]
        self.assertEqual(tuple(sj), ("IS", "CIS"))      # 자본변동표(SCE)에서 집지 않는다
        self.assertIn("ifrs-full_ProfitLoss", ids)
        self.assertNotIn("ifrs-full_ProfitLossAttributableToOwnersOfParent", ids)

    def test_지배주주_귀속행은_제외_목록에_있다(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))
        from risk_metrics import NET_INCOME_EXCLUDE_IDS
        for bad in ("ifrs-full_ProfitLossAttributableToOwnersOfParent",
                    "ifrs-full_ProfitLossAttributableToNoncontrollingInterests"):
            self.assertIn(bad, NET_INCOME_EXCLUDE_IDS)


class 과거재무이력(unittest.TestCase):
    def test_동일한_당기열과_단위로_잔액을_검산한다(self):
        from extract_financial_history import parse_balance, parse_tree

        html = """<html><body><p>연결 재무상태표</p><p>2022.12.31 현재</p><p>(단위: 백만원)</p>
        <table><thead><tr><th>항목</th><th>주석</th><th>제 54 기</th><th>제 53 기</th></tr></thead><tbody>
        <tr><td>자산총계</td><td>3</td><td>1,000</td><td>1,100</td></tr>
        <tr><td>부채총계</td><td>5</td><td>300</td><td>400</td></tr>
        <tr><td>자본총계</td><td>7</td><td>700</td><td>700</td></tr>
        <tr><td>부채와자본총계</td><td>3</td><td>1,000</td><td>1,100</td></tr></tbody></table></body></html>"""
        current = pd.Timestamp("2022-12-31")
        root, _ = parse_tree(html.encode(), "balance.html")
        result = parse_balance(root, current)
        self.assertEqual(result["total_assets"], 1_000_000_000)
        self.assertEqual(result["debt_assets_pct"], 30)
        rounded = html.replace("부채와자본총계</td><td>3</td><td>1,000", "부채와자본총계</td><td>3</td><td>999")
        rounded_root, _ = parse_tree(rounded.encode(), "balance.html")
        self.assertEqual(parse_balance(rounded_root, current), result)
        self.assertIsNone(parse_balance(root, pd.Timestamp("2021-12-31")))
        inconsistent, _ = parse_tree(html.replace("<td>300</td>", "<td>330</td>").encode(), "balance.html")
        self.assertIsNone(parse_balance(inconsistent, current))


if __name__ == "__main__":
    unittest.main(verbosity=2)
