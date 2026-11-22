#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""200개 기업 공시 본문 청크 만들기 — `<데이터 루트>/parsed_200/` (ADR-031 후속, 결정 D1-a)

이 스크립트가 답하는 질문: 200개 기업 공시의 **본문 문장**을 에이전트가 근거로 쓰려면 무엇을 어떻게 만드나?

200개 데이터(`data_parsed/`)에는 공시 표에서 뽑은 항목값만 있고 본문이 없다. 그래서 사업보고서·
공정공시 서술·증권신고서처럼 본문에 답이 있는 질문(골든셋 15문항)을 못 답한다. 이 스크립트는
**원문 ZIP → `dart_parse.parse_zip` → 청크 정책 v3(`dart_parse.make_chunks`)** 로 50개판과 같은
방식의 청크를 200개 기업 공시에 대해 만든다. 파서·청크 규칙을 새로 쓰지 않는다(재파싱 결과와 같게).

    # 1) 팀 드라이브에서 (기본 경로 — 2022~2026 연도·회사 폴더의 원문 ZIP)
    python src/pipeline/drive_zips.py --index                 # 한 번: 접수번호 → 파일 ID 목록 (약 1분 30초)
    python src/pipeline/build_chunks_200.py --drive
    # 2) 원문 ZIP이 로컬 폴더에 있을 때 (하위 폴더까지 찾는다)
    python src/pipeline/build_chunks_200.py --zip-dir "G:/내 드라이브/DArtB 200/2024"
    # 3) 드라이브에도 없는 공시만 OpenDART에서 (환경변수 DART_API_KEY, 하루 20,000건 한도 → 이어 받기)
    python src/pipeline/build_chunks_200.py --api --scope in_scope
    # 상태만
    python src/pipeline/build_chunks_200.py --check

대상 (`--scope`)
  in_scope  data_parsed에서 `parse_status != out_of_scope` 인 공시 (약 2.5만 건) — 기본
  golden    골든셋 근거 공시만 (eval/results/agent200_골든셋_원인.csv) — 시험용
  all       기준일까지 전부 (약 8.5만 건, 정기·지분·기타 포함)
  어느 경우든 **published_date ≤ 2026-10-30**(에이전트 기준일, ADR-031)만

산출 (`<데이터 루트>/parsed_200/`, git에 올리지 않는다 — ADR-006)
  chunks.jsonl     한 줄 = 청크. chunk_id·rcept_no·kind·section_path·text + corp_code·stock_code·
                   corp_name·published_date·report_nm (50개판과 달리 메타를 청크에 같이 둔다 —
                   docs_index를 따로 맞출 필요가 없다)
  docs_index.csv   한 줄 = 공시. status(ok/partial/empty/bad_zip/no_zip/api_error)·n_chunks·source
  offsets.json     rcept_no → [줄 시작 바이트 위치]. 에이전트가 필요한 공시만 읽는다(1GB+ 파일 통째 읽기 금지)
  zips/            --api로 받은 원문 ZIP (원본 불변, 철칙 5)

이어 하기: docs_index.csv에 이미 있는 공시는 건너뛴다. `--redo-failed`면 실패한 것만 다시.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "src" / "agent"))
sys.path.insert(0, str(REPO / "src" / "analysis"))

AS_OF = "2026-10-30"
OUT_DIR = "parsed_200"
INDEX_COLS = ["rcept_no", "corp_code", "stock_code", "corp_name", "published_date", "report_nm",
              "status", "n_chunks", "source", "error"]
RCEPT = re.compile(r"(?<!\d)(\d{14})(?!\d)")


