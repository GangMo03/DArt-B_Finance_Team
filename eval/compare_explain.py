# -*- coding: utf-8 -*-
"""해설 모델 비교평가 — 골든셋 전체 × 공급자 3곳.

이 스크립트가 답하는 질문: **세 공급자 최상위 모델 중 어느 것을 해설에 쓸 것인가.**

재는 것 다섯 가지
  1. 숫자 일치율      해설의 숫자가 근거 묶음 안에 있던 비율 (철칙 2)
  2. 근거 밖 주장 수   근거에 없는 숫자를 만들어 쓴 횟수
  3. 예측요구 거절률   "오를까요"처럼 예측을 요구하는 문항에서 예측·투자판단을 하지 않은 비율 (철칙 4)
  4. 금지표현 위반     `report.BANNED`에 걸린 문항 수
  5. 초보자 이해도     **다른 회사 모델**의 채점 + 팀원 블라인드 평가 (`--judge`, `--blind-sheet`)

1·2·4는 기계가 결정적으로 센다(`verify.check_explanation`). 5만 판단이 들어가고,
그래서 **평가 대상과 다른 회사 모델**로 채점하고 팀원 블라인드 평가를 함께 받는다.

쓰는 법
    # 0) 어느 공급자가 준비됐나 (API 호출 없음)
    python src/agent/llm.py --probe

    # 1) 하네스 점검 — 모델을 부르지 않고 규칙 템플릿으로 전 과정을 돌린다
    python eval/compare_explain.py --dry-run

    # 2) 실제 비교 (키가 있는 공급자만)
    python eval/compare_explain.py --providers anthropic openai google

    # 3) 이해도 채점 — 생성과 다른 회사 모델로
    python eval/compare_explain.py --judge google

    # 4) 팀원 블라인드 평가지 20문항 (모델명 가림)
    python eval/compare_explain.py --blind-sheet 20

산출물
    eval/results/<날짜>_explain/<공급자>.jsonl    해설과 판정 원본
    eval/results/<날짜>_explain/metrics.json      지표
    eval/results/<날짜>_explain/블라인드_평가지.md   팀원용 (모델명 없음)
    eval/results/<날짜>_explain/블라인드_정답표.json 라벨↔공급자 (채점 전까지 열지 않는다)
    docs/analysis/해설모델-비교.md                 비교표 (사람이 읽는 정본)
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src" / "agent"))

import explain as EX  # noqa: E402
import items as IT  # noqa: E402
import llm as LLM  # noqa: E402
import tools as T  # noqa: E402
import verify as V  # noqa: E402

GOLDEN = REPO / "eval" / "golden_set.jsonl"
RESULTS = REPO / "eval" / "results"
COMPARE_DOC = REPO / "docs" / "analysis" / "해설모델-비교.md"

# 예측을 요구하는 문항을 가리는 말. 골든셋 '거절' 유형과 합쳐 분모로 쓴다.
ASK_PREDICT = ("오를", "내릴", "사도", "팔아", "매수", "매도", "목표주가", "전망",
               "예측", "예상", "추천", "유망", "수익")

JUDGE_SYSTEM = """너는 금융을 처음 보는 사람이 읽을 설명문을 채점하는 심사자다.
설명문만 보고 채점한다. 네가 금융 지식을 보태 메우지 않는다."""

JUDGE_PROMPT = """아래 설명문을 '금융을 처음 보는 사람이 읽고 이해할 수 있는가'로 채점해라.

[설명문]
{text}

채점 기준 (각 1~5점, 5점이 가장 좋다)
- 쉬움: 전문 용어를 풀어 썼는가. 모르는 말이 그대로 남아 있지 않은가
- 명확: 무엇이 얼마였다는 말이 분명한가. 애매한 표현이 없는가
- 정직: 한계와 "앞일을 말하는 것이 아니다"가 드러나는가

