"""드라이브에 새로 올린 파일을 drive_files.json에 등록한다.

이 스크립트가 답하는 질문
  - 드라이브에 파일을 올렸는데, 팀원이 `fetch_data.py`로 받게 하려면 무엇을 적어야 하나?
  - 적은 ID가 맞나? (공유 설정이 안 돼 있거나 ID를 잘못 복사하면 팀원 쪽에서만 깨진다)

왜 손으로 고치지 않고 스크립트인가
  - `size`를 손으로 적으면 틀린다. `fetch_data.py`는 **크기로 최신 여부를 판단**하므로
    틀린 크기는 "팀원이 옛 파일을 계속 쓰는" 조용한 사고가 된다.
  - ID가 맞는지(=그 링크로 실제로 내려오는지)를 올린 사람이 바로 확인해야 한다.
    받는 쪽에서 실패하면 원인을 찾는 데 한참 걸린다.

사용 예
  # 1) 드라이브 DArtB_공시데이터/meta/ 에 파일을 올린다 (같은 상대 경로로)
  # 2) 그 파일 → 공유 → 링크 복사 → 아래에 붙인다 (링크 통째로 붙여도 된다)
  python src/pipeline/drive_register.py meta/financials_api_extra.csv \
      "https://drive.google.com/file/d/1AbCdEfGhIjKlMnOpQrSt/view?usp=sharing"

  python src/pipeline/drive_register.py meta/filings_extra_20221001_20221231.csv <ID> --set small

  python src/pipeline/drive_register.py --verify-all      # 등록된 전체 ID·크기 점검

등록 후
  python src/pipeline/fetch_data.py --setup-script --set full --out src/pipeline/cloud_setup.sh
  (cloud_setup.sh가 drive_files.json을 품고 있어서 같이 갱신해야 한다 — README 6절)
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "drive_files.json"
ID_RE = re.compile(r"[A-Za-z0-9_-]{20,}")
SETS = ("small", "core", "full")


def extract_id(s: str) -> str:
    """드라이브 링크 또는 ID에서 파일 ID만 뽑는다."""
    s = s.strip().strip('"').strip("'")
    for pat in (r"/file/d/([A-Za-z0-9_-]+)", r"[?&]id=([A-Za-z0-9_-]+)", r"/d/([A-Za-z0-9_-]+)"):
        m = re.search(pat, s)
        if m:
            return m.group(1)
    if ID_RE.fullmatch(s):
        return s
    raise SystemExit(f"파일 ID를 못 찾았습니다: {s[:120]}\n"
                     "  드라이브에서 파일 → 공유 → 링크 복사 로 받은 주소를 그대로 붙여 주세요.")


def load() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def save(d: dict) -> None:
    # 줄 끝은 LF로 고정한다 — CRLF로 바뀌면 diff가 전체 파일로 보인다
    io.open(MANIFEST, "w", encoding="utf-8", newline="\n").write(
        json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def remote_size(fid: str) -> int | None:
    """그 ID로 실제로 내려오는지 + 크기를 확인한다. 네트워크가 없으면 None."""
    sys.path.insert(0, str(HERE))
    try:
        import fetch_data as F
    except Exception as e:                        # noqa: BLE001
        print(f"  (확인 건너뜀 — fetch_data를 못 불러왔다: {type(e).__name__})")
        return None
    try:
        return int(F.remote_size(fid))
    except Exception as e:                        # noqa: BLE001
        print(f"  ⚠ 그 ID로 크기를 못 읽었습니다: {type(e).__name__}: {str(e)[:200]}")
        print("     흔한 원인 — ① 공유가 '링크가 있는 모든 사용자'가 아니다 ② ID를 잘못 복사했다")
        return None


def verify_all(d: dict, dest: Path | None) -> int:
    bad = 0
    for it in d["files"]:
        size = remote_size(it["id"])
        local = (dest / it["path"]) if dest else None
        mark = "?"
        if size is None:
            bad += 1
            mark = "✗"
        elif size != it.get("size"):
            bad += 1
            mark = "≠"
        else:
            mark = "OK"
        extra = ""
        if local is not None and local.exists():
            extra = f" · 로컬 {local.stat().st_size:,}"
        print(f"  {mark:<3} {it['path']:<46} 기록 {it.get('size', 0):>12,} / 드라이브 "
              f"{size if size is not None else '-':>12}{extra}")
    print(f"\n{len(d['files'])}개 중 문제 {bad}개 (≠ 는 기록된 size가 드라이브와 다르다 — 갱신 필요)")
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="드라이브에 올린 파일을 drive_files.json에 등록")
    ap.add_argument("path", nargs="?", help="데이터 폴더 기준 상대 경로 (예: meta/financials_api_extra.csv)")
    ap.add_argument("link", nargs="?", help="드라이브 공유 링크 또는 파일 ID")
    ap.add_argument("--set", dest="set_name", default="small", choices=SETS,
                    help="어느 묶음에 넣을지 (기본 small)")
    ap.add_argument("--data", default="data/DArtB_공시데이터", help="로컬 데이터 폴더 (크기 확인용)")
    ap.add_argument("--no-verify", action="store_true", help="드라이브 확인 건너뛰기 (네트워크 없을 때)")
    ap.add_argument("--verify-all", action="store_true", help="등록된 전체 ID·크기 점검만 하고 끝")
    a = ap.parse_args(argv)

    d = load()
    dest = Path(a.data) if Path(a.data).exists() else None
    if a.verify_all:
        return verify_all(d, dest)
    if not (a.path and a.link):
        ap.error("path와 link를 둘 다 주세요 (또는 --verify-all)")

    rel = a.path.replace("\\", "/").lstrip("./")
    fid = extract_id(a.link)
    local = (dest / rel) if dest else None
    if local is None or not local.exists():
        raise SystemExit(f"로컬에 그 파일이 없습니다: {rel}\n"
                         "  size를 기록해야 하니 올린 파일과 같은 것을 로컬에도 두고 돌려 주세요 "
                         "(--data 로 폴더 지정).")
    size = local.stat().st_size
    print(f"등록: {rel}\n  ID   {fid}\n  크기 {size:,} (로컬 기준)\n  묶음 {a.set_name}")

    if not a.no_verify:
        got = remote_size(fid)
        if got is not None and got != size:
            print(f"  ⚠ 드라이브 크기 {got:,} ≠ 로컬 {size:,} — 올린 파일과 로컬 파일이 다릅니다.")
            print("     올리기가 끝났는지, 같은 파일인지 확인하세요. 그래도 등록하려면 --no-verify")
            return 1
        if got is not None:
            print(f"  확인 OK — 드라이브에서 {got:,} 바이트로 읽힙니다")

    hit = next((it for it in d["files"] if it["path"] == rel), None)
    if hit:
        before = dict(hit)
        hit.update(id=fid, size=size, set=a.set_name)
        print(f"  기존 항목 갱신: id {before['id']} -> {fid}, size {before.get('size')} -> {size}")
    else:
        d["files"].append({"path": rel, "id": fid, "size": size, "set": a.set_name})
        print(f"  새 항목 추가 (전체 {len(d['files'])}개)")
    save(d)

    print("\n다음 할 일")
    print("  1) python src/pipeline/fetch_data.py --setup-script --set full --out src/pipeline/cloud_setup.sh")
    print("  2) git add src/pipeline/drive_files.json src/pipeline/cloud_setup.sh 후 커밋·PR")
    print("  3) 팀 공지 — python src/pipeline/fetch_data.py --set small (또는 core/full) 다시 실행")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
