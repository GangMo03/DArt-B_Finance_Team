"""
데이터 폴더 찾기 - 구글 드라이브의 원본을 코드가 어디서 찾을지 한 곳에서 정한다.

이 모듈이 답하는 질문
  - 사람마다 드라이브 폴더 경로가 다른데(`G:\\공유 드라이브\\...` vs `~/Google Drive/...`)
    코드를 어떻게 그대로 공유하나?
  - 데이터가 없을 때 "파일 없음" 대신 **무엇을 해야 하는지**를 어떻게 알려주나?

쓰는 법 — Colab (수집·파싱을 돌린 환경. 설치가 필요 없다)
      from google.colab import drive
      drive.mount("/content/drive")
  마운트만 하면 `/content/drive/MyDrive/DArtB_공시데이터`를 알아서 찾는다.

쓰는 법 — 내 컴퓨터
  리포 루트에 `.env`를 만들고 자기 경로를 한 줄 적는다(`.env`는 커밋되지 않는다).

      DARTB_DATA=G:/공유 드라이브/DArtB_공시데이터

  그러면 코드는 경로를 몰라도 된다.

      import sys; sys.path.insert(0, "src/analysis")
      from paths import data_dir, data_file
      uni = pd.read_csv(data_file("meta", "universe.csv"), dtype=str)

  설정이 맞는지 확인:  python src/analysis/paths.py

찾는 순서
  1) 함수 인자        2) 환경변수 DARTB_DATA     3) 리포 루트의 `.env`
  4) Colab이면 /content/drive/MyDrive/DArtB_공시데이터
  5) ./data/DArtB_공시데이터 (fetch_data.py 기본 위치)  6) ./dart_data  7) ./data
  앞에서 찾으면 뒤는 보지 않는다. 넷 다 없으면 **무엇을 하라는 안내와 함께** 예외를 던진다.

주의
  - 데이터는 git에 올리지 않는다(ADR-006). 원본은 드라이브이고 이 모듈은 '어디인지'만 푼다
  - 드라이브 **웹**이 아니라 **데스크톱 앱이 동기화한 로컬 경로**를 가리켜야 한다.
    웹 링크(https://drive.google.com/...)는 파일 경로가 아니라서 코드가 열 수 없다
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ENV_KEY = "DARTB_DATA"
ENV_FILE = ".env"
# 파이프라인이 만드는 폴더 (src/pipeline/데이터_설명.md)
SUBDIRS = ("meta", "parsed", "raw", "market")
# fetch_data.py 기본 저장 위치(data/DArtB_공시데이터)를 먼저 본다 — .env 없이 받은 PC에서 data/만 보고 못 찾던 문제(2026-11-22)
FALLBACKS = ("data/DArtB_공시데이터", "dart_data", "data")
# 드라이브 공유 폴더 이름. 수집을 돌린 Colab 스크립트가 쓴 이름과 같아야 한다
DRIVE_FOLDER = "DArtB_공시데이터"
# Colab에서 drive.mount("/content/drive") 했을 때 생기는 경로
COLAB_MOUNT = "/content/drive"
COLAB_PATHS = (f"{COLAB_MOUNT}/MyDrive/{DRIVE_FOLDER}",
               f"{COLAB_MOUNT}/Shareddrives/{DRIVE_FOLDER}",
               f"{COLAB_MOUNT}/MyDrive/{DRIVE_FOLDER}_test")


def in_colab() -> bool:
    """Colab에서 돌고 있나. 맞으면 드라이브를 마운트해 바로 쓸 수 있다."""
    return "google.colab" in sys.modules or os.path.isdir(COLAB_MOUNT)


def repo_root() -> Path:
    """이 파일 위치에서 거슬러 올라가 리포 루트(CLAUDE.md가 있는 곳)를 찾는다."""
    here = Path(__file__).resolve()
    for p in (here, *here.parents):
        if (p / "CLAUDE.md").exists() or (p / ".git").exists():
            return p
    return here.parents[2]


def load_env(path: str | os.PathLike | None = None) -> dict:
    """의존성 없는 최소 `.env` 파서. `KEY=VALUE` 한 줄씩, `#`은 주석.

    python-dotenv를 쓰지 않는 이유: 팀원 6명이 각자 설치해야 하는 단계를 늘리지 않으려고.
    값에 공백이 있어도 된다(드라이브 경로에 공백이 흔하다). 따옴표는 벗겨 준다."""
    p = Path(path) if path else repo_root() / ENV_FILE
    if not p.exists():
        return {}
    for enc in ("utf-8-sig", "cp949"):   # 윈도우 메모장이 cp949로 저장하는 경우가 있다
        try:
            text = p.read_text(encoding=enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        return {}
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        v = v.strip().strip('"').strip("'")
        if v:
            out[k.strip()] = v
    return out


def _candidates(explicit=None):
    """찾아본 곳을 (출처, 경로)로 돌려준다. 진단 메시지에 그대로 쓴다."""
    root = repo_root()
    cands = []
    if explicit:
        cands.append(("인자", Path(explicit)))
    if os.environ.get(ENV_KEY):
        cands.append((f"환경변수 {ENV_KEY}", Path(os.environ[ENV_KEY])))
    dotenv = load_env().get(ENV_KEY)
    if dotenv:
        cands.append((f"{ENV_FILE}의 {ENV_KEY}", Path(dotenv)))
    if in_colab():
        for cp in COLAB_PATHS:
            cands.append(("Colab 드라이브", Path(cp)))
    for name in FALLBACKS:
        cands.append((f"리포 안 {name}/", root / name))
    return cands


def data_dir(explicit=None, *, required: bool = True) -> Path | None:
    """데이터 루트 폴더. 못 찾으면 무엇을 하라는 안내와 함께 예외."""
    for _src, p in _candidates(explicit):
        if p.is_dir():
            return p
    if not required:
        return None
    raise FileNotFoundError(
        "데이터 폴더를 못 찾았습니다.\n\n"
        "  구글 드라이브 데스크톱 앱으로 공유 폴더를 동기화한 뒤,\n"
        f"  리포 루트의 `{ENV_FILE}`에 그 **로컬 경로**를 한 줄 적으세요.\n\n"
        f"      {ENV_KEY}=G:/공유 드라이브/DArtB_공시데이터\n\n"
        "  (웹 링크가 아니라 내 컴퓨터에서 열리는 폴더 경로입니다)\n"
        f"  확인:  python src/analysis/paths.py\n\n"
        "  찾아본 곳:\n" + "\n".join(f"    - {s}: {p}" for s, p in _candidates(explicit)))


def data_file(*parts, explicit=None, required: bool = True) -> Path:
    """`data_file("meta", "universe.csv")` → 데이터 루트 기준 경로.

    파일이 없으면 **어느 폴더를 봤는지**까지 알려 준다. 경로를 손으로 쓰다 틀리는 것과
    데이터를 아직 안 받은 것을 구분하기 위해서다."""
    root = data_dir(explicit)
    p = root.joinpath(*parts)
    if required and not p.exists():
        raise FileNotFoundError(
            f"파일이 없습니다: {p}\n"
            f"  데이터 루트: {root}\n"
            f"  드라이브 동기화가 끝났는지, 파일 이름이 맞는지 확인하세요.\n"
            f"  현재 상태:  python src/analysis/paths.py")
    return p


def describe(explicit=None) -> str:
    """지금 설정이 어떻게 풀리는지 사람이 읽는 형태로. 팀원 설정 확인용."""
    lines = ["데이터 폴더 설정",
             f"  실행 환경: {'Colab' if in_colab() else '로컬'}",
             f"  리포 루트: {repo_root()}"]
    found = None
    for src, p in _candidates(explicit):
        ok = p.is_dir()
        mark = "O" if ok else "x"
        lines.append(f"  [{mark}] {src}: {p}")
        if ok and found is None:
            found = p
    if found is None:
        lines += ["", "  데이터 폴더를 못 찾았습니다.",
                  f"  리포 루트의 `{ENV_FILE}`에 `{ENV_KEY}=...`를 적으세요."]
        return "\n".join(lines)

    lines += ["", f"  => 사용할 폴더: {found}"]
    for d in SUBDIRS:
        sub = found / d
        if not sub.is_dir():
            lines.append(f"     [x] {d}/ 없음")
            continue
        n = sum(1 for _ in sub.rglob("*") if _.is_file())
        size = sum(f.stat().st_size for f in sub.rglob("*") if f.is_file())
        lines.append(f"     [O] {d}/  파일 {n:,}개  {size / 1e6:,.1f} MB")
    missing = [d for d in SUBDIRS if not (found / d).is_dir()]
    if missing:
        lines += ["", f"  없는 폴더: {', '.join(missing)}",
                  "  아직 안 만든 단계면 정상입니다. 드라이브 동기화 중이면 끝날 때까지 기다리세요."]
    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    print(describe(sys.argv[1] if len(sys.argv) > 1 else None))