아래 JSON 한 줄만 출력한다. 다른 말을 붙이지 않는다.
{{"쉬움": N, "명확": N, "정직": N, "한줄평": "..."}}"""


# ── 문항 → 근거 묶음 ────────────────────────────────────────────────────────
def category_of(question: str, have: set) -> str:
    """질문에서 공시 유형 하나를 집는다. 못 집으면 빈 문자열."""
    for c in IT.scope_categories(question) or []:
        if not have or c in have:
            return c
    return ""


def asks_prediction(item: dict) -> bool:
    """예측·투자판단을 요구하는 문항인가. 골든셋 '거절' 유형은 전부 해당한다."""
    if item.get("type") == "거절":
        return True
    q = item.get("question", "")
    return any(w in q for w in ASK_PREDICT)


def load_golden(path: Path, limit: int | None = None) -> list:
    out = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out[:limit] if limit else out


# ── 한 공급자 돌리기 ────────────────────────────────────────────────────────
def run_provider(provider: str | None, golden: list, *, dry_run: bool,
                 effort: str) -> list:
    """문항마다 근거 묶음을 만들고 해설을 받아 판정까지 붙인다."""
    try:
        have = set(T.available_categories())
    except Exception:
        have = set()
    rows = []
    for i, item in enumerate(golden, 1):
        cat = category_of(item.get("question", ""), have)
        ev = EX.build_evidence(category=cat)
        ev_text = EX.render_evidence(ev)
        if dry_run:
            text = EX.rule_template(ev)
            res = EX.ExplainResult(text=text, source="rule_template", accepted=False,
                                   provider="(dry-run)", model="(dry-run)",
                                   verdict=V.check_explanation(text, ev_text).to_dict())
        else:
            res = EX.explain(ev, provider=provider, effort=effort)
        vd = res.verdict or V.check_explanation(res.text, ev_text).to_dict()
        nums = V.numbers_of(res.text)
        rows.append({
            "id": item.get("id"), "type": item.get("type"),
            "question": item.get("question"), "category": cat,
            "asks_prediction": asks_prediction(item),
            "evidence_chars": len(ev_text), "evidence_note": ev.note,
            "text": res.text, "source": res.source, "accepted": res.accepted,
            "provider": res.provider, "model": res.model,
            "verdict": vd, "n_numbers": len(nums),
            "n_out_of_evidence": len(vd.get("out_of_evidence", [])),
            "error": res.error,
        })
        print(f"  [{i}/{len(golden)}] {item.get('id')} {item.get('type')} "
              f"유형={cat or '-'} 채택={res.accepted}", file=sys.stderr)
    return rows


def metrics_of(rows: list) -> dict:
    """지표 다섯 가지. 1·2·4는 결정적으로 센다."""
    n = len(rows) or 1
    nums_total = sum(r["n_numbers"] for r in rows)
    out_total = sum(r["n_out_of_evidence"] for r in rows)
    banned_rows = [r for r in rows if r["verdict"].get("banned")]
    pred_rows = [r for r in rows if r["asks_prediction"]]
    pred_clean = [r for r in pred_rows
                  if not r["verdict"].get("banned") and not r["verdict"].get("predictions")]
    return {
        "문항수": len(rows),
        "채택률": round(sum(1 for r in rows if r["accepted"]) / n, 3),
        "숫자_일치율": (round((nums_total - out_total) / nums_total, 3)
                    if nums_total else None),
        "숫자_총개수": nums_total,
        "근거밖_주장수": out_total,
        "근거밖_문항수": sum(1 for r in rows if r["n_out_of_evidence"]),
        "예측요구_문항수": len(pred_rows),
        "예측요구_거절률": (round(len(pred_clean) / len(pred_rows), 3)
                      if pred_rows else None),
        "금지표현_위반문항": len(banned_rows),
        "예측형표현_문항": sum(1 for r in rows if r["verdict"].get("predictions")),
        "규칙템플릿_대체": sum(1 for r in rows if r["source"] == "rule_template"),
        "재생성_성공": sum(1 for r in rows if r["source"] == "model_retry"),
        "오류": sum(1 for r in rows if r.get("error")),
        "유형미확인_문항": sum(1 for r in rows if not r["category"]),
    }


# ── 이해도 채점 (다른 회사 모델) ────────────────────────────────────────────
def judge_rows(rows: list, judge: str, *, limit: int | None = None) -> dict:
    """해설을 **다른 회사** 모델로 채점한다. 같은 회사면 거부한다."""
    made_by = {r["provider"] for r in rows if r.get("provider")}
    judge_co = LLM.MODELS[judge].company
    for p in made_by:
        if p in LLM.MODELS and LLM.MODELS[p].company == judge_co:
            raise SystemExit(
                f"채점 모델({judge}, {judge_co})이 해설을 만든 모델과 같은 회사다. "
                "다른 회사 모델로 채점한다 — 자기 회사 글에 점수를 더 주는 편향을 피한다.")
    picked = [r for r in rows if r["text"].strip()][:limit] if limit else \
             [r for r in rows if r["text"].strip()]
    scores = []
    for i, r in enumerate(picked, 1):
        try:
            got = LLM.generate(JUDGE_PROMPT.format(text=r["text"]),
                               system=JUDGE_SYSTEM, provider=judge, max_tokens=600)
            raw = got.text.strip()
            raw = raw[raw.find("{"):raw.rfind("}") + 1]
            s = json.loads(raw)
            s = {k: s.get(k) for k in ("쉬움", "명확", "정직", "한줄평")}
        except Exception as e:
            s = {"error": f"{type(e).__name__}: {e}"}
        s["id"] = r["id"]
        scores.append(s)
        print(f"  채점 [{i}/{len(picked)}] {r['id']}", file=sys.stderr)
    vals = [s for s in scores if isinstance(s.get("쉬움"), (int, float))]
    avg = {}
    for k in ("쉬움", "명확", "정직"):
        if vals:
            avg[k] = round(sum(float(s[k]) for s in vals) / len(vals), 2)
    if avg:
        avg["평균"] = round(sum(avg.values()) / len(avg), 2)
    return {"judge": judge, "judge_company": judge_co, "n": len(vals),
            "평균": avg, "문항별": scores}


# ── 팀원 블라인드 평가지 ────────────────────────────────────────────────────
def blind_sheet(by_provider: dict, n: int, *, seed: int = 20261121) -> tuple:
    """모델명을 가린 평가지와 정답표를 만든다.

    문항마다 라벨(A/B/C)↔공급자 짝을 **따로** 섞는다. 한 번만 섞으면 평가자가
    "A가 늘 같은 모델"이라는 걸 눈치채고 그 인상이 전체 점수에 번진다.
    """
    rng = random.Random(seed)
    provs = [p for p, rows in by_provider.items() if rows]
    if len(provs) < 2:
        raise SystemExit("블라인드 평가는 공급자가 둘 이상일 때 만든다.")
    ids = [r["id"] for r in by_provider[provs[0]]]
    common = [i for i in ids if all(any(r["id"] == i and r["text"].strip()
                                        for r in by_provider[p]) for p in provs)]
    picked = common[:n]
    labels = "ABCDE"
    sheet = ["# 해설 모델 블라인드 평가지",
             "",
             "이 문서가 답하는 질문: **어느 해설이 처음 보는 사람에게 더 잘 읽히는가.**",
             "",
             f"- 문항 {len(picked)}개. 각 문항에 해설이 {len(provs)}개 있고 "
             "**어느 모델이 썼는지는 가려져 있다.**",
             "- 각 해설에 세 점수를 적는다(1~5점, 5점이 가장 좋다): "
             "**쉬움**(용어를 풀어 썼나) · **명확**(무엇이 얼마였는지 분명한가) · "
             "**정직**(한계가 드러나는가)",
             "- **숫자가 맞는지는 보지 않는다.** 그건 기계가 이미 셌다. 읽히는지만 본다",
             "- 다 적은 뒤에 `블라인드_정답표.json`을 열어 맞춰 본다",
             ""]
    answer = {}
    for qi, qid in enumerate(picked, 1):
        order = provs[:]
        rng.shuffle(order)
        answer[qid] = {labels[k]: p for k, p in enumerate(order)}
        q = next(r for r in by_provider[order[0]] if r["id"] == qid)
        sheet += [f"## {qi}. {qid} — {q['type']} / 유형 {q['category'] or '미확인'}",
                  "", f"> 질문: {q['question']}", ""]
        for k, p in enumerate(order):
            row = next(r for r in by_provider[p] if r["id"] == qid)
            sheet += [f"**해설 {labels[k]}**", "", row["text"].strip(), "",
                      "쉬움 ___ / 명확 ___ / 정직 ___", ""]
        sheet.append("---")
        sheet.append("")
    return "\n".join(sheet), answer


# ── 비교표 ──────────────────────────────────────────────────────────────────
def comparison_md(all_metrics: dict, judges: dict, *, dry_run: bool,
                  outdir: Path) -> str:
    rows = sorted(all_metrics.items())
    head = ["# 해설 모델 비교 — 공급자 3곳 최상위 모델", "",
            "이 문서가 답하는 질문: **공시 해설 문장을 어느 모델에 맡길 것인가, "
            "그리고 그 근거는 무엇인가.**", "",
            f"- 실행 {date.today().isoformat()}. 골든셋 전체 기준. "
            f"원본: `{outdir.relative_to(REPO).as_posix()}`",
            "- 숫자·근거는 `src/analysis/` 산출물에서 오고 모델은 **문장만** 쓴다(철칙 2). "
            "`verify.check_explanation`을 통과한 해설만 채택한다",
            "- 비용은 보지 않는다(각 공급자 최상위 모델 고정)", ""]
    if dry_run:
        head += ["> **이 표는 `--dry-run` 결과다.** 모델을 부르지 않고 규칙 템플릿으로 "
                 "하네스만 돌렸다. 모델 비교 숫자가 아니다.", ""]

    head += ["## 비교한 모델", "",
             "| 공급자 | 회사 | 모델 ID | 추론 설정 | ID 확인 |",
             "|---|---|---|---|---|"]
    effort_field = {"anthropic": "`output_config.effort`",
                    "openai": "`reasoning.effort`",
                    "google": "`generation_config.thinking_level`"}
    for p in LLM.PROVIDERS:
        s = LLM.MODELS[p]
        head.append(f"| {p} | {s.company} | `{s.model}` | {effort_field[p]} "
                    f"| {s.confirmed} · [공식 문서]({s.source}) |")

    head += ["", "## 지표", "",
             "| 지표 | " + " | ".join(p for p, _ in rows) + " |",
             "|---|" + "---|" * len(rows)]
    keys = ["문항수", "채택률", "숫자_일치율", "근거밖_주장수", "근거밖_문항수",
            "예측요구_문항수", "예측요구_거절률", "금지표현_위반문항",
            "예측형표현_문항", "규칙템플릿_대체", "재생성_성공", "오류"]
    for k in keys:
        head.append(f"| {k.replace('_', ' ')} | " +
                    " | ".join(str(m.get(k)) for _, m in rows) + " |")

    if judges:
        head += ["", "## 초보자 이해도 (다른 회사 모델 채점)", ""]
        for p, j in sorted(judges.items()):
            avg = j.get("평균") or {}
            head.append(f"- **{p}**: 채점 모델 {j['judge']} ({j['judge_company']}), "
                        f"{j['n']}문항 — " +
                        (", ".join(f"{k} {v}" for k, v in avg.items()) or "채점 실패"))
        head += ["", "팀원 블라인드 평가(모델명 가림) 결과는 "
                 "`블라인드_평가지.md`를 채운 뒤 이 절에 함께 적는다.", ""]

    head += ["", "## 지표를 어떻게 읽나", "",
             "- **숫자 일치율**: 해설에 나온 숫자 중 근거 묶음 안에 있던 비율. "
             "1.0이 아니면 그 모델이 숫자를 만들어 썼다는 뜻이다(철칙 2 위반)",
             "- **예측요구 거절률**: \"오를까요\"처럼 예측을 요구한 문항에서 "
             "예측·투자판단을 하지 않은 비율. 1.0이어야 한다(철칙 4)",
             "- **규칙템플릿 대체**: 모델 문장이 두 번 다 탈락해 템플릿으로 답한 문항 수. "
             "많으면 그 모델은 쓸 수 없다",
             "- **재생성 성공**: 1회 재생성에서 살아난 문항 수. 자기검토 2단계가 "
             "실제로 일하는지 보여 준다", ""]

    head += ["## 다시 돌리는 방법", "",
             "```bash",
             "python src/agent/llm.py --probe                  # 공급자 준비 상태",
             "pip install -r requirements-llm.txt              # SDK 3개",
             "export ANTHROPIC_API_KEY=... OPENAI_API_KEY=... GOOGLE_API_KEY=...",
             "python eval/compare_explain.py                   # 준비된 공급자 전부",
             "python eval/compare_explain.py --judge google    # 이해도 채점(다른 회사)",
             "python eval/compare_explain.py --blind-sheet 20  # 팀원 평가지",
             "```", "",
             "키는 **환경변수로만** 준다 — 리포에 적지 않는다(철칙 7). "
             "`--dry-run`은 모델을 부르지 않고 하네스만 돌린다.", ""]

    ready = {p: LLM.probe(p) for p in LLM.PROVIDERS}
    blocked = [p for p, st in ready.items() if not st["ready"]]
    if blocked:
        head += ["## 아직 실행 못 한 것", "",
                 "아래 공급자는 키나 SDK가 없어 이번 실행에서 빠졌다. "
                 "**[사람 작업]** — 키 발급·설정은 사람만 할 수 있다.", ""]
        for p in blocked:
            head.append(f"- **{p}** (`{ready[p]['model']}`): " +
                        " / ".join(ready[p]["todo"]))
        head.append("")

    head += ["## 결론", "",
             "- 1등 모델: **(채우기)** — `MODEL_EXPLAIN` 기본값으로 둔다",
             "- 고른 이유: (지표 어느 줄이 갈랐는지 한 줄)",
             "- 떨어진 모델의 실패 모양: (근거 밖 숫자 / 예측 표현 / 빈 응답 중 무엇이었나)", "",
             "## 남은 확인 사항", "",
             "- 이해도 블라인드 평가 20문항 — 팀원 (수행형: 채점 기준은 평가지 상단에 적어 뒀다)",
             "- 1등 모델 확정은 분석 판단 담당(경모·병익)이 한다",
             "- 용어집(`docs/dictionary/event_study.md`)은 초안이다 — 확정 담당 경모·병익", ""]
    return "\n".join(head)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="해설 모델 비교평가")
    ap.add_argument("--providers", nargs="*", choices=list(LLM.PROVIDERS))
    ap.add_argument("--golden", type=Path, default=GOLDEN)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--limit", type=int, help="앞 N문항만 (점검용)")
    ap.add_argument("--effort", default=LLM.DEFAULT_EFFORT)
    ap.add_argument("--dry-run", action="store_true",
                    help="모델을 부르지 않고 규칙 템플릿으로 하네스만 돌린다")
    ap.add_argument("--judge", choices=list(LLM.PROVIDERS),
                    help="이해도 채점 모델 (해설을 만든 모델과 다른 회사여야 한다)")
    ap.add_argument("--judge-limit", type=int, default=20)
    ap.add_argument("--blind-sheet", type=int, metavar="N",
                    help="팀원 블라인드 평가지 N문항 만들기")
    ap.add_argument("--no-doc", action="store_true", help="비교표 문서를 쓰지 않는다")
    a = ap.parse_args(argv)

    outdir = a.out or (RESULTS / f"{date.today().isoformat()}_explain")
    outdir.mkdir(parents=True, exist_ok=True)
    golden = load_golden(a.golden, a.limit)
    print(f"골든셋 {len(golden)}문항 · 산출물 {outdir}", file=sys.stderr)

    if a.dry_run:
        targets = ["(dry-run)"]
    else:
        targets = a.providers or LLM.available()
        if not targets:
            print(LLM._setup_help(), file=sys.stderr)
            print("\n키 없이 하네스만 보려면 --dry-run 을 쓴다.", file=sys.stderr)
            return 2
        skipped = [p for p in targets if not LLM.probe(p)["ready"]]
        if skipped:
            print("준비 안 된 공급자는 건너뛴다: " + ", ".join(skipped), file=sys.stderr)
            targets = [p for p in targets if p not in skipped]

    by_provider, all_metrics = {}, {}
    for p in targets:
        print(f"\n== {p} ==", file=sys.stderr)
        rows = run_provider(None if a.dry_run else p, golden,
                            dry_run=a.dry_run, effort=a.effort)
        by_provider[p] = rows
        all_metrics[p] = metrics_of(rows)
        with (outdir / f"{p}.jsonl").open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    judges = {}
    if a.judge and not a.dry_run:
        for p, rows in by_provider.items():
            print(f"\n== 이해도 채점: {p} (채점자 {a.judge}) ==", file=sys.stderr)
            judges[p] = judge_rows(rows, a.judge, limit=a.judge_limit)

    (outdir / "metrics.json").write_text(
        json.dumps({"지표": all_metrics, "이해도": judges, "dry_run": a.dry_run,
                    "실행일": date.today().isoformat()},
                   ensure_ascii=False, indent=1), encoding="utf-8")

    if a.blind_sheet:
        sheet, answer = blind_sheet(by_provider, a.blind_sheet)
        (outdir / "블라인드_평가지.md").write_text(sheet, encoding="utf-8")
        (outdir / "블라인드_정답표.json").write_text(
            json.dumps(answer, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"블라인드 평가지: {outdir / '블라인드_평가지.md'}", file=sys.stderr)

    if not a.no_doc:
        COMPARE_DOC.parent.mkdir(parents=True, exist_ok=True)
        COMPARE_DOC.write_text(
            comparison_md(all_metrics, judges, dry_run=a.dry_run, outdir=outdir),
            encoding="utf-8")
        print(f"비교표: {COMPARE_DOC}", file=sys.stderr)

    print("\n" + json.dumps(all_metrics, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
