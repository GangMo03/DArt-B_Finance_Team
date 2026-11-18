#!/bin/bash
# DArtB 공시 데이터 — Claude Code 클라우드 환경 설정 스크립트 (자동 생성: fetch_data.py --setup-script)
# 붙여 넣는 곳: claude.ai/code → 환경 설정(Edit cloud environment) → Setup script
# 하는 일: 데이터를 /opt/dartb/DArtB_공시데이터 에 받아 둔다. 5분 안에 끝나면 환경 캐시(스냅샷)에 저장돼
#          다음 세션부터는 받지 않고 바로 쓴다. 못 받은 파일은 세션 시작 훅이 이어 받는다.
# 필요: 네트워크 '사용자 지정'에 drive.usercontent.google.com 추가 (+ 기본 목록 포함 체크)
# 이 스크립트는 실패해도 세션을 막지 않는다(항상 exit 0).
set +e
D=/opt/dartb
mkdir -p "$D/bin"
cat > "$D/bin/fetch_data.py" <<'__DARTB_PY_EOF__'
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
구글 드라이브의 DArtB_공시데이터를 내려받는다 (표준 라이브러리만 사용).

이 스크립트가 답하는 질문: "클론만 한 상태에서 수집·파싱 데이터를 어떻게 바로 쓰나?"

  python src/pipeline/fetch_data.py                  # small 세트(약 80MB): meta 표 + docs_index·validation
  python src/pipeline/fetch_data.py --set core       # + chunks·sections (약 1.7GB)
  python src/pipeline/fetch_data.py --set full       # + tables (약 3.8GB)
  python src/pipeline/fetch_data.py --only parsed/chunks.jsonl
  python src/pipeline/fetch_data.py --check          # 받지 않고 상태만 출력

받는 위치: <리포>/data/DArtB_공시데이터/  (data/는 .gitignore — 커밋되지 않음)
  --dest 로 바꿀 수 있다. 환경변수 DARTB_DATA(src/analysis/paths.py와 같은 규약)가 있으면 그 경로가 기본값.

동작
  - 파일 목록과 드라이브 ID는 src/pipeline/drive_files.json
  - 로컬 파일 크기가 드라이브의 현재 크기와 같으면 건너뛴다 (다시 실행해도 빠름)
  - 받다가 끊기면 .part 에서 이어 받는다
  - 다 받으면 크기를 대조하고, jsonl은 마지막 줄이 JSON으로 읽히는지 확인한 뒤 제자리에 옮긴다
  - 드라이브 공유가 '링크가 있는 모든 사용자'가 아니면 로그인 페이지(HTML)가 오는데, 이를 감지해 알려준다

다운로드 경로
  기본: https://drive.usercontent.google.com (네트워크 허용 목록에 drive.usercontent.google.com 필요)
  환경변수 GOOGLE_API_KEY 가 있으면: https://www.googleapis.com/drive/v3 (Drive API 키 사용,
  Claude Code 클라우드의 기본 'Trusted' 네트워크에서도 통과)

종료 코드: 0 = 요청한 파일 모두 준비됨, 1 = 일부 실패, 2 = 설정 문제(공유·네트워크)
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
MANIFEST = HERE / "drive_files.json"
DEFAULT_DEST = REPO / "data" / "DArtB_공시데이터"
SET_ORDER = ["small", "core", "full"]
CHUNK = 1 << 20  # 1MB
UA = "dartb-fetch/1.0"


class ShareError(Exception):
    """드라이브가 파일 대신 HTML(로그인·권한 페이지)을 돌려줌"""


def url_for(fid: str) -> str:
    base = os.environ.get("DARTB_FETCH_BASE")  # 테스트용 (로컬 가짜 서버)
    if base:
        return f"{base}?id={fid}"
    key = os.environ.get("GOOGLE_API_KEY")
    if key:
        return f"https://www.googleapis.com/drive/v3/files/{fid}?alt=media&key={key}"
    return f"https://drive.usercontent.google.com/download?id={fid}&export=download&confirm=t"


def redact(s: str) -> str:
    key = os.environ.get("GOOGLE_API_KEY")
    return s.replace(key, "***") if key else s


