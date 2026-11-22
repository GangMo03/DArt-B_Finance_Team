"""확정된 소비자용 용어 설명을 읽는다."""
import re
from functools import lru_cache
from pathlib import Path

DICTIONARY = Path(__file__).resolve().parents[2] / "docs" / "dictionary" / "공시용어_설명.md"
BASICS = {"공시": "공시는 회사가 중요한 결정이나 실적을 공개하는 공식 발표예요. "
                   "금융감독원 전자공시시스템(DART)에서 원문을 확인할 수 있어요."}
ALIASES = {"자사주": "자기주식", "자사주 취득": "자기주식 취득", "자사주 매입": "자기주식 취득",
           "자사주 소각": "자기주식 소각", "자사주 처분": "자기주식 처분", "CB": "전환사채"}


@lru_cache(maxsize=1)
def load_terms() -> dict[str, str]:
    items = re.split(r"(?m)^##\s+([^\n]+)$", DICTIONARY.read_text(encoding="utf-8-sig"))
    result = {}
    for term, section in zip(items[1::2], items[2::2]):
        meta, heading, explanation = section.partition("### 이용자에게 제공할 설명")
        if heading and re.search(r"(?m)^- 상태: 검토 완료 · 확정\s*$", meta):
            first = re.split(r"\n\s*\n", explanation.strip(), maxsplit=1)[0]
            result[term.strip()] = re.sub(r"\*\*|`", "", first)
    return result


def definition(question: str):
    query = re.sub(r"\s+", "", question.casefold()).rstrip("?？.!。")
    terms = {**load_terms(), **BASICS}
    for name, term in {**{t: t for t in terms}, **ALIASES}.items():
        key = re.escape(re.sub(r"\s+", "", name.casefold()))
        suffix = (r"(?:이란|란|(?:이|가|은|는|을|를)?(?:뜻(?:이(?:뭐(?:야|예요)|뭔가요))?|"
                  r"정의|의미|뭐(?:야|예요|에요)|뭔가요|무엇인가요|무슨뜻(?:이야|이에요)|"
                  r"(?:쉽게|간단히)?(?:설명|알려)(?:해)?(?:줘|주세요)?))")
        if re.fullmatch(key + suffix, query):
            return term, terms[term]
    return None
