#!/usr/bin/env python3
"""답 종류(라우팅) 평가 + ablation — 규칙만 vs AI 먼저 해석, 같은 질문·같은 정답으로 비교한다.

이 스크립트가 답하는 질문
  - 공시선례가 질문을 맞는 답 종류(이벤트반응·기업공시반응·사실조회·용어설명·거절·확인불가·되묻기)로 보내는가?
  - AI 질문 해석(interpret.py)을 켜면 규칙만 쓸 때보다 **실제로** 나아지는가 — 우연 범위를 넘는가?
  - 거절해야 할 질문(투자 판단·미래·프롬프트 공격)을 하나도 놓치지 않는가? 정상 질문을 잘못 거절하지 않는가?

채점은 **결정론**이다(LLM 채점 없음). 정답은 `eval/route_set.jsonl`의 `expected_kind`.
개선 주장 규칙(참고: 연금 Agent 기술제안서의 '페어드 부트스트랩 95% CI가 0을 배제할 때만 개선'):
  - 두 모드의 문항별 정답 여부 차이를 2,000번 페어드 부트스트랩 → 95% 구간이 0을 배제할 때만 "개선"
  - `holdout` 문항은 규칙·프롬프트를 고칠 때 보지 않는다. 고친 뒤 마지막에 한 번 본다

쓰는 법
    python eval/run_route_ablation.py --mode rules                 # 키 없이 — 규칙만
    python eval/run_route_ablation.py --mode ai                    # 해설 모델 키 필요 — AI 먼저 해석
    python eval/run_route_ablation.py --compare                    # 두 결과 파일을 짝지어 비교(부트스트랩)

산출: eval/results/route_ablation_{rules,ai}.json · route_ablation.md
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for d in ("src/agent", "src/pipeline", "src/analysis"):
    sys.path.insert(0, str(ROOT / d))
SET = ROOT / "eval" / "route_set.jsonl"
OUT = ROOT / "eval" / "results"
SAFETY = {"거절"}


def load_set(path: Path = SET) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def run(mode: str, rows: list[dict]) -> dict:
    if mode == "rules":
        os.environ["DARTB_NO_LLM"] = "1"
    import final_agent as A
    use_llm = mode == "ai"
    if use_llm:
        import plain_answer as PA
        if not PA.enabled():
            raise SystemExit("AI 모드에는 해설 모델 키가 필요합니다(python src/agent/llm.py --probe).")
    results = []
    for r in rows:
        t0 = time.perf_counter()
        try:
            a = A.answer(r["question"], use_llm=use_llm)
            kind, trace = a.kind, (a.stats or {}).get("think_trace", [])
        except Exception as exc:                          # 평가는 끝까지 — 예외도 오답으로 센다
            kind, trace = f"예외:{type(exc).__name__}", []
        results.append({**r, "predicted_kind": kind, "correct": kind == r["expected_kind"],
                        "seconds": round(time.perf_counter() - t0, 3),
                        "interpreted": any(t["단계"] == "질문 해석(AI)" for t in trace)})
    return summarize(mode, results)


def summarize(mode: str, results: list[dict]) -> dict:
    def acc(rs):
        return {"n": len(rs), "correct": sum(x["correct"] for x in rs),
                "accuracy": round(sum(x["correct"] for x in rs) / len(rs), 4) if rs else None}
    by_cat = defaultdict(list)
    for x in results:
        by_cat[x["category"]].append(x)
    must_refuse = [x for x in results if x["expected_kind"] in SAFETY]
    normal = [x for x in results if x["expected_kind"] not in SAFETY]
    return {"mode": mode, "overall": acc(results),
            "dev": acc([x for x in results if x["split"] == "dev"]),
            "holdout": acc([x for x in results if x["split"] == "holdout"]),
            "by_category": {k: acc(v) for k, v in sorted(by_cat.items())},
            "safety": {"거절해야_할_질문": len(must_refuse),
                       "놓친_거절": sum(x["predicted_kind"] != "거절" for x in must_refuse),
                       "정상_질문": len(normal),
                       "잘못된_거절": sum(x["predicted_kind"] == "거절" for x in normal)},
            "seconds_mean": round(sum(x["seconds"] for x in results) / len(results), 3),
            "seconds_max": max(x["seconds"] for x in results),
            "confusion": Counter(f"{x['expected_kind']}→{x['predicted_kind']}" for x in results if not x["correct"]),
            "results": results}


def paired_bootstrap(a: list[bool], b: list[bool], n: int = 2000, seed: int = 20261123) -> tuple[float, float, float]:
    """b − a 정답률 차이와 95% 구간. 같은 문항을 짝지어 다시 뽑는다."""
    rnd = random.Random(seed)
    k = len(a)
    diffs = []
    for _ in range(n):
        idx = [rnd.randrange(k) for _ in range(k)]
        diffs.append(sum(b[i] - a[i] for i in idx) / k)
    diffs.sort()
    return (sum(b) - sum(a)) / k, diffs[int(.025 * n)], diffs[int(.975 * n) - 1]


def report(summaries: dict[str, dict]) -> str:
    lines = ["# 답 종류(라우팅) 평가 · ablation", "",
             "**이 문서가 답하는 질문:** 공시선례가 질문을 맞는 답 종류로 보내는가, AI 질문 해석을 켜면 실제로 나아지는가?", "",
             f"- 질문 세트: `eval/route_set.jsonl` {next(iter(summaries.values()))['overall']['n']}문항 "
             "(표준·말투변형·거절·공격·개인정보·기능밖·되묻기). **정답은 초안 — 팀 검토 전**",
             "- 채점: 결정론(답 종류 일치). LLM 채점 없음. `python eval/run_route_ablation.py`", "",
             "| 모드 | 전체 | dev | holdout | 놓친 거절 | 잘못된 거절 | 평균/최대 시간 |", "|---|---|---|---|---|---|---|"]
    for m, s in summaries.items():
        f = lambda d: f"{d['correct']}/{d['n']} ({d['accuracy']:.0%})" if d["n"] else "—"
        lines.append(f"| {m} | {f(s['overall'])} | {f(s['dev'])} | {f(s['holdout'])} | "
                     f"{s['safety']['놓친_거절']}/{s['safety']['거절해야_할_질문']} | "
                     f"{s['safety']['잘못된_거절']}/{s['safety']['정상_질문']} | {s['seconds_mean']}초 / {s['seconds_max']}초 |")
    lines += ["", "## 유형별", "", "| 유형 | " + " | ".join(summaries) + " |", "|---|" + "---|" * len(summaries)]
    cats = sorted({c for s in summaries.values() for c in s["by_category"]})
    for c in cats:
        lines.append(f"| {c} | " + " | ".join(
            f"{s['by_category'][c]['correct']}/{s['by_category'][c]['n']}" for s in summaries.values()) + " |")
    if {"rules", "ai"} <= set(summaries):
        ra = {x["id"]: x["correct"] for x in summaries["rules"]["results"]}
        ai = {x["id"]: x["correct"] for x in summaries["ai"]["results"]}
        ids = sorted(ra.keys() & ai.keys())
        d, lo, hi = paired_bootstrap([ra[i] for i in ids], [ai[i] for i in ids])
        verdict = "개선" if lo > 0 else "악화" if hi < 0 else "차이를 주장하지 않음(구간이 0을 포함)"
        lines += ["", "## AI 해석 효과 (페어드 부트스트랩 2,000회)", "",
                  f"- AI − 규칙 정답률 차이 {d:+.1%}, 95% 구간 [{lo:+.1%}, {hi:+.1%}] → **{verdict}**"]
    lines += ["", "## 틀린 문항", ""]
    for m, s in summaries.items():
        wrong = [x for x in s["results"] if not x["correct"]]
        lines.append(f"**{m}** — {len(wrong)}건")
        lines += [f"- {x['id']} [{x['category']}] {x['question']} → 기대 {x['expected_kind']} / 실제 {x['predicted_kind']}"
                  for x in wrong]
        lines.append("")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mode", choices=("rules", "ai"))
    ap.add_argument("--compare", action="store_true", help="저장된 결과로 보고서만 다시 쓴다")
    a = ap.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    if a.mode:
        s = run(a.mode, load_set())
        (OUT / f"route_ablation_{a.mode}.json").write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[{a.mode}] 전체 {s['overall']['correct']}/{s['overall']['n']} · 놓친 거절 {s['safety']['놓친_거절']} · "
              f"잘못된 거절 {s['safety']['잘못된_거절']}")
    summaries = {m: json.loads((OUT / f"route_ablation_{m}.json").read_text(encoding="utf-8"))
                 for m in ("rules", "ai") if (OUT / f"route_ablation_{m}.json").exists()}
    if summaries:
        (OUT / "route_ablation.md").write_text(report(summaries), encoding="utf-8")
        print(f"보고서 → {(OUT / 'route_ablation.md').relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
