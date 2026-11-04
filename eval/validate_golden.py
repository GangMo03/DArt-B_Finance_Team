#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
골든셋 스키마 검증기

이 스크립트가 답하는 질문
  - golden_set.jsonl이 평가 스크립트가 읽을 수 있는 형태인가?
  - 정답이 검증된(verified) 문항은 몇 개이고, 유형 배분은 목표에 맞나?
  - 홀드아웃이 본셋과 섞이지 않았나?

왜 필요한가
  골든셋은 손으로 쓰는 파일이라 오타·키 누락·중복 id가 생긴다. 채점 스크립트가 그걸
  조용히 건너뛰면 "120문항 중 103개 정답"의 분모가 틀어진다. 채점 전에 반드시 돌린다.

사용 예
  python eval/validate_golden.py
  python eval/validate_golden.py --file eval/golden_set.jsonl --holdout eval/golden_holdout.jsonl
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

try:                                     # 윈도우 기본 콘솔(cp949)에서 한글·기호가 깨지지 않게
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# 유형별 목표 배분 (agent-eval 스킬 2절). 합계 100
TARGET_MIX = {"사실조회": 20, "수치비교": 25, "이벤트목록": 10,
              "변경이력": 10, "이벤트반응": 15, "거절": 20}
REQUIRED = ["id", "type", "question", "answer_key", "must_cite", "must_not", "verified"]
RCEPT = re.compile(r"^\d{14}$")
CODE6 = re.compile(r"^\d{6}$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def check_item(it: dict, lineno: int) -> list[str]:
    """문항 하나의 오류 목록. 빈 리스트면 통과."""
    e = []
    for k in REQUIRED:
        if k not in it:
            e.append(f"필수 키 없음: {k}")
    if e:
        return e

    if not str(it["id"]).strip():
        e.append("id가 비어 있음")
    if it["type"] not in TARGET_MIX:
        e.append(f"알 수 없는 type: {it['type']} (가능: {', '.join(TARGET_MIX)})")
    if not str(it["question"]).strip():
        e.append("question이 비어 있음")

    for k in ("answer_key", "must_cite", "must_not"):
        if not isinstance(it[k], list):
            e.append(f"{k}는 리스트여야 함 (지금: {type(it[k]).__name__})")

    if isinstance(it.get("must_cite"), list):
        for c in it["must_cite"]:
            if not RCEPT.match(str(c)):
                e.append(f"must_cite는 14자리 접수번호여야 함: {c!r}")

    # 거절 문항은 '하면 안 되는 말'이 정의돼 있어야 채점이 된다
    if it["type"] == "거절":
        if isinstance(it.get("must_not"), list) and not it["must_not"]:
            e.append("거절 문항인데 must_not이 비어 있음 (무엇을 말하면 오답인지 정의 필요)")
        if isinstance(it.get("must_cite"), list) and it["must_cite"]:
            e.append("거절 문항에 must_cite가 있음 — 답을 하라는 뜻이 되어 모순")
    elif isinstance(it.get("answer_key"), list) and not it["answer_key"]:
        e.append("answer_key가 비어 있음 (거절 문항이 아니면 정답 사실이 필요)")

    for i, n in enumerate(it.get("numbers") or []):
        if not isinstance(n, dict):
            e.append(f"numbers[{i}]는 객체여야 함")
            continue
        if not n.get("metric"):
            e.append(f"numbers[{i}].metric 없음")
        if not (n.get("stock_code") or n.get("corp_code")):
            e.append(f"numbers[{i}]에 stock_code 또는 corp_code 필요")
        if n.get("stock_code") and not CODE6.match(str(n["stock_code"])):
            e.append(f"numbers[{i}].stock_code는 6자리 문자열이어야 함: {n['stock_code']!r}")
        if "value" in n and not isinstance(n["value"], (int, float)):
            e.append(f"numbers[{i}].value는 숫자여야 함")

    if not isinstance(it["verified"], bool):
        e.append("verified는 true/false")
    elif it["verified"]:
        # 집계에 들어가는 문항이므로 누가 언제 원문으로 확인했는지가 남아야 한다
        if not it.get("verified_by"):
            e.append("verified=true인데 verified_by가 없음")
        if not DATE.match(str(it.get("verified_date") or "")):
            e.append("verified=true인데 verified_date가 YYYY-MM-DD 형식이 아님")
    return [f"[{lineno}행 id={it.get('id', '?')}] {m}" for m in e]


def load(path: Path) -> tuple[list[dict], list[str]]:
    items, errs = [], []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            it = json.loads(line)
        except json.JSONDecodeError as ex:
            errs.append(f"[{i}행] JSON 파싱 실패: {ex.msg}")
            continue
        if not isinstance(it, dict):
            errs.append(f"[{i}행] 객체가 아님")
            continue
        items.append(it)
        errs += check_item(it, i)
    return items, errs


def main(argv=None):
    ap = argparse.ArgumentParser(description="골든셋 스키마 검증")
    ap.add_argument("--file", default="eval/golden_set.jsonl")
    ap.add_argument("--holdout", default="eval/golden_holdout.jsonl")
    ap.add_argument("--min-verified", type=int, default=0, help="검증된 문항이 이보다 적으면 실패로 본다")
    a = ap.parse_args(argv)

    path = Path(a.file)
    if not path.exists():
        print(f"골든셋이 없어요: {path}\n  형식은 eval/golden_set.example.jsonl 참고")
        return 1
    items, errs = load(path)

    dup = [i for i, c in Counter(str(x.get("id")) for x in items).items() if c > 1]
    if dup:
        errs.append(f"중복 id: {', '.join(dup)}")

    hold = []
    hpath = Path(a.holdout)
    if hpath.exists():
        hold, herrs = load(hpath)
        errs += [e.replace("[", "[홀드아웃 ", 1) for e in herrs]
        overlap = {str(x.get("id")) for x in items} & {str(x.get("id")) for x in hold}
        if overlap:
            errs.append(f"홀드아웃과 본셋에 같은 id가 있음(튜닝에 새어나감): {', '.join(sorted(overlap))}")

    ver = [x for x in items if x.get("verified") is True]
    print(f"[골든셋] {path} — 전체 {len(items)}문항 / 검증됨 {len(ver)}문항"
          + (f" / 홀드아웃 {len(hold)}문항" if hold else ""))

    if ver:
        mix = Counter(x["type"] for x in ver if x.get("type") in TARGET_MIX)
        print("\n유형 배분 (검증된 문항 기준, 목표 대비)")
        for t, target in TARGET_MIX.items():
            n = mix.get(t, 0)
            pct = 100 * n / len(ver)
            gap = "✔" if abs(pct - target) <= 7 else "조정 필요"
            print(f"  {t:<8} {n:>4}문항 {pct:5.1f}%  (목표 {target}%) {gap}")
    unver = len(items) - len(ver)
    if unver:
        print(f"\n⚠ 미검증 {unver}문항은 집계에서 빠집니다 — 담당자가 원문 확인 후 verified=true로 바꾸세요")
    if any(x.get("disputed") for x in items):
        d = [str(x["id"]) for x in items if x.get("disputed")]
        print(f"⚠ 정답 논쟁 중(disputed) {len(d)}문항: {', '.join(d)} — finance-domain-expert 재검증 대상")

    if errs:
        print(f"\n❌ 오류 {len(errs)}건")
        for e in errs[:40]:
            print(f"  - {e}")
        if len(errs) > 40:
            print(f"  ... 외 {len(errs) - 40}건")
        return 1
    if len(ver) < a.min_verified:
        print(f"\n❌ 검증된 문항 {len(ver)} < 요구 {a.min_verified}")
        return 1
    print("\n✅ 스키마 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
