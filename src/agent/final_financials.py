"""최종 재무비율 엑셀에서 대상일 전에 공개된 보고서의 수치를 찾는다."""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from zipfile import BadZipFile

import pandas as pd


WORKBOOK = Path(__file__).resolve().parents[2] / "_workspace/200개기업_재무비율_위험점수_최종.xlsx"
RATIOS = ("영업이익률", "매출성장률", "부채/총자산", "유동비율", "영업현금흐름/총자산", "현금성자산/총자산")
IDENTITY = {"기업코드": "corp_code", "종목코드": "stock", "분석연도": "year", "기간": "period", "재무제표기준": "basis"}


@lru_cache(maxsize=1)
def _load() -> pd.DataFrame:
    detail = pd.read_excel(WORKBOOK, sheet_name="전체 연도 상세", header=5,
                           usecols=[*IDENTITY, *RATIOS, "원문링크"],
                           dtype={"기업코드": str, "종목코드": str, "원문링크": "string"})
    detail["receipt"] = detail["원문링크"].str.extract(r"^https://dart\.fss\.or\.kr/dsaf001/main\.do\?rcpNo=(\d{14})$")
    for column in (*RATIOS, "분석연도"):
        detail[column] = pd.to_numeric(detail[column], errors="coerce")
    return detail.dropna(subset=["receipt", "분석연도"]).rename(columns=IDENTITY).drop(columns=["원문링크"])


def snapshot(catalog: pd.DataFrame, stock: str, before: pd.Timestamp) -> dict | None:
    """같은 날은 접수 시각이 없으므로 제외한다. 정정은 엑셀이 인용한 접수일을 사용한다."""
    try:
        finance = _load()
    except (OSError, ValueError, KeyError, BadZipFile):
        return None
    filings = catalog[catalog["stock"].eq(stock) & catalog["date"].lt(before)]
    if filings.empty:
        return None
    report = finance[finance["stock"].eq(stock)].merge(
        filings[["corp_code", "stock", "receipt", "date", "title"]],
        on=["corp_code", "stock", "receipt"], how="inner", validate="many_to_one",
    )
    if report.empty:
        return None
    row = report.sort_values(["year", "date", "receipt"], ascending=False).iloc[0]
    ratios = {name: float(row[name]) for name in RATIOS if pd.notna(row[name]) and math.isfinite(row[name])}
    if not ratios:
        return None
    return {"year": int(row["year"]), "period": str(row["period"]),
            "basis": {"CFS": "연결", "OFS": "별도"}.get(row["basis"], str(row["basis"])),
            "ratios": ratios, "source": {"rcept_no": row["receipt"], "rcept_dt": row["date"].date().isoformat(),
                                         "report_nm": row["title"], "stock_code": stock}}
