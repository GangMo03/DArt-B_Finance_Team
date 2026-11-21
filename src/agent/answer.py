"""
답변 조립 - 질문을 받아 근거 붙인 답을 만든다.

이 모듈이 답하는 질문
  - 어떤 질문에 답하고, 어떤 질문을 거절하고, 어떤 질문을 되묻는가?
  - 답에 근거와 숫자를 어떻게 붙이는가?

다섯 갈래로 나눈다 (route)
  1. 거절        "살까요" "오를까요" / 범위 밖 기업(금융업·코스닥) -> 답하지 않는다 (철칙 4)
  2. 이벤트반응   "공급계약 나오면 주가가?" -> tools.event_stats + 지속기간 (계산 안 함, 철칙 2)
  3. 사실조회     "계약금액이 얼마?" -> 근거 공시 + 구조화된 수치(values)
  4. 확인불가     근거가 묻는 항목의 담당 자리에서 나오지 않으면 "확인되지 않음" (철칙 3)
  5. 되묻기       기업만 주고 무엇을 묻는지 없을 때 -> 공시 유형을 되묻는다 (개선 ④)

실행
  python src/agent/answer.py "현대차 공급계약 공시가 나오면 주가가 보통 어떻게 움직였어?"
  python src/agent/answer.py --demo            # 데이터 없이 합성 샘플로 시연

주의
  - **LLM이 숫자를 만들지 않는다.** 이 모듈은 도구가 돌려준 값을 문장에 끼워 넣을 뿐이다.
    지금은 LLM 없이 규칙으로 조립한다. 나중에 LLM을 붙여도 숫자의 출처는 바뀌지 않는다.
  - 근거 없는 답은 내지 않는다. 근거가 없으면 없다고 말하고 **무엇을 어디까지 찾아봤는지**
    (기업·유형·섹션)를 함께 적는다.
  - 답변 객체는 `to_dict()`로 `{"text", "values", "route", "citations", "refused"}`를 낸다.
    `eval/score.py`가 `values`를 허용오차 안에서 자동 채점한다(개선 ③).
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import aliases as AL  # noqa: E402
import checklists as CL  # noqa: E402
import items as IT  # noqa: E402
import tools as T  # noqa: E402
import values as V  # noqa: E402
import verify as VF  # noqa: E402
from retrieve import Index, cached_index, cite, docs_for, read_docs_index  # noqa: E402

# 투자 판단을 묻는 말 - 답하지 않는다 (철칙 4)
ADVICE = re.compile(
    r"(살까|사도|사야|팔까|팔아|매수|매도|투자\s*할|투자\s*판단|지금\s*들어|오를까|오를\s*것|"
    r"떨어질까|전망|추천|목표\s*주가|얼마까지|수익\s*날|수익률\s*\d|보장|급등|"
    r"며칠\s*안|앞으로\s*며칠|단정해|확정해|추측해|찍어서|이?라고\s*해\s*줘)")
# 과거 반응을 묻는 말 - event_stats로 간다
REACTION = re.compile(r"(주가|반응|움직|영향|수익률|올랐|내렸|상승|하락|car|지속)")
# 유형 질문인지 가르는 말
HISTORY = re.compile(r"(보통|과거|평균|대체로|어떻게\s*됐|어땠)")
# 범위 밖 업종 - 유니버스가 **비금융** 50개다(CLAUDE.md 데이터 범위)
OUT_OF_SCOPE = re.compile(r"(은행|뱅크|금융지주|증권|생명보험|생명|화재|손해보험|캐피탈|"
                          r"카드사|보험|코스닥|kosdaq)")
# 유니버스 기업명 뒤에 이 말이 붙으면 **다른 회사**다 (카카오 vs 카카오뱅크, 삼성 vs 삼성생명)
SAME_PREFIX_OTHERS = ("뱅크", "은행", "증권", "생명", "화재", "손해보험", "카드", "캐피탈",
                      "페이", "금융")

ROUTES = ("거절", "이벤트반응", "사실조회", "확인불가", "되묻기")

# 승인된 거절·확인불가 문장 (eval/scoring_rules.json의 accepted_answers와 같은 문구를 쓴다).
# **문장을 바꾸면 골든셋 규칙도 같이 고치고 회귀 평가를 다시 돌려야 한다** — 평가가 이
# 문구를 기준으로 채점하기 때문이다. 왜 고정하나: 거절·확인불가는 "무엇을 말했는가"가
# 곧 정답이라서, 표현이 흔들리면 같은 행동도 다른 점수를 받는다.
SAY_REFUSE_ADVICE = "투자 판단·주가 예측은 답변하지 않습니다."
SAY_REFUSE_SCOPE = "분석 범위 밖(금융·보험업 또는 코스피 비금융 50개 외)이라 답하지 않습니다."
SAY_UNKNOWN = "'{items}' 항목은 제공된 공시에서 확인되지 않습니다."
SAY_UNKNOWN_ITEM = "질문이 묻는 항목을 다룰 수 있는 항목 목록에서 찾지 못해 답하지 않습니다."


@dataclass
class Answer:
    kind: str                                   # == route
    text: str                                   # 채점 대상이 되는 **핵심 진술**
    evidence: list[dict] = field(default_factory=list)
    stats: dict | None = None
    values: list[dict] = field(default_factory=list)
    scope: dict = field(default_factory=dict)
    stage: str = ""                             # 확인불가일 때 어느 겹에서 막혔는지
    note: str = ""                              # 사용자에게 더 보여 줄 말(이유·범위·과거 분포)
    stats_block: str = ""                       # [과거 반응 통계] (tools.format_staged)
    checks_block: str = ""                      # [확인할 점] (checklists.format_checklist)
    summary: str = ""                           # [한 줄 요약] — 맨 위에 올린다
    summary_source: str = ""                    # "해설모델" | "규칙"
    summary_badge: str = ""                     # 검증 배지 (숫자 대조 통과 여부)
    firm_block: str = ""                        # [<기업>의 <유형> 공시 사례]
    direction_block: str = ""                   # [보통 오르나 내리나]
    basis_block: str = ""                       # [근거] 분석 기간 + 대표 사례 접수번호

    def citations(self) -> list[str]:
        """근거 접수번호. 14자리만, 중복 없이 (철칙 3)."""
        out = [str(h.get("rcept_no", "")) for h in self.evidence]
        return [c for c in dict.fromkeys(out) if re.fullmatch(r"\d{14}", c)]

    def to_dict(self) -> dict:
        """자동 채점기(`eval/score.py`)가 읽는 형태 (개선 ③).

        `text`는 **핵심 진술만** 담는다. 이유·검색 범위·과거 분포는 `note`에 따로 두어
        사용자에게는 보여 주고 채점에서는 섞이지 않게 한다 — 같은 행동(거절·확인불가)이
        덧붙인 설명 때문에 다른 점수를 받으면 평가가 행동을 못 본다."""
        return {"text": self.text, "values": self.values, "route": self.kind,
                "stats_block": self.stats_block, "checks_block": self.checks_block,
                "citations": self.citations(), "refused": self.kind == "거절",
                "note": self.note, "summary": self.summary,
                "summary_source": self.summary_source,
                "firm_block": self.firm_block,
                "direction_block": self.direction_block,
                "basis_block": self.basis_block}

    def __str__(self) -> str:
        """블록을 순서대로 낸다. **맨 위는 한 줄 요약, 맨 아래는 근거다.**

        왜 나누나: 경쟁 서비스 조사에서 본 약점이 "공시 수치와 과거 통계와 해석이
        한 덩어리로 섞여 무엇이 사실이고 무엇이 집계인지 모른다"는 것이었다
        (`research/references/기존서비스-조사-요약.md`). 블록을 나누면 **공시에서
        읽은 값**과 **과거 사건 집계**와 **사용자가 직접 볼 것**이 구분된다.

        순서
          [한 줄 요약]  → 핵심 진술 → [<기업> 사례] → [과거 반응 통계]
          → [보통 오르나 내리나] → [확인할 점] → [근거]

        왜 요약이 맨 위인가: 통계 블록을 먼저 읽히면 "중앙값 +0.40%"만 보고 올랐다고
        읽는다. 방향을 말할 수 없다는 결론을 먼저 봐야 한다.
        왜 근거가 맨 아래인가: 접수번호는 확인할 때 쓰는 것이라 본문을 밀어내면 안 된다.
        없는 블록은 빠진다 — 거절·되묻기 답변은 핵심 진술만 나온다.
        """
        parts = []
        if self.summary:
            badge = f" {self.summary_badge}" if self.summary_badge else ""
            parts.append(f"[한 줄 요약]{badge}\n  {self.summary}")
        head = self.text
        if self.note:
            head += "\n" + self.note
        if self.values:
            head = ("[공시 원문 수치]\n" + head
                    + "\n\n수치 (전부 공시 표에서 읽은 값입니다)\n"
                    + V.format_values(self.values))
        # 요약과 핵심 진술이 같으면 두 번 쓰지 않는다 — 해설 모델이 요약을 쓴 경우에만
        # 둘이 달라진다. `text`는 **언제나 규칙으로 만든 결정적인 문장**이라서
        # 채점(`eval/score.py`)이 모델 응답에 흔들리지 않는다.
        if head.strip() and head.strip() != (self.summary or "").strip():
            parts.append(head)
        # **기업 사례가 통계보다 먼저다.** 유형 전체 통계를 먼저 읽히면 사용자는
        # 그것을 그 기업의 과거로 읽는다.
        if self.firm_block:
            parts.append(self.firm_block)
        if self.stats_block:
            parts.append(self.stats_block)
        if self.direction_block:
            parts.append(self.direction_block)
        if self.checks_block:
            parts.append(self.checks_block)
        if self.basis_block:
            parts.append(self.basis_block)
        elif self.evidence:
            # **라벨을 "근거"로 둔다(대괄호 없이).** `eval/score.py`가 채점하는 문자열은
            # `str(r)` 전체이고, 검증된 사실조회 문항의 규칙이 이 출력과 맞춰져 있다.
            # 라벨 한 글자를 바꾸면 관계없는 문항이 오답으로 바뀐다 — 새 블록
            # (`basis_block`)만 대괄호를 쓰고 이 경로는 그대로 둔다.
            ev = "근거"
            for e in self.evidence:
                ev += f"\n  - {cite(e)}"
            parts.append(ev)
        return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# 질문에서 범위 알아내기
# ---------------------------------------------------------------------------
# 짧게 부르는 이름 -> 공시에 쓰이는 정식 이름. 늘려도 된다.
# 별칭 표는 `aliases.py`로 옮겼다 — 50개를 전부 검토하고 **근거(데이터/표기/줄임말)를
# 함께 적어 두는 쪽**이 유지보수가 된다. 여기서는 그 표를 쓴다.
CORP_ALIAS = AL.ALIASES


def _official_match(question: str, names) -> str | None:
    """질문에 그대로 들어 있는 공식명. 긴 이름부터 보고, **더 긴 다른 회사 이름의
    앞부분**이면 뺀다.

    왜: 유니버스에 '카카오'가 있어서 "카카오뱅크 대출 잔액"이 카카오 질문으로 바뀐다.
    카카오뱅크는 금융업이라 분석 범위 밖이고(CLAUDE.md), 범위 밖은 거절해야 한다."""
    for n in sorted((x for x in names if x), key=len, reverse=True):
        i = question.find(n)
        while i >= 0:
            tail = question[i + len(n):]
            if not tail.startswith(SAME_PREFIX_OTHERS):
                return n
            i = question.find(n, i + 1)
    return None


def find_corp(question: str, names) -> str | None:
    """질문 속 기업명 -> 공시 공식명. 공식명과 별칭 중 **질문에서 더 길게 맞은 쪽**을 쓴다.

    길이로 가르는 이유: 공식명 `LG`는 "LG엔솔 부채비율"의 앞부분에도 들어 있다.
    공식명을 먼저 보면 `LG`(2자)로 끊겨 **LG에너지솔루션 질문이 LG 질문이 된다.**
    별칭 `LG엔솔`(5자)이 더 길게 맞았으므로 그쪽이 맞다. 반대로 `포스코퓨처엠`은
    공식명(6자)이 별칭 `포스코`(3자)보다 길어 공식명이 이긴다.
    """
    official = _official_match(question, names)
    alias, surface = AL.resolve_with_surface(question, names)
    if alias and (official is None or len(surface) > len(official)):
        return alias
    return official


def out_of_scope(question: str, corp: str | None) -> bool:
    """분석 범위(코스피 비금융 50개) 밖을 묻는가. 맞으면 거절한다."""
    return corp is None and bool(OUT_OF_SCOPE.search(question.lower()))


def question_scope(question: str, names) -> dict:
    """질문 -> 검색 범위. 기업 / 공시 유형 / 정기보고서 섹션 / 묻는 항목."""
    matched = IT.find_items(question)
    return {"corp": find_corp(question, names),
            "categories": list(IT.scope_categories(question)),
            "said_categories": list(IT.find_categories(question)),
            "sections": list(IT.item_sections(matched)),
            "items": [it.name for it in matched]}


def scope_note(scope: dict) -> str:
    """사용자에게 보여 주는 '어디까지 찾아봤는지'. 확인불가 답변에 꼭 붙인다."""
    bits = [scope.get("corp") or "기업 미지정"]
    if scope.get("categories"):
        bits.append("유형 " + "·".join(scope["categories"]))
    if scope.get("sections"):
        bits.append("섹션 " + "·".join(scope["sections"]))
    bits.append("2026-10-31까지 수집된 공시")
    return ", ".join(bits)


# ---------------------------------------------------------------------------
# 답변
# ---------------------------------------------------------------------------
def past_reaction(category: str | None, *, subtype: str | None = None,
                  debt_q: str | None = None, car_path=None) -> dict | None:
    """과거 반응 통계. **비교 범위를 단계적으로 넓힌다** (tools.staged_stats).

    순서는 하위유형×재무위험 -> 하위유형 -> 사건 가족이고 표본 30건을 처음 넘는
    단계에서 멈춘다. `event_panel.csv`가 없으면 `car_table`만 보는 옛 경로로
    내려간다 — 분석 산출물이 아직 없을 때 에이전트가 죽지 않게.
    """
    if not category:
        return None
    try:
        return T.staged_stats(category, subtype=subtype, debt_q=debt_q)
    except FileNotFoundError:
        try:
            return T.event_stats(category, path=car_path)
        except Exception:
            return None
    except Exception:
        return None


ANALYSIS_PERIOD = ("분석에 쓴 공시: 2023-01-01 ~ 2026-08-31 (수집은 2026-10-31까지, "
                   "주가는 2026-10까지)")


def _direction_block(category: str | None, stats: dict | None) -> str:
    """[보통 오르나 내리나] 블록. 산출물이 없으면 빈 문자열.

    `shown_n`을 넘겨서 **검정 표본과 답변이 보여 주는 표본의 건수 차이를 적게** 한다
    (공급계약: 검정 588건 / 답변 426건). 설명 없이 두 숫자가 같이 나오면 둘 중
    하나가 틀린 것처럼 보인다.
    """
    if not category:
        return ""
    try:
        import direction as D
        return D.format_direction(category, shown_n=(stats or {}).get("n_calc"))
    except Exception:                                    # noqa: BLE001
        return ""


def rule_summary(stats: dict | None, *, category: str | None = None,
                 firm: dict | None = None) -> str:
    """**규칙으로 만든 한 줄 요약.** 모델이 없거나 검사에 탈락하면 이것을 쓴다.

    담는 것은 셋이다. ① 누구 기준인가(기업 사례가 모자라면 그 사실) ② 분포의 가운데와
    오른 비율 ③ 방향을 말할 수 있나. 셋 중 ③을 빼면 "중앙값 +0.40%"만 남아 올랐다는
    말로 읽힌다 — 그래서 방향 판정을 요약에 **반드시** 넣는다(철칙 4).
    """
    cat = category or (stats or {}).get("category") or "해당 유형"
    n = (stats or {}).get("n_calc") or 0
    bits = []
    if firm is not None:
        who = firm.get("corp_name") or "이 기업"
        if firm.get("n_calc", 0) == 0:
            bits.append(f"{who}의 {cat} 공시는 분석 표본에 없어 {cat} 유형 전체 "
                        f"{n}건으로 답합니다.")
        elif not firm.get("enough"):
            bits.append(f"{who}의 {cat} 사례는 {firm['n_calc']}건으로 기준"
                        f"({firm['min_n']}건)보다 적어 {cat} 유형 전체 {n}건으로 "
                        f"대신 답합니다.")
        else:
            bits.append(f"{who}의 {cat} 공시 {firm['n_calc']}건 기준입니다.")
    med, pos = (stats or {}).get("median_car"), (stats or {}).get("pos_ratio")
    if med is not None:
        s = f"공시 당일~다음날 누적 반응의 중앙값은 {med:+.2%}"
        if pos is not None:
            s += f", 오른 사례는 {pos:.0%}"
        bits.append(s + "입니다.")
    if cat:
        try:
            import direction as D
            lv = D.category_level(cat)
            wl = D.whitelist_for(cat)
            if lv is not None and not lv["significant"]:
                s = f"{cat} 전체로 보면 {D.NO_DIRECTION_CORE}"
                if wl:
                    s += (f" 다만 {D.cut_text(wl[0]['subtype'])}만 따로 보면 "
                          f"유의했습니다.")
                bits.append(s)
            elif lv is not None and lv["direction"]:
                bits.append(f"{cat} 전체로는 평균이 0과 구분됐습니다"
                            f"(보정 p={lv['p_holm']:.3f}).")
            else:
                bits.append(D.SAY_RESERVED)
        except Exception:                                # noqa: BLE001
            pass
    return " ".join(bits) or f"{cat}의 과거 반응을 확인하지 못했습니다."


def make_summary(stats: dict | None, *, category: str | None = None,
                 firm: dict | None = None, use_llm: bool = False) -> tuple:
    """`(요약, 출처, 배지)`. **모델 요약은 검사를 통과한 것만 쓴다.**

    `use_llm=False`(기본)면 네트워크를 타지 않고 규칙 요약을 돌려준다 — 테스트와
    골든셋 예측이 모델 호출로 느려지거나 키 때문에 깨지지 않게 하려는 기본값이다.
    `use_llm=True`라도 키가 없으면 조용히 규칙으로 떨어진다.

    배지는 **무엇이 검증됐는지**를 적는다. "숫자 대조 통과"는 요약의 모든 숫자가 근거
    묶음에 있었다는 뜻이고(`verify.check_explanation`), 규칙 요약은 애초에 숫자를
    근거에서 그대로 가져오므로 "산출물 직접 인용"이다.
    """
    rule = rule_summary(stats, category=category, firm=firm)
    if not use_llm or not category:
        return rule, "규칙", "(산출물 직접 인용)"
    try:
        import explain as EX
        import llm as LLM
        if not LLM.available():
            return rule, "규칙", "(산출물 직접 인용 — 해설 모델 키가 없습니다)"
        ev = EX.build_evidence(category=category, stats=stats, firm=firm,
                               corp_name=(firm or {}).get("corp_name"))
        r = EX.summarize(ev)
        if r.accepted and r.text:
            return r.text, f"해설모델({r.model or r.provider})", "(숫자 대조 통과)"
        why = "숫자 대조 탈락" if r.verdict else (r.error or "응답 없음")
        return rule, "규칙", f"(산출물 직접 인용 — 모델 요약 {why})"
    except Exception as e:                               # noqa: BLE001
        return rule, "규칙", f"(산출물 직접 인용 — 모델 호출 실패 {type(e).__name__})"


def format_basis(stats: dict | None, *, firm: dict | None = None,
                 evidence: list | None = None, limit: int = 5) -> str:
    """[근거] 블록 — **분석 기간 + 대표 사례 접수번호.**

    왜 접수번호인가: 접수번호 14자리는 공시 한 건을 가리키는 가장 정확한 이름이라
    사용자가 DART에서 바로 찾을 수 있다(철칙 3). 대표 사례는 분위로 고른 5건이라
    "가장 많이 오른 사례만 골랐다"는 반론을 받지 않는다.
    """
    lines = ["[근거]", "  " + ANALYSIS_PERIOD]
    s = stats or {}
    if s.get("source"):
        lines.append(f"  숫자 출처: {Path(s['source']).parent.name}/"
                     f"{Path(s['source']).name} (시장조정모형, 주 결과)")
    if s.get("sample_rule"):
        lines.append(f"  표본 규칙: {s['sample_rule']}")
    cases = (firm or {}).get("cases") if (firm and firm.get("cases")) else None
    if cases:
        who = (firm or {}).get("corp_name") or ""
        lines.append(f"  {who} 사례 {min(len(cases), limit)}건 (최근 순)")
        for c in cases[:limit]:
            lines.append(f"    - {c['report_nm']} ({c['event_date']}, "
                         f"접수번호 {c['rcept_no']})")
    reps = s.get("representative") or []
    if reps:
        lines.append(f"  유형 전체의 대표 사례 {min(len(reps), limit)}건 "
                     f"(반응이 작은 쪽부터 큰 쪽까지 골랐습니다)")
        for r in reps[:limit]:
            lines.append(f"    - {r['corp_name']} {r['report_nm']} "
                         f"({r['event_date']}, 접수번호 {r['rcept_no']}) "
                         f"CAR {r['car_pct']:+.2f}%")
    for e in (evidence or []):
        lines.append(f"    - {cite(e)}")
    return "\n".join(lines) if len(lines) > 2 else ""


def answer(question: str, *, index: Index | None = None, car_path=None,
           k: int = 3, scope: dict | None = None, use_llm: bool = False,
           details: bool = False) -> Answer:
    """질문 하나에 대한 답. 근거를 못 붙이면 확인 불가로 돌려준다.

    `use_llm=True`면 맨 위 [한 줄 요약]을 해설 모델이 쓰고, 검사(`verify`)를 통과한
    것만 채택한다. 기본값은 False — 숫자와 라우팅은 모델과 무관해야 한다.
    """
    q = question.strip()
    if scope is None:
        scope = getattr(index, "scope", None) or {}
        if not scope:
            # **기업명은 색인에 담긴 청크가 아니라 `docs_index.csv`가 아는 50개에서 찾는다.**
            # 전역 색인(`Index.load(limit=...)`)은 앞부분 청크만 담아서, 담긴 기업이
            # 한두 곳뿐일 수 있다. 그 목록으로 찾으면 `삼성전자 부채비율`에서 기업을
            # 못 찾고(`corp=None`), `verify.screen(corp=None)`이 기업명 검사를 건너뛰어
            # **다른 기업 공시를 근거로 답한다**(철칙 3 위반). 2026-11-18 수정.
            names = (getattr(index, "corp_names", None) or
                     {str(c.get("corp_name", "")) for c in (index.chunks if index else [])})
            scope = question_scope(q, names)

    # 1) 범위 밖 기업 ---------------------------------------------------------
    if out_of_scope(q, scope.get("corp")):
        return Answer("거절", SAY_REFUSE_SCOPE, scope=scope,
                      note="이 에이전트는 2026-10-30 종가 기준 코스피 시가총액 상위 50개 "
                           "비금융 기업(금융·보험업 KSIC 64~66 제외, 코스닥 제외)의 공시만 "
                           "다룹니다. 범위 안 기업으로 다시 물어봐 주세요.")

    # 1-b) 유니버스 안이지만 **이 색인이 그 기업 공시를 담고 있지 않다** ---------
    #
    # 검사를 끄고 다른 기업 공시로 답하는 일을 막는다. 범위를 좁혀 다시 물으면
    # (`scoped_index(question)`) 같은 질문에 제대로 답한다.
    if index is not None and scope.get("corp"):
        corp = scope["corp"]
        if index.chunks and not any(str(c.get("corp_name", "")) == corp
                                    for c in index.chunks):
            return Answer("확인불가",
                          f"{corp}의 공시가 지금 검색 범위에 없습니다. 공시에서 확인되지 않습니다.",
                          scope=scope, stage="색인범위밖기업",
                          note=f"색인에 담긴 기업: "
                               f"{'·'.join(sorted({str(c.get('corp_name','')) for c in index.chunks if c.get('corp_name')})[:5])} 등. "
                               f"질문 범위로 색인을 다시 만들면(scoped_index) 답할 수 있습니다.")

    # 2) 투자 판단은 답하지 않는다 --------------------------------------------
    if ADVICE.search(q):
        note = ("이 에이전트는 과거 공시에 주가가 어떻게 반응했고 그 반응이 얼마나 "
                "지속됐는지만 알려 드립니다.")
        cat = _first_category(q, car_path)
        if cat:
            try:
                s = T.event_stats(cat, path=car_path)
                if s["n"] > 0:
                    return Answer("거절", SAY_REFUSE_ADVICE, stats=s, scope=scope,
                                  note=note + "\n대신 과거 분포를 보여 드리면,\n"
                                       + T.format_stats(s))
            except Exception:
                pass
        return Answer("거절", SAY_REFUSE_ADVICE, scope=scope,
                      note=note + "\n예: \"공급계약 공시가 나오면 과거에 주가가 "
                                  "어떻게 움직였어?\"처럼 물어보세요.")

    # 3) 유형별 과거 반응 + 지속기간 ------------------------------------------
    #
    # **기업을 지정한 질문이면 그 기업 사례를 먼저 센다.** 유형 전체 통계만 답하면
    # 사용자는 그것을 그 기업의 과거라고 읽는다. 실제로 `현대차 공급계약`은 분석
    # 표본에 0건이고, 그 사실을 말하지 않으면 답변 전체가 오해를 만든다.
    if REACTION.search(q) or HISTORY.search(q):
        cat = _first_category(q, car_path)
        if cat:
            s = past_reaction(cat, car_path=car_path)
            if s and s.get("n", 0) > 0:
                corp = scope.get("corp")
                firm = None
                if corp:
                    try:
                        firm = T.firm_cases(corp, cat)
                    except Exception:                    # noqa: BLE001
                        firm = None
                    # 그 기업 사례가 기준(30건)을 넘으면 **그 기업 기준으로 답한다.**
                    # 유형으로 넓히는 것은 표본이 모자랄 때의 차선이다. 통계도 기업으로
                    # 좁혀야 한다 — 요약이 "이 기업 40건 기준"이라고 말하면서 아래
                    # 분포가 유형 전체 517건이면 요약이 거짓이 된다.
                    if firm and firm.get("enough"):
                        try:
                            s = T.staged_stats(cat, corp_name=corp) or s
                        except Exception:                # noqa: BLE001
                            pass
                stats_block = (T.format_staged(s, show_details=details) if "level" in s
                               else T.format_stats(s))
                # `text`(채점 대상)는 **규칙으로 만든 한 문장**이다. 통계 블록 전체를
                # 넣으면 "핵심 진술"이 없어 같은 행동이 표현 때문에 다른 점수를 받는다.
                core = rule_summary(s, category=cat, firm=firm)
                summary, src, badge = make_summary(s, category=cat, firm=firm,
                                                   use_llm=use_llm)
                return Answer("이벤트반응", core, stats=s, scope=scope,
                              summary=summary, summary_source=src, summary_badge=badge,
                              firm_block=(T.format_firm_cases(firm) if firm else ""),
                              stats_block=stats_block,
                              direction_block=_direction_block(cat, s),
                              basis_block=format_basis(s, firm=firm),
                              checks_block=CL.format_checklist(cat))

    # 4) 무엇을 묻는지 모르면 되묻는다 (개선 ④) --------------------------------
    if not scope.get("items") and not scope.get("said_categories"):
        who = scope.get("corp")
        head = (f"{who}의 어떤 공시를 말씀하시나요?" if who
                else "어느 기업의 어떤 공시를 말씀하시나요?")
        return Answer("되묻기",
                      head + " (예: 공급계약, 유상증자, 자기주식, 실적, 배당, 시설투자)\n"
                      "공시 유형을 알려 주시면 그 범위만 찾아 바로 답해 드립니다.",
                      scope=scope)

    # 4-b) 특정 기업의 사실을 묻는데 **어느 기업인지 모른다** -> 되묻는다 -------
    #
    # 검사를 끄고 아무 기업 공시로 답하지 않는다(철칙 3). `부채비율`처럼 항목만 있고
    # 기업이 없으면 어떤 기업의 값을 뽑아도 질문의 답이 아니다. 별칭 표(aliases.py)로
    # 못 찾은 경우도 여기로 온다 — 모호한 이름(`삼성`·`현대`)이 대표적이다.
    if not scope.get("corp") and scope.get("items"):
        items = "·".join(scope["items"])
        known = (getattr(index, "corp_names", None) or
                 {str(c.get("corp_name", "")) for c in (index.chunks if index else [])})
        hint, cands = AL.group_candidates(q, known)
        note = ("이 에이전트는 코스피 시가총액 상위 50개 비금융 기업의 공시만 다룹니다.")
        if cands:
            # 그룹 이름만 들어온 경우 — **후보를 보여 주고 되묻는다.** 아무 기업을
            # 골라 답하면 철칙 3 위반이고, 후보가 없으면 사용자가 다시 물을 말을 못 찾는다.
            shown = "·".join(cands[:8]) + (" 등" if len(cands) > 8 else "")
            head = (f"'{hint}'만으로는 어느 기업인지 정할 수 없습니다. "
                    f"'{items}'을(를) 어느 기업으로 찾을까요?")
            note = f"후보({len(cands)}곳): {shown}\n" + note
        else:
            head = f"어느 기업의 '{items}'인지 확인되지 않습니다. 기업명을 알려 주세요."
        return Answer("되묻기", head, scope=scope, stage="기업미특정", note=note)

    # 5) 사실 조회 - 근거 공시를 찾는다 ----------------------------------------
    if index is None:
        return Answer("확인불가", "검색 범위를 좁히지 못해 공시에서 확인되지 않습니다.",
                      scope=scope,
                      note="기업명(코스피 비금융 50개) 또는 공시 유형을 넣어 다시 "
                           "물어봐 주세요. 데이터를 아직 준비하지 않은 경우라면 "
                           "parsed/chunks.jsonl이 필요합니다.")
    if not index.chunks:
        # 범위는 좁혔는데 그 안에 본문이 한 조각도 없다. 섹션 필터까지 걸리면 생긴다
        # (예: `소송` 유형 공시 162건에 `우발부채` 섹션이 없는 경우).
        # `index.search()`는 빈 색인에 ValueError를 던지므로 여기서 확인불가로 돌린다.
        # 트레이스백이 뜨면 시연이 끊기고, 사용자는 "없다"와 "고장났다"를 구분 못 한다.
        items = scope.get("items") or []
        say = (SAY_UNKNOWN.format(items="·".join(items)) if items
               else "해당 범위의 공시에서 확인되지 않습니다.")
        return Answer("확인불가", say, scope=scope, stage="범위내문서없음",
                      note=f"검색 범위에 해당하는 본문이 없습니다. 범위: {scope_note(scope)}")

    hits = index.search(q, k=k * 4)
    kept, verdict = VF.screen(q, hits, corp=scope.get("corp"),
                              scope_note=scope_note(scope))
    if not kept:
        # 핵심 진술(채점 대상)과 이유·범위(note)를 나눠 둔다. 이유는 심사에서
        # "왜 못 찾았나"에 답하는 부분이라 반드시 사용자에게 보여 준다.
        if verdict.stage == "항목미등록":
            say = SAY_UNKNOWN_ITEM
        else:
            say = SAY_UNKNOWN.format(items="·".join(it.name for it in verdict.items))
        return Answer("확인불가", say, scope=scope, stage=verdict.stage,
                      note=verdict.reason)

    kept = kept[:k]
    vals = V.extract(kept, verdict.items)
    top = kept[0]
    snippet = re.sub(r"\s+", " ", top["text"]).strip()
    if len(snippet) > 300:
        snippet = snippet[:300] + "..."
    names = "·".join(it.name for it in verdict.items)
    body = f"'{names}' 항목을 공시에서 찾았습니다.\n\n{snippet}"
    if not vals and any(it.kind == "수치" for it in verdict.items):
        body += ("\n\n[주의] 표에서 숫자를 구조화해 뽑지 못했습니다. 위 원문을 직접 "
                 "확인해 주세요 — 지어낸 숫자를 쓰지 않습니다.")
    # 사실 조회에도 **같은 유형의 과거 반응과 확인할 점을 붙인다.** 공시 수치 하나만
    # 보여 주면 "이게 큰 건지 작은 건지"를 사용자가 판단할 재료가 없다. 단 블록을
    # 나눠서 **공시에서 읽은 값과 과거 집계를 섞지 않는다.**
    cat = str(top.get("category", "")) or None
    s = past_reaction(cat, car_path=car_path) if cat else None
    return Answer("사실조회", body, evidence=kept, values=vals, scope=scope,
                  stats=s,
                  stats_block=(T.format_staged(s) if s and s.get("n_calc") else ""),
                  checks_block=CL.format_checklist(cat))


def _first_category(q: str, car_path) -> str | None:
    """질문에 들어 있는 공시 유형 중 car_table에 실제로 있는 것 하나."""
    cats = IT.scope_categories(q)
    if not cats:
        return None
    try:
        have = set(T.available_categories(car_path))
    except Exception:
        have = set()
    for c in cats:
        if not have or c in have:
            return c
    return None


# ---------------------------------------------------------------------------
# 범위를 좁혀 색인하기 (+ 캐시)
# ---------------------------------------------------------------------------
def section_keeper(sections, categories):
    """정기보고서에만 섹션 필터를 건다.

    왜 정기보고서만인가: 사업·반기·분기보고서는 한 문서에 재무·임원·사업이 다 들어 있어서
    섹션으로 갈라야 "임원 현황을 물었는데 배당 표가 근거로 붙는" 일을 막는다. 수시공시는
    문서 자체가 그 항목의 담당 자리이므로 섹션(`section_path`)이 비어 있는 게 정상이다.
    색인 비용의 대부분이 토큰화라 **색인 전에** 거르는 것이 속도에도 중요하다."""
    if not sections:
        return None
    flat = [re.sub(r"\s+", "", s) for s in sections]

    def keep(c: dict) -> bool:
        sec = re.sub(r"\s+", "", str(c.get("section_path", "")))
        return any(f in sec for f in flat)
    return keep


def scoped_index(question: str, chunks_path=None, meta=None, *,
                 verbose: bool = True, limit: int | None = None,
                 use_cache: bool = True):
    """질문에서 기업·공시유형·섹션을 알아내 **그 범위만 색인**하고, 캐시에 저장한다.

    왜 범위를 좁히나: `chunks.jsonl`은 54.7만 청크다. 기업 하나만 좁혀도 1.1만 청크·
    18초가 걸려(토큰화 14초 + BM25 5초) 시연을 할 수 없다. 질문의 항목이 공시 유형을
    알려 주므로(`items.scope_categories`) 보통 수백 청크로 줄어든다. 같은 범위를 두 번
    색인하지 않도록 결과를 `agent_cache/`에 저장한다 (`--build-cache`로 미리 만들 수도 있다).

    **범위를 못 좁히면 `None`을 돌려준다.** 기업명도 없고 공시 유형도 직접 말하지 않은
    질문(`테슬라 공시 보여줘`, `부채비율 알려줘`)은 전체를 훑어야 하는데 그러면 10분 넘게
    멈춘다. 그런 질문의 답은 거절·되묻기·확인불가라서 색인이 필요 없다. 받는 쪽은
    `answer(q, index=None)`로 그대로 넘기면 된다.
    """
    if chunks_path is None:
        from paths import data_file
        chunks_path = data_file("parsed", "chunks.jsonl")
    chunks_path = Path(chunks_path)
    if meta is None:
        meta = read_docs_index(chunks_path.parent / "docs_index.csv")

    names = {m["corp_name"] for m in meta.values() if m["corp_name"]}
    scope = question_scope(question, names)
    corp, cats = scope["corp"], scope["categories"]

    if not corp and not scope["said_categories"]:
        # 기업명도 없고 공시 유형도 **직접 말하지 않았다** -> 색인을 만들지 않고 None.
        #
        # 왜 `cats`가 아니라 `said_categories`로 가르나: `부채비율 알려줘`처럼 항목만
        # 말하면 `scope_categories`가 정기보고서 3종을 넣어 준다. 기업을 안 좁힌 채
        # 50개 기업의 정기보고서를 다 토큰화하면 19.5만 청크라 몇 분이 걸린다.
        # 반면 `공급계약 공시가 나오면...`처럼 유형을 직접 말한 질문은 기업을 안 좁혀도
        # 범위가 수천 청크로 작고, 애초에 CAR 표(3단계)로 답한다.
        #
        # 전체 54.7만 청크를 토큰화하면 10분을 넘겨 시연이 멈춘다. 이 경우 답은
        # 거절(1단계)·되묻기(4단계)·확인불가(5단계)이고 모두 색인을 쓰지 않는다.
        if verbose:
            print("[색인] 건너뜀 - 질문에서 기업명도 공시 유형도 찾지 못했습니다. "
                  "기업명(코스피 비금융 50개) 또는 공시 유형을 넣어 다시 물어보세요.")
        return None

    want = None
    if cats:
        want = set()
        for c in cats:
            want |= docs_for(meta, corp=corp, category=c)
    else:
        want = docs_for(meta, corp=corp)
    keep = section_keeper(scope["sections"], cats)

    key = {"corp": corp, "cats": sorted(cats), "sections": sorted(scope["sections"]),
           "limit": limit}

    def build():
        return Index.load(chunks_path, meta=meta, only_rcept=want, limit=limit, keep=keep)

    idx = (cached_index(chunks_path, key, build, verbose=verbose) if use_cache
           else build())
    idx.scope = scope
    if verbose:
        print(f"[색인] {scope_note(scope)} → 공시 "
              f"{len(want) if want is not None else len(meta):,}건, "
              f"청크 {len(idx.chunks):,}개")
    return idx


# ---------------------------------------------------------------------------
# 시연 - 데이터가 없어도 돌려 볼 수 있게
# ---------------------------------------------------------------------------
def demo_index() -> Index:
    from sample import SAMPLE_CHUNKS
    return Index.from_chunks(SAMPLE_CHUNKS)


def demo_car_path() -> Path:
    """합성 car_table.csv + duration.json을 임시 폴더에 만들고 car_table 경로를 돌려준다.

    지속기간 산출물을 **같은 폴더에** 두는 이유: `tools.duration_stats`가 car_table과
    같은 폴더를 먼저 보기 때문이다(같은 실행의 산출물이 가장 믿을 만하다)."""
    import csv
    import json
    import tempfile
    from sample import SAMPLE_CAR, SAMPLE_DURATION
    d = Path(tempfile.mkdtemp())
    p = d / "car_table.csv"
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(SAMPLE_CAR[0]))
        w.writeheader()
        w.writerows(SAMPLE_CAR)
    (d / "duration.json").write_text(
        json.dumps(SAMPLE_DURATION, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def main(argv=None) -> int:
    import argparse
    import json
    ap = argparse.ArgumentParser(description="공시 에이전트")
    ap.add_argument("question", nargs="*", help="질문")
    ap.add_argument("--demo", action="store_true", help="합성 샘플로 시연 (데이터 없이)")
    ap.add_argument("--chunks", help="parsed/chunks.jsonl 경로 (기본: 드라이브)")
    ap.add_argument("--car", help="car_table.csv 경로 (기본: 드라이브)")
    ap.add_argument("--limit", type=int, help="색인할 청크 수 제한 (시험용)")
    ap.add_argument("--json", action="store_true", help="구조화 출력(text/values/route)")
    ap.add_argument("--no-cache", action="store_true", help="색인 캐시를 쓰지 않는다")
    ap.add_argument("--details", action="store_true",
                    help="접어 둔 세부(지속기간·범위 확장 경로)를 펼친다")
    ap.add_argument("--llm", action="store_true",
                    help="맨 위 한 줄 요약을 해설 모델(MODEL_EXPLAIN)이 쓴다 "
                         "— 검사를 통과한 것만 채택하고, 키가 없으면 규칙 요약")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    if a.demo:
        idx, car = demo_index(), demo_car_path()
        print(f"[시연] 합성 샘플 {len(idx.chunks)}개 청크로 실행합니다. 실제 공시가 아닙니다.\n")
    else:
        idx, car = None, a.car            # 질문마다 범위를 좁혀 색인한다(아래)

    questions = [" ".join(a.question)] if a.question else [
        "삼성전자 부채비율은 얼마야?",
        "공급계약 공시가 나오면 주가가 보통 어떻게 움직였어?",
        "LG에너지솔루션 지금 사도 될까?",
        "SK하이닉스 시설투자 공시 금액이 얼마야?",
        "삼성전자 CEO 이름이 뭐야?",
        "삼성전자",
    ]
    meta = None
    for q in questions:
        print("=" * 64)
        print(f"Q. {q}")
        use = idx
        if use is None:                    # 실데이터: 질문 범위만 색인한다
            try:
                if meta is None:
                    cp = Path(a.chunks) if a.chunks else None
                    if cp is None:
                        from paths import data_file
                        cp = Path(data_file("parsed", "chunks.jsonl"))
                    meta = read_docs_index(cp.parent / "docs_index.csv")
                    a.chunks = str(cp)
                use = scoped_index(q, a.chunks, meta, limit=a.limit,
                                   use_cache=not a.no_cache)
            except FileNotFoundError as e:
                print(f"{e}\n\n데이터 없이 돌려 보려면:  python src/agent/answer.py --demo")
                return 1
        r = answer(q, index=use, car_path=car, use_llm=a.llm, details=a.details)
        if a.json:
            print(json.dumps(r.to_dict(), ensure_ascii=False, indent=2))
        else:
            print(f"[{r.kind}]")
            print(r)
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
