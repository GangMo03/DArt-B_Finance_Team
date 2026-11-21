# -*- coding: utf-8 -*-
"""해설 문장 만들기 — 근거 묶음만 넣고, 검사를 통과한 것만 채택한다.

이 모듈이 답하는 질문
  - LLM에 **무엇을** 넣나? → 근거 묶음(통계·과거 사례 3~5건·용어집 발췌·한계 문구)뿐이다.
    질문 원문도, 공시 전문도, 주가도 넣지 않는다. 모델이 쓸 수 있는 숫자를 묶음으로 못 박는다.
  - 모델이 숫자를 만들어 내면 어떻게 아나? → `verify.check_explanation`이 해설의 모든 숫자를
    묶음과 대조한다. 하나라도 묶음에 없으면 채택하지 않는다.
  - 모델이 실패하면 답을 못 주나? → 1회 재생성, 그래도 실패면 **규칙 템플릿**으로 답한다.
    해설이 없어도 숫자와 근거는 나간다.

2단계로 쓴다 (초안 → 자기검토 → 수정). 자기검토에서 모델이 스스로 "근거 밖 숫자"와
"예측 표현"을 찾게 하고, 그 결과를 다시 기계로 검사한다. 모델의 자기검토를 믿는 것이
아니라, 기계 검사에 걸릴 것을 모델이 미리 줄이게 하는 장치다.

철칙 2(계산은 LLM에 맡기지 않는다)·3(근거 표기)·4(예측·투자권유 금지)를 구조로 지킨다.
숫자는 전부 `src/analysis/` 산출물에서 온 것이고 LLM은 그 숫자를 **말로 풀기만** 한다.

쓰는 법
    # 근거 묶음만 보기 (모델 호출 없음)
    python src/agent/explain.py --evidence 공급계약
    python src/agent/explain.py --evidence 공급계약 --json

    # 해설 만들기 (MODEL_EXPLAIN 또는 --provider)
    python src/agent/explain.py 공급계약 --provider anthropic

    from explain import build_evidence, render_evidence, explain
    ev = build_evidence(category="공급계약")
    r = explain(ev, provider="openai")
    print(r.text, r.accepted, r.source)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import llm as LLM  # noqa: E402
import tools as T  # noqa: E402
import verify as V  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
DICT_DIR = REPO / "docs" / "dictionary"

PEER_MIN, PEER_MAX = 3, 5

# 해설에 반드시 함께 나가는 한계 문구. 묶음에 넣어 모델이 빼먹지 못하게 한다.
LIMITS = (
    "과거 같은 유형 공시의 분포이고, 앞일을 말하는 것이 아니다.",
    "분석에 쓴 마지막 공시일은 2026-08-31이다(수집은 2026-10-31까지).",
    "같은 날 다른 공시가 겹친 사건이 있어 반응을 한 공시 탓으로 돌릴 수 없다.",
    "표본이 30건보다 적으면 '보통 이렇다'고 말하지 않는다.",
)

SYSTEM = """너는 공시 분석 결과를 처음 보는 사람에게 설명하는 역할이다.

반드시 지킬 것
1. **주어진 근거 묶음 안의 숫자만** 쓴다. 근거에 없는 숫자를 쓰거나, 더하기·나누기로
   새 숫자를 만들지 않는다. 비율·평균을 네가 계산하지 않는다.
2. **앞일을 말하지 않는다.** "오를 것", "전망", "예상된다", "가능성이 높다", "호재/악재",
   "매수/매도", "목표주가"를 쓰지 않는다. 과거 사례가 어땠는지까지만 말한다.
3. 근거 묶음의 **한계 문구를 빠뜨리지 않는다.**
4. 전문 용어가 나오면 용어집 발췌의 설명을 한 번 풀어 쓴다.
5. 숫자를 고쳐 쓰지 말고, 반올림이 필요하면 소수 둘째 자리까지만 한다.

말투: 4~7문장. 한국어. 금융을 처음 보는 사람이 읽고 이해할 수 있게 쓴다."""

DRAFT = """다음 근거 묶음만 보고 해설을 써라.

{evidence}

근거 묶음 밖의 숫자와 앞일에 대한 말은 쓰지 않는다. 해설 본문만 출력한다."""

REVIEW = """아래는 근거 묶음과, 그것을 보고 쓴 해설 초안이다.

