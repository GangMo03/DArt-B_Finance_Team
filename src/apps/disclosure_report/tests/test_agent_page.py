# -*- coding: utf-8 -*-
"""채팅형 공시 에이전트 화면 테스트.
실행: python src/apps/disclosure_report/tests/test_agent_page.py

**드라이브 데이터 없이 돈다.** 합성 `event_panel.csv`를 임시 폴더에 만들고 `DARTB_DATA`로
가리킨 뒤 `AppTest`로 화면을 돌려 본다. 모델 키도 필요 없다 — 화면 기본값이 규칙 요약이다.

보는 것
  - 질문 하나를 넣으면 **요약·핵심 숫자 3개·대표 사례**가 뜨는지
  - 숫자가 화면에서 다시 계산되지 않고 `answer.py`가 돌려준 값과 **같은지**
  - 예측 요구("오를까?")를 **거절**하는지, 범위 밖 기업을 거절하는지 (철칙 4)
  - 방향을 말할 수 없는 유형에 **"말할 수 없습니다"가 화면에 뜨는지** (철칙 4)
  - 사이드바에 **키 값이 새지 않는지** (환경변수 값 금지)
  - 기업 사례가 0건일 때 "유형 전체로 대신한다"가 화면에 보이는지
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAGE = HERE.parent / "pages" / "1_공시_에이전트.py"
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO / "src" / "agent"))
sys.path.insert(0, str(REPO / "src" / "analysis"))

import pandas as pd  # noqa: E402

CAT = "공급계약"
N = 40                      # MIN_N(30)을 넘겨 "보통 이렇다"를 말할 수 있게
FAKE_KEY = "sk-테스트키값절대노출금지-0123456789"


def make_root(tmp: Path) -> Path:
    """`<root>/analysis_market_adj/event_panel.csv` 하나만 만든다.

    이 화면은 `ar_panel`을 쓰지 않는다(경로 그래프는 리포트 화면 몫). 히스토그램은
    `event_panel`의 CAR 값만 쓴다.
    """
    adir = tmp / "analysis_market_adj"
    adir.mkdir(parents=True, exist_ok=True)
    rows = []
    for i in range(N):
        car = -0.06 + 0.004 * i            # -6% ~ +9.6%, 중앙값 양수
        rows.append({
            "rcept_no": f"2024032280{i:04d}", "event_id": f"E{i}",
            "corp_code": f"{i:08d}", "stock_code": f"{i:06d}",
            "corp_name": f"비교기업{i}", "report_nm": "단일판매ㆍ공급계약체결",
            "rcept_dt": "20240322", "event_date": f"2024-03-{(i % 28) + 1:02d}",
            "category": CAT, "subtype": None, "categories": CAT,
            "category_group": "영업·투자", "n_merged": 1, "later_corrected": False,
            "is_subsidiary": False, "subsidiary_report": False,
            "obs_max_rel_day": 60, "sigma_pre": 0.02, "debt_q3": "하(낮은위험)",
            "CAR_-5_-1": 0.001, "CAR_0_1": car, "CAR_0_5": car,
            "CAR_0_20": car, "BHAR_0_60": car,
        })
    # 표본 규칙에 걸려 **빠져야** 하는 세 건 (자회사 / 해지 / 복합)
    rows += [
        {**rows[0], "rcept_no": "20240322809001", "corp_name": "자회사건",
         "is_subsidiary": True, "subsidiary_report": True, "CAR_0_1": 0.90},
        {**rows[0], "rcept_no": "20240322809002", "corp_name": "해지건",
         "report_nm": "단일판매ㆍ공급계약해지", "CAR_0_1": -0.90},
        {**rows[0], "rcept_no": "20240322809003", "corp_name": "복합건",
         "n_merged": 3, "CAR_0_1": 0.80},
    ]
    pd.DataFrame(rows).to_csv(adir / "event_panel.csv", index=False,
                              encoding="utf-8-sig")
    return tmp


class AgentPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        make_root(cls.tmp)
        os.environ["DARTB_DATA"] = str(cls.tmp)
        # **키가 있는 것처럼 두고** 화면에 값이 새지 않는지 본다. 토글은 꺼져 있으므로
        # 모델을 부르지 않는다(SDK가 없으면 available()이 비어 토글 자체가 안 뜬다).
        os.environ["ANTHROPIC_API_KEY"] = FAKE_KEY
        from streamlit.testing.v1 import AppTest     # noqa: PLC0415
        cls.AppTest = AppTest

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("ANTHROPIC_API_KEY", None)

    def ask(self, question: str):
        at = self.AppTest.from_file(str(PAGE), default_timeout=180).run()
        self.assertFalse(at.exception, at.exception)
        at.chat_input[0].set_value(question).run()
        self.assertFalse(at.exception, at.exception)
        return at

    def body(self, at) -> str:
        """화면에 나온 글 전부를 한 덩어리로. 문구가 떴는지 볼 때 쓴다."""
        parts = [m.value for m in at.markdown] + [c.value for c in at.caption]
        parts += [t.value for t in at.text] + [w.value for w in at.warning]
        parts += [i.value for i in at.info] + [e.value for e in at.error]
        return "\n".join(str(p) for p in parts)

    # --- 1. 유형 질문 — 요약·숫자·대표 사례가 뜬다 --------------------------
    def test_유형_질문에_요약과_숫자가_뜬다(self):
        at = self.ask("공급계약 공시가 나오면 주가가 보통 어떻게 움직였어?")
        labels = {m.label for m in at.metric}
        self.assertIn("비교한 과거 사례", labels)
        self.assertIn("가운데 반응 (중앙값)", labels)
        self.assertIn("오른 사례", labels)

        # **화면이 다시 계산하지 않는다** — answer.py가 돌려준 값과 같아야 한다
        import tools as T
        s = T.staged_stats(CAT, min_n=30,
                           path=self.tmp / "analysis_market_adj" / "event_panel.csv")
        n = next(m.value for m in at.metric if m.label == "비교한 과거 사례")
        med = next(m.value for m in at.metric if m.label == "가운데 반응 (중앙값)")
        pos = next(m.value for m in at.metric if m.label == "오른 사례")
        self.assertEqual(n, f"{s['n_calc']:,}건")
        self.assertEqual(med, f"{s['median_car'] * 100:+.2f}%")
        self.assertEqual(pos, f"{s['pos_ratio'] * 100:.0f}%")

        # 표본 규칙에 걸린 세 건이 빠졌는지 — 섞였으면 n이 43이 된다
        self.assertEqual(s["n_calc"], N, f"표본 규칙이 안 걸렸다: {s['dropped']}")

        # 대표 사례 표와 히스토그램
        self.assertTrue(at.dataframe, "대표 사례 표가 없다")
        self.assertTrue(at.get("plotly_chart"), "분포 히스토그램이 없다")

    # --- 2. 방향을 말할 수 없으면 화면에 적는다 (철칙 4) --------------------
    def test_방향을_말할_수_없다고_적는다(self):
        at = self.ask("공급계약 공시가 나오면 주가가 보통 어떻게 움직였어?")
        text = self.body(at)
        # 합성 데이터에 `advanced/g1_confirmatory.csv`가 없으면 판단 유보로 떨어진다.
        # 어느 쪽이든 **방향 판정이 화면에 있어야** 한다 — 중앙값만 남으면 올랐다고 읽힌다.
        import direction as D
        self.assertTrue(
            any(x in text for x in ("오른다/내린다고 말할 수 없", "유의",
                                    D.SAY_RESERVED)),
            f"방향 판정이 화면에 없다:\n{text[:600]}")

    def test_답변에_금지_표현이_없다(self):
        """**답변 영역만** 본다. 사이드바 안내문에는 `"오를 것이다"를 답하지 않습니다`처럼
        금지 표현이 인용으로 들어 있어서, 화면 전체를 긁으면 안내문이 위반으로 잡힌다.
        검사는 리포트 생성기와 **같은 함수**(`report.check_banned`)로 한다 — 기준이
        두 곳으로 갈리면 한쪽만 고쳐지고 다른 쪽은 통과한다."""
        at = self.ask("공급계약 공시가 나오면 주가가 보통 어떻게 움직였어?")
        import report as RP
        # 요약·핵심 진술·방향 블록 — 에이전트가 **생성한** 문장만 모은다
        made = "\n".join(str(m.value) for m in at.main.markdown)
        made += "\n" + "\n".join(str(w.value) for w in at.main.warning)
        hits = RP.check_banned(made)
        self.assertFalse(hits, f"답변에 금지 표현: {hits}\n{made[:600]}")

    # --- 3. 예측 요구와 범위 밖 기업은 거절한다 (철칙 4) --------------------
    def test_예측_요구를_거절한다(self):
        at = self.ask("삼성전자 내일 주가 오를까?")
        text = self.body(at)
        self.assertIn("투자 판단·주가 예측은 답변하지 않습니다", text)

    def test_범위_밖_기업을_거절한다(self):
        at = self.ask("카카오뱅크 작년 대출 잔액 알려줘")
        self.assertIn("분석 범위 밖", self.body(at))

    # --- 4. 기업 사례가 0건이면 유형으로 대신한다고 적는다 ------------------
    def test_기업_사례_0건이면_유형으로_대신한다고_적는다(self):
        at = self.ask("현대차 공급계약 공시가 나오면 주가가 보통 어떻게 움직였어?")
        text = self.body(at)
        self.assertTrue("0건" in text and "유형 전체" in text,
                        f"기업 사례 0건 고지가 없다:\n{text[:600]}")

    # --- 5. 키 값이 화면에 새지 않는다 --------------------------------------
    def test_키_값이_화면에_없다(self):
        at = self.ask("공급계약 공시가 나오면 주가가 보통 어떻게 움직였어?")
        whole = self.body(at) + "\n".join(
            str(m.value) for m in at.sidebar.markdown) + "\n".join(
            str(c.value) for c in at.sidebar.caption)
        self.assertNotIn(FAKE_KEY, whole, "API 키 값이 화면에 나왔다")
        self.assertNotIn("sk-", whole, "키처럼 보이는 문자열이 화면에 있다")

    # --- 6. 같은 질문은 다시 계산하지 않는다 (캐시) -------------------------
    def test_같은_질문은_캐시된다(self):
        at = self.AppTest.from_file(str(PAGE), default_timeout=180).run()
        q = "공급계약 공시가 나오면 주가가 보통 어떻게 움직였어?"
        at.chat_input[0].set_value(q).run()
        first = next(m.value for m in at.metric if m.label == "비교한 과거 사례")
        at.chat_input[0].set_value(q).run()
        self.assertFalse(at.exception, at.exception)
        vals = [m.value for m in at.metric if m.label == "비교한 과거 사례"]
        self.assertEqual(len(vals), 2, "답변 기록이 두 개 쌓여야 한다")
        self.assertEqual(vals[0], first)
        self.assertEqual(vals[1], first, "같은 질문에 다른 숫자가 나왔다")


if __name__ == "__main__":
    unittest.main(verbosity=2)
