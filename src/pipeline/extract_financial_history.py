"""2023년 공시 분석에 쓸 이전 재무상태표의 당기 잔액을 접수번호별로 추출한다."""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import pandas as pd
from lxml.etree import LxmlError

import drive_zips
from dart_parse import (detect_unit, first_period_value, is_correction_table, match_account, norm_label, parse_tree,
                        table_grid, tag_of, text_of)
from fetch_final_data import DATA_DIR

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "agent"))
from final_data import load
from final_financials import HISTORY_FILE, history_asof, load_history

DART = "https://dart.fss.or.kr"
ARCHIVE = "1lyHep4eJlC8_kzToCnNYAp4cQxEo3lwJ"  # 학술제/dart_dataset (정기·절차 원문 포함)
MANIFEST = re.compile(r"^(?:\[기재정정\]\s*)?(사업|분기|반기)보고서\s*\((202[12])\.(0[1-9]|1[0-2])\)$")
SECTION = re.compile(r"^(?:\d+(?:-\d+)*[.)]\s*)?(연결\s*재무제표|(?:별도\s*)?재무제표)$")
DATE = re.compile(r"(?<!\d)(20\d\d)\s*(?:[./-]|년)\s*(\d{1,2})\s*(?:[./-]|월)\s*\d{1,2}")
PERIOD = re.compile(r"제\s*\d+(?:\s*\([당전]\))?\s*기|당\s*(?:분|반)?\s*기|당해|20\d\d\s*[./년-]")
ACCOUNTS = {"자산총계", "부채총계", "자본총계"}
RESEARCH = HERE.parents[1] / "research" / "datasets_200"


def targets(catalog: pd.DataFrame) -> pd.DataFrame:
    periods = catalog["title"].str.extract(MANIFEST)
    frame = catalog.loc[periods[0].notna()].copy()
    frame[["form", "year", "month"]] = periods.dropna()
    frame["period_end"] = pd.to_datetime(frame["year"] + "-" + frame["month"]) + pd.offsets.MonthEnd(0)
    return frame[frame["date"].gt(frame["period_end"]) & frame["date"].lt("2024-01-01")]


def archive_index(frame: pd.DataFrame, workers: int) -> dict[str, str]:
    folders = []
    for year, folder, is_folder in drive_zips.ls(ARCHIVE):
        if not is_folder or year not in {"2022", "2023"}:
            continue
        firms = set(frame.loc[frame["date"].dt.year.eq(int(year)), "corp_code"])
        children = drive_zips.ls(folder)
        nested = next((child for title, child, is_dir in children if is_dir and title == year), None)
        if nested:
            children = drive_zips.ls(nested)
        folders.extend(child for title, child, is_dir in children
                       if is_dir and (corp := drive_zips.CORP.search(title)) and corp[1] in firms)
    print(f"팀 원문 드라이브 회사·연도 폴더 {len(folders):,}개 확인", flush=True)
    wanted = set(frame["receipt"])

    def list_reports(folder: str) -> dict:
        try:
            return {match[1]: file for name, file, is_dir in drive_zips.ls(folder)
                    if not is_dir and (match := drive_zips.RCEPT.search(name)) and match[1] in wanted}
        except OSError:
            return {}

    index = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for found in pool.map(list_reports, folders):
            index.update(found)
    return index


def _balances(cells: list[list[str]], header_rows: int) -> tuple[float, float, float] | None:
    headers = list(zip(*cells[:max(1, header_rows)]))
    periods = [i for i, column in enumerate(headers) if any(PERIOD.search(value) for value in column)]
    values = {}
    direct_assets = False
    for row in cells[max(1, header_rows):]:
        for i, label in enumerate(row[:2]):
            account = match_account(label)
            if account not in ACCOUNTS:
                continue
            current = next((index for index in periods if index > i), None)
            if current is not None:
                end = current + 1
                while end < len(headers) and headers[end] == headers[current]:
                    end += 1
                # 병합된 당기 머리글 아래의 빈 칸은 건너뛰고, 전기 머리글 경계에서 멈춘다.
                amount = first_period_value(row[current:end])
            else:
                tail = [v for j, v in enumerate(row[i + 1:], i + 1)
                        if j >= len(headers) or not any("주석" in text for text in headers[j])]
                amount = first_period_value(tail[:1])
            if amount is None:
                return None
            explicit_assets = account == "자산총계" and "자산" in norm_label(label)
            if account in values and values[account] != amount:
                # 자산 행과 부채·자본 합계 행의 원문 반올림 차이면 자산 행을 보존한다.
                if account != "자산총계" or direct_assets == explicit_assets or abs(values[account] - amount) > 2:
                    return None
                if direct_assets:
                    break
            values[account] = amount
            direct_assets |= explicit_assets
            break
    if values.keys() != ACCOUNTS:
        return None
    assets, liabilities, equity = (values[name] for name in ("자산총계", "부채총계", "자본총계"))
    if assets > 0 and liabilities >= 0 and abs(assets - liabilities - equity) <= 2:
        return assets, liabilities, equity
    return None


