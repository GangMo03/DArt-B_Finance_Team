import json
import sqlite3
import unittest

import pandas as pd

from core import (aggregate, demo_data, guess_mapping, join_car, make_database,
                  normalize, read_records, timeline, validate_car)


def parse(rows):
    raw = read_records(json.dumps(rows).encode(), "test.json")
    return normalize(raw, guess_mapping(raw.columns))


def row(receipt, code="00000001", date="20250301", **kwargs):
    return {"rcept_no": receipt, "corp_code": code, "corp_name": "동일 이름",
            "rcept_date": date, "event_type": "실적", "sector": "미분류", **kwargs}


class DataContractTests(unittest.TestCase):
    def test_company_date_is_not_unique_and_company_name_not_key(self):
        data, bad, report = parse([row("001"), row("002"), row("003", "00000002")])
        self.assertEqual(len(data), 3)
        self.assertEqual(data.corp_code.iloc[0], "00000001")
        self.assertEqual(len(aggregate(data, ["회사"])), 2)
        self.assertEqual(aggregate(data, ["회사", "날짜", "공시 유형"])["공시 건수"].sum(), 3)

    def test_bad_dates_duplicates_and_conflicts_are_accounted_for(self):
        data, rejected, quality = parse([row("001"), row("001"), row("002"),
                                        row("002", event_type="배당"), row("003", date="20250230")])
        self.assertEqual(data.rcept_no.tolist(), ["001"])
        self.assertEqual(len(rejected), 3)
        self.assertEqual(quality["exact_duplicates"], 1)
        self.assertEqual(quality["conflicting_ids"], 1)
        self.assertEqual(quality["input_rows"], quality["valid_rows"] + quality["rejected_rows"] + quality["exact_duplicates"])

    def test_missing_periods_zero_and_percent_from_zero_undefined(self):
        data, _, _ = parse([row("1", date="20250101"), row("2", date="20250301")])
        trend = timeline(data, "전체", "월", "2025-01-01", "2025-03-31")
        self.assertEqual(trend["공시 건수"].tolist(), [1, 0, 1])
        self.assertEqual(trend["전기 대비 증감률(%)"].iloc[1], -100)
        self.assertTrue(pd.isna(trend["전기 대비 증감률(%)"].iloc[2]))

    def test_nested_json_raw_and_timezone(self):
        raw = read_records(json.dumps({"data": [row("001", date="2025-01-01T16:00:00Z", details={"amount": 3, "items": [1, 2]})]}).encode(), "nested.json")
        self.assertIn("details.amount", raw)
        data, _, _ = normalize(raw, guess_mapping(raw.columns))
        self.assertEqual(str(data.rcept_date.iloc[0].date()), "2025-01-02")
        self.assertEqual(json.loads(data.raw_json.iloc[0])["details"]["items"], [1, 2])

    def test_car_join_requires_unique_configuration_and_keeps_unmatched(self):
        filings, _, _ = parse([row("001"), row("002")])
        raw = pd.DataFrame([dict(rcept_no="001", analysis_id="run1", window_start=-1, window_end=1, car=3),
                            dict(rcept_no="001", analysis_id="run1", window_start=0, window_end=5, car=5),
                            dict(rcept_no="999", analysis_id="run1", window_start=-1, window_end=1, car=1)])
        car = validate_car(raw, percent_units=True)
        merged = join_car(filings, car, "run1", -1, 1)
        self.assertEqual(len(merged), 2)
        self.assertAlmostEqual(merged.car.iloc[0], .03)
        self.assertTrue(pd.isna(merged.car.iloc[1]))
        with self.assertRaises(ValueError):
            validate_car(pd.concat([raw, raw.iloc[[0]]]))

    def test_sqlite_keys_and_counts(self):
        data, _, report = parse([row("001"), row("002", sector="반도체")])
        payload = make_database(data, report)
        conn = sqlite3.connect(":memory:")
        conn.deserialize(payload)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM filing_explorer").fetchone()[0], 2)
        self.assertEqual(conn.execute("SELECT corp_code FROM companies").fetchone()[0], "00000001")
        self.assertFalse(conn.execute("PRAGMA foreign_key_check").fetchall())
        self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM car_results").fetchone()[0], 0)
        conn.close()

    def test_conflicting_sector_blocks_master_export(self):
        data, _, report = parse([row("001", sector="바이오"), row("002", sector="반도체")])
        self.assertTrue(report["master_conflicts"])
        with self.assertRaises(ValueError):
            make_database(data, report)

    def test_demo_aggregation_is_consistent(self):
        raw = demo_data()
        data, rejected, report = normalize(raw, guess_mapping(raw.columns))
        self.assertFalse(len(rejected))
        self.assertGreater(len(data), 500)
        self.assertEqual(aggregate(data, ["섹터", "공시 유형"])["공시 건수"].sum(), len(data))
        self.assertAlmostEqual(aggregate(data, ["섹터", "공시 유형"])["비중(%)"].sum(), 100)


if __name__ == "__main__":
    unittest.main()
