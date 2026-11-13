# -*- coding: utf-8 -*-
"""
해시 대조 - 줄바꿈(CRLF/LF) 차이로 깨지지 않게 한다.

이 모듈이 답하는 질문
  - 고정된 SHA256과 지금 파일이 같은 내용인가? (줄바꿈 표기 차이는 빼고)
  - 어느 형태(있는 그대로 / LF / CRLF)로 맞았는가?

왜 필요한가 (eval/README.md 5·6절)
  `core.autocrlf=true`인 윈도우에서 체크아웃하면 git이 LF를 CRLF로 바꿔 놓는다.
  **내용이 같아도 바이트가 달라 SHA256이 달라진다.** 그런데 고정된 해시가 두 형태로
  섞여 기록돼 있다 — 28건은 CRLF본 기준, 7건은 LF본 기준이다(기록한 사람의 환경이
  달랐다). 그래서 한쪽으로 통일하면 반대쪽이 깨진다. 2026-11-12에 `.gitattributes`로
  통일을 시도했다가 순효과가 마이너스라 되돌렸다.

  해법(2026-11-13 확정, README 6절의 1번): **해시 계산 전에 줄바꿈을 정규화**한다.
  `\r\n` -> `\n`으로 정규화한 본과, 거기서 다시 `\n` -> `\r\n`으로 되돌린 본까지
  세 가지를 계산해 **기록된 해시가 그중 하나와 맞으면 통과**시킨다. 내용이 바뀌면
  세 형태 모두 달라지므로 "내용 변경은 그대로 잡아낸다"는 성질은 유지된다.
  불변 기록(`eval/revisions/`)을 한 글자도 고치지 않는 유일한 방법이기도 하다.

  양쪽으로 다 계산하는 이유: 기록이 CRLF본 기준인 파일은 LF로만 정규화하면 못 맞춘다.
  **정규화는 "비교 기준을 하나로 만드는" 것이지 "파일을 고치는" 것이 아니다.**

쓰는 법
    from hash_check import matches, which_form
    assert matches(path, expected_sha256)          # 통과/실패
    print(which_form(path, expected_sha256))       # 'as-is' | 'lf' | 'crlf' | None
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
# 줄바꿈 정규화로도 복원할 수 없는 스냅샷(원인·근거를 적어 둔다)
EXCEPTIONS_FILE = HERE / "line_ending_exceptions.json"


def forms(data: bytes) -> dict[str, bytes]:
    """같은 내용의 세 가지 줄바꿈 표기. 비교 기준을 하나로 만들기 위한 것."""
    lf = data.replace(b"\r\n", b"\n")
    return {"as-is": data, "lf": lf, "crlf": lf.replace(b"\n", b"\r\n")}


def digests(data: bytes) -> dict[str, str]:
    return {k: hashlib.sha256(v).hexdigest() for k, v in forms(data).items()}


def which_form(path, expected: str) -> str | None:
    """기록된 해시가 어느 형태와 맞는가. 하나도 안 맞으면 None."""
    data = Path(path).read_bytes()
    for name, digest in digests(data).items():
        if digest == expected:
            return name
    return None


def load_exceptions() -> dict:
    """줄바꿈으로 설명되지 않는 예외 목록. 없으면 빈 dict."""
    if not EXCEPTIONS_FILE.exists():
        return {}
    try:
        return json.loads(EXCEPTIONS_FILE.read_text(encoding="utf-8")).get("files", {})
    except (OSError, ValueError):
        return {}


def exception_for(path, expected: str) -> dict | None:
    """이 파일이 '원본 바이트가 git에 남지 않은' 기록된 예외인가.

    예외로 인정하는 조건을 둘 다 본다 — 아무 파일이나 통과시키면 검사가 무의미해진다.
      1) 예외 목록에 `expected`(원래 고정 해시)가 같은 값으로 적혀 있다
      2) 지금 파일 내용이 예외 목록에 적힌 `committed_sha256`과 같다
         (= 커밋된 상태에서 더 바뀌지 않았다)
    """
    p = Path(path).resolve()
    for name, info in load_exceptions().items():
        try:
            if (HERE.parent / name).resolve() != p:
                continue
        except OSError:
            continue
        if info.get("recorded_sha256") != expected:
            continue
        now = digests(p.read_bytes())
        if now["as-is"] == info.get("committed_sha256") or \
           now["lf"] == info.get("committed_lf_sha256"):
            return dict(info, path=name)
    return None


def matches(path, expected: str) -> bool:
    """줄바꿈 표기를 무시하고 내용이 같은가. 기록된 예외는 통과시킨다."""
    return which_form(path, expected) is not None or exception_for(path, expected) is not None


def explain(path, expected: str) -> str:
    """실패했을 때 쓸 설명. 테스트 메시지에 그대로 넣는다."""
    form = which_form(path, expected)
    if form:
        return f"{path}: {form} 형태로 일치"
    exc = exception_for(path, expected)
    if exc:
        return (f"{path}: 기록된 예외 — {exc.get('reason', '')} "
                f"(커밋된 내용과는 일치)")
    got = digests(Path(path).read_bytes())
    return (f"{path}: 내용 불일치. 기대 {expected[:12]}…, "
            f"실제 as-is {got['as-is'][:12]}… / lf {got['lf'][:12]}… / "
            f"crlf {got['crlf'][:12]}…")
