"""
팀 데이터 환경 설정·점검 CLI - 드라이브 연결을 명령 한 줄로 끝낸다.

이 스크립트가 답하는 질문
  - 내 컴퓨터 설정이 맞나? 뭐가 빠졌나? (doctor)
  - 드라이브 경로를 어떻게 등록하나? (init)
  - 로컬에만 있는 주가 파일을 드라이브에 어떻게 올리나? (push-market)

쓰는 법
  python src/pipeline/setup_data.py doctor
      내 설정을 전부 점검한다. 통과면 종료코드 0, 문제가 있으면 1.
      팀원은 이 출력을 그대로 복사해서 공유하면 된다.

  python src/pipeline/setup_data.py init --path "G:/공유 드라이브/DArtB_공시데이터"
      경로를 확인하고 리포 루트 `.env`에 DARTB_DATA를 써 넣은 뒤 doctor를 돌린다.
      `.env`가 없으면 `.env.example`을 복사해 만든다. 기존 값은 덮어쓰기 전에 보여 준다.

  python src/pipeline/setup_data.py example
      `.env.example`에 DARTB_DATA 줄을 추가한다(이미 있으면 아무것도 안 한다).
      리포에 커밋하는 템플릿을 고치는 것이므로 한 사람만 한 번 돌리면 된다.

  python src/pipeline/setup_data.py push-market [--dry-run]
      로컬 `data/market/*.csv`를 드라이브 `market/`으로 복사한다.
      드라이브에 이미 같은 파일이 있으면 크기·수정시각을 보여 주고 물어본다.

주의
  - 드라이브는 **동기화 폴더**다. 여기에 쓰면 팀 전원에게 즉시 반영된다.
    git과 달리 되돌릴 이력이 없으므로 push-market은 항상 확인을 받는다.
  - 파일 인코딩은 UTF-8로 읽고 쓴다. PowerShell의 Get-Content/Set-Content로
    `.env`를 고치면 한글이 깨지고 BOM이 붙는다(README 협업 규칙).
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "analysis"))

from paths import ENV_FILE, ENV_KEY, SUBDIRS, data_dir, describe, load_env  # noqa: E402

EXAMPLE_FILE = ".env.example"
EXAMPLE_BLOCK = (
    "# 구글 드라이브 공유 폴더를 로컬에 동기화한 **경로**. 웹 링크가 아니다.\n"
    "# 윈도우에서도 역슬래시 대신 슬래시를 쓴다. 따옴표는 필요 없다.\n"
    "#   예) DARTB_DATA=G:/공유 드라이브/DArtB_공시데이터\n"
    "# 설정 방법: docs/드라이브-연결.md   확인: python src/pipeline/setup_data.py doctor\n"
    "DARTB_DATA=\n"
)
MARKET_FILES = ("주가.csv", "기업.csv", "환율.csv")


# ---------------------------------------------------------------------------
# 공통
# ---------------------------------------------------------------------------
def read_text(p: Path) -> str:
    """UTF-8 우선, 윈도우 메모장이 CP949로 저장한 경우까지 받아 준다."""
    for enc in ("utf-8-sig", "utf-8", "cp949"):
        try:
            return p.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError("utf-8", b"", 0, 1, f"{p} 인코딩을 못 읽었습니다")


def write_text(p: Path, s: str) -> None:
    """항상 UTF-8(BOM 없음) + LF로 쓴다. 섞이면 git diff가 파일 전체를 바꾼 것처럼 본다."""
    p.write_text(s, encoding="utf-8", newline="\n")


def has_key(text: str, key: str) -> bool:
    return any(ln.strip().split("=", 1)[0].strip() == key
               for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#"))


def human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:,.1f} {unit}" if unit != "B" else f"{n:,} B"
        n /= 1024
    return f"{n:,.1f} GB"


def folder_stat(p: Path) -> tuple[int, int]:
    files = [f for f in p.rglob("*") if f.is_file()]
    return len(files), sum(f.stat().st_size for f in files)


# ---------------------------------------------------------------------------
# example - .env.example에 DARTB_DATA 줄 추가
# ---------------------------------------------------------------------------
def cmd_example(a) -> int:
    p = ROOT / EXAMPLE_FILE
    if not p.exists():
        print(f"[x] {EXAMPLE_FILE}이 없습니다: {p}")
        return 1
    text = read_text(p)
    if has_key(text, ENV_KEY):
        print(f"[O] {EXAMPLE_FILE}에 {ENV_KEY}가 이미 있습니다. 바꾸지 않았습니다.")
        return 0
    new = text if text.endswith("\n") else text + "\n"
    new += "\n" + EXAMPLE_BLOCK
    if a.dry_run:
        print(f"[dry-run] {p}에 아래를 덧붙입니다:\n")
        print(EXAMPLE_BLOCK)
        return 0
    write_text(p, new)
    print(f"[O] {EXAMPLE_FILE}에 {ENV_KEY} 줄을 추가했습니다: {p}")
    print("    git diff 로 확인하고 커밋하세요. (한글이 깨지지 않았는지 함께 봅니다)")
    return 0


# ---------------------------------------------------------------------------
# init - 내 .env에 DARTB_DATA 등록
# ---------------------------------------------------------------------------
def cmd_init(a) -> int:
    raw = a.path.strip().strip('"').strip("'")
    if raw.lower().startswith(("http://", "https://", "www.")):
        print(f"[x] 웹 주소를 주셨습니다: {raw}\n\n"
              "    이건 브라우저 링크라 코드가 열 수 없습니다. 필요한 건 **내 컴퓨터의 폴더 경로**입니다.\n"
              "    예) G:/공유 드라이브/DArtB_공시데이터\n\n"
              "    얻는 방법 두 가지\n"
              "      A. Google Drive 데스크톱 앱 설치 -> 공유 폴더에 '오프라인 액세스' 켜기\n"
              "         -> 탐색기 주소창에서 경로 복사   (권장: 이후 자동 동기화)\n"
              "      B. 드라이브 웹에서 폴더를 ZIP으로 내려받아 풀기\n"
              "         -> 그 폴더 경로를 쓴다          (한 번만 받는 스냅샷)\n\n"
              "    자세히: docs/드라이브-연결.md")
        return 1
    target = Path(os.path.expanduser(raw)).resolve()
    if not target.is_dir():
        print(f"[x] 그런 폴더가 없습니다: {target}\n"
              f"    탐색기에서 열리는 경로인지 확인하세요. 드라이브 웹 링크는 경로가 아닙니다.\n"
              f"    설정 방법: docs/드라이브-연결.md")
        return 1

    missing = [d for d in SUBDIRS if not (target / d).is_dir()]
    if len(missing) == len(SUBDIRS):
        print(f"[x] {target} 안에 {', '.join(SUBDIRS)} 중 아무것도 없습니다.\n"
              f"    상위 폴더를 가리켰거나 동기화가 아직 안 끝났을 수 있습니다.")
        if not a.force:
            print("    그래도 등록하려면 --force")
            return 1

    env_path = ROOT / ENV_FILE
    if env_path.exists():
        text = read_text(env_path)
    else:
        ex = ROOT / EXAMPLE_FILE
        text = read_text(ex) if ex.exists() else ""
        print(f"[i] {ENV_FILE}이 없어 {EXAMPLE_FILE}을 바탕으로 만듭니다.")

    value = target.as_posix()
    old = load_env(env_path).get(ENV_KEY) if env_path.exists() else None
    if old and old != value:
        print(f"[!] 기존 값이 있습니다.\n    전: {old}\n    후: {value}")
        if not a.force and input("    덮어쓸까요? [y/N] ").strip().lower() not in ("y", "yes"):
            print("    취소했습니다.")
            return 1

    lines, done = [], False
    for ln in text.splitlines():
        head = ln.strip().split("=", 1)[0].strip()
        if head == ENV_KEY and not ln.strip().startswith("#"):
            lines.append(f"{ENV_KEY}={value}")
            done = True
        else:
            lines.append(ln)
    if not done:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append(f"{ENV_KEY}={value}")
    write_text(env_path, "\n".join(lines) + "\n")
    print(f"[O] {ENV_FILE}에 등록했습니다: {ENV_KEY}={value}")
    print(f"    ({ENV_FILE}은 .gitignore에 있어 커밋되지 않습니다)\n")
    return cmd_doctor(a)


# ---------------------------------------------------------------------------
# doctor - 전체 점검
# ---------------------------------------------------------------------------
def cmd_doctor(a) -> int:
    print("=" * 64)
    print(f"DArt-B 데이터 환경 점검  {datetime.now():%Y-%m-%d %H:%M}")
    print("=" * 64)
    problems, todos = [], []

    # 1) .env
    env_path = ROOT / ENV_FILE
    if env_path.exists():
        val = load_env(env_path).get(ENV_KEY)
        print(f"[O] {ENV_FILE} 있음" + (f"  {ENV_KEY}={val}" if val else f"  (단, {ENV_KEY} 없음)"))
        if not val and not os.environ.get(ENV_KEY):
            problems.append(f"{ENV_FILE}에 {ENV_KEY}가 없습니다")
            todos.append('python src/pipeline/setup_data.py init --path "드라이브경로"')
    else:
        print(f"[x] {ENV_FILE} 없음")
        if not os.environ.get(ENV_KEY):
            problems.append(f"{ENV_FILE}이 없습니다")
            todos.append('python src/pipeline/setup_data.py init --path "드라이브경로"')
    if os.environ.get(ENV_KEY):
        print(f"[O] 환경변수 {ENV_KEY}={os.environ[ENV_KEY]}  (.env보다 우선합니다)")

    # 2) 데이터 폴더
    print()
    root = data_dir(required=False)
    if root is None:
        print("[x] 데이터 폴더를 못 찾았습니다.")
        print()
        print(describe())
        print()
        print("할 일:")
        print("  1. 구글 드라이브 데스크톱 앱 설치 + 공유 폴더 오프라인 액세스 켜기")
        print('  2. python src/pipeline/setup_data.py init --path "G:/공유 드라이브/DArtB_공시데이터"')
        print("  자세히: docs/드라이브-연결.md")
        return 1
    print(f"[O] 데이터 폴더: {root}")

    # 3) 하위 폴더 - raw/ 는 원문 ZIP이라 분석·에이전트에 필수가 아니다
    print()
    OPTIONAL = {"raw": "공시 원문 ZIP. 직접 대조할 때만 필요 (용량 대부분을 차지)"}
    for d in SUBDIRS:
        sub = root / d
        opt = d in OPTIONAL
        if not sub.is_dir():
            print(f"  [{'-' if opt else 'x'}] {d}/ 없음" + (f"   (선택) {OPTIONAL[d]}" if opt else ""))
            if not opt:
                problems.append(f"{d}/ 폴더가 없습니다")
            continue
        n, size = folder_stat(sub)
        mark = "O" if n else ("-" if opt else "!")
        print(f"  [{mark}] {d}/  파일 {n:,}개  {human(size)}" + ("   (선택)" if opt else ""))
        if not n and not opt:
            problems.append(f"{d}/ 가 비어 있습니다 (동기화 중일 수 있습니다)")

    # 4) 핵심 파일
    print()
    key_files = [("meta/universe.csv", "최종 50개 기업"),
                 ("meta/filings_selected.csv", "수집한 공시 목록"),
                 ("parsed/chunks.jsonl", "에이전트 검색 색인 입력 - 필수"),
                 ("parsed/validation.csv", "파싱 정확도 대조"),
                 ("market/주가.csv", "주가·지수 패널"),
                 ("market/기업.csv", "기업 목록")]
    for rel, desc in key_files:
        f = root / rel
        if f.exists():
            print(f"  [O] {rel:<28} {human(f.stat().st_size):>10}  {desc}")
        else:
            print(f"  [x] {rel:<28} {'':>10}  {desc} - 없음")
            problems.append(f"{rel}이 없습니다")

    # 5) 키 무결성 (앞자리 0 손실)
    print()
    print("키 열 점검 (앞자리 0 손실 - 조인이 조용히 깨지는 사고)")
    try:
        import pandas as pd
        from panel import code_health
        checks = [("market/주가.csv", "티커", 6), ("market/기업.csv", "티커", 6),
                  ("meta/universe.csv", "stock_code", 6)]
        any_checked = False
        for rel, col, width in checks:
            f = root / rel
            if not f.exists():
                continue
            df = pd.read_csv(f, dtype=str, encoding="utf-8-sig", usecols=lambda c: True)
            if col not in df.columns:
                alt = [c for c in df.columns if c in ("티커", "stock_code", "종목코드")]
                if not alt:
                    print(f"  [-] {rel}: 키 열({col})이 없습니다. 열: {list(df.columns)[:6]}")
                    continue
                col = alt[0]
            h = code_health(df[col], width)
            any_checked = True
            if h["손상행"]:
                print(f"  [!] {rel} [{col}]: {h['손상행']:,}/{h['행']:,}행 손상 "
                      f"(자릿수 {h['자릿수분포']}) - panel.py 로더가 읽을 때 복구합니다")
                todos.append(f"{rel}을 읽을 때 panel.load_price_panel/normalize_code를 쓰세요 (ADR-007)")
            else:
                print(f"  [O] {rel} [{col}]: 정상 ({h['고유값']}종)")
        if not any_checked:
            print("  [-] 점검할 파일이 아직 없습니다")
    except ImportError as e:
        print(f"  [-] 건너뜀 ({e}). pip install -r requirements.txt")

    # 6) 로컬에만 있는 주가 파일
    local_market = ROOT / "data" / "market"
    only_local = [f for f in MARKET_FILES
                  if (local_market / f).exists() and not (root / "market" / f).exists()]
    if only_local:
        print()
        print(f"[!] 로컬에만 있고 드라이브에 없는 파일: {', '.join(only_local)}")
        print("    새로 합류한 팀원은 이 파일을 못 받습니다.")
        todos.append("python src/pipeline/setup_data.py push-market")

    # 결과
    print()
    print("=" * 64)
    if problems:
        print(f"문제 {len(problems)}건")
        for p in problems:
            print(f"  - {p}")
    else:
        print("문제 없음. 분석을 시작할 수 있습니다.")
    if (root / "parsed" / "chunks.jsonl").exists():
        print("\n에이전트 실행 준비 완료:")
        print('  $ python src/agent/answer.py "삼성전자 부채비율은?"')
    if todos:
        print("\n할 일")
        for t in dict.fromkeys(todos):
            print(f"  $ {t}" if t.startswith("python") else f"  - {t}")
    print("=" * 64)
    return 1 if problems else 0


# ---------------------------------------------------------------------------
# push-market - 로컬 주가 파일을 드라이브로
# ---------------------------------------------------------------------------
def cmd_push_market(a) -> int:
    root = data_dir(required=False)
    if root is None:
        print("[x] 데이터 폴더를 못 찾았습니다. 먼저 init 하세요.")
        return 1
    src_dir, dst_dir = ROOT / "data" / "market", root / "market"
    if not src_dir.is_dir():
        print(f"[x] 로컬 폴더가 없습니다: {src_dir}")
        return 1
    if src_dir.resolve() == dst_dir.resolve():
        print(f"[x] 보낼 곳과 가져올 곳이 같은 폴더입니다: {src_dir}\n"
              f"    {ENV_KEY}가 설정되지 않아 리포 안 data/ 로 폴백한 상태입니다.\n"
              f"    드라이브에는 아무것도 올라가지 않습니다.\n\n"
              f'    먼저 등록하세요:  python src/pipeline/setup_data.py init --path "드라이브경로"\n'
              f"    설정 방법: docs/드라이브-연결.md")
        return 1

    plan = []
    for name in MARKET_FILES:
        s = src_dir / name
        if not s.exists():
            continue
        d = dst_dir / name
        if not d.exists():
            plan.append((s, d, "새로 올림"))
        elif s.stat().st_size == d.stat().st_size:
            plan.append((s, d, "같은 크기 - 건너뜀"))
        else:
            plan.append((s, d, f"덮어씀 (드라이브 {human(d.stat().st_size)} "
                               f"<- 로컬 {human(s.stat().st_size)})"))
    if not plan:
        print(f"[i] 올릴 파일이 없습니다: {src_dir}")
        return 0

    print(f"대상 폴더: {dst_dir}")
    for s, d, why in plan:
        print(f"  {s.name:<12} {human(s.stat().st_size):>10}  {why}")
    todo = [(s, d) for s, d, why in plan if "건너뜀" not in why]
    if not todo:
        print("\n[O] 전부 이미 올라가 있습니다.")
        return 0
    if a.dry_run:
        print("\n[dry-run] 실제로 복사하지 않았습니다.")
        return 0

    print("\n드라이브는 동기화 폴더라 복사하면 팀 전원에게 즉시 반영되고, 되돌릴 이력이 없습니다.")
    if input(f"{len(todo)}개 파일을 복사할까요? [y/N] ").strip().lower() not in ("y", "yes"):
        print("취소했습니다.")
        return 1
    dst_dir.mkdir(parents=True, exist_ok=True)
    for s, d in todo:
        shutil.copy2(s, d)
        print(f"  [O] {s.name} -> {d}")
    print(f"\n완료 {len(todo)}개. 드라이브 앱의 동기화가 끝나야 다른 팀원에게 보입니다.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="DArt-B 데이터 환경 설정·점검",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='예) python src/pipeline/setup_data.py init --path "G:/공유 드라이브/DArtB_공시데이터"')
    ap.add_argument("command", nargs="?", default="doctor",
                    choices=["doctor", "init", "example", "push-market"])
    ap.add_argument("--path", help="init: 드라이브 동기화 폴더의 로컬 경로")
    ap.add_argument("--force", action="store_true", help="확인 없이 진행")
    ap.add_argument("--dry-run", action="store_true", help="무엇을 할지만 보여 주고 바꾸지 않음")
    a = ap.parse_args(argv)

    try:  # 한글·기호 출력이 파이프로 갈 때 윈도우 기본 인코딩에서 죽는 것을 막는다
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    if a.command == "init" and not a.path:
        ap.error('init에는 --path가 필요합니다. 예: --path "G:/공유 드라이브/DArtB_공시데이터"')
    return {"doctor": cmd_doctor, "init": cmd_init,
            "example": cmd_example, "push-market": cmd_push_market}[a.command](a)


if __name__ == "__main__":
    sys.exit(main())
