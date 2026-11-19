# -*- coding: utf-8 -*-
"""⑨ ADR 부록 표 — 결정 · 기각한 대안 · 근거를 한 줄씩.

이 표가 답하는 질문: **"왜 그렇게 정했습니까"에 전부 한 줄로 답할 수 있는가.**
발표 부록 1~2장짜리이고, 질의응답에서 펴 놓고 보는 장이다.

`docs/decisions/*.md`를 **읽어서** 만든다 — 손으로 옮겨 적지 않는다. 손으로 적으면
ADR이 바뀔 때 부록만 옛 내용으로 남는다. 각 ADR에서 뽑는 것은 세 가지다.

  결정     "## 결정" 절의 첫 표/문단, 없으면 제목 뒤 첫 문단
  기각     "기각한 대안" 표의 첫 열(대안 이름)
  상태     머리말의 `**상태: …**`

뽑히지 않은 칸은 **빈칸으로 둔다**(지어내지 않는다 — 철칙 6). 표가 길어 그림 두 장으로
나눈다. 같은 내용을 `presentation/figures/09_ADR_부록표.md`로도 남긴다 — 슬라이드에
붙일 때는 그림보다 표 원문이 편하다.

실행: python src/analysis/figures/fig09_adr_table.py
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import style as S

DEC_DIR = S.REPO / "docs" / "decisions"
STATUS = re.compile(r"\*\*상태:\s*([^\*]+)\*\*")
ROWS_PER_FIG = 11


HEAD_CELLS = {"항목", "대안", "선택지", "#", "구분", "왜 기각했나", "값", "무엇", "결정"}


def table_rows(lines: list[str], start: int, limit: int = 40) -> list[list[str]]:
    """그 절에서 **처음 만나는 표**의 데이터 행들을 칸 목록으로 돌려준다."""
    rows, started = [], False
    for ln in lines[start:start + limit]:
        t = ln.strip()
        if t.startswith("#"):          # 다음 절로 넘어갔다 — 남의 표를 집지 않는다
            break
        if t.startswith("|"):
            started = True
            if re.fullmatch(r"\|[\s\-:|]+\|", t):
                continue
            cells = [re.sub(r"\*+|`", "", c.strip()) for c in t.strip("|").split("|")]
            if cells and cells[0] in HEAD_CELLS:
                continue
            rows.append(cells)
        elif started and t:
            break
    return rows


def first_cells(lines: list[str], start: int, limit: int = 40) -> list[str]:
    """표의 **첫 열**만. 선택지 목록(기각한 대안)에 쓴다."""
    return [r[0] for r in table_rows(lines, start, limit) if r and r[0]]


def first_pairs(lines: list[str], start: int, limit: int = 40, k: int = 2) -> str:
    """표를 `항목 = 값` 꼴로 k개까지. 첫 열만 모으면 항목 이름만 남아 뜻이 없다."""
    out = []
    for r in table_rows(lines, start, limit)[:k]:
        if len(r) >= 2 and r[1]:
            out.append(f"{r[0]} = {r[1][:70]}")
        elif r and r[0]:
            out.append(r[0][:70])
    return " · ".join(out)


def parse(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    num = re.match(r"ADR-(\d+)", path.name)
    title = lines[0].lstrip("# ").strip() if lines else path.stem
    title = re.sub(r"^ADR-\d+\s*[.—\-]\s*", "", title)      # 'ADR-001 — …' / 'ADR-015. …'
    m = STATUS.search(text)
    rec = {"번호": f"ADR-{num.group(1)}" if num else path.stem, "제목": title,
           "파일": path.name, "상태": m.group(1).strip() if m else "",
           "결정": "", "기각": ""}
    for i, ln in enumerate(lines):
        h = ln.strip()
        if rec["결정"] == "" and re.fullmatch(r"#+\s*결정.*", h):
            rec["결정"] = first_pairs(lines, i + 1)
            if not rec["결정"]:
                body = [x.strip() for x in lines[i + 1:i + 8] if x.strip() and not x.startswith("#")]
                rec["결정"] = re.sub(r"[*`]+", "", body[0])[:100] if body else ""
        # 절 제목이 ADR마다 다르다: '기각한 대안' / '검토한 대안' / '검토했지만 택하지 않은 것'
        if rec["기각"] == "" and h.startswith("#") and re.search(
                r"기각|검토한\s*대안|택하지\s*않은|대안", h):
            cells = [c for c in first_cells(lines, i + 1) if c != "—"]
            rec["기각"] = " · ".join(cells[:3])
    return rec


def wrap(s: str, n: int) -> str:
    out, line = [], ""
    for word in str(s).split():
        if len(line) + len(word) + 1 > n:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    out.append(line)
    return "\n".join(out[:3])


def draw(rows: list[dict], part: int, total: int) -> None:
    S.use_style()
    head = ["ADR", "무엇을 정했나", "결정", "기각한 대안", "상태"]
    widths = [0.072, 0.235, 0.345, 0.268, 0.08]
    fig, ax = plt.subplots(figsize=(13.2, 0.62 * len(rows) + 1.5))
    ax.axis("off")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, len(rows) + 1.4)
    xs = [sum(widths[:i]) for i in range(len(widths))]
    y0 = len(rows) + 0.5
    for x, h in zip(xs, head):
        ax.text(x + 0.006, y0, h, fontsize=9.5, fontweight="bold", color=S.INK, va="center")
    ax.plot([0, 1], [y0 - 0.4, y0 - 0.4], color=S.INK, linewidth=1.1)
    for i, r in enumerate(rows):
        y = len(rows) - 1 - i + 0.5
        if i % 2 == 0:
            ax.axhspan(y - 0.45, y + 0.45, color="#FAFAFB", zorder=0)
        cells = [r["번호"], wrap(r["제목"], 26), wrap(r["결정"] or "—", 46),
                 wrap(r["기각"] or "—", 34), r["상태"] or "—"]
        for x, c, w in zip(xs, cells, widths):
            ax.text(x + 0.006, y, c, fontsize=7.6, color=S.INK, va="center",
                    linespacing=1.35)
        ax.plot([0, 1], [y - 0.45, y - 0.45], color=S.PALE, linewidth=0.7)
    ax.set_title(f"의사결정 기록 — 결정 · 기각한 대안 · 상태  ({part}/{total})",
                 fontsize=12, loc="left", pad=12)
    S.save(fig, f"09_ADR_부록표_{part}", title=f"⑨ ADR 부록 표 ({part}/{total})",
           inputs=["docs/decisions/ADR-*.md"], n={"ADR": len(rows)},
           reading="어떤 선택을 왜 했고 무엇을 버렸는지 — 질의응답에서 펴 놓는 장이다.")


def main(argv=None) -> int:
    argparse.ArgumentParser(description="⑨ ADR 부록 표").parse_args(argv)
    files = sorted(p for p in DEC_DIR.glob("ADR-*.md"))
    rows = [parse(p) for p in files]
    parts = [rows[i:i + ROWS_PER_FIG] for i in range(0, len(rows), ROWS_PER_FIG)]
    for i, part in enumerate(parts, 1):
        draw(part, i, len(parts))

    md = ["# ⑨ ADR 부록 표 — 결정 · 기각한 대안 · 상태", "",
          f"`docs/decisions/`의 ADR {len(rows)}건을 읽어 만든 표입니다 "
          "(`src/analysis/figures/fig09_adr_table.py`). 손으로 옮겨 적지 않습니다 — "
          "ADR이 바뀌면 다시 돌리면 됩니다.", "",
          "| ADR | 무엇을 정했나 | 결정 | 기각한 대안 | 상태 |", "|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| [{r['번호']}](../../docs/decisions/{r['파일']}) | {r['제목']} "
                  f"| {r['결정'] or '—'} | {r['기각'] or '—'} | {r['상태'] or '—'} |")
    out = S.OUT_DIR / "09_ADR_부록표.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"[figures] 저장 {out.relative_to(S.REPO)}  (ADR {len(rows)}건)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
