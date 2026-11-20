# -*- coding: utf-8 -*-
"""⑧ 에이전트 평가표 — 골든셋 경로별 결과와 **거절·확인 불가 정확도**.

**좋아 보이게 만들지 않는다.** 지금 점수는 낮고, 낮은 이유가 에이전트가 아니라
**채점 입력(수치 묶음 미제출)**에 있다. 그 구분을 그림 안에 적는다 — 발표에서
"정답 0건"만 보이면 질문이 거기서 멈춘다.

읽는 수치 (`eval/results/README.md`가 정한 정본)
  - 본 채점: `eval/results/20261116_agent_verified.md` (verified 33문항)
  - 정책 채점: `eval/results/20261116_agent_policy.md` (거절·확인 불가 10문항)
  - 경로(type)는 `eval/golden_set.jsonl`에서 붙인다

**일반 LLM 비교는 미측정이다.** 그림에 "미측정"이라고 적고 빈 칸으로 둔다
(없는 숫자를 만들지 않는다 — 철칙 6).

실행: python src/analysis/figures/fig08_agent_eval.py
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import style as S

REPO = S.REPO
VERIFIED = REPO / "eval" / "results" / "20261116_agent_verified.md"
POLICY = REPO / "eval" / "results" / "20261116_agent_policy.md"
GOLDEN = REPO / "eval" / "golden_set.jsonl"

ROW = re.compile(r"^\|\s*([a-z]+-\d+)\s*\|\s*([a-z_]+)\s*\|\s*(.*?)\s*\|\s*$")
STATES = ["correct", "incorrect", "manual_review", "invalid_input"]
STATE_KO = {"correct": "정답", "incorrect": "오답", "manual_review": "수동 검토 대기",
            "invalid_input": "입력 오류"}
# 농도만 다르게 — 색으로 좋다/나쁘다를 말하지 않는다
STATE_COLOR = {"correct": S.INK, "incorrect": "#9AA0A8",
               "manual_review": S.FAINT, "invalid_input": S.PALE}


def read_md(path: Path) -> dict:
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = ROW.match(line)
        if m and m.group(2) in STATES:
            rows[m.group(1)] = {"status": m.group(2), "cause": m.group(3)}
    return rows


def main(argv=None) -> int:
    argparse.ArgumentParser(description="⑧ 에이전트 평가표").parse_args(argv)
    ver, pol = read_md(VERIFIED), read_md(POLICY)
    types = {}
    for line in GOLDEN.read_text(encoding="utf-8").splitlines():
        if line.strip():
            g = json.loads(line)
            types[g["id"]] = g.get("type", "기타")

    routes = {}
    for rid, r in ver.items():
        t = types.get(rid, "기타")
        routes.setdefault(t, {s: 0 for s in STATES})[r["status"]] += 1
    order = sorted(routes, key=lambda t: -sum(routes[t].values()))

    # incorrect의 정체 — 수치 묶음 미제출인지 근거누락인지
    miss_num = sum(1 for r in ver.values()
                   if r["status"] == "incorrect" and "(없음)" in r["cause"])
    miss_cite = sum(1 for r in ver.values()
                    if r["status"] == "incorrect" and "근거누락" in r["cause"]
                    and "(없음)" not in r["cause"])
    pol_cnt = {s: sum(1 for r in pol.values() if r["status"] == s) for s in STATES}

    S.use_style()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.6, 4.3),
                                   gridspec_kw={"width_ratios": [1.5, 1]})
    y = np.arange(len(order))
    left = np.zeros(len(order))
    for s in STATES:
        vals = np.array([routes[t][s] for t in order], float)
        if vals.sum() == 0:
            continue
        ax1.barh(y, vals, left=left, color=STATE_COLOR[s], edgecolor="white",
                 linewidth=0.8, height=0.55, label=STATE_KO[s])
        for yi, (v, l) in enumerate(zip(vals, left)):
            if v:
                ax1.text(l + v / 2, yi, f"{int(v)}", ha="center", va="center",
                         fontsize=8.5, color="white" if s == "correct" else S.INK)
        left += vals
    ax1.set_yticks(y, [f"{t}  ({sum(routes[t].values())}문항)" for t in order], fontsize=9)
    ax1.invert_yaxis()
    ax1.set_xlabel("문항 수")
    ax1.set_title("골든셋 경로별 채점 결과 (verified 33문항)", fontsize=11)
    ax1.legend(loc="lower right", fontsize=8)

    # 오른쪽 — 정책(거절·확인 불가)과 일반 LLM 비교
    ax2.axis("off")
    ax2.set_xlim(0, 1)
    ax2.set_ylim(0, 1)
    ax2.set_title("거절·확인 불가 정확도", fontsize=11)
    ax2.text(0.5, 0.86, "집계 전", ha="center", fontsize=26,
             fontweight="bold", color=S.INK)
    ax2.text(0.5, 0.74, f"정책 {len(pol)}문항 — 자동 정답 {pol_cnt['correct']}건 · "
             f"오답 {pol_cnt['incorrect']}건 ·\n수동 검토 대기 {pol_cnt['manual_review']}건",
             ha="center", fontsize=9, color=S.MID, linespacing=1.6)
    ax2.text(0.5, 0.60, "채점 규칙의 지문과 에이전트 문장이 달라\n자동 판정이 서지 않았습니다. "
             "**거절을 못 했다는 뜻이\n아닙니다** — 아직 세지 않았다는 뜻입니다.",
             ha="center", fontsize=8.5, color=S.MID, linespacing=1.6)
    ax2.axhline(0.47, color=S.FAINT, linewidth=0.9)
    ax2.text(0.5, 0.37, "일반 LLM 비교", ha="center", fontsize=10,
             fontweight="bold", color=S.INK)
    ax2.text(0.5, 0.24, "미측정", ha="center", fontsize=18, color=S.MID)
    ax2.text(0.5, 0.10, "같은 골든셋을 외부 LLM에 돌린 기록이 없습니다.\n"
             "없는 숫자를 만들지 않습니다.", ha="center", fontsize=8,
             color=S.MID, linespacing=1.6)

    fig.suptitle("공시 에이전트 평가 — 2026-11-16 실측", y=0.99, fontsize=12,
                 fontweight="bold", color=S.INK)
    fig.tight_layout(rect=(0, 0.20, 1, 0.94))
    fig.text(0.005, 0.015,
             f"**'정답 0건'을 '다 틀렸다'로 읽으면 안 된다.** 오답 "
             f"{sum(r['status'] == 'incorrect' for r in ver.values())}건의 정체는 "
             f"수치 묶음 미제출 {miss_num}건 + 근거누락 {miss_cite}건이다. 앞쪽은 채점 입력을 "
             f"만드는 쪽(run_agent_predictions.py)이 항목명→metric 매핑을 아직 안 넘겨서이고, "
             f"에이전트는 values를 이미 구조화해 낸다(결정 A-3 대기).\n"
             f"수동 검토 대기는 아직 정답으로도 오답으로도 세지 않는다. 정본: eval/results/README.md",
             fontsize=7.5, color=S.MID, va="bottom", linespacing=1.6)

    S.save(fig, "08_에이전트_평가표", title="⑧ 에이전트 평가표",
           inputs=["eval/results/20261116_agent_verified.md",
                   "eval/results/20261116_agent_policy.md", "eval/golden_set.jsonl"],
           n={"verified 문항": len(ver), "정책 문항": len(pol)},
           note="2026-11-16 실측",
           reading="아직 점수를 말할 단계가 아니다 — 오답의 대부분이 채점 입력(수치 묶음 미제출) 때문이고, 거절 10문항은 자동 판정이 서지 않아 집계 전이다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
