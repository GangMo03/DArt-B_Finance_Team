"""Data contracts and aggregation logic, independent of Streamlit.

One filing per row. Preserve raw JSON; never explode nested arrays implicitly.
CAR is an optional imported result, not calculated by this dashboard.
"""
from __future__ import annotations

import io
import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DIMENSIONS = {"회사": "corp_name", "섹터": "sector", "공시 유형": "event_type", "날짜": "period"}
FREQUENCIES = {"일": "D", "주": "W-SUN", "월": "M", "분기": "Q"}
FIELDS = {
    "rcept_no": ("공시 고유번호 · 필수", ["rcept_no", "filing_id", "공시번호", "접수번호"]),
    "corp_code": ("기업 고유코드 · 필수", ["corp_code", "company_id", "기업코드", "고유번호"]),
    "corp_name": ("회사명 · 필수", ["corp_name", "company_name", "회사명", "기업명"]),
    "rcept_date": ("공시 일자/일시 · 필수", ["rcept_date", "disclosed_at", "date", "공시일자", "접수일자"]),
    "event_type": ("공시 유형 · 미연결 시 미분류", ["event_type", "category", "공시유형", "사건유형"]),
    "report_name": ("공시 제목 · 선택", ["report_nm", "report_name", "title", "공시제목"]),
    "sector": ("섹터 · 미연결 시 미분류", ["sector", "industry", "섹터", "업종"]),
    "stock_code": ("종목코드 · 선택", ["stock_code", "ticker", "종목코드"]),
}


def read_records(data: bytes, filename: str) -> pd.DataFrame:
    """CSV, JSON records, common list wrappers, or JSONL. Nested fields use dots."""
    if filename.lower().endswith(".csv"):
        for encoding in ("utf-8-sig", "cp949"):
            try:
                table = pd.read_csv(io.BytesIO(data), dtype=str, encoding=encoding, keep_default_na=False)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValueError("CSV 인코딩을 확인해 주세요. UTF-8 또는 CP949를 지원합니다.")
        records = table.to_dict("records")
    else:
        content = data.decode("utf-8-sig")
        if filename.lower().endswith((".jsonl", ".ndjson")):
            records = [json.loads(line) for line in content.splitlines() if line.strip()]
        else:
            parsed = json.loads(content)
            if isinstance(parsed, list):
                records = parsed
            elif isinstance(parsed, dict):
                # Unknown wrappers are not guessed. Adapt here after parser handoff.
                containers = [parsed[k] for k in ("data", "results", "list", "filings")
                              if isinstance(parsed.get(k), list)]
                if len(containers) > 1:
                    raise ValueError("목록 후보가 여러 개입니다. 공시 레코드 배열만 추출해 업로드해 주세요.")
                records = containers[0] if containers else [parsed]
            else:
                raise ValueError("JSON은 객체 또는 객체 배열이어야 합니다.")
        if not all(isinstance(row, dict) for row in records):
            raise ValueError("각 레코드는 JSON 객체여야 합니다. 배열 구조를 확인해 주세요.")
    frame = pd.json_normalize(records, sep=".")
    if not records:
        raise ValueError("파일에 공시 레코드가 없습니다.")
    if any(str(c).startswith("__") for c in frame.columns):
        raise ValueError("__로 시작하는 컬럼은 내부용 예약 이름입니다.")
    frame["__raw_json"] = [json.dumps(row, ensure_ascii=False, default=str) for row in records]
    frame["__source_file"] = filename
    return frame


def guess_mapping(columns) -> dict[str, str | None]:
    return {key: next((c for c in aliases if c in columns), None)
            for key, (_, aliases) in FIELDS.items()}


def _text(series: pd.Series) -> pd.Series:
    return series.fillna("").astype(str).str.strip()


def _date(value):
    text = str(value).strip()
    try:
        if len(text) == 8 and text.isdigit():
            timestamp = pd.to_datetime(text, format="%Y%m%d", errors="raise")
        else:
            timestamp = pd.Timestamp(text)
        if pd.isna(timestamp):
            return pd.NaT
        if timestamp.tzinfo is not None:
            timestamp = timestamp.tz_convert("Asia/Seoul").tz_localize(None)
        # Date is calendar date in Korea. No assumption about event trading day.
        return timestamp.normalize()
    except (ValueError, TypeError, OverflowError):
        return pd.NaT