[근거 묶음]
{evidence}

[초안]
{draft}

할 일 두 가지를 순서대로 한다.

1) 초안을 점검한다. 특히 두 가지를 찾는다.
   - 근거 묶음에 **없는 숫자**가 초안에 있는지 (반올림은 괜찮다)
   - 앞일을 말하는 표현이 있는지 ("전망", "예상", "오를 것", "가능성이 높다",
     "호재/악재", "매수/매도" 등)
2) 찾은 것을 고친 **수정본**을 쓴다. 문제가 없으면 초안을 그대로 다시 쓴다.

아래 형식 그대로 출력한다.

## 점검
- (찾은 문제를 한 줄씩. 없으면 "없음")

## 수정본
(해설 본문만)"""


# ── 근거 묶음 ───────────────────────────────────────────────────────────────
@dataclass
class Evidence:
    """해설에 넣을 근거. **이 안에 없는 숫자는 해설에 못 쓴다.**"""

    category: str = ""
    stats: dict | None = None
    stats_text: str = ""
    peers: list = field(default_factory=list)
    duration: dict | None = None
    duration_text: str = ""
    glossary: list = field(default_factory=list)
    limits: list = field(default_factory=lambda: list(LIMITS))
    source: str = ""                 # 숫자가 어느 산출물 폴더에서 왔나 (ADR-015)
    note: str = ""
    # **방향 판정을 근거에 넣는다.** 넣지 않으면 모델이 "중앙값 +0.40%"만 보고
    # "소폭 상승했다"로 쓴다 — 유형 전체로는 0과 구분되지 않는다는 것이 결론인데도.
    direction: list = field(default_factory=list)
    # 기업을 지정한 질문이면 그 기업 사례. 0건이면 "유형으로 대신한다"가 근거에 들어간다
    firm: dict | None = None
    firm_text: str = ""

    def to_dict(self) -> dict:
        return {"category": self.category, "stats": self.stats,
                "stats_text": self.stats_text, "peers": self.peers,
                "duration": self.duration, "duration_text": self.duration_text,
                "glossary": self.glossary, "limits": self.limits,
                "direction": self.direction, "firm": self.firm,
                "firm_text": self.firm_text,
                "source": self.source, "note": self.note}


def load_glossary() -> dict:
    """`docs/dictionary/*.md`에서 용어 사전을 읽는다.

    형식은 팀 용어 사전 템플릿(`.claude/skills/team-docs/assets/`)과 같다 —
    `## 용어 (영문)` 다음의 **첫 문단이 한 줄 정의**이고 그 아래 불릿은 왜 쓰나·
    어떻게 구하나·우리 코드에서다. 해설 프롬프트에는 **한 줄 정의만** 넣는다:
    사전 전체를 넣으면 근거보다 용어 설명이 길어져 모델이 그쪽을 설명하기 시작한다.

    사전이 비어 있으면 빈 dict를 돌려주고 `build_evidence`가 그 사실을 `note`에
    적는다 — 조용히 넘어가지 않는다.
    """
    out = {}
    if not DICT_DIR.is_dir():
        return out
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
                term = None                       # 첫 문단만 쓴다
    return out


def glossary_for(text: str, glossary: dict | None = None) -> list:
    """근거에 실제로 나온 용어만 뽑는다. 사전 전체를 넣으면 모델이 엉뚱한 말을 끌어온다."""
    glossary = load_glossary() if glossary is None else glossary
    hits = []
    for term, desc in glossary.items():
        key = term.split("(")[0].strip()
        found = bool(key) and key in text
        if not found:
            # 괄호 안의 약어·영문 표기로도 찾는다 — 근거 묶음은 '누적비정상수익률'이
            # 아니라 'CAR'로 적혀 있다. 한 글자 약어는 오탐이 많아 두 글자부터 본다.
            for abbr in re.findall(r"\(([^)]+)\)", term):
                for tok in re.split(r"[,/]", abbr):
                    tok = tok.strip()
                    if len(tok) >= 2 and re.search(rf"\b{re.escape(tok)}\b", text):
                        found = True
                        break
                if found:
                    break
        if found:
            hits.append({"term": term, "desc": desc})
    return hits


def peer_cases(category: str, *, limit: int = PEER_MAX, path=None,
               corp_name: str | None = None) -> list:
    """같은 유형의 과거 사례 3~5건. 사건 단위 표(`event_panel.csv`)에서 읽는다.

    **표본 규칙은 `tools.event_sample` 하나에서 온다.** 전에는 여기서 `n_merged == 1`만
    걸렀고 `tools.staged_stats`는 자회사 공시까지 뺐다 — 그래서 같은 답변 안에서
    통계는 426건 기준인데 그 아래 "과거 사례"는 자회사 공시가 섞인 588건에서 고른
    것이었다. 사례 하나가 통계 모집단에 없는 사건일 수 있다는 뜻이고, 심사에서
    "이 사례는 왜 통계에 없나"를 물으면 답할 말이 없다.

    고르는 법도 `tools._representative`와 같다(분위 5점) — 가장 많이 오른 사례만
    보여 주면 "이런 공시는 오른다"로 읽힌다.
    """
    try:
        import pandas as pd            # noqa: F401  (event_sample이 필요로 한다)
    except Exception:                  # noqa: BLE001
        return []
    try:
        df = T._load_event_panel(path=path)
    except FileNotFoundError:
        return []
    if df is None or df.empty:
        return []
    if not {"category", "CAR_0_1"} <= set(df.columns):
        return []
    sel, _ = T.event_sample(df, category=category, corp_name=corp_name)
    if sel.empty:
        return []
    import pandas as pd
    vals = pd.to_numeric(sel["CAR_0_1"], errors="coerce").dropna()
    if vals.empty:
        return []
    rows = T._representative(sel, vals, limit=max(limit, PEER_MIN))
    return [{"corp_name": r["corp_name"], "event_date": r["event_date"],
             "rcept_no": r["rcept_no"], "report_nm": r["report_nm"] or category,
             "car_0_1_pct": r["car_pct"]} for r in rows]


def build_evidence(*, category: str = "", stats: dict | None = None,
                   peers: list | None = None, path=None,
                   corp_name: str | None = None, firm: dict | None = None) -> Evidence:
    """해설에 넣을 근거를 한 묶음으로 만든다.

    숫자는 전부 `src/analysis/` 산출물에서 읽는다 — 이 함수가 계산하지 않는다.
    주 결과는 `analysis_market_adj/`(시장조정모형, ADR-015)에서 온다.

    `corp_name`을 주면 **그 기업의 사례 수부터** 근거에 담는다. 0건이거나 30건 미만이면
    "유형 전체로 대신한다"는 사실이 근거에 들어가므로 모델이 그것을 빼먹을 수 없다.
    """
    notes = []
    if stats is None and category:
        stats = T.staged_stats(category, path=path) or T.event_stats(category, path=path)
    stats_text = ""
    if stats:
        # `staged_stats`의 키는 `level`·`stages`다. 전에는 `"stage" in stats`로 봐서
        # **항상 거짓**이었고, 단계적 통계를 만들어 놓고도 `format_stats`로 출력했다
        # — 비교 범위·제외 내역·오른 비율이 근거 묶음에서 빠져 있었다(2026-11-21 수정).
        stats_text = (T.format_staged(stats, show_details=True) if "level" in stats
                      else T.format_stats(stats))
    elif category:
        notes.append("과거 반응 통계를 찾지 못했다 — 산출물이 아직 없거나 유형 이름이 다르다.")

    dur = T.duration_stats(category) if category else None
    dur_text = T.format_duration(dur) if dur else ""

    if firm is None and corp_name and category:
        try:
            firm = T.firm_cases(corp_name, category, path=path)
        except Exception:                                # noqa: BLE001
            firm = None
    firm_text = T.format_firm_cases(firm) if firm else ""

    if peers is None:
        # **기업 사례가 30건을 넘을 때만 그 기업으로 좁힌다.** 0건인 기업으로 좁히면
        # 사례가 없어져서 통계(유형 전체)와 사례(없음)가 또 어긋난다.
        narrow = corp_name if (firm and firm.get("enough")) else None
        peers = peer_cases(category, path=path, corp_name=narrow) if category else []
    if category and len(peers) < PEER_MIN:
        notes.append(f"과거 사례가 {len(peers)}건뿐이다(필요 {PEER_MIN}건) — "
                     "사례 없이 통계만으로 해설한다.")

    gl = load_glossary()
    if not gl:
        notes.append("용어집(docs/dictionary/)이 비어 있다 — 용어 풀이 없이 해설한다.")

    direction = []
    if category:
        try:
            import direction as D
            direction = D.lines_for(category,
                                    shown_n=(stats or {}).get("n_calc"))
        except Exception as e:                           # noqa: BLE001
            notes.append(f"방향 판정을 읽지 못했다({type(e).__name__}) — 방향을 말하지 않는다.")

    ev = Evidence(category=category, stats=stats, stats_text=stats_text,
                  peers=peers, duration=dur, duration_text=dur_text,
                  direction=direction, firm=firm, firm_text=firm_text,
                  source=T.CAR_TABLE_DIRS[0], note=" / ".join(notes))
    ev.glossary = glossary_for(render_evidence(ev, with_glossary=False), gl)
    return ev


def render_evidence(ev: Evidence, *, with_glossary: bool = True) -> str:
    """모델에 넣을 글. **여기 있는 숫자만** 해설에 쓸 수 있다."""
    parts = [f"[공시 유형] {ev.category or '(지정 없음)'}",
             f"[숫자 출처] {ev.source} (시장조정모형, 주 결과)"]
    if ev.firm_text:
        parts.append(ev.firm_text)
    if ev.stats_text:
        parts.append("[과거 반응 통계]\n" + ev.stats_text)
    if ev.direction:
        parts.append("[방향 판정 — 이 판정을 요약에 반드시 담는다]\n"
                     + "\n".join(f"- {s}" for s in ev.direction))
    # 지속기간 문장은 `format_staged`가 통계 안에 이미 넣어 주는 경우가 있다.
    # 두 번 넣으면 모델이 같은 숫자를 두 번 말한다.
    if ev.duration_text and ev.duration_text not in ev.stats_text:
        parts.append("[영향 지속기간]\n" + ev.duration_text)
    if ev.peers:
        lines = [f"- {p['corp_name']} {p['event_date']} {p['report_nm']} "
                 f"(접수번호 {p['rcept_no']}): CAR(0,+1) {p['car_0_1_pct']}%"
                 for p in ev.peers]
        parts.append(f"[과거 사례 {len(ev.peers)}건]\n" + "\n".join(lines))
    if with_glossary and ev.glossary:
        lines = [f"- {g['term']}: {g['desc']}" for g in ev.glossary]
        parts.append("[용어집 발췌]\n" + "\n".join(lines))
    if ev.limits:
        parts.append("[한계]\n" + "\n".join(f"- {s}" for s in ev.limits))
    return "\n\n".join(parts)


# ── 규칙 템플릿 (모델이 실패했을 때) ────────────────────────────────────────
def rule_template(ev: Evidence) -> str:
    """LLM 없이 조립한 해설. 숫자와 근거는 그대로 나간다."""
    out = []
    if ev.stats_text:
        out.append(f"{ev.category or '해당 유형'} 공시의 과거 반응은 다음과 같습니다.")
        out.append(ev.stats_text)
    else:
        out.append(f"{ev.category or '해당 유형'}의 과거 반응 통계를 확인하지 못했습니다.")
    if ev.duration_text:
        out.append(ev.duration_text)
    if ev.peers:
        out.append("과거 사례: " + "; ".join(
            f"{p['corp_name']} {p['event_date']} CAR(0,+1) {p['car_0_1_pct']}%"
            for p in ev.peers))
    out.append("한계: " + " ".join(ev.limits))
    return "\n".join(out)


# ── 해설 생성 ───────────────────────────────────────────────────────────────
@dataclass
class ExplainResult:
    """해설 한 건의 결과와 그 판정. 비교평가가 이것을 읽는다."""

    text: str
    source: str                      # "model" | "model_retry" | "rule_template"
    accepted: bool
    provider: str = ""
    model: str = ""
    verdict: dict = field(default_factory=dict)
    attempts: list = field(default_factory=list)   # 시도별 {draft, review, text, verdict}
    error: str = ""

    def to_dict(self) -> dict:
        return {"text": self.text, "source": self.source, "accepted": self.accepted,
                "provider": self.provider, "model": self.model,
                "verdict": self.verdict, "attempts": self.attempts, "error": self.error}


def _revised(review_text: str, draft: str) -> str:
    """자기검토 응답에서 수정본만 뽑는다. 형식이 깨지면 초안을 쓴다."""
    m = re.search(r"##\s*수정본\s*\n(.+)\Z", review_text or "", re.S)
    if m:
        body = m.group(1).strip()
        if body:
            return body
    return draft


def _one_attempt(ev_text: str, provider, model, effort, max_tokens) -> dict:
    """초안 → 자기검토 → 수정본 (2단계)."""
    d = LLM.generate(DRAFT.format(evidence=ev_text), system=SYSTEM, provider=provider,
                     model=model, effort=effort, max_tokens=max_tokens)
    if not d.text.strip():
        return {"draft": "", "review": "", "text": "", "provider": d.provider,
                "model": d.model, "stop_reason": d.stop_reason}
    r = LLM.generate(REVIEW.format(evidence=ev_text, draft=d.text), system=SYSTEM,
                     provider=provider, model=model, effort=effort, max_tokens=max_tokens)
    return {"draft": d.text, "review": r.text, "text": _revised(r.text, d.text),
            "provider": d.provider, "model": d.model, "stop_reason": d.stop_reason}


def explain(ev: Evidence, *, provider: str | None = None, model: str | None = None,
            effort: str = LLM.DEFAULT_EFFORT,
            max_tokens: int = LLM.DEFAULT_MAX_TOKENS) -> ExplainResult:
    """근거 묶음으로 해설을 만든다. 검사를 통과한 것만 채택한다.

    실패하면 1회 재생성하고, 그래도 실패하면 규칙 템플릿으로 답한다.
    """
    ev_text = render_evidence(ev)
    attempts = []
    last = {}
    for i in range(2):                               # 본 시도 + 재생성 1회
        try:
            got = _one_attempt(ev_text, provider, model, effort, max_tokens)
        except LLM.LLMUnavailable as e:
            return ExplainResult(text=rule_template(ev), source="rule_template",
                                 accepted=False, error=str(e), attempts=attempts)
        except Exception as e:                       # 네트워크·429·스키마 변경 등
            attempts.append({"error": f"{type(e).__name__}: {e}"})
            last = {}
            continue
        vd = V.check_explanation(got["text"], ev_text)
        attempts.append({**got, "verdict": vd.to_dict()})
        last = got
        if vd.ok:
            return ExplainResult(text=got["text"],
                                 source="model" if i == 0 else "model_retry",
                                 accepted=True, provider=got["provider"],
                                 model=got["model"], verdict=vd.to_dict(),
                                 attempts=attempts)
    return ExplainResult(text=rule_template(ev), source="rule_template", accepted=False,
                         provider=last.get("provider", ""), model=last.get("model", ""),
                         verdict=(attempts[-1].get("verdict", {}) if attempts else {}),
                         attempts=attempts)


# ── 한 줄 요약 ──────────────────────────────────────────────────────────────
SUMMARY = """다음 근거 묶음만 보고 **한 문장**으로 요약해라.

