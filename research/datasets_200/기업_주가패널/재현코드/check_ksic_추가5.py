"""
추가 5개 기업(201~205위)과 그 사이에서 제외한 금융 3개의 DART 업종코드(KSIC)를 확인하고 universe 파일에 적는다.

이 스크립트가 답하는 질문
  - 추가한 5개가 200개 선정과 같은 규칙(금융·보험업 KSIC 64~66 제외, 비금융지주 64992 포함)을 만족하나?

키는 .env의 DART_API_KEY에서 읽고 화면·파일에 출력하지 않는다.
사용: python check_ksic_추가5.py <.env 경로>
"""
import sys
import time
from pathlib import Path

import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ENC = "utf-8-sig"
CHECK = {"00854997": "에스디바이오센서", "00133858": "세방전지", "00260392": "대원전선", "01267170": "SK케미칼",
         "00123143": "보령", "00113562": "롯데손해보험", "00117601": "유안타증권", "00135917": "한화손해보험"}


def is_fin(code: str) -> bool:
    return code[:2] in ("64", "65", "66") and not code.startswith("64992")


def main() -> int:
    key = next((l.split("=", 1)[1].strip().strip('"').strip("'") for l in open(sys.argv[1], encoding="utf-8")
                if l.strip().startswith("DART_API_KEY=")), "")
    assert key, "DART_API_KEY 없음"
    got = {}
    for cc, nm in CHECK.items():
        j = requests.get("https://opendart.fss.or.kr/api/company.json", params={"crtfc_key": key, "corp_code": cc}, timeout=30).json()
        got[cc] = j.get("induty_code", "")
        print(f"{nm:10s} {cc}  KSIC {got[cc]:6s}  {'금융·보험(제외 대상)' if is_fin(got[cc]) else '비금융'}  [{j.get('status')}]")
        time.sleep(0.3)
    add = ["00854997", "00133858", "00260392", "01267170", "00123143"]
    fin = ["00113562", "00117601", "00135917"]
    ok = all(got[c] and not is_fin(got[c]) for c in add) and all(is_fin(got[c]) for c in fin)
    for f in ("universe_205.csv", "universe_candidates_205.csv"):
        u = pd.read_csv(ROOT / f, dtype=str, encoding=ENC)
        u["induty_code"] = u["corp_code"].map(got).fillna(u["induty_code"])
        if f.startswith("universe_candidates"):
            for c in fin:
                u.loc[u.corp_code.eq(c), "reason"] = f"금융·보험업({got[c]})"
        u.to_csv(ROOT / f, index=False, encoding=ENC)
    print("\n규칙 확인:", "통과 — 추가 5개 모두 비금융, 사이 3개 모두 금융·보험" if ok else "⚠️ 불일치 — 위 표를 확인하세요")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
