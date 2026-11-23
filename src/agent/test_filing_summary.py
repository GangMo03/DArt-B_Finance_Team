# -*- coding: utf-8 -*-
"""공시 쉬운 요약(filing_summary.py) 테스트. 실행: python src/agent/test_filing_summary.py (pytest로도 돈다)

데이터 없이 돈다 — 원문 표에서 읽은 값(rows)을 직접 만들어 넣는다.
보는 것: 숫자는 원문 값만(새로 계산하지 않음) · 자회사 공시 구분 · 조사 · 증감 말 · 판단 표현 없음 · 파싱 안 된 공시는 지어내지 않음
"""
from __future__ import annotations

import re
import sys
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import filing_summary as S  # noqa: E402

BANNED = re.compile(r"오를|내릴|사세요|파세요|추천|호재|악재|좋은 소식|나쁜 소식")


def row(field, value, label, unit="", rng=""):
    return {"field_id": field, "value": value, "값": label, "unit": unit, "범위": rng, "항목": field}


class Summary(unittest.TestCase):
    def test_유상증자_자회사(self):
        sub = "주식 종류 보통주 · 자회사 또는 종속회사 · Solidigm Inc."
        case = {"group": "유상증자", "rows": [
            row("issue_shares", "1651029378", "1,651,029,378 주", "shares", sub),
            row("issue_price_confirmed", "8920", "8,920 원/주", "KRW/share", sub),
            row("offering_method", "주주배정증자", "주주배정증자", "", "자회사 또는 종속회사 · Solidigm Inc."),
            row("payment_date", "2026-03-01", "2026-03-01", "date")]}
        s = S.summarize(case, title="유상증자결정(종속회사의주요경영사항)", corp="SK하이닉스")
        self.assertIn("SK하이닉스의 자회사 Solidigm Inc.가 새 주식", s["lead"])
        self.assertIn("본사가 아니라 자회사", s["note"])
        text = " ".join(s["points"])
        self.assertIn("약 16억 5,102만 주", text)
        self.assertIn("8,920 원/주", text)
        self.assertIn("지금 주주들에게 먼저", text)
        self.assertNotRegex(text + s["lead"], BANNED)

    def test_공급계약_조사와_기간(self):
        case = {"group": "공급계약", "rows": [
            row("contract_name", "KF-21 최초양산", "KF-21 최초양산"), row("counterparty", "한국항공우주산업(주)", "한국항공우주산업(주)"),
            row("contract_amount", "91975189750", "91,975,189,750 원", "KRW"), row("revenue_ratio_pct", "2.51", "2.51%", "%"),
            row("contract_start", "2026-04-20", "2026-04-20", "date"), row("contract_end", "2028-11-30", "2028-11-30", "date")]}
        s = S.summarize(case, title="단일판매ㆍ공급계약체결", corp="한화시스템")
        self.assertTrue(s["lead"].startswith("한화시스템이 한국항공우주산업(주)과"))
        self.assertIn("약 919억 원 — 회사 1년 매출의 2.51%", s["points"][0])
        self.assertIn("2026-04-20 ~ 2028-11-30", s["points"][1])

    def test_실적은_이번_기간과_증감(self):
        case = {"group": "손익구조 변경", "rows": [
            row("sales", "500000000000", "500,000,000,000 원", "KRW", "비교 기준 전년 동기"),
            row("sales", "655300000000", "655,300,000,000 원", "KRW", "비교 기준 이번 기간"),
            row("sales", "42.9", "42.9%", "%", "비교 기준 전년 동기 대비"),
            row("operating_profit", "-12.5", "-12.5%", "%", "비교 기준 전년 동기 대비"),
            row("operating_profit", "86300000000", "86,300,000,000 원", "KRW", "비교 기준 이번 기간")]}
        s = S.summarize(case, title="매출액또는손익구조30%(대규모법인은15%)이상변경", corp="해성디에스")
        self.assertIn("매출: 6,553억 원 (1년 전 같은 기간보다 42.9% 늘었어요)", s["points"])
        self.assertIn("영업이익: 863억 원 (1년 전 같은 기간보다 12.5% 줄었어요)", s["points"])

    def test_계획은_원문_내용을_항목으로(self):
        case = {"group": "실적전망·사업계획", "rows": [
            row("plan_title", "중장기 투자 전략", "중장기 투자 전략"),
            row("plan_content", "AI D/C 서버용 패키지 기판/MLCC 투자(부산) - 고성능 패키지 기판, 고부가 MLCC 마더라인 "
                "핵심기지로 육성 - 핵심 R&D 투자 거점으로 운영", "…")]}
        s = S.summarize(case, title="장래사업ㆍ경영계획(공정공시)", corp="삼성전기")
        self.assertIn("‘중장기 투자 전략’에 관한 앞으로의 사업·경영 계획", s["lead"])
        self.assertEqual(s["details"], ["AI D/C 서버용 패키지 기판/MLCC 투자(부산)",
                                        "고성능 패키지 기판, 고부가 MLCC 마더라인 핵심기지로 육성", "핵심 R&D 투자 거점으로 운영"])

    def test_원문_소제목별로_묶는다(self):
        g = S.tree("1. 주요 사업계획 - 해외 공장 증설 - 리튬 생산 확대 2. 재무전략 - 배당 35~40% 3. 재무목표 - 매출 87.9조원")
        self.assertEqual([x["title"] for x in g], ["주요 사업계획", "재무전략", "재무목표"])
        self.assertEqual(g[0]["items"], ["해외 공장 증설", "리튬 생산 확대"])
        g = S.tree("AI 기판 투자(부산) - 핵심기지로 육성 - R&D 거점으로 운영")
        self.assertEqual(g, [{"title": "AI 기판 투자(부산)", "items": ["핵심기지로 육성", "R&D 거점으로 운영"]}])
        flat = S.tree("■ A사 지분 매입 ■ B사 합작 ■ C 공장 매각")       # 세부 항목 없는 나열은 한 묶음
        self.assertEqual(flat, [{"title": None, "items": ["A사 지분 매입", "B사 합작", "C 공장 매각"]}])

    def test_숫자_칩과_목적은_따로(self):
        case = {"group": "공급계약", "rows": [
            row("contract_amount", "91975189750", "91,975,189,750 원", "KRW"), row("revenue_ratio_pct", "2.51", "2.51%", "%"),
            row("counterparty", "방위사업청", "방위사업청"), row("purpose", "- 군 통신체계 성능개량", "…")]}
        s = S.summarize(case, title="단일판매ㆍ공급계약체결", corp="한화시스템")
        self.assertTrue(all(f["value"] for f in s["facts"]))
        self.assertIn("군 통신체계 성능개량", s["why"])

    def test_AI_정리는_원문에_없는_숫자면_버린다(self):
        import plain_answer as PA
        from unittest.mock import patch
        summ = {"lead": "포스코홀딩스가 2028년까지 29.1조원 투자 계획을 밝혔어요.", "points": [], "groups": [], "why": [], "reply": []}
        bad = type("R", (), {"text": '{"한줄": "50조원을 투자해요", "핵심": [{"제목": "투자", "설명": "50조원"}]}'})()
        good = type("R", (), {"text": '{"한줄": "2028년까지 29.1조원 투자", "핵심": [{"제목": "투자", "설명": "29.1조원을 써요"}]}'})()
        with patch.object(PA, "enabled", return_value=True), patch.object(PA.LLM, "generate", return_value=bad):
            self.assertIsNone(S.explain(summ))
        with patch.object(PA, "enabled", return_value=True), patch.object(PA.LLM, "generate", return_value=good):
            self.assertEqual(S.explain(summ)["items"][0]["title"], "투자")

    def test_네_칸_배경_영향_유의사항(self):
        summ = {"lead": "POSCO홀딩스가 앞으로의 사업·경영 계획을 밝힌 공시예요.", "words": [], "why": [], "reply": [], "note": ""}
        impact = {"label": "사업·경영계획", "window": "[0,+1]", "own": {"[0,+1]": .0367, "[0,+5]": .0484, "[0,+20]": .1937},
                  "peers": {"n": 110, "median": .003, "lo": -.053, "hi": .070, "positive": .56}, "above": .77,
                  "same_day_others": 2, "next_error": False, "history": {"nth": 2, "last": "2025-01-10"}, "sector": "철강 지주"}
        out = S.sections(summ, impact, group="실적전망·사업계획")
        self.assertEqual(out["background"][0], "회사가 앞으로 무엇에 투자하고 어떤 목표를 세웠는지 시장에 미리 알리는 공시예요.")
        self.assertIn("공정공시", out["background_more"][0])                        # 둘째 문장부터는 펼쳐 보기
        self.assertIn("이번이 2번째예요 (직전 2025-01-10)", " ".join(out["background"]))
        self.assertEqual(out["impact_lines"], ["공시 뒤 이틀, 코스피보다 3.7% 더 올랐어요.",
                                               "이 공시 전에 나온 비슷한 공시 110건과 비교하면 많이 더 오른 편이에요 (상위 23%)."])
        self.assertIn("10건 중 8건이 -5.3% ~ +7.0%", " ".join(out["impact_more"]))
        self.assertEqual([x["value"] for x in out["impact_stats"]], [.0367, .0484, .1937])   # 값은 받은 그대로
        self.assertTrue(all(len(x) <= 45 for x in out["cautions"]), out["cautions"])     # 바로 보이는 줄은 짧게
        caution = " ".join(out["cautions"])
        self.assertIn("2건 더", caution)
        self.assertIn("계획이에요", caution)
        self.assertIn("앞으로의 주가는 알려 주지 않아요", caution)
        self.assertNotRegex(" ".join(out["impact_lines"] + out["background"]), BANNED)

    def test_주가_자료가_없어도_유의사항은_나온다(self):
        out = S.sections({"lead": "", "words": [], "why": [], "reply": [], "note": ""}, None)
        self.assertEqual(out["impact_lines"], [])
        self.assertTrue(any("투자 판단" in x for x in out["cautions_more"]))
        self.assertIn("지난 기록이에요. 앞으로의 주가는 알려 주지 않아요.", out["cautions"])

    def test_문장은_말줄임표로_끊지_않는다(self):
        long = "국가대표 핵심자원 공급자로서 산업자원, 전략자원, 에너지자원 'Triple-Core' 체제 구축으로 안정성과 성장성을 확보 " * 3
        g = S.tree("□ 사업계획 - " + long + " - 짧은 항목")
        self.assertEqual(g[0]["items"][0], long.strip())                         # 원문 항목은 끝까지
        self.assertFalse(any(x.endswith("…") for x in g[0]["items"]))
        self.assertEqual(S.finish("첫 문장이에요. 둘째 문장은 아주 길어서 잘려야 하는 문장이에요.", 20), "첫 문장이에요.")
        self.assertEqual(S.finish("끊을 문장 끝이 없는 아주 긴 명사형 항목 계속 계속 계속", 10),
                         "끊을 문장 끝이 없는 아주 긴 명사형 항목 계속 계속 계속")           # 끝이 없으면 자르지 않음

    def test_서술형_투자금액은_원문_글자_그대로_핵심_결과로(self):
        texts = [{"field_id": "plan_investment", "항목": "예상투자금액",
                  "값": "□ 2026년 시설투자 예상 금액: 약 84.4조원 - DS: 76.8조원 - SDC: 3.9조원"}]
        k = S.key_result(texts)
        self.assertEqual((k["label"], k["value"]), ("2026년 시설투자 예상 금액", "약 84.4조원"))
        self.assertEqual([(p["name"], p["plain"], p["value"]) for p in k["parts"]],
                         [("DS", "반도체", "76.8조원"), ("SDC", "삼성디스플레이", "3.9조원")])
        k = S.key_result([{"field_id": "plan_investment", "항목": "", "값": "□ 약 4,600억원 - 토지 683억원 - 건물 2,797억"}])
        self.assertEqual([(p["name"], p["value"]) for p in k["parts"]], [("토지", "683억원"), ("건물", "2,797억")])
        k = S.key_result([{"field_id": "plan_investment", "항목": "",
                           "값": "ㅇ 3년간 IT 구축 4조원 ㅇ 향후 5년 AX 인프라 6조원 ※ 상기 금액은 변동될 수 있습니다."}])
        self.assertEqual([(p["name"], p["value"]) for p in k["parts"]], [("향후 5년 AX 인프라", "6조원")])
        self.assertEqual(k["rest"], [])                                                  # ※ 뒤 유의 문구는 뺌
        case = {"group": "실적전망·사업계획", "rows": [row("plan_title", "2026년 시설투자 계획", "2026년 시설투자 계획")],
                "original_text": texts}
        s = S.summarize(case, title="장래사업ㆍ경영계획(공정공시)", corp="삼성전자")
        self.assertEqual(s["facts"][:3], [{"label": "2026년 시설투자 예상 금액", "value": "약 84.4조원"},
                                          {"label": "그중 DS (반도체)", "value": "76.8조원"},
                                          {"label": "그중 SDC (삼성디스플레이)", "value": "3.9조원"}])
        self.assertEqual(s["key_line"], "2026년 시설투자 예상 금액은 약 84.4조원이에요.")

    def test_원문_항목_쪼개기와_상투문구_제외(self):
        got = S.details("■ 사업 현황 - 2024년 목표 매출: 3.5조원 가. 대주주 : A사 나. 투자자 : B사 "
                        "※ 투자유의사항 투자자는 신중히 투자하시기 바랍니다.")
        self.assertEqual(got, ["사업 현황", "2024년 목표 매출: 3.5조원", "대주주 : A사", "투자자 : B사"])

    def test_파싱_안_된_공시는_지어내지_않는다(self):
        s = S.summarize(None, title="유상증자결정", corp="삼성전자")
        self.assertEqual((s["lead"], s["points"]), ("", []))
        self.assertIn("원문", s["note"])
        self.assertIn("유상증자", [w for w, _ in s["words"]])          # 용어 뜻은 팀 용어집에서

    def test_숫자_표기는_단위만_바꾼다(self):
        self.assertEqual(S.korean_amount(Decimal("47021000000")), "약 470억 원")
        self.assertEqual(S.korean_amount(Decimal("1056100000000")), "1조 561억 원")
        self.assertEqual(S.korean_amount(Decimal("79385"), "주"), "79,385 주")
        self.assertEqual(S.josa("방위사업청", "과와"), "방위사업청과")
        self.assertEqual(S.josa("CJ"), "CJ가")


if __name__ == "__main__":
    unittest.main(verbosity=2)
