"""
기업 목록(universe_200.csv) → 기업_200.csv · market_of_200.csv 를 만든다.

이 스크립트가 답하는 질문
  - 선정한 200개 기업의 2026-10-30 시가총액·종가·거래량·거래대금을 어디서 가져오나?
    → KRX OpenAPI 유가증권 일별매매정보 원본(krx_raw/20261030.json). 공식값이다.

선행 단계 (기업 선정, 팀 리포 코드 그대로)
  python src/pipeline/dart_collect.py universe --out <폴더> --n-corps 200 --pool 320 --base-date 20261030
  - 2026-10-30 KOSPI 시가총액 순, 우선주·스팩·리츠·금융보험업(KSIC 64~66) 제외, 비금융지주(64992) 포함
  - DART API 키(DART_API_KEY) 필요. 결과: meta/universe.csv · meta/universe_candidates.csv

사용
  python make_companies_200.py --universe ../universe_200.csv --krx-day <krx_raw>/20261030.json --out ..
"""
import argparse
import json
from pathlib import Path

import pandas as pd

ENC = "utf-8-sig"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", required=True)
    ap.add_argument("--krx-day", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    u = pd.read_csv(a.universe, dtype=str, encoding=ENC)
    k = pd.DataFrame(json.loads(Path(a.krx_day).read_text(encoding="utf-8"))["OutBlock_1"]).set_index("ISU_CD")
    num = lambda col: u["stock_code"].map(k[col].str.replace(",", "")).astype("int64")
    assert (num("MKTCAP").astype(str) == u["marcap"]).all(), "universe 시가총액이 KRX와 다릅니다"
    comp = pd.DataFrame({"순위": u["no"].astype(int), "티커": u["stock_code"], "종목명": u["name"],
                         "시가총액": num("MKTCAP"), "종가": num("TDD_CLSPRC"), "거래량": num("ACC_TRDVOL"),
                         "거래대금": num("ACC_TRDVAL"), "다트고유번호": u["corp_code"]})
    mo = pd.DataFrame({"stock_code": u["stock_code"], "name": u["name"], "market": "KOSPI",
                       "index_code": "KOSPI", "corp_code": u["corp_code"]})
    out = Path(a.out)
    comp.to_csv(out / "기업_200.csv", index=False, encoding=ENC)
    mo.to_csv(out / "market_of_200.csv", index=False, encoding=ENC)
    print(f"기업_200.csv · market_of_200.csv {len(comp)}개")


if __name__ == "__main__":
    main()
