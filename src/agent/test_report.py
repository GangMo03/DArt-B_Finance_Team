# -*- coding: utf-8 -*-
"""공시 리포트(P0) 테스트.

**드라이브 데이터 없이 돈다.** 합성 `event_panel.csv`·`ar_panel.csv.gz`를 임시
폴더에 만들어 넣고, 리포트가 그것만 읽어 섹션을 조립하는지 본다.

보는 것
  - 섹션 ①②③⑤⑧이 다 나오고, 없는 블록은 "집계 없음"으로 비는지
  - **경로 합 대조**: AR 경로의 구간 합이 표의 창별 CAR과 다르면 리포트를 내지 않는지
  - **금지 문장 검사**: 투자 판단·예측 표현이 섞이면 막는지 (철칙 4)
  - 템플릿이 숫자를 지어내지 않는지 — 출력의 수치가 입력 패널 값과 같은지
"""
from __future__ import annotations

import gzip
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "analysis"))

import pandas as pd  # noqa: E402

import report as R  # noqa: E402

RNO = "20250418000538"


def make_data(tmp: Path, *, break_path: bool = False) -> tuple[Path, Path]:
    """합성 산출물 2개. `break_path=True`면 경로 합과 표를 일부러 어긋나게 한다."""
    ar = [0.02, 0.01, -0.005, 0.004, 0.001, 0.009, 0.0004, 0.0007, -0.03, 0.013, -0.0095]
    rel = list(range(-5, 6))
    car_m5_m1 = sum(ar[:5])
    car_0_1 = sum(ar[5:7])
    car_0_5 = sum(ar[5:])
    panel = pd.DataFrame([{
        "rcept_no": RNO, "corp_code": "00126566", "stock_code": "012450",
        "corp_name": "한화에어로스페이스", "report_nm": "주요사항보고서(유상증자결정)",
        "rcept_dt": "20250418", "event_date": "2025-04-18",
        "category": "증자감자", "subtype": "유상증자", "category_group": "자본조달",
        "categories": "증자감자", "n_merged": 1, "later_corrected": False,
        "is_subsidiary": False, "obs_max_rel_day": 5,
        "CAR_-5_-1": car_m5_m1, "CAR_0_1": (car_0_1 + 0.01) if break_path else car_0_1,
        "CAR_0_5": car_0_5, "sigma_pre": 0.05,
        "debt_ratio": 2.81, "debt_q3": "상(높은위험)", "icr": 6.77, "log_assets": 31.4,
    }])
    p_panel = tmp / "event_panel.csv"
    panel.to_csv(p_panel, index=False, encoding="utf-8-sig")

    arp = pd.DataFrame({"rcept_no": RNO, "rel_day": rel,
                        "date": [f"2025-04-{10 + i:02d}" for i in range(len(rel))],
                        "ar": ar})
    p_ar = tmp / "ar_panel.csv.gz"
    with gzip.open(p_ar, "wt", encoding="utf-8") as f:
        arp.to_csv(f, index=False)
    return p_panel, p_ar


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    tmp = Path(tempfile.mkdtemp())
    p_panel, p_ar = make_data(tmp)

    # --- 1. 정상 경로 -------------------------------------------------------
    rep = R.report_json(RNO, path=p_panel, ar_path=p_ar, facts_root=tmp, with_peers=False)
    assert rep["1_identity"]["corp_name"] == "한화에어로스페이스"
    assert rep["1_identity"]["n_merged"] == 1
    assert rep["3_market_reaction"]["path_check"]["ok"] is True, rep["3_market_reaction"]["path_check"]
    assert abs(rep["3_market_reaction"]["standardized"]["CAR_0_1"]
               - rep["3_market_reaction"]["windows"]["CAR_0_1"] / 0.05) < 1e-12
    assert rep["5_condition"]["debt_q3"] == "상(높은위험)"
    assert rep["7_checklist"]["family"] == "자본조달" and len(rep["7_checklist"]["lines"]) == 3
    print("섹션 조립: 통과")

    # 사후 관측이 5일뿐이라 한계에 그 말이 있어야 한다
    notes = " ".join(rep["8_limits"]["notes"])
    assert "5거래일까지만" in notes, notes
    assert "투자 판단" in rep["8_limits"]["no_advice"]
    print("한계 섹션: 통과")

    # --- 2. 마크다운 — 숫자를 지어내지 않는다 -------------------------------
    md = R.to_markdown(rep)
    for head in ("## ② 공시 원문 수치", "## ③ 시장 반응", "## ⑤ 조건", "## ⑧ 한계"):
        assert head in md, head
    car = rep["3_market_reaction"]["windows"]["CAR_0_1"]
    assert f"{car * 100:+.2f}%" in md, md[:300]
    # 유상증자 발행조건 파일이 없는 환경이므로 ② 블록은 비어 있어야 한다
    assert "집계 없음" in md, "원문 수치가 없는데 다른 값을 끌어왔다"
    print("마크다운·수치 일치: 통과")

    # --- 3. 금지 문장 검사 --------------------------------------------------
    assert R.check_banned(md) == [], R.check_banned(md)
    for bad in ("이 공시는 호재입니다", "주가가 오를 것으로 봅니다", "지금 사도 됩니다",
                "목표 주가는 10만원", "수익률을 보장합니다"):
        assert R.check_banned(bad), f"금지 문장을 못 잡았다: {bad}"
    print("금지 문장 검사: 통과")

    # --- 4. 경로 합 대조 — 어긋나면 리포트를 내지 않는다 --------------------
    tmp2 = Path(tempfile.mkdtemp())
    p2, a2 = make_data(tmp2, break_path=True)
    try:
        R.report_json(RNO, path=p2, ar_path=a2, facts_root=tmp2, with_peers=False)
        raise AssertionError("경로 합이 어긋나는데 리포트가 나왔다")
    except R.ReportError as e:
        assert "AR 경로 합" in str(e), str(e)
    print("경로 합 대조: 통과")

    # --- 5. 없는 공시 -------------------------------------------------------
    try:
        R.report_json("99999999999999", path=p_panel, ar_path=p_ar, facts_root=tmp,
                       with_peers=False)
        raise AssertionError("없는 공시인데 리포트가 나왔다")
    except R.ReportError as e:
        assert "찾지 못했습니다" in str(e)
    print("없는 공시: 통과")

    print("ALL REPORT TESTS PASSED")
    return 0


# --- NaN이 섞이면 JSON이 아니다 (2026-11-18 회귀) ----------------------------
# 패널의 빈칸은 float('nan')으로 들어온다. json.dumps는 NaN을 그대로 쓰지만
# 표준 JSON이 아니라서 브라우저·다른 언어 파서가 거부한다. 화면(P1)이 JSON을
# 내려받기로 주므로 여기서 막는다.
import json as _json

with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)
    p_panel, p_ar = make_data(tmp)
    df = pd.read_csv(p_panel)
    df["subtype"] = float("nan")              # 하위유형 없는 공시 (공급계약·정기보고서 등)
    df.to_csv(p_panel, index=False, encoding="utf-8-sig")
    rep = R.report_json(RNO, path=p_panel, ar_path=p_ar, facts_root=tmp, with_peers=False)
    assert rep["1_identity"]["subtype"] is None, rep["1_identity"]["subtype"]
    _json.dumps(rep, ensure_ascii=False, allow_nan=False)   # NaN이 남으면 여기서 터진다
    md = R.to_markdown(rep)
    assert "nan" not in md.lower(), [l for l in md.splitlines() if "nan" in l.lower()][:3]
print("NaN 제거·표준 JSON: 통과")


if __name__ == "__main__":
    raise SystemExit(main())