def normalize(raw: pd.DataFrame, mapping: dict) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    raw = raw.reset_index(drop=True)
    missing = [key for key in ("rcept_no", "corp_code", "corp_name", "rcept_date") if not mapping.get(key)]
    if missing:
        raise ValueError("필수 컬럼을 연결해 주세요: " + ", ".join(missing))
    mapped = [value for value in mapping.values() if value]
    if len(mapped) != len(set(mapped)):
        raise ValueError("하나의 원본 컬럼을 여러 항목에 중복 연결할 수 없습니다.")
    frame = pd.DataFrame(index=raw.index)
    for key in FIELDS:
        frame[key] = _text(raw[mapping[key]]) if mapping.get(key) else ""
    frame["raw_json"] = raw["__raw_json"]
    frame["source_file"] = raw["__source_file"]
    reasons = pd.Series("", index=raw.index)
    for key in ("rcept_no", "corp_code", "corp_name"):
        reasons.loc[frame[key].eq("")] += key + " 누락; "
    frame["rcept_date"] = pd.to_datetime(frame["rcept_date"].map(_date))
    reasons.loc[frame.rcept_date.isna()] += "날짜 해석 실패; "
    frame["sector"] = frame.sector.replace("", "미분류")
    frame["event_type"] = frame.event_type.replace("", "미분류")
    frame["report_name"] = frame.report_name.replace("", "제목 없음")
    # Normalize only unambiguous KRX six-digit numeric stock codes.
    frame["stock_code"] = frame.stock_code.map(lambda x: x.zfill(6) if x.isdigit() and len(x) <= 6 else x)
    bad = reasons.ne("")
    rejected = raw.loc[bad].copy()
    rejected["거절 사유"] = reasons[bad]
    clean = frame.loc[~bad].copy()
    # Same receipt id + different content must be reviewed, not silently overwritten.
    signatures = clean.drop(columns=["source_file"]).astype(str).apply(tuple, axis=1)
    conflicts = signatures.groupby(clean.rcept_no).nunique()
    conflict_ids = conflicts[conflicts > 1].index
    conflict_mask = clean.rcept_no.isin(conflict_ids)
    if conflict_mask.any():
        extra = raw.loc[clean.index[conflict_mask]].copy()
        extra["거절 사유"] = "동일 공시번호의 내용 충돌 · 모두 제외"
        rejected = pd.concat([rejected, extra])
    clean = clean.loc[~conflict_mask]
    duplicate_count = int(clean.duplicated("rcept_no").sum())
    clean = clean.drop_duplicates("rcept_no").sort_values(["rcept_date", "rcept_no"]).reset_index(drop=True)
    # Company master must not arbitrarily pick an industry/name from conflicting rows.
    master_conflicts = []
    for code, rows in clean.groupby("corp_code"):
        for column in ("corp_name", "sector", "stock_code"):
            values = rows[column]
            values = values[~values.isin(["", "미분류"])]
            if values.nunique() > 1:
                master_conflicts.append(f"{code}: {column}")
    report = {"input_rows": len(raw), "valid_rows": len(clean), "rejected_rows": len(rejected),
              "exact_duplicates": duplicate_count, "conflicting_ids": len(conflict_ids),
              "master_conflicts": master_conflicts}
    return clean, rejected, report


def with_period(frame: pd.DataFrame, grain="월") -> pd.DataFrame:
    output = frame.copy()
    output["period"] = output.rcept_date.dt.to_period(FREQUENCIES[grain]).dt.start_time
    return output


def aggregate(frame: pd.DataFrame, dimensions: list[str], grain="월") -> pd.DataFrame:
    """corp_code remains in the grouping key even when company names collide."""
    frame = with_period(frame, grain)
    keys = []
    for dimension in dimensions:
        if dimension == "회사":
            keys.extend(["corp_code", "corp_name"])
        else:
            keys.append(DIMENSIONS[dimension])
    if not keys:
        raise ValueError("집계 기준을 하나 이상 선택해 주세요.")
    output = frame.groupby(keys, dropna=False).rcept_no.nunique().rename("공시 건수").reset_index()
    output["비중(%)"] = output["공시 건수"] / max(1, output["공시 건수"].sum()) * 100
    return output.sort_values("공시 건수", ascending=False)


def timeline(frame: pd.DataFrame, split: str, grain: str, start, end) -> pd.DataFrame:
    frame = with_period(frame, grain)
    if split == "전체":
        frame["series"] = "전체"
    elif split == "회사":
        frame["series"] = frame.corp_name + " [" + frame.corp_code + "]"
    else:
        frame["series"] = frame[DIMENSIONS[split]]
    counts = frame.groupby(["period", "series"]).rcept_no.nunique()
    periods = pd.period_range(pd.Timestamp(start), pd.Timestamp(end), freq=FREQUENCIES[grain]).start_time
    grid = pd.MultiIndex.from_product([periods, sorted(frame.series.unique())], names=["period", "series"])
    result = counts.reindex(grid, fill_value=0).rename("공시 건수").reset_index()
    result["전기 대비 증감(건)"] = result.groupby("series")["공시 건수"].diff()
    previous = result.groupby("series")["공시 건수"].shift()
    result["전기 대비 증감률(%)"] = (result["공시 건수"] / previous.replace(0, np.nan) - 1) * 100
    return result


