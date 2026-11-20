# -*- coding: utf-8 -*-
"""발표 그림을 전부 다시 만들고 **목록표**를 쓴다.

왜 목록표가 필요한가: 슬라이드에 그림만 남으면 반년 뒤에 "이 숫자 어디서 나왔지"에
답할 수 없다. 그림마다 **생성 스크립트·입력 파일·n·핵심 한 줄 해석**을
`presentation/figures/그림목록.md`에 모은다. 각 그림의 `_meta/<이름>.json`을 읽어
만들기 때문에 **손으로 옮겨 적지 않는다.**

실행
    python src/analysis/figures/make_all.py                 # 전부
    python src/analysis/figures/make_all.py --only 03 10    # 번호로 고르기
    python src/analysis/figures/make_all.py --index-only    # 목록표만 다시 쓰기

`fig02_spec_curve.py`는 패널을 두 번 다시 만들어서 몇 분 걸린다.
`--only`로 빼거나 `--skip-공개일`을 쓰면 짧아진다.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import style as S

SCRIPTS = [
    ("01", "fig01_flow.py", "분석 흐름도"),
    ("02", "fig02_spec_curve.py", "강건성 — 명세 곡선"),
    ("03", "fig03_heatmap.py", "가족 × 부채비율 3분위 히트맵"),
    ("04", "fig04_caar_paths.py", "가족별 CAAR 경로"),
    ("05", "fig05_placebo.py", "플라시보 — 모형 비교"),
    ("06", "fig06_coverage.py", "2026 커버리지"),
    ("07", "fig07_contract_size.py", "계약 규모별 반응 (탐색적)"),
    ("08", "fig08_agent_eval.py", "에이전트 평가표"),
    ("09", "fig09_adr_table.py", "ADR 부록 표"),
    ("10", "fig10_duration.py", "유형별 지속기간"),
]


def write_index() -> Path:
    metas = []
    for f in sorted(S.META_DIR.glob("*.json")):
        try:
            metas.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    lines = [
        "# 발표용 그림 목록",
        "",
        "> **이 문서가 답하는 질문**: 어떤 그림이 있고, 각 그림은 **어느 스크립트가 "
        "어느 파일에서 몇 건으로** 만들었으며, 한 줄로 어떻게 읽는가?",
        "",
        "`python src/analysis/figures/make_all.py`가 다시 쓴다. **손으로 고치지 않는다.**",
        "",
        "- 스크립트: `src/analysis/figures/` · 그림: `presentation/figures/`",
        "- 숫자는 전부 **정본 산출물**(`analysis_market_adj/` 등)에서 읽는다 — 그림이 계산하지 않는다(철칙 2)",
        "- 색은 **회색 계열만** 쓴다. 한국 시장에서 빨강은 상승, 파랑은 하락을 뜻해 "
        "부호를 색으로 칠하면 결론을 먼저 주게 된다",
        "",
        "| 그림 | 제목 | 생성 스크립트 | 입력 | n | 한 줄 해석 |",
        "|---|---|---|---|---|---|",
    ]
    for m in metas:
        n = m.get("n")
        n_text = (", ".join(f"{k} {v:,}" if isinstance(v, int) else f"{k} {v}"
                            for k, v in n.items()) if isinstance(n, dict)
                  else f"{n:,}" if isinstance(n, int) else str(n))
        if len(n_text) > 110:
            n_text = n_text[:107] + "…"
        lines.append(
            f"| [`{m['파일']}`]({m['파일']}) | {m.get('제목', '')} "
            f"| `{m.get('생성_스크립트', '')}` "
            f"| {' + '.join(f'`{x}`' for x in m.get('입력_파일', []))} "
            f"| {n_text} | {m.get('읽는_법', '')} |")
    lines += [
        "",
        "## 그림에 남는 것",
        "",
        "각 그림 **아래 한 줄**에 생성 스크립트·입력 파일·n이 찍혀 있다. 슬라이드에 "
        "붙여 넣은 뒤에도 출처가 그림에 남아 있어야 질의응답에서 \"그 숫자 어디서 "
        "나왔습니까\"에 답할 수 있다. 같은 내용이 `_meta/<이름>.json`에도 있다.",
        "",
        "## 다시 만들기",
        "",
        "```bash",
        "python src/analysis/figures/make_all.py              # 전부",
        "python src/analysis/figures/make_all.py --only 03 10 # 번호로",
        "```",
        "",
        "`fig02`는 이벤트 패널을 두 번 다시 만들어서 몇 분 걸린다 "
        "(`--skip-공개일`로 줄일 수 있다). 임시로 만든 폴더는 끝나고 지운다 — "
        "**정본 산출물 폴더는 건드리지 않는다.**",
    ]
    out = S.OUT_DIR / "그림목록.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="발표 그림 전체 생성")
    ap.add_argument("--only", nargs="*", help="번호 (예: 03 10)")
    ap.add_argument("--index-only", action="store_true", help="목록표만 다시 쓴다")
    ap.add_argument("--data")
    a, rest = ap.parse_known_args(argv)

    if not a.index_only:
        todo = [s for s in SCRIPTS if not a.only or s[0] in a.only]
        fail = []
        for num, name, title in todo:
            path = HERE / name
            if not path.exists():
                print(f"[{num}] {title} — 스크립트가 아직 없습니다 ({name}). 건너뜁니다")
                continue
            print(f"\n=== [{num}] {title}  ({name})")
            cmd = [sys.executable, "-u", str(path), *(["--data", a.data] if a.data else []), *rest]
            r = subprocess.run(cmd)
            if r.returncode != 0:
                fail.append(num)
        if fail:
            print(f"\n실패: {', '.join(fail)}")

    out = write_index()
    print(f"\n[figures] 목록표 {out.relative_to(S.REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
