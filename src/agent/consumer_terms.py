"""확정된 소비자용 용어 설명을 읽는다 (`docs/dictionary/공시용어_설명.md`, 기열 검토 확정분만).

이 모듈이 답하는 질문
  - "자사주가 뭐예요?"처럼 용어를 물으면 어떤 설명을 돌려주나? → `definition`
  - 공시 유형 답(예: 유상증자 반응) 맨 위에 붙일 용어 풀이 한 줄은? → `term_for`

용어집 제목이 `## 자기주식(자사주)`처럼 괄호 별칭을 달고 있으면 **본명과 괄호 안 별칭을 둘 다** 찾는 이름으로 쓴다.
(2026-11-22 이전에는 제목 전체만 키로 써서 "자사주가 뭐예요?"·"CB가 뭐야?"가 KeyError로 멈췄다.)
"""
import re
from functools import lru_cache
from pathlib import Path

DICTIONARY = Path(__file__).resolve().parents[2] / "docs" / "dictionary" / "공시용어_설명.md"
BASICS = {"공시": "공시는 회사가 중요한 결정이나 실적을 공개하는 공식 발표예요. "
                   "금융감독원 전자공시시스템(DART)에서 원문을 확인할 수 있어요."}
# 질문에 나오는 말 → 용어집 본명 (괄호 별칭 `자사주`·`CB`·`BW`는 제목에서 자동으로 읽는다)
ALIASES = {"자사주 취득": "자기주식 취득", "자사주 매입": "자기주식 취득",
           "자사주 소각": "자기주식 소각", "자사주 처분": "자기주식 처분"}
SUFFIX = (r"(?:이란|란|(?:이|가|은|는|을|를)?(?:뜻(?:이(?:뭐(?:야|예요)|뭔가요))?|"
          r"정의|의미|뭐(?:야|예요|에요)|뭔가요|무엇인가요|무슨뜻(?:이야|이에요)|"
          r"(?:쉽게|간단히)?(?:설명|알려)(?:해)?(?:줘|주세요)?))")


@lru_cache(maxsize=1)
def _entries() -> tuple[dict, dict]:
    """(본명 → 첫 문단 설명, 괄호 별칭 → 본명). 상태가 '검토 완료 · 확정'인 항목만."""
    text = DICTIONARY.read_text(encoding="utf-8-sig") if DICTIONARY.exists() else ""
    items = re.split(r"(?m)^##\s+([^\n]+)$", text)
    terms, alias = {}, {}
    for heading, section in zip(items[1::2], items[2::2]):
        meta, mark, explanation = section.partition("### 이용자에게 제공할 설명")
        if not (mark and re.search(r"(?m)^- 상태: 검토 완료 · 확정\s*$", meta)):
            continue
        first = re.split(r"\n\s*\n", explanation.strip(), maxsplit=1)[0]
        m = re.fullmatch(r"\s*(.+?)\s*\(\s*([^)]+?)\s*\)\s*", heading)
        name = m.group(1) if m else heading.strip()
        terms[name] = re.sub(r"\*\*|`", "", first)
        if m:
            alias[m.group(2)] = name
    return terms, alias


def load_terms() -> dict[str, str]:
    """본명 → 첫 문단 설명. 해설 모델 시스템 프롬프트(`plain_answer.glossary`)도 이걸 쓴다."""
    return dict(_entries()[0])


def _names() -> dict[str, str]:
    """질문에서 찾을 이름 → 본명 (본명 · 괄호 별칭 · ALIASES)."""
    terms, alias = _entries()
    out = {t: t for t in (*terms, *BASICS)}
    out.update(alias)
    out.update({k: v for k, v in ALIASES.items() if v in terms})
    return out


def definition(question: str):
    """질문이 "용어 + 뭐예요/뜻/설명해줘" 꼴이면 (본명, 설명). 아니면 None."""
    query = re.sub(r"\s+", "", question.casefold()).rstrip("?？.!。")
    terms = {**load_terms(), **BASICS}
    for name, term in _names().items():
        key = re.escape(re.sub(r"\s+", "", name.casefold()))
        if re.fullmatch(key + SUFFIX, query) and term in terms:
            return term, terms[term]
    return None


def term_for(label: str | None):
    """공시 유형 이름(예: '유상증자', '자기주식 취득(직접)') 안의 가장 긴 용어집 용어 → (본명, 설명).

    답 맨 위에 '이 공시가 무엇인지' 한 줄을 붙이려고 쓴다. 맞는 용어가 없으면 None.
    """
    if not label:
        return None
    terms = load_terms()
    flat = re.sub(r"\s+", "", str(label))
    hits = [(name, term) for name, term in _names().items()
            if term in terms and len(name) >= 2 and re.sub(r"\s+", "", name) in flat]
    if not hits:
        return None
    _, term = max(hits, key=lambda x: len(x[0]))
    return term, terms[term]
