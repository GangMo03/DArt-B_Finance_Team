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
# 자료 버전 고정(2026-11-24, R9 19,178건판). 드라이브 파일이 바뀌면 화면 숫자가 조용히 바뀌므로 해시로 알린다.
# 팀이 자료를 일부러 바꿨다면 새 해시로 이 표를 고치고 커밋한다(`--check`가 지금 해시를 보여 준다).
EXPECTED_SHA256 = {
    CLASSIFIED_WORKBOOK: "9b55a9529241e30ba9d5205650cfd92869bf7884f9322847a8717a01180690b4",
    WORKBOOK: "01bcf297250b7e52f562adedd57026a765a523a26e5c8ecc46dcb0d40d07b46f",
    FULL_REPORT: "e82756b2456071e02433d4dfd401a80c0d91980ca936ae5f341ea0d909fa7429",
}


def sha256(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def verify(items=REQUIRED_FILES) -> list[tuple[str, str]]:
    """(파일, 상태) — 상태: 일치 · 다름(지금 해시) · 없음 · 기준 없음."""
    out = []
    for item in items:
        path = DATA_DIR / item["path"]
        want = EXPECTED_SHA256.get(item["path"])
        if not path.is_file():
            out.append((item["path"], "없음"))
        elif want is None:
            out.append((item["path"], "기준 없음"))
        else:
            got = sha256(path)
            out.append((item["path"], "일치" if got == want else f"다름 {got}"))
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="다운로드 없이 파일 유무 확인")
    parser.add_argument("--with-report", action="store_true", help="엑셀의 출처인 Real_Final HTML도 저장")
    args = parser.parse_args()
    items = (*REQUIRED_FILES, SELECTED_FILE) if args.with_report else REQUIRED_FILES
    if args.check:
        states = verify(items)
        for name, state in states:
            print(f"{state:8}  {DATA_DIR / name}" if not state.startswith("다름") else
                  f"다름      {DATA_DIR / name}\n          지금 해시 {state[3:]} — 기준과 달라요. 드라이브 자료가 바뀌었는지 확인하세요")
        if any(state == "없음" for _, state in states):
            return 1
        return 3 if any(state.startswith("다름") for _, state in states) else 0
    with ThreadPoolExecutor(max_workers=len(items)) as pool:
        results = list(pool.map(lambda item: fetch_locked(item, DATA_DIR), items))
    for _, message in results:
        print(message)
    for name, state in verify(items):
        if state.startswith("다름"):
            print(f"주의: {name}의 해시가 고정해 둔 기준과 달라요({state[3:]}). 드라이브 자료가 바뀌었다면 EXPECTED_SHA256을 갱신하세요.")
    return int(any(state not in {"ok", "skip"} for state, _ in results))


if __name__ == "__main__":
    raise SystemExit(main())
