"""krx_fix_prices 테스트 — 합성 데이터라 드라이브 데이터·KRX 키 없이 돈다.

확인하는 것
  1. 수정 사건(분할)이 있으면 그 이전 날짜에 누적 계수가 곱해지고, 마지막 날은 원시가 그대로다
  2. 구간 시작 전 칸·시가·거래량은 절대 바뀌지 않는다
  3. 패널이 이미 KRX와 같은 칸은 '바꾼 칸'에 들어가지 않는다
  4. 거래정지(KRX 원시 종가 0)인 날은 바꾸지 않고, 그다음 날 계수도 1로 본다
"""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import krx_fix_prices as kf  # noqa: E402

START = "2026-09-14"
DATES = ["2026-09-11", "2026-09-14", "2026-09-15", "2026-09-16"]


def krx_rows():
    # 튜플 = (종가, 전일대비, 고가, 저가, 시가). KRX 전일대비 = 종가 − 기준가
    # A: 09-15에 2:1 분할 (KRX 기준가 500, 종가 500 → 전일대비 0. 직전 종가 1000 → 계수 0.5)
    # B: 09-15 거래정지 (가격 0), 09-16 재개
    a = [(1000, 0, 1010, 990, 1000), (1000, 0, 1020, 980, 1000), (500, 0, 510, 490, 500), (520, 20, 525, 495, 505)]
    b = [(200, 0, 205, 195, 200), (210, 10, 212, 199, 201), (0, 0, 0, 0, 0), (220, 10, 222, 208, 209)]
    rows = []
    for code, seq in (("000001", a), ("000002", b)):
        for d, (c, diff, h, lo, o) in zip(DATES, seq):
            rows.append({"date": d, "stock_code": code, "open": o, "high": h, "low": lo, "close": c, "prev_diff": diff})
    return pd.DataFrame(rows).astype({k: float for k in ("open", "high", "low", "close", "prev_diff")})


def panel_from(adj):
    """KRX 수정가와 같은 패널을 만든 뒤, 구간 종가만 일부러 틀리게 한다 (네이버 통합 시세 흉내)."""
    p = adj[["date", "stock_code"]].copy()
    for c in ("open", "high", "low", "close"):
        p[c] = kf.round_half_up(adj[f"{c}_adj"].fillna(0)).astype("int64")
    p["volume"] = (adj["close"] > 0).astype("int64") * 1000
    wrong = (p["date"] >= START) & (p["close"] > 0) & (p["stock_code"] == "000001")
    p.loc[wrong, "close"] += 3
    p.loc[(p["date"] == "2026-09-16") & (p["stock_code"] == "000001"), "high"] += 4
    return p[["date", "stock_code", "close", "volume", "open", "high", "low"]].reset_index(drop=True)


class TestKrxFix(unittest.TestCase):
    def setUp(self):
        self.adj = kf.adjust(krx_rows())
        self.panel = panel_from(self.adj)

    def test_split_factor_applied_backwards(self):
        a = self.adj[self.adj["stock_code"] == "000001"].set_index("date")
        self.assertAlmostEqual(a.loc["2026-09-15", "factor"], 0.5)
        self.assertAlmostEqual(a.loc["2026-09-14", "close_adj"], 500.0)     # 1000 × 0.5
        self.assertAlmostEqual(a.loc["2026-09-16", "close_adj"], 520.0)     # 마지막 날 = 원시가

    def test_halt_day_left_alone(self):
        b = self.adj[self.adj["stock_code"] == "000002"].set_index("date")
        self.assertTrue(pd.isna(b.loc["2026-09-15", "close_adj"]))
        self.assertAlmostEqual(b.loc["2026-09-16", "factor"], 1.0)          # 기준가 210 = 직전 거래일 종가

    def test_build_changes_only_wrong_cells(self):
        new, ch, checks = kf.build(self.panel, self.adj, start=START)
        self.assertTrue(all(checks.values()), checks)
        # 틀리게 만든 칸: 000001 종가 3일(09-14·15·16) + 고가 1칸
        self.assertEqual(sorted(ch["column"].value_counts().items()), [("close", 3), ("high", 1)])
        self.assertEqual(set(ch["stock_code"]), {"000001"})
        before = self.panel["date"] < START
        pd.testing.assert_frame_equal(new[before], self.panel[before])
        pd.testing.assert_series_equal(new["open"], self.panel["open"])
        pd.testing.assert_series_equal(new["volume"], self.panel["volume"])
        fixed = new[(new["stock_code"] == "000001") & (new["date"] == "2026-09-16")].iloc[0]
        self.assertEqual((fixed["close"], fixed["high"]), (520, 525))


if __name__ == "__main__":
    unittest.main(verbosity=2)
