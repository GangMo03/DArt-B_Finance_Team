import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest


class DashboardTests(unittest.TestCase):
    def test_presets_combined_grouping_timeline_and_empty_filter(self):
        at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30).run()
        self.assertFalse(at.exception)
        self.assertEqual(at.metric[0].value, "607건")
        for preset in ["섹터별", "날짜별", "공시 유형별", "직접 조합"]:
            next(w for w in at.radio if w.label == "빠른 보기").set_value(preset).run()
            self.assertFalse(at.exception)
        next(w for w in at.multiselect if w.label == "GROUP BY 기준").set_value(["회사", "날짜", "공시 유형"]).run()
        next(w for w in at.selectbox if w.label == "선을 나눌 기준").set_value("회사").run()
        next(w for w in at.radio if w.label == "Y축").set_value("전기 대비 증감률(%)").run()
        self.assertFalse(at.exception)
        next(w for w in at.multiselect if w.label == "섹터").set_value([]).run()
        self.assertFalse(at.exception)
        self.assertEqual(at.metric[0].value, "0건")

    def test_export_and_upload_mode_without_file(self):
        at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30).run()
        next(w for w in at.button if w.label == "전체 유효 공시로 SQLite DB 만들기").click().run()
        self.assertFalse(at.exception)
        self.assertIn("db_export", at.session_state)
        next(w for w in at.radio if w.label == "데이터 소스").set_value("내 파일 업로드").run()
        self.assertFalse(at.exception)
        self.assertTrue(any("공시 파일" in w.value for w in at.info))
