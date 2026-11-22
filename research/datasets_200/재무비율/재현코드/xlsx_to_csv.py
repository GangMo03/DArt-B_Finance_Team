"""195개기업_재무비율.xlsx(시트 '전체 연도 상세') → 재무비율_200.csv

이 스크립트가 답하는 질문: 엑셀로 받은 재무비율 정본을 키가 깨지지 않는 CSV로 어떻게 옮겼나?

  python research/datasets_200/재무비율/재현코드/xlsx_to_csv.py <엑셀 경로>

- 값은 바꾸지 않는다(작업 철칙 5). 열 이름만 영문 키로 붙이고 rcept_no·available_from을 더한다
- rcept_no = 원문링크의 rcpNo(비율을 계산한 정기보고서 접수번호)
- available_from = rcept_no 앞 8자리(보고서 공시일). **이 날부터만 쓸 수 있다**(작업 철칙 1)
"""
import re
import sys
from pathlib import Path

import pandas as pd

OUT = Path(__file__).resolve().parents[1] / "재무비율_200.csv"


def main(xlsx: str) -> None:
    raw = pd.read_excel(xlsx, sheet_name="전체 연도 상세", header=None, dtype=str)
    hdr = raw.index[raw.iloc[:, 0] == "PDF목록번호"][0]
    df = raw.iloc[hdr + 1:].copy()
    df.columns = raw.iloc[hdr].tolist()
    df = df.dropna(subset=["기업코드"])
    df["기업코드"] = df["기업코드"].str.zfill(8)
    df["종목코드"] = df["종목코드"].str.zfill(6)
    df["rcept_no"] = df["원문링크"].str.extract(r"rcpNo=(\d{14})")[0]
    df["available_from"] = pd.to_datetime(df["rcept_no"].str[:8], format="%Y%m%d").dt.strftime("%Y-%m-%d")
    df = df.rename(columns={"기업코드": "corp_code", "종목코드": "stock_code"})
    df.to_csv(OUT, index=False, encoding="utf-8-sig")
    print(f"{OUT.name}: {len(df)}행 · 기업 {df['corp_code'].nunique()} · 연도 {sorted(df['분석연도'].unique())}"
          f" · 접수번호 없음 {int(df['rcept_no'].isna().sum())}")


if __name__ == "__main__":
    main(sys.argv[1])
