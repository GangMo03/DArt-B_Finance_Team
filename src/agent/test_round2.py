"""
2차 수정 회귀 테스트 — 사건 해석(events), 서술·주석 추출(extractors), 정정/종속회사/`-` 규칙.

이 파일이 답하는 질문
  - 질문의 (기업, 날짜) 사건을 바르게 풀고, 그 공시에서 역할이 맞는 값만 읽는가?
  - 앞선 수정(종속회사 제외·원공시 우선·`-`=미기재)이 일괄 규칙이 아니라 근거 규칙으로 바뀌었는가?

특정 골든셋 문항에 맞춘 예외가 없다. 합성 표는 공시에서 흔한 꼴만 쓰고, 실제 공시 테스트는 원문
표에서 독립적으로 읽은 값과 비교한다. 실행:  python -m unittest test_round2   (src/agent에서)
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
import events as EV  # noqa: E402
import extractors as EX  # noqa: E402
import items as IT  # noqa: E402
import values as V  # noqa: E402
import verify as VF  # noqa: E402

DATA = HERE.parents[1] / "data" / "DArtB_공시데이터" / "parsed"


def hit(text, **kw):
    base = {"rcept_no": "20250101000001", "rcept_dt": "20250101", "corp_name": "테스트",
            "category": "증자감자", "kind": "table", "text": text, "table_id": "t0",
            "report_nm": "주요사항보고서(유상증자결정)"}
    base.update(kw)
    return base


class TestEvents(unittest.TestCase):
    def test_short_date_takes_year_from_previous(self):
        d = EV.parse_dates("A사 2024-10-02 대비 10-11 비교")
        self.assertEqual([x for _, x in d], ["20241002", "20241011"])

    def test_two_companies_two_dates_are_assigned_by_proximity(self):
        corps = [(0, "가기업"), (22, "나기업")]
        dates = EV.parse_dates("가기업 2024-01-31 계약과 나기업 2025-11-10 계약")
        ev = EV.assign(corps, dates)
        self.assertEqual([(e.corp, e.date) for e in ev], [("가기업", "20240131"), ("나기업", "20251110")])

    def test_date_before_company_uses_following_company(self):
        ev = EV.assign([(14, "가기업")], EV.parse_dates("2024-10-28 결과보고서의 가기업"))
        self.assertEqual([(e.corp, e.date) for e in ev], [("가기업", "20241028")])

    def test_version_intent(self):
        self.assertEqual(EV.version_intent("2025-05-19 정정표에서 전후 값을 비교"), "any")
        self.assertEqual(EV.version_intent("2025-05-19 확정가 공시상 시설자금은?"), "corrected")
        self.assertEqual(EV.version_intent("2025-09-30 결정 단계에서 매각대금은 확정됐는가?"), "initial")
        self.assertEqual(EV.version_intent("2025-09-30 지분처분 처분금액은?"), "any")

    def test_correction_name(self):
        self.assertTrue(EV.is_correction("[기재정정]주요사항보고서(유상증자결정)"))
        self.assertFalse(EV.is_correction("주요사항보고서(유상증자결정)"))


class TestExtractors(unittest.TestCase):
    def test_purpose_amounts_keep_roles(self):
        t = ("주주가치 제고 및 주식기준보상 등의 목적으로 취득할 예정임. 약 7,000억원은 주주가치 제고 목적으로, "
             "약 3,000억원은 주식기준보상 등의 목적으로 취득할 예정임(합계 1조원).")
        got = {r["목적"]: r["값"] for r in EX.purpose_amounts(t)}
        self.assertEqual(got, {"주주가치 제고": 700_000_000_000, "주식기준보상": 300_000_000_000})

    def test_total_and_part_need_same_sentence(self):
        t = "2024년 11월 향후 1년간 총 10조원 규모의 자사주 분할 매입 계획을 발표하고, 이 중 3조원은 소각하였습니다."
        got = {r["역할"]: r["값"] for r in EX.total_and_part(t)}
        self.assertEqual(got["총 규모"], 10_000_000_000_000)
        self.assertEqual(got["그중 일부"], 3_000_000_000_000)
        # 다른 문장에 있는 `이 중`은 총 규모의 일부라고 단정할 수 없다
        t2 = "총 10조원 규모의 매입 계획을 발표하였습니다. 한편 이 중 3조원을 소각하였습니다."
        self.assertEqual([r["역할"] for r in EX.total_and_part(t2)], ["총 규모"])

    def test_dated_entries_split(self):
        c = "2024-02-05 조회공시 요구 2024-03-04 답변(미확정)"
        self.assertEqual(len(EX.dated_entries(c)), 2)

    def test_blank_meaning_needs_a_note(self):
        notes = ["- 상기 처분금액은 공모가액 범위가 확정되지 않아 미정임"]
        label, why = EX.classify_blank(notes, ["처분금액"])
        self.assertEqual(label, "미확정")
        label, why = EX.classify_blank(["| 처분금액(원) | - |"], ["처분금액"])
        self.assertIn("사유 확인 불가", label)             # 근거가 없으면 의미를 붙이지 않는다

    def test_reserve_reason_marks_nondisclosure(self):
        t = "| 8. 공시유보 관련내용 | 유보사유 | 경영상 비밀유지 | 경영상 비밀유지 |"
        self.assertEqual(EX.reserve_reason([t]), "경영상 비밀유지")
        label, _ = EX.classify_blank([t], ["계약금액"], EX.reserve_reason([t]))
        self.assertEqual(label, "비공개(공시유보)")

    def test_segment_company_sentence(self):
        got = EX.segment_companies("[전기판매부문] 대상회사 : 가나전력 가. 생산설비 [원자력부문] 대상회사 : 다라수력")
        self.assertEqual([(g["부문"], g["회사"]) for g in got], [("전기판매부문", "가나전력"), ("원자력부문", "다라수력")])

    def test_correction_table_detected(self):
        self.assertTrue(EX.is_correction_table("항 목 | 정정사유 | 정 정 전 | 정 정 후"))
        self.assertFalse(EX.is_correction_table("| 1. 신주의 종류와 수 | 보통주식 | 100 |"))


class TestTableFormats(unittest.TestCase):
    def test_text_chunk_with_embedded_table_is_read(self):
        t = "유상증자결정(종속회사의 주요경영사항)\n| 1. 신주의 종류와 수 | 보통주식(주) | 400,000,000 |\n| 2. 액면가 | - | - |"
        got = V.extract([hit(t, kind="text")], [IT.by_name("신주수")])
        self.assertEqual([g["값"] for g in got], [400_000_000])

    def test_long_prefix_label_is_a_different_row(self):
        t = ("[표] 자기주식취득\n| 2. 취득예정금액(원) | 보통주식 | 1,000 |\n"
             "| 2. 직전 사업연도말 이후 자기주식 취득금액 | 99,999 |\n")
        got = V.extract([hit(t, category="자기주식")], [IT.by_name("자기주식취득금액")])
        self.assertEqual([g["값"] for g in got], [1000])

    def test_dash_subtitle_is_ignored(self):
        t = "[표] 정정\n| 2. 계약내역 | 계약금액(원) | - | 5,000 |"
        got = V.extract([hit(t, category="공급계약")], [IT.by_name("계약금액")])
        self.assertEqual([(g["값"], g.get("소제목")) for g in got], [(5000, "")])


    def test_correction_table_sentence_with_two_values_is_not_read(self):
        """정정표의 문장 칸에는 정정 전·후 값이 나란하다. 첫 값(정정 전)을 답으로 가져오지 않는다."""
        t = ("[표] 정정\n| 항 목 | 정정사유 | 정 정 전 | 정 정 후 |\n"
             "| 기타 | 기재 정정 | 상기 2. 취득예정금액은 1주당 공개매수가격인 830,000원에 최대 취득예정주식수를 곱한 금액입니다. | "
             "상기 2. 취득예정금액은 1주당 공개매수가격인 890,000원에 최대 취득예정주식수를 곱한 금액입니다. |")
        got = V.extract([hit(t, category="자기주식")], [IT.by_name("공개매수가")])
        self.assertEqual(got, [])

    def test_body_sentence_value_is_read_when_unambiguous(self):
        t = "[표] 취득\n| 기타 | 상기 2. 취득예정금액은 1주당 공개매수가격인 890,000원에 최대 취득예정주식수를 곱한 금액입니다. |"
        got = V.extract([hit(t, category="자기주식")], [IT.by_name("공개매수가")])
        self.assertEqual([g["값"] for g in got], [890000])

    def test_bare_start_date_needs_contract_group_label(self):
        t = ("[표] 자기주식\n| 2. 계약기간 | 시작일 | 2026-03-10 |\n"
             "| 5. 소각을 위한 자기주식 취득 예정기간 | 시작일 | 2026-03-11 |")
        got = V.extract_fields([hit(t, category="자기주식")], [IT.by_name("신탁계약기간")])
        self.assertEqual([g["값"] for g in got], ["2026-03-10"])

    def test_price_item_rejects_share_unit_table(self):
        t = "[표] 증자 (단위: 주)\n| 발행가액 | 19,150 |"
        self.assertEqual(V.extract([hit(t)], [IT.by_name("발행가")]), [])


class TestVersionAndSubsidiaryRules(unittest.TestCase):
    ORIG = dict(rcept_no="20250930800083", rcept_dt="20250930", report_nm="타법인주식및출자증권처분결정",
                category="타법인주식", corp_name="가기업")

    def _pair(self):
        orig = hit("[표] 처분\n| 처분금액(원) | - |\n| 6. 이사회결의일(결정일) | 2025-09-30 |", **self.ORIG)
        fix = hit("[표] 처분\n| 처분금액(원) | 1,000 |\n| 6. 이사회결의일(결정일) | 2025-09-30 |",
                  **dict(self.ORIG, rcept_no="20251001800092", rcept_dt="20251001",
                         report_nm="[기재정정]타법인주식및출자증권처분결정"))
        return orig, fix

    def test_initial_question_uses_date_matched_filing(self):
        orig, fix = self._pair()
        kept, v = VF.screen("가기업의 2025-09-30 결정 단계에서 처분금액은?", [fix, orig], corp="가기업")
        self.assertEqual([h["rcept_no"] for h in kept], ["20250930800083"])

    def test_corrected_question_prefers_correction_that_points_to_the_event(self):
        """정정 이후 확정값을 물으면 접수일이 달라도 그 사건을 가리키는 정정 공시를 쓴다."""
        orig, fix = self._pair()
        kept, v = VF.screen("가기업의 2025-09-30 지분처분의 확정 처분금액은?", [orig, fix], corp="가기업")
        self.assertTrue(v.ok, v.reason)
        self.assertEqual([h["rcept_no"] for h in kept], ["20251001800092"])

    def test_subsidiary_report_is_kept_when_it_is_the_only_evidence(self):
        sub = hit("[표] 합병\n| 합병비율 | 1 : 1.2 |", rcept_no="20240717800638", rcept_dt="20240717",
                  category="합병분할", report_nm="회사합병결정(종속회사의주요경영사항)")
        kept, v = VF.screen("테스트의 2024-07-17 합병비율은?", [sub], corp="테스트")
        self.assertTrue(v.ok, v.reason)
        self.assertEqual(len(kept), 1)

    def test_subsidiary_report_dropped_only_when_main_decision_exists(self):
        main = hit("[표] 합병\n| 합병비율 | 1 : 1.9 |", rcept_no="20240717000415", rcept_dt="20240717",
                   category="합병분할", report_nm="주요사항보고서(회사합병결정)")
        sub = dict(main, rcept_no="20240717800638", report_nm="회사합병결정(종속회사의주요경영사항)")
        kept, v = VF.screen("테스트의 2024-07-17 합병비율은?", [sub, main], corp="테스트")
        self.assertEqual([h["rcept_no"] for h in kept], ["20240717000415"])

    def test_pick_versions_keeps_both_when_unspecified(self):
        rows = [{"사건": "e", "항목": "계약상대방", "값": "A", "rcept_no": "1", "정정": False},
                {"사건": "e", "항목": "계약상대방", "값": "B", "rcept_no": "2", "정정": True}]
        self.assertEqual(len(A._pick_versions([dict(r) for r in rows], "any")), 2)
        self.assertEqual([r["값"] for r in A._pick_versions([dict(r) for r in rows], "corrected")], ["B"])
        self.assertEqual([r["값"] for r in A._pick_versions([dict(r) for r in rows], "initial")], ["A"])

    def test_pick_versions_prefers_body_over_correction_table(self):
        rows = [{"사건": "e", "항목": "자금용도", "값": 1374, "rcept_no": "1", "정정": True, "정정표": True, "행제목": "타법인"},
                {"사건": "e", "항목": "자금용도", "값": 1300, "rcept_no": "1", "정정": True, "정정표": False, "행제목": "타법인"}]
        self.assertEqual([r["값"] for r in A._pick_versions(rows, "any")], [1300])


@unittest.skipUnless((DATA / "chunks.offsets.json").exists(), "실제 공시 데이터/오프셋 색인이 없다")
class TestRealFilingsRound2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from retrieve import read_docs_index
        cls.meta = read_docs_index(DATA / "docs_index.csv")
        cls.offs = json.loads((DATA / "chunks.offsets.json").read_text(encoding="utf-8"))

    def ask(self, q):
        idx = A.scoped_index(q, DATA / "chunks.jsonl", self.meta, verbose=False)
        return A.answer(q, index=idx)

    def raw_cells(self, rcept, label_re):
        out = []
        with open(DATA / "chunks.jsonl", "rb") as f:
            for pos, n in self.offs.get(rcept, []):
                f.seek(pos)
                c = json.loads(f.read(n).decode("utf-8"))
                for ln in c["text"].splitlines():
                    cells = [x.strip() for x in ln.strip().strip("|").split("|")]
                    if ln.startswith("|") and any(re.search(label_re, x) for x in cells[:3]):
                        out.append([x for x in cells if x and not re.search(label_re, x)])
        return out

    def test_two_company_comparison_reads_both_events(self):
        r = self.ask("HD현대중공업 2024-01-31 계약과 LS ELECTRIC 2025-11-10 계약의 공시상 매출액 대비 비율은 어느 쪽이 큰가?")
        got = {v["사건"].split()[0]: v["값"] for v in r.values}
        raw_a = self.raw_cells("20240131800443", r"^매출액대비")
        raw_b = self.raw_cells("20251110800106", r"^매출액대비")
        num = lambda rows: [float(x) for row in rows for x in row if re.fullmatch(r"[\d.]+", x)]
        self.assertEqual(got["HD현대중공업"], num(raw_a)[0])
        self.assertEqual(got["엘에스일렉트릭"], num(raw_b)[0])

    def test_event_with_no_filing_is_reported_not_substituted(self):
        r = self.ask("HMM Vale 계약의 2026-07-09 미확정 해명과 09-08 확정 공시를 비교할 때 확정 계약금액은?")
        self.assertTrue(any("2026-07-09" in m for m in [r.text]))
        self.assertTrue(all(v["사건"].endswith("2026-09-08") for v in r.values))

    def test_funds_use_body_not_correction_table(self):
        r = self.ask("삼성SDI 2025-05-19 확정가 공시상 시설자금과 타법인 증권 취득자금 중 큰 것은?")
        got = {(v.get("소제목") or v.get("행제목")).split()[0]: v["값"] for v in r.values if v["항목"] == "자금용도"}
        body = self.raw_cells("20250519000120", r"^타법인 증권취득자금")
        self.assertIn(got["타법인"], {int(x.replace(",", "")) for row in body for x in row if re.fullmatch(r"[\d,]+", x)})
        self.assertEqual(got["타법인"], 1_300_840_000_000)

    def test_total_and_part_in_periodic_report(self):
        r = self.ask("삼성전자의 2025-03-11 사업보고서가 기술한 2024년 11월 총 자사주 매입 계획과 그중 최초 매입·소각 규모를 조 단위로 비교하면?")
        roles = {v["소제목"]: v["값"] for v in r.values if v["항목"] == "자기주식취득금액"}
        self.assertEqual(roles.get("총 규모"), 10_000_000_000_000)
        self.assertEqual(roles.get("그중 일부"), 3_000_000_000_000)

    def test_same_structure_other_company_supply_contract(self):
        """골든셋에 없는 공시: 같은 규칙이 다른 기업에도 적용된다."""
        meta = self.meta
        cand = next(r for r, m in meta.items() if m["category"] == "공급계약" and m["corp_name"] == "삼성전자"
                    and not m["report_nm"].startswith("["))
        m = meta[cand]
        d = m["rcept_dt"]
        raw = {int(x.replace(",", "")) for row in self.raw_cells(cand, r"^계약금액\(원\)$") for x in row
               if re.fullmatch(r"[\d,]+", x)}
        r = self.ask(f"{m['corp_name']}의 {d[:4]}-{d[4:6]}-{d[6:]} 공급계약 계약금액은?")
        if raw:
            self.assertTrue({v["값"] for v in r.values} & raw)


if __name__ == "__main__":
    unittest.main(verbosity=2)
