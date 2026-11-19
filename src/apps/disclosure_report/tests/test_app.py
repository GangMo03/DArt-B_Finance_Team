# -*- coding: utf-8 -*-
"""공시 리포트 화면(P1) 테스트. 실행: python src/apps/disclosure_report/tests/test_app.py

**드라이브 데이터 없이 돈다.** 합성 산출물을 임시 폴더에 만들고 `DARTB_DATA`로 가리킨 뒤
`AppTest`로 화면을 돌려 본다. CI에 실데이터가 없어도 같은 결과가 나와야 한다.

보는 것
  - 섹션 ③④⑤⑦⑧이 화면에 뜨고, 지표가 **패널 값과 같은지** (화면에서 다시 계산하지 않는다)
  - 표본이 MIN_N 미만이면 **참고용이라고 경고하는지** (표본 부족을 숨기지 않는다)
  - 비교 집단 평균 경로와 이 공시 경로가 **같은 집단(members)**에서 나오는지
  - 없는 접수번호를 넣으면 조용히 비지 않고 **오류를 보여 주는지**
"""
from __future__ import annotations

import gzip
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent / "app.py"
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO / "src" / "agent"))
sys.path.insert(0, str(REPO / "src" / "analysis"))

import pandas as pd  # noqa: E402

FOCUS = "20240618800106"          # 앱이 처음 보여 주는 공시와 같은 접수번호
N_PEERS = 7                       # 비교 집단 — MIN_N(30) 미만이라 "참고용" 경고가 떠야 한다
AR_FOCUS = ([0.004, -0.002, 0.001, 0.003, -0.001, 0.0380, 0.0067, 0.002, -0.004,
             0.001, 0.0005] + [0.0006] * 15)
REL = list(range(-5, 21))


def make_root(tmp: Path) -> Path:
    """`<root>/analysis_market_adj/`에 합성 event_panel·ar_panel을 만든다."""
    adir = tmp / "analysis_market_adj"
    adir.mkdir(parents=True, exist_ok=True)
    rows, ars = [], []

    def add(rno, corp, ar, **kw):
        base = dict(rcept_no=rno, corp_code="00126362", stock_code="042700",
                    corp_name=corp, report_nm="단일판매ㆍ공급계약체결",
                    rcept_dt="20240322", event_date="2024-03-22",
                    category="공급계약", subtype=None, category_group="영업·투자",
                    categories="공급계약", n_merged=1, later_corrected=False,
                    is_subsidiary=False, obs_max_rel_day=60, sigma_pre=0.05,
                    debt_ratio=0.2657, debt_q3="하(낮은위험)", icr=563.2, log_assets=27.3)
        base.update(kw)
        base.update({"CAR_-5_-1": sum(ar[:5]), "CAR_0_1": sum(ar[5:7]),
                     "CAR_0_5": sum(ar[5:11]), "CAR_0_20": sum(ar[5:])})
        rows.append(base)
        ars.append(pd.DataFrame({"rcept_no": rno, "rel_day": REL,
                                 "date": [f"2024-{3 + (i + 13) // 31:02d}-{(i + 13) % 31 + 1:02d}"
                                          for i in range(len(REL))],
                                 "ar": ar, "event_date": base["event_date"]}))

    add(FOCUS, "한화시스템", AR_FOCUS)
    for i in range(N_PEERS):       # 비교 집단 — 공시일을 다르게 둬서 군집이 2개 이상이 되게
        ar = [0.001 * ((i % 3) - 1)] * 5 + [0.002 + 0.001 * i, -0.001] + [0.0] * 19
        add(f"2024032280{i:04d}", f"비교기업{i}", ar,
            event_date=f"2024-03-{11 + i:02d}", corp_name=f"비교기업{i}")

    pd.DataFrame(rows).to_csv(adir / "event_panel.csv", index=False, encoding="utf-8-sig")
    with gzip.open(adir / "ar_panel.csv.gz", "wt", encoding="utf-8") as f:
        pd.concat(ars, ignore_index=True).to_csv(f, index=False)
    return tmp


class ReportAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        make_root(cls.tmp)
        os.environ["DARTB_DATA"] = str(cls.tmp)
        from streamlit.testing.v1 import AppTest     # noqa: PLC0415
        cls.AppTest = AppTest

    def run_app(self):
        at = self.AppTest.from_file(str(APP), default_timeout=120).run()
        self.assertFalse(at.exception, at.exception)
        return at

    def metric(self, at, label):
        return next(m.value for m in at.metric if m.label == label)

    def test_sections_and_numbers(self):
        at = self.run_app()
        self.assertIn("한화시스템", at.title[0].value)
        # 지표는 패널 값 그대로여야 한다 — 화면에서 다시 계산하지 않는다(철칙 2)
        want = sum(AR_FOCUS[5:7]) * 100
        self.assertEqual(self.metric(at, "공시 다음 날까지, 시장 대비"), f"{want:+.2f}%")
        self.assertEqual(self.metric(at, "평소 변동폭 대비"),
                         f"{sum(AR_FOCUS[5:7]) / 0.05:+.2f}배")
        heads = [h.value for h in at.subheader]
        for want_head in ("공시에 적힌 수치", "주가가 어떻게 움직였나", "과거 비슷한 공시와 비교",
                          "이 회사의 재무 상태", "먼저 확인할 것", "반응이 얼마나 갔나",
                          "이 수치를 읽을 때 주의할 점"):
            self.assertTrue(any(want_head in h for h in heads), (want_head, heads))

    def test_small_sample_is_flagged(self):
        at = self.run_app()
        # 비교 집단 8건 < MIN_N 30 → 참고용이라고 말해야 한다
        self.assertEqual(self.metric(at, "비교한 공시"), f"{N_PEERS + 1:,}건")
        self.assertTrue(any("참고용" in w.value for w in at.warning),
                        [w.value for w in at.warning])
        # 표본이 모자라면 요약에서도 **판정하지 않는다**
        summ = next(i.value for i in at.info if "한눈에" in i.value)
        self.assertIn("참고용", summ)
        self.assertNotIn("견주면 큰 편", summ)

    def test_peer_list_matches_members(self):
        at = self.run_app()
        tables = [df.value for df in at.dataframe]
        peer = next((t for t in tables if "접수번호" in getattr(t, "columns", [])), None)
        self.assertIsNotNone(peer, "유사 사례 목록 표가 없다")
        self.assertEqual(len(peer), N_PEERS + 1)                  # members와 같은 집단
        self.assertEqual(list(peer["이 공시"]).count("★"), 1)      # 이 공시가 표시된다

    def test_summary_is_four_plain_sentences(self):
        at = self.run_app()
        summ = next((i.value for i in at.info if "한눈에" in i.value), None)
        self.assertIsNotNone(summ, "쉬운 요약이 없다")
        for n in ("1.", "2.", "3.", "4."):
            self.assertIn(n, summ)
        self.assertIn("시장 흐름을 뺀 기준으로", summ)          # CAR을 쉬운 말로
        self.assertIn("요인이 섞일 수 있어", summ)              # 20일은 단서와 함께만
        import report as RP                                     # noqa: PLC0415
        self.assertEqual(RP.check_banned(summ), [])             # 철칙 4

    def test_footer_and_advanced_settings(self):
        at = self.run_app()
        caps = [c.value for c in at.caption]
        self.assertTrue(any("투자 권유가 아닙니다" in c for c in caps), caps[-3:])
        # 고급 설정은 접혀 있어도 위젯은 살아 있다
        self.assertTrue(any(w.label == "최소 비교 표본" for w in at.number_input))
        self.assertFalse(any("시연" in str(o) for r in at.radio for o in (r.options or [])))

    def test_unknown_rcept_no_shows_error(self):
        at = self.AppTest.from_file(str(APP), default_timeout=120).run()
        next(r for r in at.radio if r.label == "고르는 방법").set_value("접수번호 직접").run()
        next(t for t in at.text_input if "접수번호" in t.label).set_value("99999999999999").run()
        self.assertFalse(at.exception, at.exception)
        self.assertTrue(at.error, "없는 접수번호인데 오류를 보여 주지 않았다")
        self.assertIn("찾지 못했습니다", at.error[0].value)

    def test_demo_cases_switch(self):
        at = self.run_app()
        labels = [o for o in next(r for r in at.radio if r.label == "공시").options]
        self.assertGreaterEqual(len(labels), 3)
        # 합성 데이터에는 첫 공시만 있다 — 나머지는 "찾지 못했습니다" 오류가 떠야 한다
        next(r for r in at.radio if r.label == "공시").set_value(labels[1]).run()
        self.assertFalse(at.exception, at.exception)
        self.assertTrue(at.error or at.title, "화면이 비었다")


if __name__ == "__main__":
    unittest.main(verbosity=2)