def targets(scope: str, root: Path, receipts: list[str] | None = None):
    import datasets_200 as D2
    f = D2.load_parsed_filings(end=AS_OF, data_root=root)
    if receipts:
        f = f[f["rcept_no"].isin(receipts)]
    elif scope == "in_scope":
        f = f[f["parse_status"] != "out_of_scope"]
    elif scope == "golden":
        p = REPO / "eval" / "results" / "agent200_골든셋_원인.csv"
        if not p.exists():
            raise SystemExit(f"{p} 없음 — python eval/check_golden_vs_200.py 먼저")
        with open(p, encoding="utf-8-sig") as fh:
            want = {r for row in csv.DictReader(fh) for r in row["dart_rcept_nos"].split()}
        f = f[f["rcept_no"].isin(want)]
    names = D2.load_companies().set_index("corp_code")["name"].to_dict()
    f = f.assign(corp_name=f["corp_code"].map(names).fillna(f["company"]))
    return f.sort_values(["published_date", "rcept_no"]).reset_index(drop=True)


def zip_index(dirs: list[str]) -> dict[str, Path]:
    """폴더(하위 포함)에서 파일 이름 속 14자리 접수번호 → ZIP 경로. '0104_최대주주변경 (2022…).zip'도 잡는다."""
    out: dict[str, Path] = {}
    for d in dirs:
        for p in Path(d).rglob("*.zip"):
            m = RCEPT.findall(p.name)
            if m:
                out.setdefault(m[-1], p)
    return out


def api_fetch(rcept_no: str, dest: Path, client) -> Path:
    raw = client.get_bytes("document.xml", rcept_no=rcept_no)
    p = dest / f"{rcept_no}.zip"
    p.write_bytes(raw)
    return p


def load_done(index_path: Path) -> dict[str, dict]:
    if not index_path.exists():
        return {}
    with open(index_path, encoding="utf-8-sig") as fh:
        return {r["rcept_no"]: r for r in csv.DictReader(fh)}


def _form(report_nm: str) -> str:
    """'[기재정정]주요사항보고서(유상증자결정)' → '주요사항보고서(유상증자결정)' — 서식별로 묶을 때 쓴다."""
    s = re.sub(r"^\[[^\]]*\]", "", str(report_nm)).strip()
    return re.sub(r"\s*\(\d{4}\.\d{2}\)$", "", s)


def write_missing(todo, root: Path, out: Path) -> None:
    """아직 원문이 없는 공시(드라이브 목록에도 없음)를 업로드 요청용 CSV로.

    `drive_path`는 드라이브에 이미 쓰는 이름 규칙 그대로다:
    `{연도}/{회사명}({corp_code}) - {업종}/MMDD_{공시명} ({rcept_no}).zip`. 회사 폴더 이름은 같은 회사의
    기존 폴더에서 가져오고, 처음 보는 회사면 `{회사명}({corp_code})`만 적는다.
    `golden`은 골든셋 근거 공시라 먼저 올리면 평가가 바로 움직인다.
    """
    import drive_zips as DZ  # noqa: PLC0415
    didx = DZ.load_index(root).get("files", {})
    miss = todo[~todo["rcept_no"].isin(didx)].copy()
    # 회사 폴더 이름: 드라이브 목록의 기존 ZIP 이름에서는 폴더명을 알 수 없으므로 회사명·corp_code로 만든다
    folder = {}
    for v in didx.values():
        folder.setdefault(v["corp_code"], None)
    gpath = REPO / "eval" / "results" / "agent200_골든셋_원인.csv"
    golden = set()
    if gpath.exists():
        with open(gpath, encoding="utf-8-sig") as fh:
            golden = {r for row in csv.DictReader(fh) for r in row["dart_rcept_nos"].split()}
    miss["form"] = miss["report_nm"].map(_form)
    miss["golden"] = miss["rcept_no"].isin(golden)
    miss["drive_path"] = [
        f"{d[:4]}/{n}({c}) - <업종>/{d[5:7]}{d[8:10]}_{re.sub(r'[\\\\/:*?\"<>|]', '', nm)} ({r}).zip"
        for d, n, c, nm, r in zip(miss["published_date"], miss["corp_name"], miss["corp_code"],
                                   miss["report_nm"], miss["rcept_no"])]
    cols = ["golden", "rcept_no", "published_date", "corp_code", "corp_name", "report_nm", "form",
            "parse_status", "source_status", "drive_path"]
    miss = miss.sort_values(["golden", "published_date"], ascending=[False, True])
    out.parent.mkdir(parents=True, exist_ok=True)
    miss[cols].to_csv(out, index=False, encoding="utf-8-sig")
    print(f"드라이브에 원문이 없는 공시 {len(miss):,}건 (골든셋 근거 {int(miss['golden'].sum())}건) → {out}")
    print(miss["form"].value_counts().head(15).to_string())


