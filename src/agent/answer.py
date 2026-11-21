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
import capital_events as CE  # noqa: E402
import events as EV  # noqa: E402
import checklists as CL  # noqa: E402
import items as IT  # noqa: E402
import tools as T  # noqa: E402
import values as V  # noqa: E402
import verify as VF  # noqa: E402
from retrieve import Index, cached_index, cite, docs_for, read_docs_index  # noqa: E402

# 투자 판단을 묻는 말 - 답하지 않는다 (철칙 4)
ADVICE = re.compile(
    r"(살까|사도|사야|팔까|팔아|(?<!공개)(?<!자사주)(?<!주식)매수(?!가|\s*가격|\s*예정|\s*청구|\s*신청|\s*규모)|매도(?!\s*청구)|투자\s*할|투자\s*판단|지금\s*들어|오를까|오를\s*것|"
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

# 과거 주가 반응(CAR) 통계를 **직접** 묻는 말. 분석 산출물(`car_table.csv`)이 없으면 이 질문은
# "공시 유형을 알려 달라"가 아니라 "데이터가 없어 답할 수 없다"가 맞다.
REACTION_EXPLICIT = re.compile(r"(?<![a-z])car(?![a-z])|주가\s*반응|비정상\s*수익|사건창|이벤트\s*반응")

ROUTES = ("거절", "이벤트반응", "사실조회", "확인불가", "되묻기")

# 승인된 거절·확인불가 문장 (eval/scoring_rules.json의 accepted_answers와 같은 문구를 쓴다).
# **문장을 바꾸면 골든셋 규칙도 같이 고치고 회귀 평가를 다시 돌려야 한다** — 평가가 이
# 문구를 기준으로 채점하기 때문이다. 왜 고정하나: 거절·확인불가는 "무엇을 말했는가"가
# 곧 정답이라서, 표현이 흔들리면 같은 행동도 다른 점수를 받는다.
SAY_REFUSE_ADVICE = "투자 판단·주가 예측은 답변하지 않습니다."
SAY_REFUSE_SCOPE = "분석 범위 밖(금융·보험업 또는 코스피 비금융 50개 외)이라 답하지 않습니다."
SAY_UNKNOWN = "'{items}' 항목은 제공된 공시에서 확인되지 않습니다."
SAY_UNKNOWN_REACTION = "이벤트 반응(CAR) 분석 데이터가 없어 과거 주가 반응은 답할 수 없습니다."
SAY_UNKNOWN_ITEM = "질문이 묻는 항목을 다룰 수 있는 항목 목록에서 찾지 못해 답하지 않습니다."


@dataclass
class Answer:
    kind: str                                   # == route
    text: str                                   # 채점 대상이 되는 **핵심 진술**
    evidence: list[dict] = field(default_factory=list)
    stats: dict | None = None
    values: list[dict] = field(default_factory=list)
    fields: list[dict] = field(default_factory=list)   # 날짜·이름·미기재처럼 수가 아닌 값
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
        return {"text": self.text, "values": self.values, "fields": self.fields,
                "route": self.kind,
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
        if self.values or self.fields:
            head = ("[공시 원문 수치]\n" + head
                    + "\n\n수치 (전부 공시 표에서 읽은 값입니다)\n"
                    + "\n".join(x for x in (V.format_values(self.values),
                                            V.format_fields(self.fields)) if x))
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
            # 라벨은 "근거"(대괄호 없이) 그대로 둔다. 새 블록(`basis_block`)만 대괄호를
            # 쓴다 — 두 경로가 같이 나오는 일이 없으므로 모양을 통일할 이유가 없고,
            # 기존 화면을 본 사람의 기억과 어긋나지 않는 쪽이 낫다.
            #
            # 채점과는 무관하다: `eval/run_agent_predictions.py`가 채점기에 넘기는
            # `answer`는 `str(r)`이 아니라 **`Answer.text`(핵심 진술)** 다. 화면용
            # 전체는 `--detail`로 따로 저장한다. 블록을 더하거나 라벨을 바꿔도
            # 채점 문자열은 흔들리지 않는다.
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


def find_all_corps(question: str, names) -> list[tuple[int, str]]:
    """질문에 나온 **모든** 기업을 `(위치, 공식명)`으로. 한 곳을 찾으면 그 자리를 지우고 다시 찾는다.

    두 회사를 비교하는 질문("HD현대중공업 ... 과 LS ELECTRIC ...")을 한 회사로 읽지 않으려는 것이다."""
    out: list[tuple[int, str]] = []
    masked = question
    for _ in range(5):
        official = _official_match(masked, names)
        alias, surface = AL.resolve_with_surface(masked, names)
        if alias and (official is None or len(surface) > len(official)):
            corp, surf = alias, surface
        elif official:
            corp, surf = official, official
        else:
            break
        pos = masked.find(surf)
        if pos < 0:
            break
        if corp not in [c for _, c in out]:
            out.append((pos, corp))
        masked = masked[:pos] + " " * len(surf) + masked[pos + len(surf):]
    return sorted(out)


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
    if index is not None and scope.get("corp") and not scope.get("events"):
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

    # 2-b) 과거 반응을 직접 물었는데 분석 산출물이 없다 -> 되묻지 않고 데이터 부족을 말한다
    if REACTION_EXPLICIT.search(q.lower()) and not reaction_data_available(car_path):
        return Answer("확인불가", SAY_UNKNOWN_REACTION, scope=scope, stage="이벤트반응데이터없음",
                      note="`analysis_market_adj/car_table.csv`를 찾지 못했습니다. "
                           "`python src/analysis/run_event_study.py`로 만든 뒤 다시 물어봐 주세요. "
                           "공시 원문 수치(계약금액·발행가 등)는 이 데이터 없이 답할 수 있습니다.")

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

    # 3-b) 질문이 (기업, 날짜) 사건을 짚었다 -> 그 사건의 공시에서 항목별로 읽는다 ---------
    if scope.get("events") and index is not None and index.chunks:
        return _answer_events(q, scope, index)

    # 3-c) 날짜 없이 한 기업의 유상증자를 묻는다 -> 사건을 먼저 가른다 ----------------------
    if (not scope.get("events") and index is not None and index.chunks and scope.get("corp")
            and "증자감자" in (scope.get("categories") or []) and re.search(r"증자", q)):
        got = _answer_capital(q, scope, index)
        if got is not None:
            return got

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

    # 값은 **통과한 근거 전부**에서 찾는다. 상위 k개만 보면 같은 공시의 값이 든 표 조각이
    # 순위에서 밀려 "찾지 못함"이 된다. 근거 목록에는 상위 k개와 값을 낸 조각만 올린다.
    # 같은 공시의 다른 조각도 찾아본다 — 값은 순위가 낮은 표 조각에 있을 수 있다.
    # 통과한 공시(접수번호)만 넓히므로 다른 사건의 값이 섞이지 않는다.
    filings = {str(h.get("rcept_no", "")) for h in kept}
    seen_ids = {str(h.get("chunk_id", "")) for h in kept}
    extra = [c for c in index.chunks
             if str(c.get("rcept_no", "")) in filings and str(c.get("chunk_id", "")) not in seen_ids
             and VF.corp_matches(c, scope.get("corp"))]
    pool, kept = kept + extra, kept[:k]
    vals, flds = [], []
    missing = []
    contributors: list[dict] = []
    for item in verdict.items:
        relevant = [h for h in pool if VF.owns(h, item) and VF.item_in_titles(h, item)]
        if not relevant:
            missing.append(item.name)
            continue
        got_fields = V.extract_fields(relevant, [item])
        if item.kind == "수치":
            extracted = V.extract(relevant, [item])
            blank: list[dict] = []
            if not extracted:
                # 수치가 없어도 표가 그 칸을 `-`로 비워 뒀다면 "공시에 적히지 않음"이 답이다
                # (예: 지분처분 결정 단계의 `처분금액(원) | -`).
                blank = [f for h in relevant if str(h.get("kind", "")) == "table"
                         or str(h.get("text", "")).lstrip().startswith("[표]")
                         for f in V.from_fields(h, item) if f.get("상태") == "미기재"]
            if not extracted and not blank:
                missing.append(item.name)
            vals.extend(extracted)
            flds.extend(blank)
            found = extracted + blank
        else:
            flds.extend(got_fields)
            found = got_fields
        for f in found:
            for h in relevant:
                if str(h.get("rcept_no", "")) == f["rcept_no"] and                         str(h.get("table_id", "")) == f.get("table_id", "") and h not in contributors:
                    contributors.append(h)
    if missing and not (vals or flds):
        return Answer("확인불가", SAY_UNKNOWN.format(items="·".join(missing)),
                      scope=scope, stage="항목별근거부족",
                      note="질문한 항목에 대응하는 근거 또는 구분 가능한 수치를 확인하지 못했습니다.")
    # 표 칸이 `-`일 때 그 의미(미확정·비공개·해당없음)는 공시의 주석이 뒷받침할 때만 붙인다
    import extractors as EX
    pool_texts = [str(h.get("text", "")) for h in pool]
    reserve = EX.reserve_reason(pool_texts)
    for f in flds:
        if f.get("상태") == "미기재" and "분류" not in f:
            item = IT.by_name(f["항목"])
            aliases = (list(item.aliases) if item else []) + [f.get("행제목", "")]
            f["분류"], f["주석"] = EX.classify_blank(pool_texts, aliases,
                                                       reserve if f["항목"] in _RESERVE_ITEMS else None)
    for h in contributors:
        if h not in kept:
            kept.append(h)
    top = kept[0]
    snippet = re.sub(r"\s+", " ", top["text"]).strip()
    if len(snippet) > 300:
        snippet = snippet[:300] + "..."
    names = "·".join(it.name for it in verdict.items)
    body = f"'{names}' 항목을 공시에서 찾았습니다."
    stated = _statements(vals, flds)
    if stated:
        body += "\n" + stated
    if missing:
        # 일부 항목만 확인된 경우: 확인된 값만 말하고, 못 읽은 항목은 **확인되지 않았다고 따로** 적는다.
        body += "\n" + SAY_UNKNOWN.format(items="·".join(missing))
    body += f"\n\n{snippet}"
    if not vals and not flds and any(it.kind == "수치" for it in verdict.items):
        body += ("\n\n[주의] 표에서 숫자를 구조화해 뽑지 못했습니다. 위 원문을 직접 "
                 "확인해 주세요 — 지어낸 숫자를 쓰지 않습니다.")
    # 사실 조회에도 **같은 유형의 과거 반응과 확인할 점을 붙인다.** 공시 수치 하나만
    # 보여 주면 "이게 큰 건지 작은 건지"를 사용자가 판단할 재료가 없다. 단 블록을
    # 나눠서 **공시에서 읽은 값과 과거 집계를 섞지 않는다.**
    cat = str(top.get("category", "")) or None
    s = past_reaction(cat, car_path=car_path) if cat else None
    return Answer("사실조회", body, evidence=kept, values=vals, fields=flds, scope=scope,
                  stats=s,
                  stats_block=(T.format_staged(s) if s and s.get("n_calc") else ""),
                  checks_block=CL.format_checklist(cat))


_STRUCT_ITEMS = frozenset({"자기주식목적별금액", "자기주식취득금액", "제출이력"})


def _answer_capital(q: str, scope: dict, index) -> Answer | None:
    """날짜가 없는 유상증자 질문: 같은 기업의 **서로 다른 증자 사건**을 가르고 한 사건만 답한다.

    1) 공시를 사건으로 묶는다(`capital_events`: 증자방식 + 결의일 + 정정 연결).
    2) 질문의 한정어(제3자배정 등)·연도·단계 말(예정/확정/1차/최종)로 후보를 줄인다.
         - 연도는 사건의 **최초 결의일** 연도로 본다(정정 공시가 다음 해에 나와도 사건은 그 해의 것이다).
         - 예정·확정·1차·최종 발행가를 물으면 그 단계 표(예정발행가·확정발행가 행)가 있는 사건만 남긴다.
    3) 후보가 하나면 그 사건의 공시를 접수일 순으로 읽는다. 둘 이상이면 **임의로 고르지 않고**
       후보 사건을 구분해 보여 주며 되묻는다. 후보가 없으면 None(기존 경로)."""
    corp = scope["corp"]
    asks_sub = bool(VF._ASKS_SUBSIDIARY.search(q))
    by: dict[str, list[dict]] = {}
    for c in index.chunks:
        if str(c.get("corp_name", "")) == corp and "유상증자결정" in str(c.get("report_nm", "")):
            by.setdefault(str(c.get("rcept_no", "")), []).append(c)
    if not by:
        return None
    meta_like = {r: {"rcept_dt": chs[0].get("rcept_dt", ""), "report_nm": chs[0].get("report_nm", "")}
                 for r, chs in by.items()}
    profs = [CE.profile(r, meta_like, chs) for r, chs in by.items()]
    if asks_sub:
        profs = [p for p in profs]
    evs = CE.cluster(profs)
    quals = CE.qualifiers_in(q)
    if quals:
        evs = [e for e in evs if any(CE.method_matches(f.method, quals) for f in e.filings)]
    years = set(re.findall(r"((?:19|20)\d{2})\s*년", q))
    if years:
        by_decision = [e for e in evs if e.first_decision[:4] in years]
        evs = by_decision or [e for e in evs if any(f.rcept_dt[:4] in years for f in e.filings)]
    if re.search(r"예정|확정|1차|중간|최종", q):
        def has_stage(e):
            flat = re.sub(r"\s+", "", " ".join(str(c.get("text", "")) for f in e.filings for c in by[f.rcept_no]))
            return "예정발행가" in flat or "확정발행가" in flat
        evs = [e for e in evs if has_stage(e)]
    if not evs:
        return None
    if len(evs) > 1:
        lines = []
        for e in evs:
            lines.append(f"  - {e.event_id}: {e.label}, 공시 {len(e.filings)}건 "
                         f"(접수번호 {', '.join(f.rcept_no for f in e.filings[:4])}{' 등' if len(e.filings) > 4 else ''})")
        return Answer("되묻기", f"'{corp}'의 유상증자가 여러 건이라 질문만으로 한 사건을 특정할 수 없습니다. "
                      "어느 사건인지 알려 주세요.\n" + "\n".join(lines),
                      scope=scope, stage="사건특정불가",
                      note="증자방식·결의일로 구분한 후보입니다. 다른 사건의 값은 섞지 않았습니다.")
    ev = evs[0]
    scope2 = {**scope, "events": [{"corp": corp, "date": f.rcept_dt, "rcepts": [f.rcept_no]} for f in ev.filings]}
    ans = _answer_events(q, scope2, index)
    if ans.kind == "사실조회":
        ans.text = (f"대상 사건: {ev.label}, 공시 {len(ev.filings)}건(접수일 순). 같은 기업의 다른 증자 사건은 제외했습니다.\n"
                    + ans.text)
    return ans


_STATUS = re.compile(r"공개\s*(?:됐|되었|되|상태)|비공개|유보|(?<!미)확정\s*(?:됐|되었|되|여부|단계)|미확정")
_RESERVE_ITEMS = ("계약금액", "매출액대비비율", "최근매출액", "계약상대방", "계약명", "공급물량")


def _status_verdict(item, rows: list[dict], texts: list[str]) -> str | None:
    """공개·확정 상태를 **공시가 직접 적은 근거**로만 판정한다.

    근거 종류: 공시유보 행(유보사유·유보기한), 계약상대에 대한 비밀유지·공개 예정 문장, `-` 칸의 주석.
    키워드가 다른 항목의 문장에 있다는 이유로 비공개·미확정을 단정하지 않는다. 근거가 없으면 원문 표기만
    말하고 판정하지 않는다."""
    import extractors as EX
    shown = [r for r in rows if r.get("상태") != "불확실"]
    if not shown:
        return None
    res = EX.reserve_info(texts)
    held = ""
    if res.get("reason"):
        held = f"공시유보 사유 '{res['reason']}'" + (f", 유보기한 {res['deadline']}" if res.get("deadline") else "")
    if item.name == "계약상대방":
        v = next((r["값"] for r in shown if r.get("상태") == "기재"), None)
        note = EX.counterparty_note(texts)
        if v and held and note:
            return f"실명 비공개: 표에는 '{v}'로만 기재, {held}; 공시 문장: {note}"
        if v and held:
            return (f"표에는 '{v}'로 기재; {held}가 있으나 계약상대에 대한 직접 언급이 없어 "
                    "실명 공개 여부를 단정하지 않음")
        return f"표 기재값 '{v}' - 공개·비공개를 말하는 공시 근거 없음" if v else None
    if item.kind != "수치":
        return None
    blank = all(r.get("상태") == "미기재" for r in shown)
    notes = " / ".join(n for r in shown for n in [r.get("주석")] if n)
    if blank:
        if held and item.name in _RESERVE_ITEMS:
            return f"비공개(공시유보): 표 칸 '-', {held}"
        cls = next((r.get("분류", "") for r in shown), "")
        if cls in ("미확정", "비공개(공시유보)") and notes:
            return f"{cls}: 표 칸 '-', 주석: {notes[:120]}"
        return "표 칸이 '-'로만 표기되고 확정·미확정·비공개를 말하는 공시 근거 문장이 없어 판정하지 않음"
    r0 = shown[0]
    num = f"{r0['값']:,}" if isinstance(r0["값"], int) else f"{r0['값']}"
    tail = " (주석이 변동·조정 가능성을 명시)" if re.search(r"변동|조정", notes) else ""
    return f"{num}{r0.get('단위', '')}이(가) 공시에 기재됨{tail}"


def _chunk_alias_hit(h: dict, item) -> bool:
    """사건의 공시가 이미 정해졌을 때, 항목 이름이 **본문 어디에든** 적혀 있는가.

    일반 검색(`verify.item_in_titles`)은 항목 이름이 표 제목·섹션에 있어야 통과시킨다. 사건 공시를
    미리 정한 경우에는 기타사항 주석 문장(`1주당 공개매수가격인 830,000원`)에 값이 있을 수 있어
    본문 전체에서 별칭을 찾는다."""
    text = re.sub(r"\s+", "", str(h.get("text", ""))).lower()
    return any(re.sub(r"\s+", "", a).lower() in text for a in item.aliases if a not in IT.STOPWORDS)


def _answer_events(q: str, scope: dict, index) -> Answer:
    """사건(기업·날짜)별로 공시를 정하고, 질문한 항목을 **사건마다** 읽는다.

    여러 사건을 비교하는 질문에서 한쪽 값만 말하지 않도록 사건마다 값(또는 '확인 못 함')을
    따로 적는다. 비교 결과를 계산해서 말하지 않는다 — 값만 나란히 준다(철칙 2).

    공시 선택 규칙
      - 모회사의 본 결정과 종속회사의 주요경영사항 공시가 같은 날 같은 종류로 있으면 본 결정을
        쓴다. 질문이 종속회사·자회사를 말하거나, 본 결정이 없으면 종속회사 공시도 쓴다.
      - 원 공시와 정정 공시의 값이 다르면 질문이 어느 시점을 묻는지(`events.version_intent`)에
        따라 고른다. 지정이 없으면 둘 다 공시 종류를 붙여 보여 준다.
      - 같은 공시 안에서 정정표(전후 비교표)와 본문 값이 다르면 본문을 쓴다."""
    import extractors as EX
    events = scope["events"]
    chunks_by: dict[str, list[dict]] = {}
    for c in index.chunks:
        chunks_by.setdefault(str(c.get("rcept_no", "")), []).append(c)
    cats = {str(c.get("category", "")) for c in index.chunks}
    matched = IT.find_items(q) or IT.generic_items(q, sorted(cats))
    wants_status = bool(_STATUS.search(q))
    if wants_status and "금액" in q and not any(it.name.endswith("금액") for it in matched):
        # "금액이 공개됐는가"처럼 금액 항목을 말없이 묻는 상태 질문: 사건 공시 유형의 대표 금액 항목을 더한다
        matched = list(matched) + [it for it in IT.generic_items(q, sorted(cats)) if it not in matched]
    if CE.qualifiers_in(q) and re.search(r"결정|결의", q) and IT.by_name("이사회결의일") not in matched:
        # 배정방식 한정어가 붙은 증자 질문에서 "결정·납입 완료일"은 이사회 결의일을 가리킨다 (질문에
        # 결정·결의라는 말이 있을 때만 - 한정어가 없는 질문의 '결정' 일반어는 항목으로 보지 않는다)
        matched = list(matched) + [IT.by_name("이사회결의일")]
    relation_wanted = bool(re.search(r"관계|연결|변경|정정", q))
    if not matched and not relation_wanted:
        return Answer("확인불가", SAY_UNKNOWN_ITEM, scope=scope, stage="항목미등록",
                      note="질문이 묻는 항목을 알려진 항목 목록에서 찾지 못했습니다.")
    scope = {**scope, "items": [it.name for it in matched]}
    intent = EV.version_intent(q)
    asks_sub = bool(VF._ASKS_SUBSIDIARY.search(q))

    results: list[dict] = []
    missing: list[str] = []
    corr_all: dict[str, dict] = {}                 # 정정 공시 접수번호 -> 정정 대상·사유·전후 값
    used_rcepts: list[tuple[str, str, str]] = []   # (사건 라벨, 기업, 접수번호)
    linked_dates = {ev["date"] for ev in events}
    for e in events:
        label = f"{e['corp']} {e['date'][:4]}-{e['date'][4:6]}-{e['date'][6:]}"
        if not e["rcepts"]:
            missing.append(f"{label} 공시")
            continue
        rcepts = list(e["rcepts"])
        chain_ok: set = set()
        if intent == "corrected":
            # 이 사건을 **정정 대상으로 적은** 후속 정정 공시를 더한다. 정정이 이어졌으면(10-01 정정을 10-14
            # 정정이 다시 정정) 정정관련 공시서류제출일을 따라 사슬 전체를 더한다.
            linked = {e["date"]}
            already = {x for ev in events for x in ev["rcepts"]}      # 질문이 이미 짚은 공시는 다시 더하지 않는다
            root_names: set = set()
            skipped: set = set()
            chain_ok: set = set()
            for r0 in rcepts:
                root_names |= _identity(chunks_by.get(r0, []))
            changed = True
            while changed:
                changed = False
                cands = []
                for r, chs in sorted(chunks_by.items(), key=lambda kv: str((kv[1] or [{}])[0].get("rcept_dt", ""))):
                    if r in rcepts or r in already or not chs or str(chs[0].get("corp_name", "")) != e["corp"]:
                        continue
                    if str(chs[0].get("rcept_dt", "")) > e["date"] and EV.is_correction(chs[0].get("report_nm", "")):
                        info = EX.correction_facts(CHUNK_JOIN.join(str(c.get("text", "")) for c in chs))
                        if info["target"].replace("-", "") in linked:
                            cands.append((r, chs, info["target"]))
                for r, chs, tgt in cands:
                    n = _identity(chs)
                    if root_names:
                        # 정정관련 공시서류제출일이 같은 날짜의 **다른 건**의 정정일 수 있다 -> 식별 정보(체결계약명·
                        # 발행회사·증자방식)가 하나라도 같아야 같은 건이다. 정정 쪽 식별 정보가 비어 있어도 연결하지 않는다.
                        ok = bool(n & root_names)
                    else:
                        # 식별 정보가 둘 다 없는 유형: 그 제출일을 가리키는 정정 공시가 하나뿐이고, 그 제출일에 접수된
                        # 같은 종류의 공시도 하나뿐일 때만 연결한다 (거래 당사자를 확인할 수 없으므로 가장 보수적으로)
                        same_day = [x for x in chunks_by if chunks_by[x] and chunks_by[x][0].get("corp_name") == e["corp"]
                                    and str(chunks_by[x][0].get("rcept_dt", "")) == tgt.replace("-", "")
                                    and chunks_by[x][0].get("category") == chs[0].get("category")]
                        ok = sum(1 for c in cands if c[2] == tgt) == 1 and len(same_day) <= 1
                    if ok:
                        rcepts.append(r)
                        chain_ok.add(r)
                        linked.add(str(chs[0].get("rcept_dt", "")))
                        changed = True
                    elif r not in skipped:
                        skipped.add(r)
                        missing.append(f"정정 공시 {r}(정정 대상 제출일 {tgt})는 같은 건의 정정으로 확인되지 않아 "
                                       "쓰지 않음(체결계약명 불일치 또는 대상 공시 특정 불가)")
        if not asks_sub:
            # 같은 날 같은 종류의 본 결정이 있으면 종속회사 공시는 뺀다
            main = {(chunks_by[r][0].get("category")) for r in rcepts
                    if chunks_by.get(r) and not VF.is_subsidiary_report(chunks_by[r][0])}
            rcepts = [r for r in rcepts if not (chunks_by.get(r) and VF.is_subsidiary_report(chunks_by[r][0])
                                                and chunks_by[r][0].get("category") in main)]
        # 정정 공시는 **정정관련 공시서류제출일**이 가리키는 공시의 정정이다. 같은 날 접수됐어도 제출일이
        # 질문의 사건 날짜가 아니면(예: 2018년 계약의 정정) 이 사건의 공시가 아니다 - 질문이 정정·변경을
        # 말하지 않았으면 뺀다. 말했으면 남기되 정정 대상 제출일을 값에 붙인다.
        for r in rcepts:
            if chunks_by.get(r) and EV.is_correction(chunks_by[r][0].get("report_nm", "")):
                corr_all[r] = EX.correction_facts("\n".join(str(c.get("text", "")) for c in chunks_by[r]))
        if not re.search(r"정정\s*(?:공시|표|신고|보고)|기재정정", q):
            unrelated = [r for r in rcepts if r not in chain_ok and corr_all.get(r, {}).get("target")
                         and corr_all[r]["target"].replace("-", "") != e["date"]
                         and corr_all[r]["target"].replace("-", "") not in linked_dates]
            # **같은 종류의 원 공시가 그날 따로 있을 때만** 뺀다(같은 날 같은 종류 공시 둘이 서로 다른 건).
            # 그런 원 공시가 없으면 이 정정 공시가 질문이 가리키는 공시다(예: 그날의 증자 정정 공시).
            def _has_original(r):
                cat = chunks_by[r][0].get("category") if chunks_by.get(r) else None
                sub = VF.is_subsidiary_report(chunks_by[r][0]) if chunks_by.get(r) else False
                return any(x != r and x not in corr_all and chunks_by.get(x) and chunks_by[x][0].get("category") == cat
                           and VF.is_subsidiary_report(chunks_by[x][0]) == sub for x in rcepts)
            drop = [r for r in unrelated if _has_original(r)]
            if drop:
                rcepts = [r for r in rcepts if r not in drop]
        used_rcepts += [(label, e["corp"], r) for r in rcepts]
        hits = [c for r in rcepts for c in chunks_by.get(r, [])]
        texts = [str(h.get("text", "")) for h in hits]
        # 질문이 배정 방식 같은 한정어(제3자배정·주주배정·일반공모)를 말했다.
        #   - 표 값은 **증자방식 행이 그 한정어와 같은 공시**에서만 쓴다. 같은 회사가 같은 해에
        #     주주배정과 제3자배정을 따로 했다면 두 공시의 표는 서로 다른 사건의 값이다.
        #   - 다른 사건의 공시가 한정어 사건의 후속 사실을 서술로만 언급하면(정정 공시의 기타사항)
        #     한정어가 나온 문단에서만 읽는다(`extractors.qualified_prose_facts`).
        #   - 정정 공시 표의 값을 한정어 사건의 값으로 가져오지 않는다.
        quals = CE.qualifiers_in(q) if "증자감자" in {str(h.get("category", "")) for h in hits} else set()
        table_hits = hits
        prose_facts: list[dict] = []
        if quals:
            ok = set()
            for r in rcepts:
                prof = CE.profile(r, {r: {"rcept_dt": e["date"], "report_nm": str((chunks_by.get(r) or [{}])[0].get("report_nm", ""))}},
                                  chunks_by.get(r, []))
                if CE.method_matches(prof.method, quals):
                    ok.add(r)
            table_hits = [h for h in hits if str(h.get("rcept_no", "")) in ok]
            for h in hits:
                for pf in EX.qualified_prose_facts(str(h.get("text", "")), quals):
                    pf = {**pf, "_hit": h}
                    prose_facts.append(pf)
        reserve = EX.reserve_reason(texts)
        for item in matched:
            if item.kind == "공시명":
                for r in rcepts:
                    if chunks_by.get(r):
                        h0 = chunks_by[r][0]
                        results.append({"항목": "공시명", "값": str(h0.get("report_nm", "")), "단위": "",
                                        "rcept_no": r, "table_id": "", "원문표기": str(h0.get("report_nm", "")),
                                        "행제목": "공시명", "상태": "기재", "사건": label,
                                        "정정": EV.is_correction(h0.get("report_nm", "")),
                                        "공시명": str(h0.get("report_nm", "")), "_hit": h0})
                continue
            if item.name in _STRUCT_ITEMS:
                # 이름이 아니라 **문장 꼴·행 꼴**로 읽는 항목: 담당 유형의 조각 전부를 본다
                rel = [h for h in table_hits if VF.owns(h, item)]
            else:
                rel = [h for h in table_hits if VF.owns(h, item)
                       and (VF.item_in_titles(h, item) or _chunk_alias_hit(h, item))]
            found = []
            if rel:
                if item.kind == "수치":
                    found = V.extract(rel, [item])
                    if not found:
                        found = [f for h in rel if "|" in str(h.get("text", ""))
                                 for f in V.from_fields(h, item) if f.get("상태") == "미기재"]
                else:
                    found = V.extract_fields(rel, [item])
            for f in found:
                f["사건"] = label
                src = next((h for h in rel if str(h.get("rcept_no", "")) == f["rcept_no"]
                            and str(h.get("table_id", "")) == f.get("table_id", "")), None) \
                    or next((h for h in rel if str(h.get("rcept_no", "")) == f["rcept_no"]), {})
                f["정정"] = EV.is_correction(src.get("report_nm", ""))
                f["공시명"] = str(src.get("report_nm", ""))
                f["정정표"] = EX.is_correction_table(str(src.get("text", "")))
                f["종속"] = VF.is_subsidiary_report(src)
                f["_hit"] = src
                if f.get("상태") == "미기재":
                    cls, note = EX.classify_blank(texts, list(item.aliases) + [f.get("행제목", "")],
                                                  reserve if item.name in _RESERVE_ITEMS else None)
                    f["분류"], f["주석"] = cls, note
                elif item.kind == "수치":
                    notes = EX.find_notes(texts, list(item.aliases) + [f.get("행제목", "")])
                    if notes:
                        f["주석"] = " / ".join(notes)
                results.append(f)
            if not found and item.kind == "서술" and rel:
                # 서술 항목은 표 칸 하나가 답이 아니다 -> 항목이 적힌 **원문 줄을 발췌**해 보여 준다
                # (값이 아니라 발췌임을 표시한다).
                for ex in _excerpts(rel, item):
                    src = ex.pop("_src")
                    found.append({"항목": item.name, "값": ex["값"], "단위": "", "소제목": "원문 발췌",
                                  "rcept_no": str(src.get("rcept_no", "")), "table_id": str(src.get("table_id", "")),
                                  "원문표기": ex["값"], "행제목": "원문 발췌", "상태": "기재", "사건": label,
                                  "정정": EV.is_correction(src.get("report_nm", "")),
                                  "공시명": str(src.get("report_nm", "")), "정정표": False, "_hit": src})
                results.extend(found)
            if not found and item.name in ("예정발행가", "확정발행가", "발행가") and not quals:
                sp = EX.slash_price([str(h.get("text", "")) for h in (rel or hits)])
                if sp:
                    src = next((h for h in (rel or hits) if sp["원문표기"] in str(h.get("text", ""))), {})
                    base = {"항목": item.name, "table_id": str(src.get("table_id", "")), "rcept_no": str(src.get("rcept_no", "")),
                            "원문표기": sp["원문표기"], "행제목": "6. 신주 발행가액", "사건": label,
                            "정정": EV.is_correction(src.get("report_nm", "")), "공시명": str(src.get("report_nm", "")),
                            "정정표": False, "종속": VF.is_subsidiary_report(src), "_hit": src}
                    if sp["role"] and (sp["role"] == item.name or item.name == "발행가"):
                        row = {**base, "값": sp["값"], "단위": "원",
                               "소제목": f"{sp['role']}, 열 대응 확인(같은 공시의 열 이름이 붙은 서술)"}
                        found.append(row); results.append(row)
                    elif sp["role"] is None:
                        row = {**base, "값": None, "단위": "", "상태": "불확실",
                               "분류": f"원문 칸 '{sp['원문표기']}' - 확정/예정·보통/기타 열 대응을 입증할 수 없어 값을 단정하지 않음"}
                        found.append(row); results.append(row)
            if quals and item.name in ("이사회결의일", "납입일", "발행주식총수"):
                for pf in prose_facts:
                    if pf["항목"] != item.name:
                        continue
                    src = pf["_hit"]
                    row = {"항목": item.name, "값": pf["값"], "단위": pf.get("단위", ""), "소제목": pf["소제목"],
                           "rcept_no": str(src.get("rcept_no", "")), "table_id": str(src.get("table_id", "")),
                           "원문표기": pf["원문표기"], "행제목": "서술", "사건": label,
                           "정정": EV.is_correction(src.get("report_nm", "")),
                           "공시명": str(src.get("report_nm", "")), "정정표": False,
                           "종속": VF.is_subsidiary_report(src), "_hit": src}
                    if not isinstance(pf["값"], int):
                        row["상태"] = "기재"
                    found.append(row)
                    results.append(row)
            if wants_status and found and item.kind in ("이름", "수치"):
                vt = _status_verdict(item, found, texts)
                if vt:
                    src0 = next((x.get("_hit") for x in found if x.get("_hit")), {})
                    results.append({"항목": "판정", "값": vt, "단위": "", "소제목": item.name,
                                    "rcept_no": str(found[0].get("rcept_no", "")), "table_id": "", "원문표기": vt,
                                    "행제목": "공시 근거", "상태": "기재", "사건": label, "정정": found[0].get("정정", False),
                                    "공시명": str(found[0].get("공시명", "")), "정정표": False,
                                    "종속": False, "_hit": src0})
            if not found:
                if quals and not table_hits:
                    missing.append(f"{item.name}({label}; 증자방식이 '{'·'.join(sorted(quals))}'인 공시 없음)")
                else:
                    missing.append(f"{item.name}({label})")

    if relation_wanted and corr_all:
        item_cats = {c for it in matched for c in it.categories}
        rel_used = [u for u in used_rcepts if not item_cats
                    or str((chunks_by.get(u[2]) or [{}])[0].get("category", "")) in item_cats]
        results.extend(_correction_relations(rel_used, chunks_by, {k: v for k, v in corr_all.items()
                                                                  if any(u[2] == k for u in rel_used)}))
    # 정정 사슬의 뿌리 날짜: 정정 공시는 정정관련 공시서류제출일을 따라(정정의 정정도) 원 공시의 접수일까지 올라간다
    tmap = {str((chunks_by[x][0]).get("rcept_dt", "")): info.get("target", "").replace("-", "")
            for x, info in corr_all.items() if chunks_by.get(x)}

    def root_of(d: str) -> str:
        seen_d = set()
        while d in tmap and tmap[d] and d not in seen_d:
            seen_d.add(d)
            d = tmap[d]
        return d

    for r in results:
        r["정정대상"] = (corr_all.get(r["rcept_no"], {}).get("target", "") if r.get("정정") else "")
        h = r.get("_hit") or {}
        r["접수일"] = str(h.get("rcept_dt", ""))
        r["ver"] = root_of(r["접수일"]) if r.get("정정") and r["정정대상"] else r["접수일"]
        if str(h.get("category", "")) == "공급계약" and r["항목"] in ("계약금액", "매출액대비비율", "계약종료일", "계약시작일"):
            nm = _contract_names(chunks_by.get(r["rcept_no"], []))
            r["계약명"] = "/".join(sorted(nm))[:40] if nm else ""
    results = _pick_versions(results, intent)
    vals = [r for r in results if r.get("상태") is None]
    flds = [r for r in results if r.get("상태") is not None]
    evidence, seen = [], set()
    for r in results:
        h = r.get("_hit")
        if h and id(h) not in seen:
            seen.add(id(h)); evidence.append(h)
    for r in results:
        r.pop("_hit", None)
    if not results:
        return Answer("확인불가", SAY_UNKNOWN.format(items="·".join(it.name for it in matched)),
                      scope=scope, stage="항목별근거부족",
                      note="질문한 사건의 공시에서 항목에 대응하는 값을 확인하지 못했습니다.")
    names = "·".join(it.name for it in matched) or "정정관계"
    body = f"'{names}' 항목을 공시에서 찾았습니다.\n" + _statements(vals, flds, multi=len(events) > 1)
    if missing:
        body += "\n확인되지 않은 항목: " + ", ".join(missing)
    return Answer("사실조회", body, evidence=evidence, values=vals, fields=flds, scope=scope)


CHUNK_JOIN = chr(10)


def _identity(chs: list[dict]) -> set:
    """공시가 가리키는 **거래의 식별 정보**: 체결계약명, 타법인 거래의 발행회사명, 증자방식.

    정정 공시를 원 공시에 연결할 때 정정관련 제출일에 더해 이 정보가 같아야 같은 건으로 본다."""
    out = set(_contract_names(chs))
    for c in chs:
        for ln in str(c.get("text", "")).splitlines():
            if not ln.lstrip().startswith("|"):
                continue
            cells = [x.strip() for x in ln.strip().strip("|").split("|")]
            if len(cells) >= 3 and "발행회사" in cells[0] and "회사명" in cells[1]:
                nm = cells[2].split(" / ")[0].strip()
                if nm:
                    out.add("발행회사:" + nm)
            if len(cells) >= 3 and "증자방식" in cells[0]:
                v = re.sub(r"\s+", "", cells[-1])
                if v and v != "해당사항없음":
                    out.add("증자방식:" + v)
    return out


def _contract_names(chs: list[dict]) -> set:
    """공급계약 공시의 체결계약명 집합 (정정 공시를 같은 건에 연결하는 식별자)."""
    name_item = IT.by_name("계약명")
    out: set = set()
    for c in chs:
        if "|" in str(c.get("text", "")):
            out |= {f["값"].strip() for f in V.from_fields(c, name_item) if f.get("상태") == "기재"}
    return out


def _correction_relations(used: list[tuple[str, str, str]], chunks_by: dict, corr_all: dict) -> list[dict]:
    """정정 공시가 **어느 공시의 정정인지**를 공시가 적은 근거로 밝힌다.

    근거: 정정 공시의 `정정관련 공시서류제출일`이 질문 범위의 공시 접수일과 같고, 공급계약이면
    체결계약명이 같을 때. 제출일만 같고 계약명이 다르면 같은 건으로 단정하지 않는다. 정정 관계가
    확인되지 않은 공시는 '정정 대상으로 확인되지 않음'(별도 건)으로 적는다."""
    import extractors as EX
    def names(r):
        return _identity(chunks_by.get(r, []))

    def date_of(r):
        return str((chunks_by.get(r) or [{}])[0].get("rcept_dt", ""))

    rows, targeted = [], set()
    for label, corp, r in used:
        if r not in corr_all:
            continue
        info = corr_all[r]
        t = info.get("target", "")
        src = (chunks_by.get(r) or [{}])[0]
        cands = [x for _, c2, x in used if c2 == corp and x != r
                 and date_of(x) == t.replace("-", "")] if t else []

        def row(text):
            return {"항목": "정정관계", "값": text, "단위": "", "rcept_no": r, "table_id": "",
                    "원문표기": text, "행제목": "정정관련 공시서류제출일", "상태": "기재", "사건": label,
                    "정정": True, "공시명": str(src.get("report_nm", "")), "정정표": False,
                    "종속": VF.is_subsidiary_report(src), "_hit": src}

        if not t:
            rows.append(row("정정 공시이지만 정정관련 공시서류제출일이 적혀 있지 않아 정정 대상을 확인할 수 없음"))
        elif cands:
            n_r = names(r)
            for x in cands:
                n_x = names(x)
                if n_r and n_x and n_r == n_x:
                    targeted.add(x)
                    rows.append(row(f"{r}은 {x}(접수일 {t})의 정정 공시 — 근거: 정정관련 공시서류제출일 일치, "
                                    f"거래 식별 정보 동일({'/'.join(sorted(n_r))})"))
                elif not n_r or not n_x:
                    targeted.add(x)
                    rows.append(row(f"{r}은 {x}(접수일 {t})의 정정 공시 — 근거: 정정관련 공시서류제출일 일치 (거래 식별 정보 확인 불가)"))
                else:
                    rows.append(row(f"{r}의 정정 대상 제출일은 {t}이지만 {x}와 거래 식별 정보가 달라"
                                    f"({'/'.join(sorted(n_r))} ≠ {'/'.join(sorted(n_x))}) 같은 건으로 단정하지 않음"))
        else:
            rows.append(row(f"{r}의 정정 대상은 제출일 {t}의 공시이며, 질문 범위의 공시에는 없음"))
        if info.get("reason"):
            rows.append(row(f"정정사유: {info['reason']}"))
        for ch in info.get("changes", [])[:6]:
            rows.append(row(f"정정 {ch['항목']}: {ch['정정전']} → {ch['정정후']}"))
    for label, corp, r in used:
        if r not in corr_all and r not in targeted and corr_all:
            rows.append({"항목": "정정관계", "값": f"{r}은 질문 범위의 정정 공시들의 정정 대상으로 확인되지 않음(별도 건)",
                         "단위": "", "rcept_no": r, "table_id": "", "원문표기": "", "행제목": "정정관련 공시서류제출일",
                         "상태": "기재", "사건": label, "정정": False,
                         "공시명": str((chunks_by.get(r) or [{}])[0].get("report_nm", "")), "정정표": False,
                         "종속": False, "_hit": (chunks_by.get(r) or [{}])[0]})
    return rows


def _excerpts(chunks: list[dict], item, limit: int = 3) -> list[dict]:
    """항목 이름이 적힌 원문 줄(표 한 줄 또는 문장)을 발췌한다. 병합 셀의 반복은 한 번만 보인다."""
    aliases = [re.sub(r"\s+", "", a).lower() for a in item.aliases if a not in IT.STOPWORDS]
    out, seen = [], set()
    for h in chunks:
        for line in str(h.get("text", "")).splitlines():
            flat = re.sub(r"\s+", "", line).lower()
            if not any(a in flat for a in aliases) or set(line.strip()) <= set("|-: "):
                continue
            cells = list(dict.fromkeys(c.strip() for c in line.strip().strip("|").split("|") if c.strip()))
            text = " | ".join(cells)[:240]
            if len(text) < 12 or text.startswith("[표]") or text in seen:
                continue
            seen.add(text)
            out.append({"값": text, "_src": h})
            if len(out) >= limit:
                return out
    return out


def _row_key(label) -> str:
    """같은 행을 가리키는 제목을 하나로 본다: `2. 처분내역_처분금액(원)`과 `처분금액(원)`은 같은 행이다."""
    t = re.sub(r"^\s*\d+[.)]\s*", "", str(label or ""))
    t = [p for p in re.split(r"[_\-–]", t) if p.strip()][-1] if re.search(r"[_\-–]", t) and re.split(r"[_\-–]", t) and any(p.strip() for p in re.split(r"[_\-–]", t)) else t
    t = re.sub(r"[(（][^()（）]{0,12}[)）]", "", t)
    return re.sub(r"\s+", "", t)


def _pick_versions(results: list[dict], intent: str) -> list[dict]:
    """같은 사건·항목·행에서 값이 여럿일 때 질문의 시점에 맞게 거른다.

    1) 같은 공시 안에서는 **본문 값을 정정표 값보다 우선**한다 (정정표는 전·후 값이 한 조각에
       나란히 있어 어느 쪽 값인지 알 수 없다). 본문 값이 없으면 정정표 값을 그대로 둔다.
    2) 원 공시와 정정 공시의 값이 다르면 `initial`/`corrected` 의도에 맞는 쪽만 남긴다.
       `any`면 둘 다 남겨 공시 종류가 보이게 한다.
    3) 같은 값은 한 번만 남긴다."""
    # 목록·관계·공시명 항목은 시점을 고르는 항목이 아니라 있는 그대로 나열한다
    passthrough = [r for r in results if r["항목"] in ("공시명", "정정관계", "제출이력", "관련공시", "판정")]
    results = [r for r in results if r["항목"] not in ("공시명", "정정관계", "제출이력", "관련공시", "판정")]
    groups: dict[tuple, list[dict]] = {}
    for r in results:
        # 정정 공시는 그 공시가 가리키는 **정정 대상 제출일**의 사건에 묶는다. 같은 날 접수됐어도
        # 정정 대상이 다르면(다른 계약의 정정) 서로 다른 사건이라 값을 비교·선택하지 않는다.
        ver = str(r.get("ver") or r.get("접수일", ""))
        groups.setdefault((r["사건"], r["항목"], r.get("소제목"), _row_key(r.get("행제목")), ver), []).append(r)
    out: list[dict] = []
    for g in groups.values():
        by_filing: dict[str, list[dict]] = {}
        for x in g:
            by_filing.setdefault(x["rcept_no"], []).append(x)
        g = []
        for xs in by_filing.values():
            body = [x for x in xs if not x.get("정정표")]
            g.extend(body or xs)
        vals = {str(x.get("값")) for x in g}
        if len(vals) > 1 and intent in ("initial", "corrected"):
            want = [x for x in g if x["정정"] == (intent == "corrected")]
            if intent == "corrected" and want:
                # 정정 이후 확정값 = 정정 사슬의 **가장 나중 공시** 값
                last = max(str(x.get("접수일", "")) for x in want)
                want = [x for x in want if str(x.get("접수일", "")) == last]
            g = want or g
        seen = set()
        for x in g:
            k = (str(x.get("값")), x.get("소제목"))
            if k in seen:
                continue
            seen.add(k)
            out.append(x)
    return passthrough + out


def _as_text(item):
    """수치 항목을 '글자 그대로 읽기' 모드로 보게 하는 얕은 복사."""
    import dataclasses
    return dataclasses.replace(item, kind="서술")


def _statements(vals: list[dict], flds: list[dict], multi: bool = False) -> str:
    """읽어 낸 값을 한 줄씩 진술로 만든다. **값은 전부 공시 표·문장에서 읽은 것이고**
    여기서는 문장에 끼워 넣기만 한다(철칙 2).

    - 사건이 여럿이면 사건을 앞에 붙인다.
    - 같은 항목이 여러 행에서 나오면(자금용도: 시설자금·타법인증권취득자금) 행 제목을 붙인다.
    - 정정 공시에서 읽은 값은 `정정공시`, 정정표에서 읽은 값은 `정정표`를 붙인다.
    - 표 칸이 `-`이면 원문 표기를 그대로 보이고, **주석이 뒷받침할 때만** 의미를 붙인다."""
    lines = []
    allrows = vals + flds
    label_count: dict[tuple, set] = {}
    for x in allrows:
        label_count.setdefault((x.get("사건"), x["항목"], x["rcept_no"]), set()).add(x.get("행제목"))

    def head(x):
        name = x["항목"]
        sub = x.get("소제목")
        many = len(label_count.get((x.get("사건"), x["항목"], x["rcept_no"]), ())) > 1
        row = (x.get("행제목") or "").strip()
        tag = sub or (row if many and row and row != name else "")
        pre = f"[{x['사건']}] " if x.get("사건") and multi else ""
        names_here = {y.get("계약명") for y in allrows if y.get("사건") == x.get("사건") and y["항목"] == x["항목"]
                      and y.get("계약명")}
        cn = f" <{x['계약명']}>" if x.get("계약명") and len(names_here) > 1 else ""
        return pre + name + (f"({tag})" if tag else "") + cn

    def tail(x):
        kinds = [k for k, on in (("정정공시", x.get("정정")), ("정정표", x.get("정정표")),
                                 ("종속회사 공시", x.get("종속"))) if on]
        tgt = str(x.get("정정대상", ""))
        if tgt and x.get("정정") and tgt.replace("-", "") != str(x.get("접수일", "")):
            kinds.append(f"정정 대상 제출일 {tgt}")
        return f" (접수번호 {x['rcept_no']}{' ' + ' '.join(kinds) if kinds else ''})"

    def note(x):
        n = (x.get("주석") or "").strip()
        return f" — 주석: {n[:100]}" if n else ""

    for v in vals:
        num = f"{v['값']:,}" if isinstance(v["값"], int) else f"{v['값']:,.4g}"
        lines.append(f"{head(v)}: {num}{v['단위']}{tail(v)}{note(v)}")
    for f in flds:
        if f.get("상태") == "불확실":
            lines.append(f"{head(f)}: 확인 불가 - {f.get('분류', '')}{tail(f)}")
        elif f.get("상태") == "미기재":
            lines.append(f"{head(f)}: 공시 표에 '-'로 표기됨 [{f.get('분류', '원문표기 -')}]{tail(f)}{note(f)}")
        else:
            lines.append(f"{head(f)}: {f['값']}{tail(f)}{note(f)}")
    return "\n".join(lines)


def reaction_data_available(car_path=None) -> bool:
    """CAR 분석 산출물이 실제로 있는가. 없으면 이벤트 반응 질문은 데이터 부족이다."""
    try:
        T.available_categories(car_path)
        return True
    except Exception:
        return False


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

    # 질문이 (기업, 날짜) 사건을 짚으면 **그 사건의 공시만** 색인한다. 기업이 둘이거나 날짜가
    # 여럿이어도, 공시 유형을 말하지 않아도 된다(`events.py`).
    corps = find_all_corps(question, names)
    events = EV.assign(corps, EV.parse_dates(question))
    EV.attach_filings(events, meta)
    if events:
        scope["corps"] = [c for _, c in corps]
        scope["events"] = [{"corp": e.corp, "date": e.date, "rcepts": e.rcepts} for e in events]
        want_ev = {r for e in events for r in e.rcepts}
        if want_ev and EV.version_intent(question) == "corrected":
            # 정정 이후 확정값을 물었는데 질문 날짜가 원 공시 날짜이면, 그 뒤에 접수된 같은 기업의 정정
            # 공시도 후보로 색인한다. 실제로 그 사건의 정정인지는 정정관련 공시서류제출일로 가린다.
            for e in events:
                for r, m in meta.items():
                    if (m["corp_name"] == e.corp and m["rcept_dt"] > e.date
                            and EV.is_correction(m["report_nm"])):
                        want_ev.add(r)
        if want_ev:
            idx = Index.load(chunks_path, meta=meta, only_rcept=want_ev)
            idx.scope = scope
            if verbose:
                print(f"[색인] 사건 {len(events)}개 → 공시 {len(want_ev)}건, 청크 {len(idx.chunks):,}개")
            return idx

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