def _in_statement(node, root) -> bool:
    scope = tag_of(root)
    for ancestor in node.iterancestors():
        if ancestor is root:
            return True
        tag = tag_of(ancestor)
        # 복구 파서가 이 섹션을 싸고 있는 외부 표는 무시하고, 섹션 내부 경계만 본다.
        if tag == "TABLE" or (scope.startswith("SECTION-") and tag.startswith("SECTION-") and tag <= scope):
            return False
    return False


def parse_balance(root, period_end: pd.Timestamp) -> dict | None:
    context = ""
    results = set()
    functional_currency = set()
    for node in root.iter():
        tag = tag_of(node)
        if tag not in {"TABLE", "P", "TITLE"} or not _in_statement(node, root):
            continue
        if tag != "TABLE":
            context = (context + "\n" + text_of(node))[-1600:]
            continue
        cells, header = table_grid(node)
        if not cells:
            continue
        if header > 6 and any(PERIOD.search(value) for value in cells[0]):
            header = 1
        heading = " ".join(" ".join(row) for row in cells[:max(header, 1)])
        found = _balances(cells, header)
        if found and not is_correction_table({"cells": cells, "header_rows": header, "caption": context}):
            unit, multiplier = detect_unit(heading, context)
            # 당기 열 또는 바로 앞 표 제목의 첫 날짜가 보고기간과 맞는지 확인한다.
            date = DATE.search(heading) or DATE.search(context.split("재무상태표")[-1])
            if multiplier and date and (int(date[1]), int(date[2])) == (period_end.year, period_end.month):
                values = (*[round(v * multiplier) for v in found], unit)
                results.add(values)
                if re.search(r"USD\s*기준\s*재무정보", context) and ("USD" in unit or "달러" in unit):
                    functional_currency.add(values)
        if found or len(cells) > 10:
            context = ""
        else:
            context = (context + "\n" + " ".join(" ".join(r) for r in cells))[-1600:]
    # USD 재무제표를 원화로 환산한 참고표까지 함께 싣는 경우 명시된 USD 기준을 사용한다.
    if len(results) > 1 and len(functional_currency) == 1:
        results = functional_currency
    if len(results) != 1:
        return None
    assets, liabilities, equity, unit = results.pop()
    return {"total_assets": assets, "total_liabilities": liabilities, "total_equity": equity,
            "source_unit": unit, "debt_assets_pct": 100 * liabilities / assets}


def extract(row, cache: Path, local: dict[str, Path] | None, index: dict[str, str]) -> dict:
    receipt = row.receipt
    base = {"receipt": receipt, "corp_code": row.corp_code, "stock": row.stock,
            "published": row.date.date().isoformat(), "period_end": row.period_end.date().isoformat(),
            "form": row.form, "title": row.title}
    try:
        path = local.get(receipt) if local is not None else cache / f"{receipt}.zip"
        if path is None:
            return {**base, "status": "original_missing"}
        if not path.is_file():
            if receipt not in index:
                return {**base, "status": "original_missing"}
            path = drive_zips.download(receipt, index[receipt], cache)
        with ZipFile(path) as archive:
            member = next((name for name in archive.namelist() if Path(name).stem == receipt
                           and Path(name).suffix.lower() in {".xml", ".html", ".htm"}), None)
            if member is None:
                return {**base, "status": "document_missing"}
            raw = archive.read(member)
        root, _ = parse_tree(raw, member)
        nodes = {}
        for node in root.iter():
            if tag_of(node) != "TITLE" or not tag_of(node.getparent()).startswith("SECTION-"):
                continue
            if label := SECTION.fullmatch(text_of(node)):
                basis = "CFS" if label[1].startswith("연결") else "OFS"
                nodes.setdefault(basis, []).append(node.getparent())
        basis = "CFS" if "CFS" in nodes else "OFS"
        if basis not in nodes:
            return {**base, "status": "section_missing"}
        # '해당 사항 없음'만 있는 연결 섹션은 별도 원문을 확인한다.
        if (basis == "CFS" and "OFS" in nodes and all(not any(tag_of(el) == "TABLE" for el in node.iter())
                                                     for node in nodes["CFS"])):
            basis = "OFS"
        if len(nodes[basis]) != 1:
            return {**base, "status": "section_ambiguous"}
        values = parse_balance(nodes[basis][0], row.period_end)
        if values is None:
            return {**base, "status": "balance_unverified"}
        return {**base, **values, "basis": basis, "status": "ok", "member": member,
                "source_url": f"{DART}/dsaf001/main.do?rcpNo={receipt}",
                "sha256": hashlib.sha256(raw).hexdigest()}
    except (OSError, ValueError, LxmlError, BadZipFile) as exc:
        return {**base, "status": f"error:{type(exc).__name__}"}


