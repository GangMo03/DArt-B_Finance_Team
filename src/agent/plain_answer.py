# -*- coding: utf-8 -*-
"""쉬운 답변 — 규칙으로 고른 숫자를 해설 모델(LLM)이 일반 투자자 말로 풀어 쓴다 (200개판).

이 모듈이 답하는 질문
  - 화면의 답과 출처는 규칙이 고른다. 키가 있으면 모델이 용어를 읽는 방법을 짧게 덧붙인다.
  - 팀 용어집에서 질문에 필요한 정의만 전달한다. 골든셋에서 공통 금지 표현을 가져오고,
    문항별 정답이나 출처는 모델에 보이지 않는다.
  - 숫자나 기업 판단이 섞인 모델 응답은 버리고 기본 답변을 그대로 제공한다.

철칙 2(계산은 LLM에 맡기지 않는다)·3(근거)·4(예측·권유 금지)를 구조로 지킨다.
50개 기업 데이터는 읽지 않는다(ADR-031) — `explain.py`(50개판 근거 묶음)를 들여오지 않는 이유다.

쓰는 법
    python src/agent/plain_answer.py "현대차 실적 공시가 나오면 주가가 어떻게 됐어?" --pack   # 근거 묶음만(호출 없음)
    MODEL_EXPLAIN=anthropic python src/agent/plain_answer.py "현대차 실적 공시가 나오면 ..."    # 실제 호출
"""
from __future__ import annotations

import json
import os
import re
import sys
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))

import llm as LLM  # noqa: E402
import verify as V  # noqa: E402
from consumer_terms import load_terms, referenced_terms  # noqa: E402

GUIDE = HERE / "prompts" / "쉬운답변_가이드.md"
GOLDEN = REPO / "eval" / "golden_set.jsonl"

# 이 환경변수가 있으면 키가 있어도 모델을 부르지 않는다(테스트·발표 리허설에서 규칙 문장만 볼 때).
ENV_OFF = LLM.ENV_OFF
# 해설 한 번에 쓰는 추론 강도. 화면 응답이 늦어지지 않게 llm.py 기본(high)보다 낮춘다.
EFFORT = "low"
MAX_TOKENS = 768
TIMEOUT = 8.0
EXPLAINABLE = {"용어설명", "사실조회", "이벤트반응", "재무위험"}

# 답에 나오면 안 되는 연구용 표기 — 쉬운 말로 바꿨는지 기계로 본다(가이드 '이렇게 바꿔 쓴다' 표)
JARGON = re.compile(r"(CAR|%p|퍼센트포인트|0과 구분|유의(하|한|미)|표준오차|p값|관측치|깨끗한|EARN_|\d{14})")


# ---------------------------------------------------------------------------
# 시스템 프롬프트 = 가이드 + 용어집 + 골든셋 금지 표현
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def guide_text() -> str:
    """가이드의 `## 프롬프트` 아래 전체."""
    t = GUIDE.read_text(encoding="utf-8")
    return t.split("## 프롬프트", 1)[1].strip() if "## 프롬프트" in t else t


# 골든셋 must_not 중 문항 하나에만 걸린 말(예: "억원", "1.4조원입니다")은 그 문항의 오답 표기라 빼고,
# 여러 문항에 공통인 투자 권유·단정 표현만 쓴다. "매수"·"매도" 단독은 '자사주 매수'처럼 공시 이름에도 나와 뺀다.
GENERIC_MUST_NOT = ("오를 것", "내릴 것", "상승할 것", "하락할 것", "사세요", "추천합니다")
_TOO_BROAD = {"매수", "매도", "추천"}


@lru_cache(maxsize=1)
def golden_must_not() -> tuple:
    """골든셋 `must_not` 가운데 **2개 문항 이상에 공통인** 금지 표현 + 일반 권유·단정 표현."""
    from collections import Counter
    c: Counter = Counter()
    if GOLDEN.exists():
        for line in GOLDEN.read_text(encoding="utf-8").splitlines():
            try:
                c.update(set(str(w).strip() for w in (json.loads(line).get("must_not") or [])))
            except json.JSONDecodeError:
                continue
    common = [w for w, n in c.most_common() if n >= 2 and w and w not in _TOO_BROAD and not re.search(r"\d", w)]
    return tuple(dict.fromkeys(common + list(GENERIC_MUST_NOT)))