def build_offsets(chunks_path: Path) -> dict[str, list[int]]:
    off: dict[str, list[int]] = {}
    with open(chunks_path, "rb") as fh:
        pos = 0
        for line in fh:
            m = re.search(rb'"rcept_no":\s*"(\d{14})"', line)
            if m:
                off.setdefault(m.group(1).decode(), []).append(pos)
            pos += len(line)
    return off


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description="200개 기업 공시 본문 청크 만들기")
    ap.add_argument("--scope", choices=("in_scope", "golden", "all"), default="in_scope")
    ap.add_argument("--zip-dir", action="append", default=[], help="원문 ZIP 폴더 (여러 번 가능, 하위 폴더 포함)")
    ap.add_argument("--drive", action="store_true",
                    help="팀 드라이브 원문 ZIP(drive_zips.py 목록)에서 받는다 — 기본 경로")
    ap.add_argument("--api", action="store_true", help="폴더·드라이브에 없으면 OpenDART document.xml로 받는다 (DART_API_KEY)")
    ap.add_argument("--receipt", nargs="+", help="범위 대신 지정한 접수번호의 본문만 만든다")
    ap.add_argument("--limit", type=int, help="이번에 처리할 최대 공시 수")
    ap.add_argument("--redo-failed", action="store_true")
    ap.add_argument("--check", action="store_true", help="받지 않고 상태만")
    ap.add_argument("--missing-out", help="드라이브에 원문이 없는 공시 목록을 이 CSV로 쓴다(업로드 요청용). 받지 않는다")
    ap.add_argument("--data", help="데이터 루트 (기본: paths.data_dir)")
    a = ap.parse_args(argv)

    from datasets_200 import data_root_200
    root = data_root_200(a.data)
    out = root / OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    chunks_path, index_path, off_path = out / "chunks.jsonl", out / "docs_index.csv", out / "offsets.json"
    zips_dir = out / "zips"

    tg = targets(a.scope, root, a.receipt)
    if a.receipt and (missing := sorted(set(a.receipt) - set(tg["rcept_no"]))):
        raise SystemExit("기준일까지의 메타데이터에 없는 접수번호: " + ", ".join(missing))
    done = load_done(index_path)
    ok_status = {"ok", "partial"}
    # 원문이 없었던 것(no_zip·api_error)은 언제나 다시 시도한다 — ZIP 폴더를 새로 주면 채워진다.
    # 파싱 실패(empty·bad_zip)는 --redo-failed일 때만.
    retry = {"no_zip", "api_error"} | (set() if not a.redo_failed else {"empty", "bad_zip", "error"})
    todo = tg[~tg["rcept_no"].isin([r for r, v in done.items() if v["status"] not in retry])]
    scope_label = "접수번호 지정" if a.receipt else a.scope
    print(f"대상 {len(tg):,}건 ({scope_label}, ≤ {AS_OF}) · 이미 처리 {len(tg) - len(todo):,} · 남음 {len(todo):,}")
    if a.check:
        st = {}
        for v in done.values():
            st[v["status"]] = st.get(v["status"], 0) + 1
        print("상태:", st, "· 청크 파일", f"{chunks_path.stat().st_size / 1e6:,.1f}MB" if chunks_path.exists() else "없음")
        return 0
    if a.missing_out:
        write_missing(todo, root, Path(a.missing_out))
        return 0
    if a.limit:
        todo = todo.head(a.limit)

    drive_zip_dir = root / "raw_200" / "zips"
    if a.drive:
        # 팀 드라이브(drive_files.json `folder`)에서 필요한 ZIP만 병렬로 받는다 — 목록은 drive_zips --index
        import drive_zips as DZ  # noqa: PLC0415
        didx = DZ.load_index(root).get("files", {})
        if not didx:
            raise SystemExit("드라이브 ZIP 목록이 없습니다 — python src/pipeline/drive_zips.py --index")
        need = [r for r in todo["rcept_no"] if r in didx and not (drive_zip_dir / f"{r}.zip").exists()]
        print(f"드라이브에서 받을 ZIP {len(need):,}건 (목록에 없는 {int((~todo['rcept_no'].isin(didx)).sum()):,}건은 no_zip)")
        from concurrent.futures import ThreadPoolExecutor  # noqa: PLC0415

        def _dl(r):
            try:
                DZ.download(r, didx[r]["id"], drive_zip_dir)
                return None
            except Exception as e:  # noqa: BLE001
                return f"{r}: {e}"
        with ThreadPoolExecutor(8) as ex:
            for k, err in enumerate(ex.map(_dl, need), 1):
                if err:
                    print("  받기 실패", err[:160])
                if k % 1000 == 0:
                    print(f"  받기 {k:,}/{len(need):,}", flush=True)
    zidx = zip_index(a.zip_dir + [str(d) for d in (zips_dir, drive_zip_dir) if d.exists()])
    client = None
    if a.api:
        key = os.environ.get("DART_API_KEY")
        if not key:
            raise SystemExit("DART_API_KEY 환경변수가 없습니다. 키 값은 화면·파일에 쓰지 않습니다.")
        from dart_collect import DartClient, DartLimitReached  # noqa: PLC0415
        client = DartClient(key, root)
        zips_dir.mkdir(exist_ok=True)

    import dart_parse as P  # noqa: PLC0415

    new_index = not index_path.exists()
    n_ok = n_chunks = 0
    t0 = time.time()
    with open(chunks_path, "a", encoding="utf-8") as cf, \
            open(index_path, "a", encoding="utf-8-sig" if new_index else "utf-8", newline="") as xf:
        w = csv.DictWriter(xf, fieldnames=INDEX_COLS)
        if new_index:
            w.writeheader()
        for i, r in enumerate(todo.itertuples(), 1):
            meta = {"rcept_no": r.rcept_no, "corp_code": r.corp_code, "stock_code": r.stock_code,
                    "corp_name": r.corp_name, "published_date": r.published_date, "report_nm": r.report_nm}
            row = {**meta, "status": "", "n_chunks": 0, "source": "", "error": ""}
            p = zidx.get(r.rcept_no)
            src = "zip_dir" if p else ""
            if p is None and client is not None:
                try:
                    p, src = api_fetch(r.rcept_no, zips_dir, client), "api"
                except DartLimitReached as e:  # type: ignore[name-defined]
                    print(f"\n{e} — 여기서 멈춘다. 내일 같은 명령으로 이어 한다.")
                    break
                except Exception as e:  # noqa: BLE001
                    row.update(status="api_error", error=client.redact(str(e))[:200])
            if p is None and not row["status"]:
                row["status"] = "no_zip"
            if p is not None:
                res = P.parse_zip(Path(p), r.rcept_no)
                row["status"], row["error"], row["source"] = res["status"], res["error"], src
                if res["status"] in ok_status:
                    cs = P.make_chunks({"rcept_no": r.rcept_no}, res["sections"], res["tables"])
                    for c in cs:
                        cf.write(json.dumps({**c, **{k: v for k, v in meta.items() if k != "rcept_no"}},
                                            ensure_ascii=False) + "\n")
                    row["n_chunks"] = len(cs)
                    n_ok += 1
                    n_chunks += len(cs)
            w.writerow(row)
            if i % 200 == 0:
                cf.flush(); xf.flush()
                print(f"  {i:,}/{len(todo):,} · 성공 {n_ok:,} · 청크 {n_chunks:,} · {time.time() - t0:,.0f}초", flush=True)
    if chunks_path.exists():
        off_path.write_text(json.dumps(build_offsets(chunks_path)), encoding="utf-8")
    print(f"이번 실행: 성공 {n_ok:,}건 · 청크 {n_chunks:,}개 → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
