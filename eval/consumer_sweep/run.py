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
import re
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
    ap.add_argument("--dialogs-only", action="store_true", help="이어지는 대화(손 + 생성)만 점검")
    a = ap.parse_args(argv)
    if A.readiness():
        print(A.readiness(), "→", A.COMMAND)
        return 2
    if a.dialogs_only:
        return 1 if dialogs(verbose=a.all) + generated_dialogs(verbose=a.all) else 0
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
    off_dialogs = generated_dialogs(verbose=a.all)
    return 1 if failed or wrong or broken or off or off_dialogs else 0


BROKEN = ("에 해당하는 기업을 최종 목록", "기업을 특정하지 못했어요", GENERIC)


def _turns(dialog: list[str]):
    """화면(app.py)과 같은 순서로 대화를 돈다 — 해석은 final_agent.resolve_turn 하나. (prompt, query, part, 답 또는 예외) 를 낸다."""
    last = active = prev_query = last_list = None
    for prompt in dialog:
        query, _ = A.resolve_turn(prompt, prev_query, last, active, global_prefix="전체 기업 기준", last_list=last_list)
        parts = A.split_asks(query)
        out = []
        for part in parts:
            try:
                ans = A.answer(part, use_llm=False)
            except Exception as exc:  # noqa: BLE001
                ans = exc
            out.append((part, ans))
            if not isinstance(ans, Exception):
                last = ans
                if len(ans.evidence) > 1:
                    last_list = ans
        prev_query = parts[-1]
        active = A.company_in(parts[-1]) or A.company_in(query) or active
        yield prompt, query, out


def dialogs(verbose: bool = False) -> int:
    """이어지는 대화(dialogs.json, 손으로 쓴 8개) — 막연한 되묻기·모르는 기업 되묻기·예외가 나오면 깨진 턴으로 센다."""
    import json
    broken = turns = 0
    for dialog in json.loads((Path(__file__).parent / "dialogs.json").read_text(encoding="utf-8")):
        for prompt, query, out in _turns(dialog):
            turns += 1
            for part, ans in out:
                bad = isinstance(ans, Exception) or any(b in ans.text for b in BROKEN)
                broken += bad
                if verbose or bad:
                    shown = f"{type(ans).__name__}" if isinstance(ans, Exception) else f"{ans.kind} | {ans.text[:110]}"
                    print(f"{'XX ' if bad else 'OK '} {prompt!r} → {part!r}\n     {shown}")
    print(f"이어지는 대화 {turns}턴 · 깨진 턴 {broken}")
    return broken


def generated_dialogs(verbose: bool = False) -> int:
    """생성 대화(dialogs_generated.json, generate_dialogs.py) — 턴마다 기대(답 종류·기업·공시 종류·꼭 들어갈 말)와 맞춘다.
    예외·막연한 되묻기·'‘그러면’에 해당하는 기업…' 같은 되묻기는 기대와 상관없이 어긋남. 어긋난 턴 수를 돌려준다."""
    import json
    path = Path(__file__).parent / "dialogs_generated.json"
    if not path.exists():
        print("생성 대화 없음 — python eval/consumer_sweep/generate_dialogs.py")
        return 0
    names = dict(A.load().companies[["name", "stock"]].itertuples(index=False, name=None))
    off = n = 0
    for dialog in json.loads(path.read_text(encoding="utf-8")):
        before = before_list = None                       # 앞 턴의 마지막 답·마지막 목록 — 'n번째 공시' 판정용
        for turn, (prompt, query, out) in zip(dialog, _turns([t["q"] for t in dialog])):
            n += 1
            exp = {"kinds": turn.get("kinds") or [x for x in ("이벤트반응", "기업공시반응", "사실조회", "확인불가", "되묻기", "용어설명")],
                   **{k: turn[k] for k in ("corp", "type", "say") if k in turn}}
            if "text" in turn:
                exp["say"] = [turn["text"]]
            why = []
            for part, ans in out:
                if isinstance(ans, Exception):
                    why.append(f"EXC {type(ans).__name__}: {ans}")
                elif hit := next((b for b in BROKEN if b in ans.text), None):
                    why.append(f"깨진 되묻기({hit[:12]}…)")
            if not why:
                checks = []
                for _, ans in out:
                    c = _check(ans, exp, names)
                    corp = (ans.stats or {}).get("corp_name")
                    c = [x for x in c if not (x.startswith("기업 ") and corp == exp.get("corp"))]
                    checks.append(c)
                why = [] if any(not c for c in checks) else checks[0]
            answers = [a for _, a in out if not isinstance(a, Exception)]
            last = answers[-1] if answers else None
            if not why and last is not None:
                rows = len(((last.stats or {}).get("final_result") or {}).get("rows") or [])
                text = " ".join([last.text, last.note or ""])
                if turn.get("any") and not any(w in text for w in turn["any"]):
                    why.append(f"기간 {turn['any'][0]} 없음")
                if turn.get("rows") and last.kind == "사실조회" and rows not in (turn["rows"], 0) and \
                        not re.search(r"모두\s*[\d,]+건", last.text):
                    why.append(f"{turn['rows']}건을 물었는데 {rows}건")
                total = re.search(r"모두\s*([\d,]+)건", last.text)
                if turn.get("min_rows") and rows < turn["min_rows"] and not (total and int(total[1].replace(",", "")) == rows):
                    why.append(f"전부를 물었는데 {rows}건")
                if turn.get("parts") and len(out) != turn["parts"]:
                    why.append(f"요구 {turn['parts']}개인데 {len(out)}개로 나눔")
                if (k := turn.get("nth")) and before is not None:
                    ref = before if len(before.evidence) > 1 or before_list is None else before_list
                    want = [e["rcept_no"] for e in ref.evidence]
                    got = {e["rcept_no"] for e in last.evidence}
                    if len(want) >= k and want[k - 1] not in got:
                        why.append(f"{k}번째 공시({want[k - 1]})가 아님")
            before = last or before
            if last is not None and len(last.evidence) > 1:
                before_list = last
            off += bool(why)
            if verbose or why:
                shown = "\n     ".join(f"{p} → " + (type(x).__name__ if isinstance(x, Exception) else f"{x.kind} | {x.text[:110]}")
                                       for p, x in out)
                print(f"{'XX ' if why else 'OK '} {prompt}\n     {shown}" + (f"\n     >>> {'; '.join(why)}" if why else ""))
    print(f"생성 대화 {n}턴 · 어긋남 {off}")
    return off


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
