"""검토가 끝난 공시 용어집을 입문자 질문과 연결한다."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

DICTIONARY = Path(__file__).resolve().parents[2] / "docs" / "dictionary" / "공시용어_설명.md"
BASICS = {"공시": "공시는 회사가 중요한 결정이나 실적을 공개하는 공식 발표예요. "
                   "금융감독원 전자공시시스템(DART)에서 원문을 확인할 수 있어요.",
          "공정공시": "공정공시는 회사가 실적 전망·투자 계획 같은 중요한 정보를 애널리스트나 기관 같은 일부에게만 먼저 "
                     "알리지 않고, 모든 투자자에게 같은 때에 공개하는 공시예요.",
          "시장 대비 반응": "같은 기간 주가 움직임에서 코스피 지수의 움직임을 뺀 값이에요. "
                          "주가가 내려도 코스피보다 덜 내리면 시장과 비교한 값은 플러스일 수 있어요.",
          # 2026-11-24 생성 질문 점검: '액면분할'이 회사 '분할' 설명으로, '자사주 신탁'·'교환사채'가 다른 용어로 답됐다
          "액면분할": "액면분할은 주식 1주를 여러 주로 쪼개는 것이에요. 예를 들어 1주를 5주로 나누면 주식 수는 5배가 되고 "
                     "한 주 가격은 그만큼 낮아지지만, 회사 가치나 내가 가진 지분 비율은 그대로예요.",
          "자기주식 신탁": "자사주 신탁은 회사가 증권사·은행 같은 금융회사와 계약을 맺고, 그 금융회사가 정해진 기간과 금액 안에서 "
                        "회사 대신 자사주를 사거나 파는 것이에요.",
          "교환사채(EB)": "교환사채는 회사가 돈을 빌리면서 발행하는 사채인데, 투자자가 나중에 회사가 가진 다른 회사 주식"
                         "(또는 자기주식)으로 바꿔 받을 수 있어요."}
ALIASES = {"자사주": "자기주식(자사주)", "자기주식": "자기주식(자사주)", "자사주 취득": "자기주식 취득",
           "자사주 매입": "자기주식 취득", "자사주 소각": "자기주식 소각", "주식 소각": "자기주식 소각",
           "자사주 처분": "자기주식 처분", "CB": "전환사채", "매출": "매출액", "순이익": "당기순이익",
           "CAR": "시장 대비 반응", "시장 대비 수익률": "시장 대비 반응",
           "자사주 신탁": "자기주식 신탁", "회사분할": "분할", "교환사채": "교환사채(EB)"}
_DEF = re.compile(r"이란|란|뜻|정의|의미|뭐(?:야|예요|에요|지)|뭔가요|뭔지|뭔뜻|무슨말|무엇인가요|(?:쉽게|간단히)(?:설명|알려)|설명해")
_COMPARE = re.compile(r"차이|어떻게다르|뭐가달라|다른점")


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text.casefold()).rstrip("?？.!。")


@lru_cache(maxsize=1)
def _entries() -> dict[str, list[str]]:
    items = re.split(r"(?m)^##\s+([^\n]+)$", DICTIONARY.read_text(encoding="utf-8-sig"))
    result = {term: [text] for term, text in BASICS.items()}
    for term, section in zip(items[1::2], items[2::2]):
        meta, heading, explanation = section.partition("### 이용자에게 제공할 설명")
        if heading and re.search(r"(?m)^- 상태: 검토 완료 · 확정\s*$", meta):
            result[term.strip()] = re.split(r"\n\s*\n", explanation.strip())
    return result


@lru_cache(maxsize=1)
def load_terms() -> dict[str, str]:
    return {term: re.sub(r"\*\*|`", "", parts[0]) for term, parts in _entries().items()}


@lru_cache(maxsize=1)
def _names() -> dict[str, str]:
    """찾을 이름 → 용어집 제목. 제목이 '전환사채(CB)'처럼 괄호 별칭을 달면 본명(전환사채)과 별칭(CB)도 이름으로 쓴다.
    (2026-11-22: 본명이 빠져 '전환사채가 뭐야?'가 '사채' 설명으로, 'CB가 뭐야?'가 무응답으로 갔다.)"""
    terms = load_terms()
    names = {t: t for t in terms}
    for t in terms:
        m = re.fullmatch(r"\s*(.+?)\s*\(\s*([^)]+?)\s*\)\s*", t)
        if m:
            names.setdefault(m.group(1), t)
            names.setdefault(m.group(2), t)
    for alias, term in ALIASES.items():
        target = term if term in terms else names.get(term)
        if target in terms:
            names[alias] = target
    return {_compact(name): term for name, term in names.items()}


def referenced_terms(text: str) -> list[str]:
    query = _compact(text)
    if not query:
        return []
    # 한 자리에서 '유상증자'와 그 일부인 '증자'가 겹치면 긴 용어를 고른다.
    pattern = "|".join(re.escape(name) for name in sorted(_names(), key=len, reverse=True))
    return list(dict.fromkeys(_names()[m[0]] for m in re.finditer(pattern, query)))


def definitions(question: str) -> list[tuple[str, str]]:
    query = _compact(question)
    terms = load_terms()
    if query in _names():
        term = _names()[query]
        return [(term, terms[term])]
    # 사실이나 주가를 묻는 말과 정의를 묻는 말을 구분한다.
    # '자사주가'·'신주가'의 '주가'는 주가 질문이 아니다
    if re.search(r"얼마|수치|몇(?:원|주|퍼센트)|공시일|(?<!자사)(?<!신)주가|호재|악재|계약금액|최근|(?:20\d{2})", query):
        return []
    found = referenced_terms(query)
    if len(found) >= 2 and _COMPARE.search(query):
        return [(term, terms[term]) for term in found[:2]]
    if len(found) == 1 and _DEF.search(query):
        term = found[0]
        after_term = next((query.split(alias, 1)[1] for alias, value in sorted(_names().items(), key=lambda pair: -len(pair[0]))
                           if value == term and alias in query), "")
        if _DEF.search(after_term):
            return [(term, terms[term])]
    return []


def examples(term: str) -> str:
    return next((p for p in _entries().get(term, ())[1:] if re.match(r"(?:예를 들어|예를 들면|가령)", p)), "")


def term_for(label: str | None):
    """공시 유형 이름(예: '유상증자', '자기주식 취득(직접) · …') 안의 가장 긴 용어집 용어 → (용어, 첫 문단 설명).

    유형 답 맨 위에 '이 공시가 무엇인지' 한 줄을 붙이려고 쓴다(2026-11-22). 맞는 용어가 없으면 None."""
    found = referenced_terms(label or "")
    if not found:
        return None
    return found[0], load_terms()[found[0]]