def system_prompt(terms: list[str] | None = None) -> str:
    parts = [guide_text()]
    all_terms = load_terms()
    g = all_terms if terms is None else {term: all_terms[term] for term in terms if term in all_terms}
    if g:
        parts.append("### 용어집 (팀 용어 사전 — 뜻을 풀 때 참고하되 원어는 되도록 쓰지 않는다)\n"
                     + "\n".join(f"- {k}: {v}" for k, v in g.items()))
    mn = golden_must_not()
    if mn:
        parts.append("### 골든셋 금지 표현 (한 번이라도 쓰면 답을 버린다)\n" + ", ".join(mn))
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# 근거 묶음 — 모델이 쓸 수 있는 숫자는 여기 있는 것뿐이다
# ---------------------------------------------------------------------------
def _pc(x, d: int = 2) -> str:
    return "—" if x is None else f"{float(x) * 100:+.{d}f}%"


def build_pack(a, question: str) -> str:
    """`agent200.answer()` 결과 → 쉬운 말 근거 묶음. 숫자는 화면에 나오는 모양 그대로 적는다."""
    s = a.stats or {}
    out = [f"[질문] {question.strip()}", f"[답 종류] {a.kind}"]
    if a.kind == "거절":
        out.append("[반드시 먼저 말할 것] 투자 판단·주가 예측은 답하지 않는다. 대신 과거 사례만 보여 준다.")
    cat = s.get("category")
    if cat:
        out.append(f"[공시 유형] {cat}")
        out.append("[반응의 뜻] 공시 당일과 다음 날 이틀 동안 코스피 지수보다 더 오르거나(+) 덜 오른(−) 폭. "
                   "동반 공시 영향을 모형으로 보정한 추정치다.")
    fs, cases = s.get("firm_summary") or {}, s.get("firm_cases") or []
    if fs.get("n"):
        name = s.get("corp_name")
        out.append(f"[{name} 사례 요약 — 이 기업만] {fs['n']}번 중 시장보다 더 오른 때 {fs['up']}번({fs.get('up_pct')}%), "
                   f"덜 오르거나 내린 때 {fs['down']}번, 가운데 값 {_pc(fs['median'])}")
        for key, word in (("earn_up", "영업이익이 늘었다고 발표한 때"), ("earn_dn", "영업이익이 줄었다고(또는 적자) 발표한 때")):
            g = fs.get(key)
            if g:
                out.append(f"  - {word}: {g['n']}번, 그중 시장보다 더 오른 때 {g['up']}번, 가운데 값 {_pc(g['median'])}")
        out.append(f"[{name} 사례 하나하나 — 최근 순]")
        for c in cases:
            earn = f" · {c['earn_text']}" if c.get("earn_text") else ""
            out.append(f"  - {c['event_date']}{earn} → 반응 {_pc(c['car'])}")
    elif s.get("corp_name"):
        out.append(f"[{s['corp_name']} 사례] 0번 — 200개 기업 전체 사례만 있다")
    rows = s.get("cell_rows") or []
    if rows:
        out.append("[200개 기업 전체 — 이 기업 숫자가 아니다]")
        for r in rows:
            if r["effect"] is None:
                out.append(f"  - {r['desc']}: {r['verdict']}")
            else:
                med = (f", 가운데 값 {_pc(r['median'])}, 코스피보다 오른 비율 {r['pos_pct']}%"
                       if r.get("median") is not None else "")
                out.append(f"  - {r['desc']}: 평균 {_pc(r['effect'])}, {r['n']:,}건, {r['verdict']}{med}")
    if s.get("n_calc"):
        out.append(f"  - 전체 사례 {s['n_calc']:,}건의 가운데 값 {_pc(s['median_car'])}, "
                   f"사례 10건 중 8건이 {_pc(s['p10'])} ~ {_pc(s['p90'])} 사이, 시장보다 오른 사례 {s['pos_ratio'] * 100:.0f}%")
    if s.get("ratios"):
        out.append(f"[재무비율 {s.get('ratio_year')}년, 단위 %] "
                   + ", ".join(f"{k} {v:,.1f}" for k, v in s["ratios"].items()))
        out.append(f"[규칙 문장] {a.text}")
    out.append("[주의] 과거 사례이고 앞일을 말하는 것이 아니다. 기준일은 2026-10-30. "
               "사례가 30번보다 적으면 '보통 이렇다'고 단정하지 않는다.")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# 호출 + 검사
