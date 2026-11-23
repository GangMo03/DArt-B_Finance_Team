#!/usr/bin/env python3
"""팀이 라벨링한 질문을 실제 질문 해석 API로 평가한다."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "agent"))

import interpret as IP  # noqa: E402
import llm as LLM  # noqa: E402

FIELDS = {"intent", "company", "type", "detail", "field", "topic", "sector", "n", "order"}


def cases(path: Path) -> list[dict]:
    rows, ids = [], set()
    for line_no, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict):
            raise ValueError(f"{line_no}행은 JSON 객체여야 합니다.")
        key, question, expected = (row.get(k) for k in ("id", "question", "expected"))
        if not isinstance(key, str) or not key or key in ids or not isinstance(question, str) or not question.strip():
            raise ValueError(f"{line_no}행의 ID와 질문을 확인하세요.")
        if not isinstance(expected, dict) or not set(expected) <= FIELDS or not isinstance(expected.get("intent"), str) or expected["intent"] not in IP.INTENTS:
            raise ValueError(f"{line_no}행의 기대 의도 또는 평가 항목을 확인하세요.")
        normalized = IP.validate(expected)
        for field in expected.keys() - {"intent", "company"}:
            if expected[field] != normalized[field]:
                raise ValueError(f"{line_no}행의 기대값({field})을 확인하세요.")
        if expected.get("company") and not normalized["corp"]:
            raise ValueError(f"{line_no}행의 정답 기업을 찾을 수 없습니다.")
        rows.append({"id": key, "question": question, "expected": {
            "corp" if k == "company" else k: normalized["corp" if k == "company" else k] for k in expected}})
        ids.add(key)
    if not rows:
        raise ValueError("평가하려면 팀이 검토한 질문이 한 문항 이상 필요합니다.")
    return rows


def evaluate(rows: list[dict], predict) -> dict:
    results, fields = [], Counter()
    for row in rows:
        pred = predict(row["question"])
        expected = row["expected"]
        matches = {k: pred is not None and pred.get(k) == v for k, v in expected.items()}
        for key, correct in matches.items():
            fields[key, "total"] += 1
            fields[key, "correct"] += correct
        results.append({"id": row["id"], "expected": expected, "predicted": pred,
                        "matches": matches, "joint_match": all(matches.values())})
    n = len(results)
    return {"total": n, "model_unavailable_or_invalid": sum(r["predicted"] is None for r in results),
            "intent_accuracy": fields["intent", "correct"] / n,
            "joint_accuracy": sum(r["joint_match"] for r in results) / n,
            "fields": {k: {"correct": fields[k, "correct"], "total": fields[k, "total"]}
                       for k in sorted({key for key, _ in fields})}, "results": results}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--provider", choices=tuple(LLM.MODELS))
    ap.add_argument("--model")
    args = ap.parse_args()
    try:
        rows = cases(args.input)
        provider, model = LLM.resolve(args.provider, args.model)
        if not LLM.probe(provider)["ready"]:
            raise ValueError("해설 공급자의 SDK와 로컬 API 키를 준비하세요.")
    except (ValueError, OSError, LLM.LLMUnavailable) as err:
        ap.error(str(err))
    result = evaluate(rows, lambda question: IP.interpret(question, provider=provider, model=model))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"provider": provider, "model": model, **result}, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    print(f"{result['total']}문항 · 의도 {result['intent_accuracy']:.1%} · 범위 포함 {result['joint_accuracy']:.1%} · "
          f"호출 실패·형식 오류 {result['model_unavailable_or_invalid']}건")
    return 0 if result["model_unavailable_or_invalid"] < result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