def open_url(fid: str, start: int = 0, end: int | None = None, timeout: int = 60):
    req = urllib.request.Request(url_for(fid), headers={"User-Agent": UA})
    if start or end is not None:
        req.add_header("Range", f"bytes={start}-{'' if end is None else end}")
    return urllib.request.urlopen(req, timeout=timeout)


def looks_html(resp, first: bytes) -> bool:
    ctype = (resp.headers.get("Content-Type") or "").lower()
    head = first[:200].lstrip().lower()
    return "text/html" in ctype or head.startswith(b"<!doctype html") or head.startswith(b"<html")


def remote_size(fid: str) -> int:
    """Range 0-0 요청으로 전체 크기를 알아낸다 (본문 1바이트만 받음)."""
    with open_url(fid, 0, 0, timeout=30) as r:
        first = r.read(512)
        if looks_html(r, first):
            raise ShareError("HTML 응답")
        cr = r.headers.get("Content-Range")  # bytes 0-0/12345
        if cr and "/" in cr and cr.rsplit("/", 1)[1].isdigit():
            return int(cr.rsplit("/", 1)[1])
        cl = r.headers.get("Content-Length")
        if r.status == 200 and cl and cl.isdigit():
            return int(cl)
    raise RuntimeError("크기를 알 수 없음 (Content-Range 없음)")


def jsonl_tail_ok(path: Path) -> bool:
    """마지막 줄이 JSON으로 읽히면 True — 중간에 잘린 파일을 잡는다."""
    size = path.stat().st_size
    if size == 0:
        return False
    with open(path, "rb") as f:
        back = min(size, 4 << 20)
        f.seek(size - back)
        tail = f.read()
    lines = [x for x in tail.split(b"\n") if x.strip()]
    if not lines:
        return False
    try:
        json.loads(lines[-1].decode("utf-8"))
        return True
    except Exception:
        return False


def human(n: float) -> str:
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:,.0f}{u}" if u in ("B", "KB") else f"{n:,.1f}{u}"
        n /= 1024
    return str(n)


def fetch_one(item: dict, dest: Path, retries: int = 4, quiet: bool = False) -> tuple[str, str]:
    """반환: (상태, 메시지). 상태 = skip | ok | fail | share"""
    path = dest / item["path"]
    fid = item["id"]
    try:
        size = remote_size(fid)
    except ShareError:
        return "share", f"{item['path']}: 드라이브가 파일 대신 로그인/권한 페이지를 돌려줌"
    except Exception as e:
        # 오프라인 등: 로컬 파일이 기록된 크기와 같으면 있는 것으로 본다
        if path.exists() and path.stat().st_size == item.get("size"):
            return "skip", f"{item['path']}: 드라이브 확인 실패({type(e).__name__}) — 기록된 크기와 같아 그대로 사용"
        return "fail", f"{item['path']}: 드라이브 크기 확인 실패 — {redact(str(e))[:200]}"

    if path.exists() and path.stat().st_size == size:
        return "skip", f"{item['path']}: 최신 ({human(size)})"

    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    if part.exists() and part.stat().st_size > size:
        part.unlink()
    t0 = time.time()
    last_err = ""
    for attempt in range(1, retries + 1):
        have = part.stat().st_size if part.exists() else 0
        if have == size:
            break
        try:
            with open_url(fid, have if have else 0, None, timeout=120) as r:
                first = r.read(CHUNK)
                if looks_html(r, first):
                    return "share", f"{item['path']}: 드라이브가 파일 대신 HTML을 돌려줌"
                if have and r.status != 206:  # 이어받기를 서버가 무시 → 처음부터
                    have = 0
                mode = "ab" if have else "wb"
                with open(part, mode) as f:
                    f.write(first)
                    got = have + len(first)
                    next_report = got + (200 << 20)
                    while True:
                        buf = r.read(CHUNK)
                        if not buf:
                            break
                        f.write(buf)
                        got += len(buf)
                        if not quiet and got >= next_report:
                            rate = (got - have) / max(time.time() - t0, 1e-6)
                            print(f"    … {item['path']} {human(got)}/{human(size)} ({human(rate)}/s)", flush=True)
                            next_report = got + (200 << 20)
            if part.stat().st_size == size:
                break
            last_err = f"크기 불일치 {part.stat().st_size} != {size}"
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError, OSError) as e:
            last_err = redact(str(e))[:200]
        time.sleep(min(2 ** attempt, 20))
    else:
        return "fail", f"{item['path']}: {retries}회 시도 후 실패 — {last_err}"

    if part.stat().st_size != size:
        return "fail", f"{item['path']}: 크기 불일치 — {last_err}"
    if path.suffix == ".jsonl" and not jsonl_tail_ok(part):
        return "fail", f"{item['path']}: 마지막 줄이 JSON이 아님 (드라이브 원본이 잘렸을 수 있음). .part 보존"
    os.replace(part, path)
    dt = time.time() - t0
    return "ok", f"{item['path']}: 받음 {human(size)} ({dt:,.0f}초)"


