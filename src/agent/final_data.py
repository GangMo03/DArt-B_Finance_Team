"""최종본의 공시 목록(HTML)과 선별 CAR(엑셀)를 접수번호로 연결한다."""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from zipfile import BadZipFile

import pandas as pd
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
from fetch_final_data import CLASSIFIED_WORKBOOK, DATA_DIR, FULL_REPORT, WORKBOOK

AS_OF = "2026-10-30"  # 엑셀과 Real_Final의 공통 접수 상한
WINDOWS = ("[-1,+1]", "[0,+1]", "[-5,+5]", "[0,+5]", "[0,+20]")
DEFAULT_WINDOW = "[0,+1]"
CATALOG_COLUMNS = ("receipt", "date", "corp_code", "stock", "name", "sector", "title")
CAR_COLUMNS = ("receipt", "date", "stock", "name", "group", "family", "label", "filer", "title",
               *(f"{mode}_{key}" for mode in ("same", "next")
                 for key in ("day", *WINDOWS, "nobs", "status")))
CAR_HEADER = ("접수번호", "접수일", "종목코드", "기업명", "그룹코드", "상위그룹", "그룹명", "공시주체", "공시제목",
              "당일 사건일", *(f"당일 {w}" for w in WINDOWS), "당일 추정 관측치", "당일 기준 CAR 상태",
              "다음일 사건일", *(f"다음일 {w}" for w in WINDOWS), "다음일 추정 관측치", "다음일 기준 CAR 상태")
CLASSIFIED_HEADER = (*CAR_HEADER[:4], "유형 코드", "DART 대분류", "최종 공시 유형", *CAR_HEADER[7:])
CLASSIFIED_COLUMNS = (*CAR_COLUMNS[:4], "parser_family", "dart_category", "parser_family_name", *CAR_COLUMNS[7:])
CAR_KEY = ["receipt", "date", "stock"]
MASTER = re.compile(r'<script id="car-eda-data" type="application/json">\s*\{\s*"master"\s*:\s*')


class FinalDataError(ValueError):
    """파일이 없거나 최종본의 두 자료를 안전하게 연결할 수 없다."""


@dataclass(frozen=True)
class Dataset:
    catalog: pd.DataFrame
    car: pd.DataFrame
    companies: pd.DataFrame
    root: Path = DATA_DIR


def _catalog(path: Path) -> pd.DataFrame:
    # 보고서를 실행하지 않고 지정된 JSON의 공시 목록만 읽는다.
    source = path.read_text(encoding="utf-8-sig")
    marker = MASTER.search(source)
    if not marker:
        raise FinalDataError("FULL_FINAL 보고서에 공시 목록이 없습니다.")
    rows, _ = json.JSONDecoder().raw_decode(source, marker.end())
    if not isinstance(rows, list) or not rows or any(not isinstance(r, list) or len(r) != 11 for r in rows):
        raise FinalDataError("FULL_FINAL 보고서의 공시 목록 형식이 달라졌습니다.")
    frame = pd.DataFrame((r[:7] for r in rows), columns=CATALOG_COLUMNS)
    frame["date"] = pd.to_datetime(frame["date"], format="%Y%m%d")
    return frame[frame["date"].le(AS_OF)].copy()


def _workbook(path: Path, *, classified: bool = False) -> pd.DataFrame:
    book = load_workbook(path, read_only=True, data_only=True)
    header, columns = (CLASSIFIED_HEADER, CLASSIFIED_COLUMNS) if classified else (CAR_HEADER, CAR_COLUMNS)
    try:
        rows = book["④ CAR 공시별"].iter_rows(min_row=6, max_col=len(header), values_only=True)
        if next(rows, None) != header:
            raise FinalDataError("최종 엑셀의 공시별 CAR 열 구성이 달라졌습니다.")
        frame = pd.DataFrame((r for r in rows if any(v is not None for v in r)), columns=columns)
    finally:
        book.close()
    frame["date"] = pd.to_datetime(frame["date"])
    for mode in ("same", "next"):
        frame[f"{mode}_day"] = pd.to_datetime(frame[f"{mode}_day"])
        for window in WINDOWS:
            frame[f"{mode}_{window}"] = pd.to_numeric(frame[f"{mode}_{window}"], errors="raise")
    # 엑셀 원본 오류 보정(원본 파일은 건드리지 않는다 — 철칙 5): 연말 휴장 전후 접수 28건에서 '다음 거래일 기준'
    # 사건일이 당일 기준과 같은 날로 들어가 있다(2026-11-23 점검, docs/analysis/최종자료-점검-20261123.md).
    # 다음 거래일 기준이 아니므로 그 값들을 쓰지 않고 상태에 이유를 남긴다. 당일 기준 값은 정상이다.
    wrong = frame["next_day"].notna() & frame["same_day"].notna() & frame["next_day"].le(frame["same_day"])
    if wrong.any():
        frame.loc[wrong, [f"next_{w}" for w in WINDOWS]] = float("nan")
        frame.loc[wrong, "next_status"] = "원본 오류: 다음 거래일 사건일이 당일과 같음"
    return frame[frame["date"].le(AS_OF)].copy()


@lru_cache(maxsize=1)
def _load(catalog_path: Path, car_path: Path, grouping_path: Path, version: tuple) -> Dataset:
    catalog = _catalog(catalog_path)
    car = _workbook(car_path, classified=True)
    # 기존 질문의 세부 집계에는 R코드가 필요하다. CAR와 선별 범위는 33개 유형판에서 읽는다.
    grouping = _workbook(grouping_path)[CAR_KEY + ["group", "family", "label"]]
    car = car.merge(grouping, how="left", on=CAR_KEY, validate="one_to_one")
    if car["group"].isna().any():
        raise FinalDataError("33개 유형 공시를 기존 질문의 집계 유형과 연결할 수 없습니다.")
    for frame in (catalog, car):
        if (frame.empty or not frame["receipt"].str.fullmatch(r"\d{14}").fillna(False).all()
                or not frame["stock"].str.fullmatch(r"\d{6}").fillna(False).all()
                or frame["receipt"].duplicated().any()):
            raise FinalDataError("최종 자료의 접수번호 또는 종목코드를 확인해 주세요.")
    joined = car.merge(catalog[CAR_KEY + ["sector"]], how="inner", on=CAR_KEY, validate="one_to_one")
    if len(joined) != len(car):
        raise FinalDataError("최종 엑셀과 전체 목록의 공시 키 또는 접수일이 일치하지 않습니다.")
    companies = catalog[["stock", "name"]].drop_duplicates()
    return Dataset(catalog, joined, companies, car_path.parent)


def load(root: Path = DATA_DIR) -> Dataset:
    full, workbook, grouping = root / FULL_REPORT, root / CLASSIFIED_WORKBOOK, root / WORKBOOK
    try:
        infos = (full.stat(), workbook.stat(), grouping.stat())
        version = tuple((info.st_size, info.st_mtime_ns) for info in infos)
        return _load(full, workbook, grouping, version)
    except FileNotFoundError as exc:
        raise FinalDataError("최종 공시 자료가 아직 내려받아지지 않았어요.") from exc
    except FinalDataError:
        raise
    except (OSError, UnicodeError, ValueError, BadZipFile, InvalidFileException, KeyError, AttributeError) as exc:
        raise FinalDataError("최종 공시 자료를 읽을 수 없어요. 내려받은 파일을 확인해 주세요.") from exc
