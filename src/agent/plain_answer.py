# -*- coding: utf-8 -*-
"""쉬운 답변 — 규칙으로 고른 숫자를 해설 모델(LLM)이 일반 투자자 말로 풀어 쓴다 (200개판).

이 모듈이 답하는 질문
  - 마지막 답 문장을 LLM에게 맡기면서 **숫자가 틀리지 않게** 어떻게 막나?
    → 모델에는 `agent200`이 고른 숫자를 쉬운 말로 정리한 **근거 묶음**만 준다. 답의 모든 숫자를
      `verify.check_explanation`으로 묶음과 대조하고, 어긋나면 1회 다시 쓰게 한 뒤 그래도 안 되면 버린다.
  - "쉽게 쓰라"는 기준은 어디서 오나?
    → `prompts/쉬운답변_가이드.md`(순서·말투·바꿔 쓸 말·예시) + 팀 용어집(`docs/dictionary/`) 첫 문단
      + 골든셋(`eval/golden_set.jsonl`)의 금지 표현(`must_not`)을 합쳐 시스템 프롬프트로 넣는다.
  - 키가 없으면? → 아무것도 부르지 않고 `None`을 돌려준다. 그러면 `agent200`의 규칙 문장이 그대로 나간다.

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

GUIDE = HERE / "prompts" / "쉬운답변_가이드.md"
DICT_DIR = REPO / "docs" / "dictionary"
GOLDEN = REPO / "eval" / "golden_set.jsonl"

# 이 환경변수가 있으면 키가 있어도 모델을 부르지 않는다(테스트·발표 리허설에서 규칙 문장만 볼 때).
ENV_OFF = "DARTB_NO_LLM"
# 해설 한 번에 쓰는 추론 강도. 화면 응답이 늦어지지 않게 llm.py 기본(high)보다 낮춘다.
EFFORT = "medium"
MAX_TOKENS = 1500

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


@lru_cache(maxsize=1)
def glossary() -> dict:
    """`docs/dictionary/*.md`의 `## 용어` 다음 첫 문단(한 줄 정의). explain.load_glossary와 같은 규칙."""
    out = {}
    for p in sorted(DICT_DIR.glob("*.md")):
        term = None
        for line in p.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^##\s+(.+?)\s*$", line)
            if m:
                term = m.group(1)
                continue
            s = line.strip()
            if term and s and not s.startswith(("#", "-", ">", "|")):
                out.setdefault(term, re.sub(r"\*\*|`", "", s))
                term = None
    from consumer_terms import load_terms
    out.update(load_terms())
    return out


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


def system_prompt() -> str:
    parts = [guide_text()]
    g = glossary()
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


def check_tooltip(text: str, pack: str) -> list:
    why = check(text, pack)
    if re.search(r"[0-9％%]|(?:첫째|둘째|세 배|절반|전부|대부분)", text):
        why.append("수치·순위·표본 해석은 기본 답변에서만 표시합니다.")
    return why


def enabled() -> bool:
    if os.environ.get(ENV_OFF):
        return False
    try:
        return bool(os.environ.get(LLM.ENV_CHOICE)) or bool(LLM.available())
    except Exception:                                    # noqa: BLE001
        return False


def compose(a, question: str, *, provider: str | None = None, model: str | None = None) -> dict | None:
    """쉬운 답 한 단락. 검사를 통과하면 dict(text, provider, model, tries), 아니면 None(규칙 문장을 쓴다)."""
    pack = build_pack(a, question)
    system = system_prompt()
    prompt = ("기본 답변 아래에 붙일 용어 해설 한두 문장만 써라. 해당 질문에 도움이 되는 지표의 뜻이나 읽는 방법을 설명한다. "
              "수치·날짜·순위·기업 평가·주가 방향 판단을 쓰지 않고, 위의 결론을 반복하지 않는다.\n\n" + pack)
    last_why: list = []
    for tries in (1, 2):
        try:
            r = LLM.generate(prompt, system=system, provider=provider, model=model,
                             effort=EFFORT, max_tokens=MAX_TOKENS)
        except Exception as e:                           # noqa: BLE001 — 키·네트워크 문제는 규칙 문장으로
            return {"text": None, "error": f"{type(e).__name__}: {e}".splitlines()[0]}
        text = (r.text or "").strip()
        last_why = check_tooltip(text, pack)
        if not last_why:
            return {"text": text, "provider": r.provider, "model": r.served_by or r.model, "tries": tries}
        prompt = ("앞서 쓴 답이 검사에 걸렸다: " + " / ".join(last_why)
                  + "\n숫자·순위·방향 판단 없이 용어의 뜻을 짧게 설명하라.\n\n"
                  + pack + "\n\n[앞서 쓴 답]\n" + text)
    return {"text": None, "rejected": last_why}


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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