def fetch_locked(item: dict, dest: Path, retries: int = 4, quiet: bool = False) -> tuple[str, str]:
    """같은 파일을 두 프로세스가 동시에 받지 않게 잠근다 (예: 세션 시작 훅 두 개가 겹칠 때)."""
    lock_path = dest / (item["path"] + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        import fcntl
    except ImportError:  # Windows: 잠금 없이 진행
        return fetch_one(item, dest, retries, quiet)
    with open(lock_path, "w") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return "busy", f"{item['path']}: 다른 프로세스가 받는 중 — 건너뜀"
        try:
            return fetch_one(item, dest, retries, quiet)
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


def select(items: list[dict], set_name: str, only: list[str] | None, from_set: str = "small") -> list[dict]:
    if only:
        want = set(only)
        picked = [x for x in items if x["path"] in want]
        missing = want - {x["path"] for x in picked}
        if missing:
            raise SystemExit(f"drive_files.json에 없는 경로: {', '.join(sorted(missing))}")
        return picked
    lo, hi = SET_ORDER.index(from_set), SET_ORDER.index(set_name)
    return [x for x in items if lo <= SET_ORDER.index(x.get("set", "full")) <= hi]


SETUP_TEMPLATE = """#!/bin/bash
# DArtB 공시 데이터 — Claude Code 클라우드 환경 설정 스크립트 (자동 생성: fetch_data.py --setup-script)
# 붙여 넣는 곳: claude.ai/code → 환경 설정(Edit cloud environment) → Setup script
# 하는 일: 데이터를 /opt/dartb/DArtB_공시데이터 에 받아 둔다. 5분 안에 끝나면 환경 캐시(스냅샷)에 저장돼
#          다음 세션부터는 받지 않고 바로 쓴다. 못 받은 파일은 세션 시작 훅이 이어 받는다.
# 필요: 네트워크 '사용자 지정'에 drive.usercontent.google.com 추가 (+ 기본 목록 포함 체크)
# 이 스크립트는 실패해도 세션을 막지 않는다(항상 exit 0).
set +e
D=/opt/dartb
mkdir -p "$D/bin"
cat > "$D/bin/fetch_data.py" <<'{mpy}'
{py}
{mpy}
cat > "$D/bin/drive_files.json" <<'{mjs}'
{js}
{mjs}
timeout {budget} python3 "$D/bin/fetch_data.py" --dest "$D/DArtB_공시데이터" --set {set} --quiet > "$D/setup_fetch.log" 2>&1
echo "setup fetch exit=$?" >> "$D/setup_fetch.log"
exit 0
"""


def setup_script(set_name: str, budget: int) -> str:
    py = Path(__file__).read_text(encoding="utf-8").rstrip("\n")
    js = MANIFEST.read_text(encoding="utf-8").rstrip("\n")
    mpy, mjs = "__DARTB" + "_PY_EOF__", "__DARTB" + "_JSON_EOF__"  # 소스 안에 끝 표시가 그대로 나오지 않게
    vals = {"mpy": mpy, "mjs": mjs, "py": py, "js": js, "budget": str(budget), "set": set_name}
    # 한 번에 치환 — 끼워 넣은 소스 안의 {py} 같은 글자가 다시 치환되지 않게
    return re.sub(r"\{(mpy|mjs|py|js|budget|set)\}", lambda m: vals[m.group(1)], SETUP_TEMPLATE)


def status(items: list[dict], dest: Path) -> None:
    for x in items:
        p = dest / x["path"]
        if p.exists():
            same = "" if p.stat().st_size == x.get("size") else "  (기록된 크기와 다름 — 드라이브가 갱신됐을 수 있음)"
            print(f"  ✔ {x['path']:<32} {human(p.stat().st_size):>9}{same}")
        else:
            print(f"  · {x['path']:<32} {'없음':>9}  [{x.get('set')}]")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="DArtB 공시 데이터 내려받기 (구글 드라이브 공개 링크)")
    ap.add_argument("--set", choices=SET_ORDER, default="small", help="받을 묶음 (기본 small)")
    ap.add_argument("--from-set", choices=SET_ORDER, default="small",
                    help="이 묶음부터 받기 (예: --from-set core --set full = 큰 파일만)")
    ap.add_argument("--setup-script", action="store_true",
                    help="클라우드 환경 설정에 붙여 넣을 스크립트를 출력 (데이터는 받지 않음)")
    ap.add_argument("--budget", type=int, default=240, help="--setup-script의 다운로드 시간 상한(초)")
    ap.add_argument("--out", "-o", help="--setup-script 결과를 이 파일로 쓴다 (UTF-8·LF 고정). "
                                       "**윈도우에서는 이 옵션을 쓰세요** — PowerShell의 `>`는 "
                                       "UTF-16으로 쓰고 한글을 '?'로 깨뜨려서 셸 스크립트가 못 돈다")
    ap.add_argument("--only", nargs="+", help="특정 파일만 (drive_files.json의 path)")
    ap.add_argument("--dest", default=os.environ.get("DARTB_DATA") or os.environ.get("DARTB_DATA_DIR") or str(DEFAULT_DEST))
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--check", action="store_true", help="받지 않고 로컬 상태만 출력")
    ap.add_argument("--quiet", action="store_true", help="진행률 출력 생략")
    a = ap.parse_args(argv)

    if a.setup_script:
        text = setup_script(a.set, a.budget)
        if a.out:
            # 셸 스크립트라서 인코딩·줄끝을 직접 고정한다. BOM이나 CRLF가 섞이면
            # `#!/bin/bash`를 못 읽어 클라우드 설정이 조용히 실패한다.
            with open(a.out, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print(f"[setup] {a.out} ({len(text.encode('utf-8')):,} 바이트, UTF-8·LF)")
        else:
            sys.stdout.write(text)
        return 0
    man = json.loads(MANIFEST.read_text(encoding="utf-8"))
    dest = Path(a.dest).expanduser()
    items = select(man["files"], a.set, a.only, a.from_set)

    if a.check:
        print(f"[fetch] 데이터 위치: {dest}")
        status(man["files"], dest)
        return 0

    dest.mkdir(parents=True, exist_ok=True)
    need = sum(x.get("size", 0) for x in items if not (dest / x["path"]).exists())
    free = shutil.disk_usage(dest).free
    if need > free:
        print(f"[fetch] ✖ 디스크 공간 부족: 필요 약 {human(need)}, 남은 공간 {human(free)}")
        return 1
    print(f"[fetch] {len(items)}개 파일 → {dest}  (새로 받을 양 약 {human(need)})", flush=True)

    results: list[tuple[str, str]] = []
    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as ex:
        futs = {ex.submit(fetch_locked, x, dest, 4, a.quiet): x for x in items}
        for fu in as_completed(futs):
            st, msg = fu.result()
            results.append((st, msg))
            mark = {"skip": "·", "busy": "…", "ok": "✔", "fail": "✖", "share": "✖"}[st]
            print(f"  {mark} {msg}", flush=True)

    n = {k: sum(1 for s, _ in results if s == k) for k in ("ok", "skip", "busy", "fail", "share")}
    print(f"[fetch] 받음 {n['ok']} · 최신 {n['skip']} · 다른 프로세스가 받는 중 {n['busy']} · 실패 {n['fail'] + n['share']}")
    if n["share"]:
        print("  → 드라이브 DArtB_공시데이터 폴더를 '링크가 있는 모든 사용자 — 뷰어'로 공유했는지 확인하세요.\n"
              f"    폴더: {man['folder']['url']}")
        return 2
    if n["fail"]:
        print("  → ① 네트워크 허용 목록에 drive.usercontent.google.com 이 있는지, ② 드라이브 폴더가 "
              "'링크가 있는 모든 사용자'로 공유됐는지 확인하세요 "
              "(Claude Code 클라우드: 환경 설정 → 네트워크 액세스 → 사용자 지정).\n"
              "    같은 명령을 다시 실행하면 받은 부분부터 이어 받습니다.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
__DARTB_PY_EOF__
cat > "$D/bin/drive_files.json" <<'__DARTB_JSON_EOF__'
{
  "_설명": "구글 드라이브 DArtB_공시데이터 폴더의 파일 ID 목록. fetch_data.py가 이 목록으로 데이터를 받는다. 드라이브에서 파일을 '덮어쓰기(같은 ID 유지)'로 갱신하면 이 파일은 고칠 필요가 없다. 파일을 지우고 새로 올려 ID가 바뀌었으면 여기 id를 바꾼다. size는 기록 시점(2026-11-07, parsed/·manifest.json·데이터_설명.md는 2026-11-12 재파싱분) 크기이며 참고용이다 — 실제 비교는 드라이브의 현재 크기로 한다.",
  "folder": {
    "name": "DArtB_공시데이터",
    "id": "1M-2ChaCJXN8cf5cH4QxQDDPf4celMt0J",
    "url": "https://drive.google.com/drive/folders/1M-2ChaCJXN8cf5cH4QxQDDPf4celMt0J"
  },
  "sets": {
    "small": "meta 표 + market 주가 패널 + 문서 + docs_index·validation (약 83MB) — 공시 목록·재무 API·기업 목록·주가/지수",
    "core": "small + chunks.jsonl + sections.jsonl (약 1.7GB) — 에이전트 검색·텍스트 분석까지",
    "full": "core + tables.jsonl (약 3.8GB) — 공시 표에서 피처를 뽑을 때"
  },
  "files": [
    {
      "path": "manifest.json",
      "id": "1_lEkgwTQBYELv-nd9SqnAiXfzuL7KCq3",
      "size": 3266,
      "set": "small"
    },
    {
      "path": "데이터_설명.md",
      "id": "1G4l47JwHtmCraxKsYmMhLTqtA0g80smX",
      "size": 10140,
      "set": "small"
    },
    {
      "path": "데이터_수정기록.md",
      "id": "1ToGnZ8P5nOpukOGCIKA9ZvZ2cn2PmiAY",
      "size": 3564,
      "set": "small"
    },
    {
      "path": "meta/universe.csv",
      "id": "1EArVe9Xc68HzSY9sH0H7IYwXMnI-Q9oA",
      "size": 3894,
      "set": "small"
    },
    {
      "path": "meta/universe_candidates.csv",
      "id": "1KjjEJ2URAChoA1awLfimS9pKVAtXSc1F",
      "size": 10705,
      "set": "small"
    },
    {
      "path": "meta/filings_selected.csv",
      "id": "1z53oJwadEVjdxygwVOQetYniv51irN7F",
      "size": 1742429,
      "set": "small"
    },
    {
      "path": "meta/filings_all.csv",
      "id": "1Kxq-ST8vuFthfjxd-CpkUGhHvMo0ggY9",
      "size": 6343224,
      "set": "small"
    },
    {
      "path": "meta/financials_api.csv",
      "id": "1VHmwAh8mqrBlzTvFdVyRN2InWwsa6I4h",
      "size": 64505979,
      "set": "small"
    },
    {
      "path": "meta/majorstock.csv",
      "id": "1SeWlerfW_yRK9HGWymmn0HgTnbZn8iqv",
      "size": 90844,
      "set": "small"
    },
    {
      "path": "meta/summary_counts.csv",
      "id": "1gpU4P4KFTKGtAI0mcJDm8t0K05ULP98s",
      "size": 2950,
      "set": "small"
    },
    {
      "path": "meta/corp_codes.csv",
      "id": "1NHUngz8IyqnGIPqJ9jdOsJn-bd01EGa5",
      "size": 4698116,
      "set": "small"
    },
    {
      "path": "meta/events_base.csv",
      "id": "1_eMaOcJwISTfaD0FNzosPu1cMCb5IsN3",
      "size": 1603970,
      "set": "small",
      "note": "2026-11-06 생성 — 코스피 교체(11-07) 전 기업 기준일 수 있음. 쓰기 전에 universe.csv와 corp_code를 대조"
    },
    {
      "path": "meta/event_counts.csv",
      "id": "1yfPubu8WJ4vM6wy3e1g9nE1njbK6RWUt",
      "size": 1289,
      "set": "small",
      "note": "events_base.csv와 같은 시점 — 위와 같은 주의"
    },
    {
      "path": "market/prices.csv",
      "id": "1fmAhHCXf_J3-Ij0e1GdSxmX6KAY-PSiO",
      "size": 3188045,
      "set": "small"
    },
    {
      "path": "market/indices.csv",
      "id": "1yYYqFtUp0oTVOP3io_M_edEM8TmhvSJR",
      "size": 63778,
      "set": "small"
    },
    {
      "path": "market/market_of.csv",
      "id": "1No5z45HOuVU8D8O3l_-iZLqa5T6FIHRI",
      "size": 2188,
      "set": "small"
    },
    {
      "path": "market/calendar.csv",
      "id": "1eTuZA97v5rYleVd70lHMCfexum0fOn_J",
      "size": 14745,
      "set": "small"
    },
    {
      "path": "market/price_coverage.csv",
      "id": "1Rpw4-kXWZalmHYhq6bqR0QNb9F0NVpzN",
      "size": 4024,
      "set": "small"
    },
    {
      "path": "market/price_issues.csv",
      "id": "1BRnZpHDHlctF4eyEB86O6V78B8FqrV66",
      "size": 6803,
      "set": "small"
    },
    {
      "path": "market/quality_report.md",
      "id": "1uPe-mzuWL7a2WIbAVGf89wVITiJFOnLt",
      "size": 4175,
      "set": "small"
    },
    {
      "path": "parsed/docs_index.csv",
      "id": "1EKsnaQn9fzIT8azkOO25uCJZCV66Gobd",
      "size": 2070175,
      "set": "small"
    },
    {
      "path": "parsed/validation.csv",
      "id": "1LOnKNzOb5aotHTCvFLdhJa8Ot5uuUQbC",
      "size": 937044,
      "set": "small"
    },
    {
      "path": "parsed/sections.jsonl",
      "id": "1Y2t8RWcFcQ9UL-CfINu9biLkxFPtJiig",
      "size": 322931458,
      "set": "core"
    },
    {
      "path": "parsed/chunks.jsonl",
      "id": "1n7mFvhMhAvFLrnEffi1ZgDRjdYElZeQW",
      "size": 1268084152,
      "set": "core"
    },
    {
      "path": "parsed/tables.jsonl",
      "id": "1gq-FEskaLIooE3mhHh04OUlloNjrK-rG",
      "size": 2129425349,
      "set": "full"
    },
    {
      "path": "meta/financials_api_extra.csv",
      "id": "1Duy85O4vTVbsaIVdcwNjLXYMHyKR10SR",
      "size": 3506811,
      "set": "small"
    },
    {
      "path": "meta/filings_extra_20221001_20221231.csv",
      "id": "1C3txgw2lKIT3eb0t7WgbuTj7B7D7iICL",
      "size": 233110,
      "set": "small"
    }
  ]
}
__DARTB_JSON_EOF__
timeout 240 python3 "$D/bin/fetch_data.py" --dest "$D/DArtB_공시데이터" --set full --quiet > "$D/setup_fetch.log" 2>&1
echo "setup fetch exit=$?" >> "$D/setup_fetch.log"
exit 0