def fetch(frame: pd.DataFrame, cache: Path, workers: int, local: dict | None, index: dict) -> pd.DataFrame:
    rows = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for item in pool.map(lambda row: extract(row, cache, local, index), frame.itertuples(index=False)):
            rows.append(item)
            if len(rows) % 50 == 0:
                print(f"{len(rows):,}/{len(frame):,}건 확인", flush=True)
    return pd.DataFrame(rows)


def check_coverage(catalog: pd.DataFrame, directory: Path) -> None:
    panel = RESEARCH / "가설검정_4가설/결과/사건_4가설.csv"
    events = pd.read_csv(panel, usecols=["stock_code", "event_date", "cell"],
                         dtype={"stock_code": str}, parse_dates=["event_date"]).rename(columns={"stock_code": "stock"})
    mapping = pd.read_csv(RESEARCH / "기업_주가패널/market_of_200.csv", usecols=["stock_code", "corp_code"],
                          dtype=str).rename(columns={"stock_code": "stock"})
    events = events[events["event_date"].dt.year.eq(2023)].merge(mapping, on="stock", how="left", validate="many_to_one")
    history = load_history(catalog, directory / HISTORY_FILE)
    matched = history_asof(events, history)
    columns = ["receipt", "date", "period_end", "basis", "debt_assets_pct"]
    keys = ["stock", "corp_code", "event_date"]
    joined = events.merge(matched.reindex(columns=keys + columns), on=keys, how="left", validate="many_to_one")
    joined = joined.rename(columns={"receipt": "financial_receipt", "date": "financial_publication_date"})
    joined.to_csv(directory / "financial_history_2023_coverage.csv", index=False, encoding="utf-8-sig")
    n = joined["debt_assets_pct"].count()
    print(f"2023년 4가설 유효 사건 중 부채/총자산 연결 {n:,}/{len(joined):,}건", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DATA_DIR)
    parser.add_argument("--workers", type=int, choices=range(1, 7), default=4)
    parser.add_argument("--stock", nargs="+", help="종목코드를 고르면 일부만 확인하며 정본 CSV를 저장하지 않습니다.")
    parser.add_argument("--zip-dir", type=Path, help="로컬 원문 ZIP 폴더. 지정하면 이 폴더의 원문만 읽습니다.")
    args = parser.parse_args()
    catalog = load(args.data).catalog
    reports = targets(catalog)
    if args.stock:
        reports = reports[reports["stock"].isin(args.stock)]
    primary = reports[reports["year"].eq("2022") & (reports["month"].ge("09") | reports["form"].eq("사업"))]
    cache = args.data / "financial_history_cache" / "zips"
    cache.mkdir(parents=True, exist_ok=True)
    if args.zip_dir and not args.zip_dir.is_dir():
        parser.error("--zip-dir에 원문 ZIP 폴더를 지정해 주세요.")
    local = {match[1]: path for path in args.zip_dir.rglob("*.zip")
             if (match := re.search(r"(?<!\d)(\d{14})(?!\d)", path.stem))} if args.zip_dir else None
    pending = primary[~primary["receipt"].isin({p.stem for p in cache.glob("*.zip")})]
    index = archive_index(pending, args.workers) if not args.zip_dir and not pending.empty else {}
    print(f"2022년 하반기·결산 후보 {len(primary):,}건", flush=True)
    result = fetch(primary, cache, args.workers, local, index)
    if result.empty:
        raise SystemExit("조건에 맞는 보고서가 없습니다.")
    early = result[result["status"].eq("ok") & result["published"].lt("2023-01-01")]
    fallback = reports[~reports["receipt"].isin(primary["receipt"]) & ~reports["stock"].isin(early["stock"])]
    if not fallback.empty:
        print(f"2023년 초 보완 후보 {len(fallback):,}건", flush=True)
        pending = fallback[~fallback["receipt"].isin({p.stem for p in cache.glob("*.zip")})]
        if not args.zip_dir and not pending.empty:
            index.update(archive_index(pending, args.workers))
        result = pd.concat([result, fetch(fallback, cache, args.workers, local, index)], ignore_index=True)
    usable = result[result["status"].eq("ok")].sort_values(["stock", "period_end", "published", "receipt"])
    print(result["status"].value_counts().to_string(), flush=True)
    print(f"추출 성공 {len(usable):,}건 · {usable['stock'].nunique()}개 기업", flush=True)
    if args.stock:
        print(usable.drop(columns=["source_url", "sha256"], errors="ignore").to_string(index=False))
        return
    result.to_csv(args.data / "financial_history_2022_audit.csv", index=False, encoding="utf-8-sig")
    if usable.empty:
        raise SystemExit("검증을 통과한 보고서가 없어 재무비율 파일을 갱신하지 않았습니다.")
    output = args.data / HISTORY_FILE
    part = output.with_suffix(".part")
    usable.to_csv(part, index=False, encoding="utf-8-sig")
    part.replace(output)
    check_coverage(catalog, args.data)


if __name__ == "__main__":
    main()
