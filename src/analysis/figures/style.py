# -*- coding: utf-8 -*-
"""발표 그림 공통 — 색·글꼴·저장 규칙. **계산하지 않는다.**

이 모듈이 답하는 질문
  - 그림 색을 무엇으로 쓰는가, 왜 빨강·파랑을 쓰지 않는가?
  - 그림마다 "이 그림은 어느 스크립트가 어느 파일에서 n개로 만들었나"를 어디에 남기는가?

**색은 회색 계열만 쓴다.** 한국 시장에서 빨강은 상승, 파랑은 하락을 뜻한다.
부호가 있는 값을 빨강·파랑으로 칠하면 "이 선이 좋다/나쁘다"로 읽히고, 심사위원이
그림을 보기 전에 결론을 받아 버린다. 그래서 **크기는 회색 농도로, 부호는 숫자와
해칭으로** 보여 준다. 공시 리포트 화면(`src/apps/disclosure_report/`)과 같은 규칙이다.

`save()`가 그림마다 세 가지를 남긴다.
  1. 그림 아래 **한 줄 꼬리말** — 생성 스크립트 · 입력 파일 · n
  2. `presentation/figures/_meta/<이름>.json` — 같은 내용을 기계가 읽을 꼴로
  3. `presentation/figures/그림목록.md` — 전체 목록 표(`make_all.py`가 다시 쓴다)

꼬리말을 그림 안에 넣는 이유: 발표 슬라이드에 붙여 넣은 뒤에도 **출처가 그림에
남아 있어야** 질의응답에서 "그 숫자 어디서 나왔습니까"에 답할 수 있다.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt          # noqa: E402
from matplotlib import font_manager      # noqa: E402

REPO = Path(__file__).resolve().parents[3]
OUT_DIR = REPO / "presentation" / "figures"
META_DIR = OUT_DIR / "_meta"

# 회색 계열만 — 공시 리포트 화면과 같은 토큰
INK = "#222222"          # 본선·글자
MID = "#6B7280"          # 보조선
FAINT = "#B9BDC6"         # 띠·격자
PALE = "#E5E7EB"          # 배경 띠
GREYS = "Greys"           # 히트맵(크기만 — 부호는 숫자·해칭으로)

_KOREAN_FONTS = ("Malgun Gothic", "NanumGothic", "Noto Sans KR", "AppleGothic",
                 "Gulim", "Dotum", "DejaVu Sans")


def korean_font() -> str:
    """설치된 한글 글꼴 하나를 고른다. 없으면 기본 글꼴(한글이 □로 나온다)."""
    have = {f.name for f in font_manager.fontManager.ttflist}
    for name in _KOREAN_FONTS:
        if name in have:
            return name
    print("[figures] ⚠ 한글 글꼴을 못 찾았습니다 — 한글이 □로 나옵니다. "
          "맑은 고딕 또는 NanumGothic을 설치하세요.")
    return "DejaVu Sans"


def use_style() -> None:
    plt.rcParams.update({
        # 한글 글꼴(맑은 고딕)에 −(U+2212)가 없다. 목록으로 주면 그 글자만 뒤 글꼴로
        # 떨어진다(matplotlib 글꼴 대체). 눈금의 음수 부호는 아예 ASCII로 돌린다.
        "font.family": [korean_font(), "DejaVu Sans"],
        "axes.unicode_minus": False,
        "figure.dpi": 200,
        "savefig.dpi": 200,
        "savefig.bbox": "tight",
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "axes.edgecolor": MID,
        "axes.labelcolor": INK,
        "axes.titlesize": 12,
        "axes.titleweight": "bold",
        "axes.titlecolor": INK,
        "axes.labelsize": 10,
        "axes.grid": True,
        "grid.color": PALE,
        "grid.linewidth": 0.6,
        "xtick.color": MID,
        "ytick.color": MID,
        "xtick.labelsize": 9,
        "ytick.labelsize": 9,
        "legend.frameon": False,
        "legend.fontsize": 9,
        "lines.linewidth": 1.6,
    })


def data_root(arg: str | None = None) -> Path:
    """데이터 폴더 — `--data` → `DARTB_DATA` → `data/DArtB_공시데이터` (ADR-010)."""
    if arg:
        return Path(arg)
    env = os.environ.get("DARTB_DATA")
    if env:
        return Path(env)
    sys.path.insert(0, str(REPO / "src" / "analysis"))
    from paths import data_dir                         # 규약은 한 곳에만 둔다
    return Path(data_dir())


def save(fig, name: str, *, title: str, inputs: list[str], n, note: str = "",
         script: str | None = None, reading: str = "") -> Path:
    """그림을 저장하고 **생성 스크립트·입력 파일·n**을 꼬리말과 메타에 남긴다.

    `n`은 숫자 하나거나 `{"라벨": 수}` 꼴이다 — 분위별·칸별 n이 여러 개인 그림이 있다.
    `reading`은 "이 그림을 한 줄로 어떻게 읽는가"다 — 발표 자료의 캡션으로 쓴다.
    """
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    META_DIR.mkdir(parents=True, exist_ok=True)
    script = script or Path(sys.argv[0]).name or "?"
    n_text = (", ".join(f"{k} {v:,}" for k, v in n.items()) if isinstance(n, dict)
              else f"{n:,}" if isinstance(n, (int, float)) else str(n))
    foot = (f"생성 {script} · 입력 {' + '.join(inputs)} · n={n_text}"
            + (f" · {note}" if note else ""))
    fig.text(0.005, 0.004, foot, fontsize=6, color=MID, ha="left", va="bottom")
    path = OUT_DIR / f"{name}.png"
    fig.savefig(path)
    plt.close(fig)
    meta = {"이름": name, "제목": title, "파일": path.name,
            "생성_스크립트": f"src/analysis/figures/{script}",
            "입력_파일": inputs, "n": n, "비고": note, "읽는_법": reading,
            "만든_때": datetime.now().isoformat(timespec="seconds")}
    (META_DIR / f"{name}.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[figures] 저장 {path.relative_to(REPO)}  (n={n_text})")
    return path


def exploratory(ax, text: str = "탐색적 — 사전 등록한 분석이 아닙니다") -> None:
    """결과를 보고 만든 분석에는 **탐색적**이라고 그림 안에 적는다 (철칙 6 취지)."""
    ax.text(0.99, 0.02, text, transform=ax.transAxes, ha="right", va="bottom",
            fontsize=8, color=MID,
            bbox=dict(facecolor="white", edgecolor=FAINT, boxstyle="round,pad=0.3"))


def sig_mark(p) -> str:
    """군집 보정 p를 별표로. 기준은 고정 — 결과를 보고 바꾸지 않는다."""
    if p is None or p != p:
        return ""
    return "***" if p < 0.01 else "**" if p < 0.05 else "*" if p < 0.10 else ""