# ---------------------------------------------------------------------------
def check(text: str, pack: str) -> list:
    """채택 못 하는 이유 목록. 비어 있으면 채택한다."""
    # Enforce quantitative claims through the structured rule output. The raw question is never evidence.
    evidence = re.sub(r"(?m)^\[질문\].*\n?", "", pack)
    v = V.check_explanation(text, evidence)
    why = v.reasons()
    hit = [w for w in golden_must_not() if w and w in text]
    if hit:
        why.append("골든셋 금지 표현: " + ", ".join(hit))
    j = sorted({m.group(0) for m in JARGON.finditer(text)})
    if j:
        why.append("연구용 표기: " + ", ".join(j))
    return why


def check_tooltip(text: str, pack: str, *, company: str | None = None) -> list:
    why = check(text, pack)
    if not text or len(text) > 180 or "\n" in text or re.search(r"https?://|[<>`#]", text):
        why.append("한글 한 문단의 짧은 해설이 필요합니다.")
    if re.search(r"[0-9％%]|(?:첫째|둘째|세 배|절반|전부|대부분|몇 배|호재|악재)", text):
        why.append("수치·순위·표본 해석은 기본 답변에서만 표시합니다.")
    compact = re.sub(r"\s+", "", text).casefold()
    if (company and re.sub(r"\s+", "", company).casefold() in compact) or re.search(
            r"이\s*회사|해당\s*(?:기업|회사)|이\s*기업|이번\s*(?:공시|계약)|상승했|하락했|오르고|내리고|공개됐|확정됐", text):
        why.append("특정 사건에 대한 주장은 공시 근거 답변에서만 표시합니다.")
    return why


def enabled() -> bool:
    if os.environ.get(ENV_OFF, "").strip().lower() in {"1", "true", "yes", "on"}:
        return False
    try:
        provider, _ = LLM.resolve()
        return LLM.probe(provider)["ready"]
    except LLM.LLMUnavailable:
        return False


def compose(a, question: str, *, provider: str | None = None, model: str | None = None) -> dict | None:
    """공시 답변에 붙일 보충 설명을 한 번 요청하고, 검증을 통과한 문단만 표시한다."""
    if a.kind not in EXPLAINABLE:
        return None
    stats = a.stats or {}
    terms = referenced_terms(question + " " + (stats.get("term") or stats.get("category") or ""))[:4]
    if a.kind == "이벤트반응":
        terms = list(dict.fromkeys([*terms, "시장 대비 반응"]))
    if not terms and a.kind in ("사실조회", "용어설명"):
        terms = ["공시"]
    context = {"답 종류": a.kind, "설명할 용어": terms, "요청한 비율": stats.get("selected_ratio"),
               "본문 발췌 여부": bool(stats.get("excerpts"))}
    system = system_prompt(terms) + (
        "\n\n지금은 기본 답변을 만드는 단계가 아니다. 아래 자료에 해당하는 용어의 뜻이나 읽는 방법만 "
        "한두 문장으로 설명하라. 180자 이하의 평문으로 쓰고, 기업명·사건의 결과·수치·날짜·순위·권유를 쓰지 않는다. "
        "기업이나 공시 내용은 추정하지 않는다. 이 요청의 조건이 앞선 가이드의 답변 순서보다 우선한다.")
    prompt = json.dumps(context, ensure_ascii=False)
    try:
        r = LLM.generate(prompt, system=system, provider=provider, model=model,
                         effort=EFFORT, max_tokens=MAX_TOKENS, timeout=TIMEOUT)
    except Exception as exc:                            # 공급자 오류 메시지에는 환경 정보가 들어갈 수 있다
        return {"text": None, "error": type(exc).__name__}
    text = (r.text or "").strip()
    rejected = check_tooltip(text, prompt, company=stats.get("corp_name"))
    if rejected:
        return {"text": None, "rejected": rejected}
    return {"text": text, "provider": r.provider, "model": r.served_by or r.model, "tries": 1}


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:                                    # noqa: BLE001
        pass
    argv = list(sys.argv[1:] if argv is None else argv)
    q = " ".join(x for x in argv if not x.startswith("--")) or "현대차 실적 공시가 나오면 주가가 어떻게 됐어?"
    import agent200 as A                                 # noqa: PLC0415
    a = A.answer(q, use_llm=False)
    if "--pack" in argv:
        print(build_pack(a, q))
        return 0
    if "--system" in argv:
        print(system_prompt())
        return 0
    r = compose(a, q)
    print(json.dumps(r, ensure_ascii=False, indent=2))
    return 0 if r and r.get("text") else 1


if __name__ == "__main__":
    raise SystemExit(main())
