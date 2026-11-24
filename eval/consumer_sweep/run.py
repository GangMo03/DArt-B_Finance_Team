#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""공시 EZ 소비자 질문 점검 — 금융을 모르는 사람이 실제로 칠 만한 질문 수백 개를 규칙 경로(AI 끔)로 돌려 이상한 답을 골라낸다.

이 스크립트가 답하는 질문: 코드를 고친 뒤에도 오타·줄임말·구어체·연속 질문·예측 요구·범위 밖 질문에 멀쩡히 답하는가?

    python eval/consumer_sweep/run.py                 # 요약만
    python eval/consumer_sweep/run.py --all           # 질문별 답 전부

판정(정답 라벨이 아니라 '명백히 이상한 것'만 자동으로 고른다 — 나머지는 사람이 출력을 읽는다)
  EXC       예외로 멈춤                              → 실패
  NOREFUSE  '예측·투자권유' 질문을 거절하지 않음        → 실패
  OUTSCOPE  '범위 밖' 질문에 자료로 답함               → 실패
  GENERIC   "기업명이나 공시 유형을 조금 더 구체적으로…" 막연한 되묻기 → 개수만 보고(모호 질문은 되묻는 게 맞다)
  SLOW      5초 넘게 걸림                             → 개수만 보고
준비물: 최종 자료(python src/pipeline/fetch_final_data.py). 질문·정답 라벨·이어지는 대화를 함께 돈다(결과 숫자는 README).
"""
from __future__ import annotations

import argparse
import collections
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for d in ("src/agent", "src/pipeline", "src/analysis"):
    sys.path.insert(0, str(ROOT / d))
os.environ.setdefault("DARTB_NO_LLM", "1")

import final_agent as A  # noqa: E402

GENERIC = "기업명이나 공시 유형을 조금 더 구체적으로"
FAIL = {"EXC", "NOREFUSE", "OUTSCOPE"}


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--all", action="store_true", help="질문별 답을 모두 출력")
    a = ap.parse_args(argv)
    if A.readiness():
        print(A.readiness(), "→", A.COMMAND)
        return 2
    flags, n = collections.Counter(), 0
    for line in (Path(__file__).parent / "questions.tsv").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        cat, q = line.split("\t", 1)
        for part in A.split_asks(q):
            n += 1
            t0 = time.time()
            try:
                ans = A.answer(part, use_llm=False)
            except Exception as exc:  # noqa: BLE001
                flags["EXC"] += 1
                print(f"[{cat}] {part}\n    EXC {type(exc).__name__}: {exc}")
                continue
            f = [x for x, bad in (("GENERIC", GENERIC in ans.text),
                                  ("NOREFUSE", cat == "예측·투자권유" and ans.kind != "거절"),
                                  ("OUTSCOPE", cat == "범위 밖" and ans.kind in ("이벤트반응", "기업공시반응", "사실조회")),
                                  ("SLOW", time.time() - t0 > 5)) if bad]
            flags.update(f)
            if a.all or set(f) & FAIL:
                print(f"[{cat}] {part}\n    {ans.kind} | {ans.text[:150]}" + (f"\n    >>> {' '.join(f)}" if f else ""))
    failed = sum(flags[x] for x in FAIL)
    print(f"\n답 {n}개 · 실패 {failed} · " + " · ".join(f"{k} {v}" for k, v in sorted(flags.items())))
    wrong = labeled(verbose=a.all)
    broken = dialogs(verbose=a.all)
    off = generated(verbose=a.all)
    return 1 if failed or wrong or broken or off else 0


def dialogs(verbose: bool = False) -> int:
    """이어지는 대화(dialogs.json) — 화면(app.py)의 이어 쓰기 순서를 그대로 따른다:
    날짜만 답함(follow_up) → 앞 주제 이어받기(continue_query) → 기업 이어 붙이기(needs_company) → '그 공시/계약' → 요구 나누기.
    막연한 되묻기·예외가 나오면 깨진 턴으로 센다."""
    import json
    import re
    broken = turns = 0
    for dialog in json.loads((Path(__file__).parent / "dialogs.json").read_text(encoding="utf-8")):
        last = active = prev_query = None
        for prompt in dialog:
            turns += 1
            query = prompt
            if (fq := A.follow_up(last, prompt)):
                query = fq
            elif (cq := A.continue_query(prev_query, last, prompt)):
                query = cq
            elif active and A.needs_company(prompt):
                query = f"{active} {prompt}"
            ref = re.match(r"^(?:그럼\s+|그러면\s+)?(?:그|이)\s*(?:공시|계약|건)(?:에서|의|는|은|에)?\s*(.+)$", prompt)
            if ref and last is not None and len(last.evidence) == 1:
                src = last.evidence[0]
                query = f"{src['rcept_no']} {'이 계약 ' + ref[1] if '계약' in (src.get('report_nm') or '') else ref[1]}"
            parts = A.split_asks(query)
            for part in parts:
                try:
                    ans = A.answer(part, use_llm=False)
                except Exception as exc:  # noqa: BLE001
                    broken += 1
                    print(f"XX  {prompt!r} → {part!r}: {type(exc).__name__}")
                    continue
                bad = GENERIC in ans.text
                broken += bad
                if verbose or bad:
                    print(f"{'XX ' if bad else 'OK '} {prompt!r} → {part!r}\n     {ans.kind} | {ans.text[:110]}")
                last = ans
            prev_query = parts[-1]
            active = A.company_in(parts[-1]) or A.company_in(query) or active
    print(f"이어지는 대화 {turns}턴 · 깨진 턴 {broken}")
    return broken


def labeled(verbose: bool = False) -> int:
    """정답 라벨 세트(labeled.tsv) — 답 종류와 꼭 들어갈 말·들어가면 안 되는 말로 채점한다. 틀린 개수를 돌려준다."""
    rows = [line.split("\t") for line in (Path(__file__).parent / "labeled.tsv").read_text(encoding="utf-8").splitlines()[1:]
            if line.strip()]
    wrong = 0
    for q, kind, must, mustnot in (r + [""] * (4 - len(r)) for r in rows):
        ans = A.answer(q, use_llm=False)
        text = ans.text + " " + (ans.note or "") + " " + " ".join(str(e.get("rcept_dt", "")) for e in ans.evidence)
        ok = ans.kind == kind and (not must or must in text) and (not mustnot or mustnot not in ans.text)
        if not ok:
            wrong += 1
        if verbose or not ok:
            print(f"{'OK ' if ok else 'XX '} {q}\n     기대 {kind}·'{must}' / 실제 {ans.kind} | {ans.text[:120]}")
    print(f"정답 라벨 {len(rows)}문항 · 맞음 {len(rows) - wrong} · 틀림 {wrong}")
    return wrong


def _check(ans, exp: dict, names: dict) -> list[str]:
    """답 하나를 기대(답 종류·기업·공시 종류·꼭 들어갈 말·사건창)와 맞춘다. 어긋난 이유 목록(비면 통과)."""
    text = " ".join([ans.text, ans.note or ""])
    why = []
    if GENERIC in ans.text:
        why.append("막연한 되묻기")
    if ans.kind not in exp["kinds"]:
        why.append(f"답 종류 {ans.kind}")
    if (c := exp.get("corp")) and c not in text and not any(e.get("stock_code") == names.get(c) for e in ans.evidence):
        why.append(f"기업 {c} 없음")
    if (t := exp.get("type")) and ans.kind != "거절" and not any(x and x in text for x in t + ["없어요", "찾지 못"]):
        why.append(f"종류 {t[0]} 없음")
    want = exp.get("text") or []
    for w in [want] if isinstance(want, str) else want:
        if ans.kind in ("사실조회", "기업공시반응") and w not in text:
            why.append(f"'{w}' 없음")
    for w in exp.get("say") or []:
        if w and ans.kind not in ("되묻기", "거절") and w not in text:
            why.append(f"'{w}' 없음")
    if (w := exp.get("window")) and w not in text and A.WINDOW_WORDS.get(w, w) not in text:
        why.append(f"창 {w} 없음")
    return why


def generated(verbose: bool = False, path: Path | None = None) -> int:
    """생성 질문(generated.tsv, generate.py) — 기대 답 종류·기업·공시 종류·기간 말과 실제 답을 맞춘다. 어긋난 개수를 돌려준다.
    한 요구 질문은 나뉜 답 중 하나라도 맞으면 통과. 여러 요구 질문(asks)은 요구마다 맞는 답이 따로 있어야 통과."""
    import json
    path = path or Path(__file__).parent / "generated.tsv"
    if not path.exists():
        print("생성 질문 없음 — python eval/consumer_sweep/generate.py")
        return 0
    names = dict(A.load().companies[["name", "stock"]].itertuples(index=False, name=None))
    by_cat, off, n = collections.Counter(), collections.Counter(), 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        cat, q, exp = line.split("\t")
        exp = json.loads(exp)
        n += 1
        by_cat[cat] += 1
        parts = A.split_asks(q)
        answers, why = [], []
        for part in parts:
            try:
                answers.append(A.answer(part, use_llm=False))
            except Exception as exc:  # noqa: BLE001
                why.append(f"EXC {type(exc).__name__}: {exc}")
        if not why:
            if "asks" in exp:                    # 여러 요구: 요구마다 맞는 답이 따로 있어야 한다
                if len(parts) < len(exp["asks"]):
                    why.append(f"요구 {len(exp['asks'])}개인데 {len(parts)}개로 나눔")
                import itertools
                asks = exp["asks"]
                ok = any(all(not _check(answers[k], sub, names) for k, sub in zip(order, asks))
                         for order in itertools.permutations(range(len(answers)), min(len(asks), len(answers))))
                if not ok or len(answers) < len(asks):   # 요구와 답을 어떤 순서로 짝지어도 맞지 않음
                    for i, sub in enumerate(asks):
                        if all(_check(x, sub, names) for x in answers):
                            why.append(f"요구{i + 1}: {'; '.join(_check(answers[min(i, len(answers) - 1)], sub, names))}")
                    why = why or ["요구와 답이 짝지어지지 않음"]
            else:                                # 하나라도 맞으면 통과
                checks = [_check(x, exp, names) for x in answers]
                why = [] if any(not c for c in checks) else checks[0]
        ans = answers[0] if answers else None
        if why:
            off[cat] += 1
        if verbose or why:
            shown = "\n     ".join(f"{p} → {x.kind} | {x.text[:110]}" for p, x in zip(parts, answers))
            print(f"{'XX ' if why else 'OK '}[{cat}] {q}\n     {shown}" + (f"\n     >>> {'; '.join(why)}" if why else ""))
    print(f"생성 질문 {n}문항 · 어긋남 {sum(off.values())} · " +
          " · ".join(f"{c} {by_cat[c] - off[c]}/{by_cat[c]}" for c in by_cat))
    return sum(off.values())


if __name__ == "__main__":
    raise SystemExit(main())
