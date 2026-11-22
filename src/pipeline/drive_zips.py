#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""200개 기업 원문 ZIP — 팀 드라이브 `DArtB 200` 폴더에서 접수번호로 찾아 받기 (ADR-031 후속)

이 스크립트가 답하는 질문: 드라이브에 연도·회사별로 흩어진 원문 ZIP 수만 개 중 필요한 것만 어떻게 받나?

드라이브 구조 (2026-11-22 기준, 폴더 ID는 `drive_files.json`의 `folder`)
    <루트>/2022 … 2026/{회사명}({corp_code}) - {업종}/MMDD_{공시명} ({rcept_no}).zip
    <루트>/data_parsed/  filings.csv · observations.csv · changes.csv · review.csv

    python src/pipeline/drive_zips.py --index           # 폴더를 훑어 접수번호 → 파일 ID 목록을 만든다(몇 분)
    python src/pipeline/drive_zips.py --get 20240131800443 20250519000120
    python src/pipeline/drive_zips.py --check           # 목록 상태

- 목록은 `<데이터 루트>/raw_200/zip_index.json`에 둔다(리포에 넣지 않는다 — 수만 줄)
- 받은 ZIP은 `<데이터 루트>/raw_200/zips/{rcept_no}.zip`. **원본 불변**(철칙 5) — 이름만 접수번호로 맞춘다
- 드라이브 폴더가 '링크가 있는 모든 사용자'로 공유돼 있어야 한다(fetch_data.py와 같은 전제)
- `build_chunks_200.py --drive`가 이 모듈을 쓴다
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "drive_files.json"
UA = "dartb-fetch/1.0"
RCEPT = re.compile(r"\((\d{14})\)\.zip$")
CORP = re.compile(r"\((\d{8})\)")


def root_id() -> str:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["folder"]["id"]


def _get(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for k in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception:  # noqa: BLE001 — 일시 오류는 잠깐 쉬고 다시
            if k == 3:
                raise
            time.sleep(2 * (k + 1))
    return b""


def ls(folder_id: str) -> list[tuple[str, str, bool]]:
    """(이름, ID, 폴더 여부). 공개 폴더의 embeddedfolderview를 읽는다."""
    s = _get(f"https://drive.google.com/embeddedfolderview?id={folder_id}").decode("utf-8")
    out = []
    for m in re.finditer(r'<a href="([^"]+)"[^>]*>.*?flip-entry-title">(.*?)</div>', s, re.S):
        url, name = m.group(1), html.unescape(m.group(2))
        i = re.search(r"/(?:folders|d)/([\w-]+)", url)
        if i:
            out.append((name, i.group(1), "/folders/" in url))
    return out


def build_index(workers: int = 8) -> dict:
    """연도 → 회사 폴더 → ZIP을 훑어 {rcept_no: {id, corp_code, year, name}}."""
    years = [(n, i) for n, i, f in ls(root_id()) if f and re.fullmatch(r"20\d\d", n)]
    jobs = []
    for y, yid in years:
        jobs += [(y, n, i) for n, i, f in ls(yid) if f]
    print(f"연도 {len(years)}개 · 회사 폴더 {len(jobs)}개 훑는 중…", flush=True)

    def one(job):
        y, cname, cid = job
        cc = CORP.search(cname)
        return [(m.group(1), {"id": fid, "corp_code": cc.group(1) if cc else "", "year": y, "name": n})
                for n, fid, f in ls(cid) if not f and (m := RCEPT.search(n))]

    idx = {}
    with ThreadPoolExecutor(workers) as ex:
        for rows in ex.map(one, jobs):
            idx.update(rows)
    return {"root": root_id(), "built": time.strftime("%Y-%m-%d %H:%M"), "n_company_folders": len(jobs),
            "files": idx}


def index_path(data_root: Path) -> Path:
    return data_root / "raw_200" / "zip_index.json"


def load_index(data_root: Path) -> dict:
    p = index_path(data_root)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def download(rcept_no: str, file_id: str, dest_dir: Path) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    p = dest_dir / f"{rcept_no}.zip"
    if p.exists() and p.stat().st_size > 0:
        return p
    raw = _get(f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t", timeout=120)
    if raw[:2] != b"PK":
        raise ValueError("ZIP이 아니라 HTML이 왔습니다 — 드라이브 공유 설정(링크가 있는 모든 사용자)을 확인하세요")
    tmp = p.with_suffix(".part")
    tmp.write_bytes(raw)
    tmp.replace(p)
    return p


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    sys.path.insert(0, str(HERE.parent / "analysis"))
    from paths import data_dir
    ap = argparse.ArgumentParser(description="드라이브 원문 ZIP 목록·받기")
    ap.add_argument("--index", action="store_true")
    ap.add_argument("--get", nargs="*")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--data")
    a = ap.parse_args(argv)
    root = Path(a.data) if a.data else data_dir()
    if a.index:
        idx = build_index()
        p = index_path(root)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(idx, ensure_ascii=False), encoding="utf-8")
        print(f"ZIP {len(idx['files']):,}개 → {p}")
    idx = load_index(root)
    if a.check or not (a.index or a.get):
        if not idx:
            print("목록 없음 — python src/pipeline/drive_zips.py --index")
            return 1
        by_year = {}
        for v in idx["files"].values():
            by_year[v["year"]] = by_year.get(v["year"], 0) + 1
        print(f"목록 {idx['built']} · ZIP {len(idx['files']):,}개 · 회사 폴더 {idx['n_company_folders']} · 연도별 {by_year}")
    for r in a.get or []:
        v = idx.get("files", {}).get(r)
        print(r, "→", download(r, v["id"], root / "raw_200" / "zips") if v else "목록에 없음")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