def validate_car(raw: pd.DataFrame, percent_units=False) -> pd.DataFrame:
    """A run identifies one model/configuration; select it before a 1:1 join."""
    required = ["rcept_no", "analysis_id", "window_start", "window_end", "car"]
    if not set(required).issubset(raw.columns):
        raise ValueError("CAR 필수 컬럼: " + ", ".join(required))
    car = raw[required + [c for c in ["event_date", "model", "estimation_start", "estimation_end"] if c in raw]].copy()
    for column in ("rcept_no", "analysis_id"):
        car[column] = _text(car[column])
        if car[column].eq("").any():
            raise ValueError(f"CAR {column}에 빈 값이 있습니다.")
    for column in ("window_start", "window_end", "car"):
        car[column] = pd.to_numeric(car[column], errors="coerce")
        if car[column].isna().any() or not np.isfinite(car[column]).all():
            raise ValueError(f"CAR {column}에 유효하지 않은 숫자가 있습니다.")
    for column in ("window_start", "window_end"):
        if (car[column] % 1 != 0).any():
            raise ValueError("이벤트 구간은 정수 거래일이어야 합니다.")
        car[column] = car[column].astype(int)
    if (car.window_start > car.window_end).any():
        raise ValueError("CAR 시작 구간이 끝 구간보다 큽니다.")
    if car.duplicated(["rcept_no", "analysis_id", "window_start", "window_end"]).any():
        raise ValueError("CAR 키가 중복됩니다. 공시번호 × analysis_id × 분석 구간을 유일하게 해 주세요.")
    if percent_units:
        car["car"] /= 100
    return car


def join_car(filings: pd.DataFrame, car: pd.DataFrame, analysis_id: str, start: int, end: int):
    selected = car[(car.analysis_id == analysis_id) & (car.window_start == start) & (car.window_end == end)]
    return filings.merge(selected, on="rcept_no", how="left", validate="one_to_one", indicator=True)


def make_database(frame: pd.DataFrame, report: dict) -> bytes:
    if report["master_conflicts"]:
        raise ValueError("기업 마스터 정보 충돌을 먼저 정리해 주세요: " + ", ".join(report["master_conflicts"][:5]))
    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
        sectors = sorted(frame.sector.unique())
        conn.executemany("INSERT INTO sectors(name) VALUES (?)", [(x,) for x in sectors])
        sector_ids = dict(conn.execute("SELECT name, sector_id FROM sectors").fetchall())
        conn.executemany("INSERT INTO event_types(name) VALUES (?)", [(x,) for x in sorted(frame.event_type.unique())])
        for code, rows in frame.groupby("corp_code"):
            def known(column, fallback):
                values = rows.loc[~rows[column].isin(["", "미분류"]), column]
                return values.iloc[0] if len(values) else fallback
            conn.execute("INSERT INTO companies VALUES (?, ?, ?, ?)",
                         (code, known("corp_name", "미분류"), known("stock_code", ""), sector_ids[known("sector", "미분류")]))
        for row in frame.itertuples():
            conn.execute("""INSERT INTO filings
                (rcept_no, corp_code, rcept_date, event_type, report_name, raw_json, source_file)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (row.rcept_no, row.corp_code, row.rcept_date.strftime("%Y-%m-%d"), row.event_type,
                 row.report_name, row.raw_json, row.source_file))
        conn.commit()
        return conn.serialize()
    finally:
        conn.close()


def demo_data() -> pd.DataFrame:
    rng = np.random.default_rng(42)
    firms = [("DEMO001", "가상 반도체 A", "반도체"), ("DEMO002", "가상 반도체 B", "반도체"),
             ("DEMO003", "가상 바이오 A", "바이오"), ("DEMO004", "가상 자동차 A", "자동차"),
             ("DEMO005", "가상 금융 A", "금융"), ("DEMO006", "가상 소재 A", "소재")]
    types = ["실적", "공급계약", "자기주식", "배당", "증자감자", "최대주주변동"]
    rows = []
    for day in pd.date_range("2025-01-01", "2025-12-31", freq="B"):
        for code, name, sector in firms:
            n = rng.poisson(.21 + (.45 if day.month in (3, 5, 8, 11) else 0))
            for _ in range(n):
                kind = str(rng.choice(types, p=[.35, .24, .15, .12, .08, .06]))
                rows.append(dict(rcept_no=f"DEMO-{len(rows)+1:06d}", corp_code=code, corp_name=name,
                                 rcept_date=day.strftime("%Y%m%d"), event_type=kind, sector=sector,
                                 report_name=f"[가상 예시] {name} {kind}", stock_code=""))
    return read_records(json.dumps(rows, ensure_ascii=False).encode(), "demo_filings.json")
