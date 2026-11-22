"""200개 공시 본문에서 질문과 일치하는 원문 대목을 찾는다."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

# 소비자가 쓰는 표현과 공시 본문에서 쓰는 표제·표현을 잇는다.
TOPICS = (
    (r"주요\s*사업|어떤\s*사업|무슨\s*사업|무슨\s*회사|뭐\s*하는\s*(?:회사|기업)|돈을?\s*어떻게\s*벌|사업\s*(?:부문|내용|구성)",
     ("사업의 개요", "사업부문", "주요 사업", "사업의 내용"), True),
    (r"주요\s*제품|어떤\s*제품|무엇을\s*(?:만들|판매)|뭘\s*(?:만들|팔)|뭐를?\s*팔|뭘\s*(?:주로\s*)?만들|제품\s*(?:구성|종류)",
     ("주요 제품 및 서비스", "주요 제품", "주요 서비스"), True),
    (r"매출\s*(?:구성|구조)|어디서\s*매출|부문별\s*매출", ("매출 및 수주상황", "부문별 매출", "매출 구성", "매출실적"), True),
    (r"주요\s*(?:고객|거래처|매출처)|고객\s*(?:집중|의존)|(?:거래처|고객)에?\s*(?:크게\s*)?의존",
     ("주요 매출처", "주요 고객", "고객 의존도", "매출처별 비중"), True),
    (r"위험\s*요인|사업\s*위험|어떤\s*위험|리스크|위험\s*관리",
     ("투자위험요소", "사업위험", "위험요인", "위험관리"), True),
    (r"자금\s*(?:사용|용도|목적)|조달\s*(?:목적|이유)|(?:돈|자금)을?\s*어디에\s*(?:쓰|사용)",
     ("자금의 사용목적", "자금 사용 목적", "자금조달의 목적", "자금 사용 계획"), False),
    (r"계약\s*(?:내용|목적|이유|기간)|무슨\s*계약|언제까지\s*(?:공급|계약)",
     ("계약내용", "계약기간", "계약의 목적", "계약명"), False),
    (r"대표\s*이사|ceo|누가\s*대표", ("대표이사",), True),
)
REPORT = re.compile(r"사업\s*보고서|반기\s*보고서|분기\s*보고서|증권\s*신고서|투자\s*설명서")
BODY = re.compile(r"공시\s*(?:원문|본문|내용|요약)|원문|본문|무슨\s*내용|뭐라고\s*(?:썼|적)|어떤\s*내용|무슨\s*일")
RECEIPT = re.compile(r"(?<!\d)(\d{14})(?!\d)")
_WORD = re.compile(r"[가-힣a-z]{2,}", re.I)
_ENDING = re.compile(r"(?:에서는|에서도|에게서|으로는|으로|에서|들을|들이|에는|에게|이랑|처럼|은|는|이|가|을|를|와|과|도|의)$")
_FALLBACK_STOP = set("공시 원문 본문 내용 보고서 회사 기업 정보 확인 검색 정리 요약 보여 설명 관련 기재 알려 알려줘 말해 "
                     "어떤 어떻게 무슨 무엇 무엇인가 뭐야 뭐예요 얼마 누구 왜 경우 특히 그냥 있나 있어 있어요 없나 "
                     "최근 최신 당시에 기준 에서 것으로 대해서 해줘 쉽게 있나요 나오는 나와 있지 포함".split())


def topic(question: str) -> tuple[tuple[str, ...], bool]:
    for pattern, terms, periodic in TOPICS:
        if re.search(pattern, question, re.I):
            return terms, periodic
    return (), False


def keywords(question: str) -> tuple[str, ...]:
    report = REPORT.sub("", question.lower())
    words = (_ENDING.sub("", w) if len(w) > 2 else w for w in _WORD.findall(report))
    return tuple(dict.fromkeys(w for w in words if len(w) >= 2 and w not in _FALLBACK_STOP))


def _normalize(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


@lru_cache(maxsize=2)
def _offsets(path: Path, mtime: int, size: int) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _snippet(text: str, terms: tuple[str, ...]) -> str:
    text = " ".join(text.split())
    patterns = [r"\s*".join(map(re.escape, _normalize(term))) for term in terms]
    match = re.search("|".join(patterns), text, re.I) if patterns else None
    start = max(0, match.start() - 55) if match else 0
    end = min(len(text), start + 360)
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


def _table_excerpt(text: str, terms: tuple[str, ...]) -> str:
    """표의 순서와 단위를 보존하며 화면에서 읽을 수 있는 줄로 보여 준다."""
    rows = []
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = list(dict.fromkeys(part.strip() for part in line.strip().strip("|").split("|") if part.strip()))
        if cells and not all(re.fullmatch(r"[-: ]+", cell) for cell in cells):
            rows.append(" · ".join(cells[:-1]) + " — " + cells[-1] if len(cells) > 1 else cells[0])
    matched = {i for i, row in enumerate(rows) if terms and any(_normalize(t) in _normalize(row) for t in terms)}
    relevant = sorted(matched | {i + 1 for i in matched if i + 1 < len(rows)}) if matched else list(range(len(rows)))
    selected = [rows[i] for i in relevant[:6]]
    return "\n".join(_snippet(row, terms) for row in selected) if selected else _snippet(text, terms)


def search(root: Path, receipts: list[str], terms: tuple[str, ...], *, known_topic: bool) -> tuple[list[dict], str]:
    """오프셋으로 후보 접수번호만 읽고, 일치가 없으면 원문과 자료 상태를 구분한다."""
    folder = root / "parsed_200"
    offset_path = folder / "offsets.json"
    matches = []
    has_chunks = False
    seen = set()
    try:
        stat = offset_path.stat()
        offsets = _offsets(offset_path, stat.st_mtime_ns, stat.st_size)
        with (folder / "chunks.jsonl").open("rb") as f:
            for rn in receipts:
                for pos in offsets.get(rn, []):
                    try:
                        f.seek(pos)
                        chunk = json.loads(f.readline())
                        if chunk.get("rcept_no") != rn:
                            continue
                        text = chunk["text"].strip()
                    except (AttributeError, KeyError, OSError, ValueError, TypeError):
                        continue
                    if not text:
                        continue
                    section = chunk.get("section_path") or ""
                    section = " › ".join(section) if isinstance(section, list) else str(section)
                    has_chunks = True
                    hay = _normalize(text)
                    body_hits = tuple(t for t in terms if _normalize(t) in hay)
                    section_hits = tuple(t for t in terms if _normalize(t) in _normalize(section))
                    if terms and known_topic and not (body_hits or (section_hits and len(text) >= 35)):
                        continue
                    if terms and not known_topic and not (
                            len(body_hits) >= 2 or (len(terms) == len(body_hits) == 1 and len(terms[0]) >= 4)):
                        continue
                    excerpt = (_table_excerpt(text, terms) if chunk.get("kind") == "table"
                               else _snippet(text, body_hits))
                    if excerpt in seen:
                        continue
                    seen.add(excerpt)
                    rank = 4 * len(body_hits) + 2 * len(section_hits) + (chunk.get("kind") == "text")
                    matches.append((rank, {"rcept_no": rn, "section": section, "text": excerpt}))
    except (OSError, ValueError, TypeError):
        return [], "unavailable"
    matches.sort(key=lambda x: -x[0])
    return [hit for _, hit in matches[:3]], "searched" if has_chunks else "missing"
