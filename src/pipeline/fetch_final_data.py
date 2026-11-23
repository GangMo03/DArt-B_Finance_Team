#!/usr/bin/env python3
"""공시그널이 사용하는 최종자료들 폴더의 공개 파일을 내려받는다."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fetch_data import fetch_locked

FOLDER_URL = "https://drive.google.com/drive/folders/1sBXbkYODZ0zD1np26gt05UqnjHd4atQy"
DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "gongsignal_final"
WORKBOOK = "공시유형_최종정리_Final.xlsx"
CLASSIFIED_WORKBOOK = "OpenDART_Classification_CAR_19178.xlsx"
FULL_REPORT = "OpenDART_CAR_EDA_FULL_FINAL.html"
SELECTED_REPORT = "OpenDART_CAR_EDA_Real_Final.html"
REQUIRED_FILES = (
    {"path": CLASSIFIED_WORKBOOK, "id": "1QsL0HnbMywSmF4qVCXsEKDnlnZq-id37"},
    {"path": WORKBOOK, "id": "1Rs_K3_FQjr5BlK2nPfkLStPE0sEVjRlJ"},
    {"path": FULL_REPORT, "id": "1FugE4jNbZMhj4pAxvhnjWP-Igcjm7sgK",
     "html_title": "<title>OpenDART 전체 공시 · EDA · CAR</title>"},
)
SELECTED_FILE = {"path": SELECTED_REPORT, "id": "1SNur_k3NzBMMktxtHE6XeZLmr0RI6e1j",
                 "html_title": "<title>OpenDART R9 선별 공시 · EDA · CAR</title>"}
COMMAND = "python src/pipeline/fetch_final_data.py"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="다운로드 없이 파일 유무 확인")
    parser.add_argument("--with-report", action="store_true", help="엑셀의 출처인 Real_Final HTML도 저장")
    args = parser.parse_args()
    items = (*REQUIRED_FILES, SELECTED_FILE) if args.with_report else REQUIRED_FILES
    if args.check:
        missing = []
        for item in items:
            path = DATA_DIR / item["path"]
            exists = path.is_file()
            print(f"{'있음' if exists else '없음'}  {path}")
            if not exists:
                missing.append(path)
        return int(bool(missing))
    with ThreadPoolExecutor(max_workers=len(items)) as pool:
        results = list(pool.map(lambda item: fetch_locked(item, DATA_DIR), items))
    for _, message in results:
        print(message)
    return int(any(state not in {"ok", "skip"} for state, _ in results))


if __name__ == "__main__":
    raise SystemExit(main())
