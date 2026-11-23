"""최종 재무비율 엑셀에서 대상일 전에 공개된 보고서의 수치를 찾는다."""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from zipfile import BadZipFile

import pandas as pd

from final_data import DATA_DIR


WORKBOOK = Path(__file__).resolve().parents[2] / "_workspace/200개기업_재무비율_위험점수_최종.xlsx"
HISTORY_FILE = "financial_history_2022.csv"
RATIOS = ("영업이익률", "매출성장률", "부채/총자산", "유동비율", "영업현금흐름/총자산", "현금성자산/총자산")
IDENTITY = {"기업코드": "corp_code", "종목코드": "stock", "분석연도": "year", "기간": "period", "재무제표기준": "basis"}
KEYS = ["corp_code", "stock"]


@lru_cache(maxsize=1)
def _load() -> pd.DataFrame:
    detail = pd.read_excel(WORKBOOK, sheet_name="전체 연도 상세", header=5,
                           usecols=[*IDENTITY, *RATIOS, "원문링크"],
                           dtype={"기업코드": str, "종목코드": str, "원문링크": "string"})
    detail["receipt"] = detail["원문링크"].str.extract(r"^https://dart\.fss\.or\.kr/dsaf001/main\.do\?rcpNo=(\d{14})$")
    for column in (*RATIOS, "분석연도"):
        detail[column] = pd.to_numeric(detail[column], errors="coerce")
    return detail.dropna(subset=["receipt", "분석연도"]).rename(columns=IDENTITY).drop(columns=["원문링크"])


@lru_cache(maxsize=3)
def _read_history(path: Path, version: tuple) -> pd.DataFrame:
    columns = [*KEYS, "receipt", "published", "period_end", "form", "title", "basis",
               "total_assets", "total_liabilities"]
    history = pd.read_csv(path, usecols=columns, dtype={key: str for key in (*KEYS, "receipt")})
    history["date"] = pd.to_datetime(history.pop("published"), format="%Y-%m-%d", errors="coerce")
    history["period_end"] = pd.to_datetime(history["period_end"], format="%Y-%m-%d", errors="coerce")
    for key in ("total_assets", "total_liabilities"):
        history[key] = pd.to_numeric(history[key], errors="coerce")
    reported_period = history["title"].str.extract(r"\((20\d\d\.\d\d)\)$", expand=False)
    keep = (history["basis"].isin(["CFS", "OFS"]) & history["date"].gt(history["period_end"])
            & history["period_end"].dt.year.isin([2021, 2022]) & history["form"].isin(["사업", "반기", "분기"])
            & history["period_end"].dt.strftime("%Y.%m").eq(reported_period)
            & history["total_assets"].gt(0) & history["total_assets"].lt(float("inf"))
            & history["total_liabilities"].ge(0) & history["total_liabilities"].lt(float("inf")))
    history = history[keep & ~history["receipt"].duplicated(keep=False)].copy()
    history["debt_assets_pct"] = 100 * history["total_liabilities"] / history["total_assets"]
    return history


def load_history(catalog: pd.DataFrame, path: Path = DATA_DIR / HISTORY_FILE) -> pd.DataFrame:
    try:
        info = path.stat()
        history = _read_history(path, (info.st_mtime_ns, info.st_size))
    except (OSError, ValueError, KeyError):
        return pd.DataFrame()
    match = [*KEYS, "receipt", "date", "title"]
    return history.merge(catalog[match], on=match, how="inner", validate="one_to_one")


def history_asof(events: pd.DataFrame, history: pd.DataFrame) -> pd.DataFrame:
    """보고서 공개일이 사건보다 앞선 경우만 연결하며, 늦게 나온 예전 기간 정정으로 기간을 되돌리지 않는다."""
    if history.empty:
        return history
    by_event = [*KEYS, "event_date"]
    rows = events[by_event].drop_duplicates().merge(history, on=KEYS, how="inner")
    rows = rows[rows["date"].lt(rows["event_date"])]
    if rows.empty:
        return rows
    # 접수 시각이 없는 동일 공개일에 수치가 충돌하면 그 행들로 비율을 확정하지 않는다.
    day = [*by_event, "period_end", "date"]
    conflicts = rows.groupby(day)[["basis", "debt_assets_pct"]].transform("nunique").gt(1).any(axis=1)
    chosen = rows.sort_values(["period_end", "date", "receipt"], ascending=[False, False, True])
    chosen = chosen.drop_duplicates(by_event)
    return chosen[~conflicts.reindex(chosen.index)]


def _history_snapshot(catalog: pd.DataFrame, stock: str, before: pd.Timestamp, path: Path) -> dict | None:
    history = load_history(catalog[catalog["stock"].eq(stock)], path)
    if history.empty:
        return None
    candidates = history[KEYS].drop_duplicates().assign(event_date=before)
    rows = history_asof(candidates, history)
    if len(rows) != 1:
        return None
    row = rows.iloc[0]
    period = row["period_end"]
    return {"year": int(period.year), "period": f"{period.month}월 말 {row['form']}보고서",
            "basis": "연결" if row["basis"] == "CFS" else "별도",
            "ratios": {"부채/총자산": float(row["debt_assets_pct"])},
            "source": {"rcept_no": row["receipt"], "rcept_dt": row["date"].date().isoformat(),
                       "report_nm": row["title"], "stock_code": stock}}


def snapshot(catalog: pd.DataFrame, stock: str, before: pd.Timestamp, *,
             history_path: Path = DATA_DIR / HISTORY_FILE) -> dict | None:
    """같은 날은 접수 시각이 없으므로 제외한다. 정정은 엑셀이 인용한 접수일을 사용한다."""
    try:
        finance = _load()
    except (OSError, ValueError, KeyError, BadZipFile):
        return _history_snapshot(catalog, stock, before, history_path)
    filings = catalog[catalog["stock"].eq(stock) & catalog["date"].lt(before)]
    if filings.empty:
        return None
    report = finance[finance["stock"].eq(stock)].merge(
        filings[["corp_code", "stock", "receipt", "date", "title"]],
        on=["corp_code", "stock", "receipt"], how="inner", validate="many_to_one",
    )
    if report.empty:
        return _history_snapshot(catalog, stock, before, history_path)
    row = report.sort_values(["year", "date", "receipt"], ascending=False).iloc[0]
    ratios = {name: float(row[name]) for name in RATIOS if pd.notna(row[name]) and math.isfinite(row[name])}
    if not ratios:
        return None
    return {"year": int(row["year"]), "period": str(row["period"]),
            "basis": {"CFS": "연결", "OFS": "별도"}.get(row["basis"], str(row["basis"])),
            "ratios": ratios, "source": {"rcept_no": row["receipt"], "rcept_dt": row["date"].date().isoformat(),
                                         "report_nm": row["title"], "stock_code": stock}}