{evidence}

조건
- 한 문장. 60자 이상 160자 이하.
- 근거 묶음 안의 숫자만 쓴다. 새 숫자를 만들지 않는다.
- 앞일을 말하지 않는다. 과거 사례가 어땠는지까지만.
- 근거에 "말할 수 없다"·"유의하지 않다"가 적혀 있으면 **그 사실을 요약에 담는다.**
- 요약 문장만 출력한다. 머리말·따옴표·목록 기호를 붙이지 않는다."""

SUMMARY_MIN, SUMMARY_MAX = 20, 300


def _clean_one_line(text: str) -> str:
    """모델 응답을 한 줄로. 머리말·따옴표·불릿을 떼고 첫 문장만 남긴다."""
    t = " ".join(str(text or "").split())
    # **따옴표·불릿을 먼저 떼고 그다음 머리말을 뗀다.** 순서를 바꾸면 `"요약: ..."`처럼
    # 따옴표가 바깥에 있는 응답에서 머리말 정규식이 맞지 않는다.
    for _ in range(2):
        t = t.strip("\"'“”‘’ ").lstrip("-•*· ").strip()
        t = re.sub(r"^(요약|한\s*줄\s*요약)\s*[:：]\s*", "", t)
    return t.strip("\"'“”‘’ ").strip()


def summarize(ev: Evidence, *, provider: str | None = None, model: str | None = None,
              effort: str = LLM.DEFAULT_EFFORT, max_tokens: int = 600) -> ExplainResult:
    """근거 묶음 -> **한 줄 요약.** 검사를 통과한 것만 채택한다(1회 재시도).

    `explain()`과 같은 근거·같은 검사를 쓰고 길이만 다르다. 답변 맨 위에 올리는
    문장이라 더 엄하게 본다 — 길이를 벗어나거나 숫자가 근거 밖이면 채택하지 않고,
    호출부(`answer.py`)가 규칙으로 만든 요약을 쓴다. 모델이 없거나 키가 없으면
    바로 `rule_template` 경로로 떨어진다(네트워크를 타지 않는다).
    """
    ev_text = render_evidence(ev)
    attempts = []
    last = {}
    for i in range(2):
        try:
            got = LLM.generate(SUMMARY.format(evidence=ev_text), system=SYSTEM,
                               provider=provider, model=model, effort=effort,
                               max_tokens=max_tokens)
        except LLM.LLMUnavailable as e:
            return ExplainResult(text="", source="rule_template", accepted=False,
                                 error=str(e), attempts=attempts)
        except Exception as e:                           # noqa: BLE001
            attempts.append({"error": f"{type(e).__name__}: {e}"})
            continue
        line = _clean_one_line(got.text)
        vd = V.check_explanation(line, ev_text)
        too_long = not (SUMMARY_MIN <= len(line) <= SUMMARY_MAX)
        attempts.append({"text": line, "verdict": vd.to_dict(), "length": len(line),
                         "provider": got.provider, "model": got.model})
        last = {"provider": got.provider, "model": got.model}
        if vd.ok and not too_long:
            return ExplainResult(text=line, source="model" if i == 0 else "model_retry",
                                 accepted=True, provider=got.provider, model=got.model,
                                 verdict=vd.to_dict(), attempts=attempts)
    return ExplainResult(text="", source="rule_template", accepted=False,
                         provider=last.get("provider", ""), model=last.get("model", ""),
                         verdict=(attempts[-1].get("verdict", {}) if attempts else {}),
                         attempts=attempts)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="해설 문장 만들기")
    ap.add_argument("category", nargs="?", default="", help="공시 유형 (예: 공급계약)")
    ap.add_argument("--evidence", metavar="유형", help="근거 묶음만 보고 끝낸다(모델 호출 없음)")
    ap.add_argument("--corp", help="기업명 — 그 기업 사례 수를 근거에 넣는다")
    ap.add_argument("--summary", action="store_true", help="4~7문장 해설 대신 한 줄 요약")
    ap.add_argument("--provider", choices=LLM.PROVIDERS)
    ap.add_argument("--model")
    ap.add_argument("--effort", default=LLM.DEFAULT_EFFORT)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                    # noqa: BLE001
        pass

    cat = a.evidence or a.category
    if not cat:
        ap.error("공시 유형을 하나 준다. 쓸 수 있는 유형: python src/agent/tools.py")
    ev = build_evidence(category=cat, corp_name=a.corp)
    if a.evidence:
        print(json.dumps(ev.to_dict(), ensure_ascii=False, indent=1) if a.json
              else render_evidence(ev))
        if ev.note:
            print("\n[주의] " + ev.note, file=sys.stderr)
        return 0
    r = (summarize(ev, provider=a.provider, model=a.model, effort=a.effort) if a.summary
         else explain(ev, provider=a.provider, model=a.model, effort=a.effort))
    if a.json:
        print(json.dumps(r.to_dict(), ensure_ascii=False, indent=1))
    else:
        print(f"[{r.source} / {r.provider or '-'} / {r.model or '-'}] "
              f"채택={r.accepted}\n\n{r.text}")
        if not r.accepted and r.verdict.get("reasons"):
            print("\n[탈락 사유] " + " / ".join(r.verdict["reasons"]), file=sys.stderr)
        if r.error:
            print("\n" + r.error, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
