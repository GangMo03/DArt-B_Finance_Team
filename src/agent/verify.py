"""
근거 검증 - "이 근거가 이 질문에 정말 답하는가"를 세 겹으로 본다.

이 모듈이 답하는 질문
  - 찾아온 공시 조각을 근거로 써도 되나, 아니면 "공시에서 확인되지 않음"이라고 해야 하나?

왜 세 겹인가 (2026-11-13 회의 확정)
  공시에 없는 항목(예: CEO 이름)을 물으면 엉뚱한 배당 공시를 근거로 붙여 답을
  만들어 냈다. 철칙 3·4 위반이고 발표에서 가장 위험한 실패다. 한 겹으로는 못 막는다.

  1단계 **질문 속 항목 확인** (`items.py`)
     질문이 묻는 항목을 알려진 항목 목록에 연결하고, 그 항목의 담당 자리
     (수시공시는 공시 유형, 정기보고서는 섹션)를 정한다. 목록에 없거나 근거가
     담당 자리에서 나오지 않았으면 확인 불가다.
  2단계 **근거 일치 조건 강화**
     단어 하나 겹치는 것으로 통과시키지 않는다. **기업명 + 묻는 항목**이 함께
     맞아야 하고, 항목은 표의 행 제목·열 제목(또는 섹션·공시명)에서 나와야 한다.
     "이름", "얼마", "금액" 같은 일반어는 매칭에서 뺀다(`items.STOPWORDS`).
  3단계 **답변 전 검증**
     숫자를 물었으면 근거에 숫자가 있어야 하고, 날짜를 물었으면 날짜가 있어야 한다.
     질문이 연도를 짚었으면 근거의 공시일·보고서명이 그 연도와 맞아야 한다.
     아니면 확인 불가로 돌린다.

세 단계 어디서 막혔는지(`stage`)를 답변에 적는다. 심사에서 "왜 못 찾았나"를 물을 때
"그냥 못 찾았다"가 아니라 "묻는 항목의 담당 섹션에 없었다"로 답할 수 있어야 한다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import items as IT

_WORD = re.compile(r"[가-힣]+|[a-zA-Z]+|[0-9][0-9,.]*")
_YEAR = re.compile(r"(19|20)\d{2}")
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
# 공시 본문에서 날짜로 통하는 표기들: 2024-04-15 / 2024.04.15 / 2024년 4월 15일 / '28.04.15
_DATE = re.compile(r"\d{4}[-./년]\s?\d{1,2}[-./월]\s?\d{1,2}|\d{2}\.\d{2}\.\d{2}")


@dataclass
class Verdict:
    """근거 판정. `ok=False`면 답하지 않고 `reason`을 그대로 사용자에게 보여 준다."""
    ok: bool
    stage: str                       # 항목미등록 / 담당자리불일치 / 근거불일치 / 기간불일치 / 통과
    reason: str = ""
    items: list = field(default_factory=list)

    def __bool__(self) -> bool:
        return self.ok


# ---------------------------------------------------------------------------
# 표 다루기
# ---------------------------------------------------------------------------
def table_titles(text: str) -> tuple[set[str], set[str]]:
    """마크다운 표에서 (행 제목, 열 제목)을 뽑는다.

    `chunks.jsonl`의 표 청크는 `| a | b |` 형태다. 행 제목은 각 줄의 **앞쪽 칸**,
    열 제목은 **첫 줄(머리행)의 모든 칸**으로 본다. 완벽한 표 구조 복원이 아니라
    "항목 이름이 표의 제목 자리에 있었는가"를 보려는 것이다(개선 ① 2단계)."""
    rows, cols = set(), set()
    lines = [l.strip() for l in text.splitlines() if l.strip().startswith("|")]
    for i, line in enumerate(lines):
        cells = [c.strip() for c in line.strip("|").split("|")]
        if not cells or set("".join(cells)) <= set("-: "):
            continue                              # |---|---| 구분선
        if not cols:
            cols.update(c for c in cells if c)
        rows.update(c for c in cells[:2] if c)    # 앞 두 칸까지 행 제목으로 본다
        if i > 400:                               # 아주 큰 표에서 멈춘다
            break
    return rows, cols


def _blob(hit: dict, *fields: str) -> str:
    return re.sub(r"\s+", "", " ".join(str(hit.get(f, "")) for f in fields)).lower()


# ---------------------------------------------------------------------------
# 1단계 - 질문 속 항목
# ---------------------------------------------------------------------------
def known_items(question: str) -> tuple[list, Verdict | None]:
    """질문이 묻는 항목을 알려진 목록에 연결한다. 못 하면 확인 불가 판정을 돌려준다."""
    found = IT.find_items(question)
    if found:
        return found, None
    hint = ", ".join(sorted({it.name for it in IT.ITEMS})[:8])
    return [], Verdict(
        False, "항목미등록",
        f"  이유: 질문이 묻는 항목이 알려진 항목 목록에 없습니다 "
        f"(다룰 수 있는 항목 예: {hint} 등 {len(IT.ITEMS)}종 — src/agent/items.py).")


def owns(hit: dict, item) -> bool:
    """이 근거가 그 항목의 **담당 자리**에서 나왔나.

    - 수시공시: 공시 유형(category)이 항목의 유형 목록에 있어야 한다
    - 정기보고서: 섹션 경로가 항목의 담당 섹션을 포함해야 한다
      (정기보고서는 한 문서에 재무·임원·사업이 다 들어 있어서 유형만으로는 못 가른다)
    - 유형 목록이 빈 항목(정정사유 등)은 유형을 가리지 않는다
    """
    cat = str(hit.get("category", ""))
    if item.categories and cat not in item.categories:
        return False
    if cat in IT.PERIODIC and item.sections:
        sec = _blob(hit, "section", "section_path")
        return any(re.sub(r"\s+", "", s).lower() in sec for s in item.sections)
    return True


# ---------------------------------------------------------------------------
# 2단계 - 기업명 + 항목이 함께 맞아야 한다
# ---------------------------------------------------------------------------
def item_in_titles(hit: dict, item) -> bool:
    """항목 이름이 **표의 행·열 제목**이나 섹션·공시명에 있나.

    본문 아무 곳에나 한 번 나오는 것으로는 통과시키지 않는다. 표 청크면 제목 자리를
    보고, 본문 청크면 섹션 경로·공시명·본문 앞머리(제목 역할)를 본다."""
    text = str(hit.get("text", ""))
    aliases = [re.sub(r"\s+", "", a).lower() for a in item.aliases
               if a not in IT.STOPWORDS]
    if not aliases:
        return False
    if str(hit.get("kind", "")) == "table" or text.lstrip().startswith("[표]"):
        rows, cols = table_titles(text)
        titles = re.sub(r"\s+", "", " ".join(rows | cols)).lower()
        if any(a in titles for a in aliases):
            return True
    head = _blob(hit, "section", "section_path", "report_nm") + text[:400].lower()
    head = re.sub(r"\s+", "", head)
    return any(a in head for a in aliases)


def corp_matches(hit: dict, corp: str | None) -> bool:
    """근거가 질문한 기업의 공시인가. 기업을 못 알아냈으면 이 조건은 건너뛴다."""
    if not corp:
        return True
    return (corp == str(hit.get("corp_name", ""))
            or corp in str(hit.get("corp_name", ""))
            or corp.lower() in str(hit.get("text", ""))[:2000].lower())


# ---------------------------------------------------------------------------
# 3단계 - 이 근거가 이 질문에 직접 답하는가
# ---------------------------------------------------------------------------
def question_years(question: str) -> set[str]:
    """질문이 짚은 연도들. 하나라도 근거와 맞으면 통과시킨다 — "2025-03-11 보고서가
    기술한 2024년 11월 계획"처럼 두 연도가 섞인 질문이 흔하기 때문이다."""
    return {m.group() for m in _YEAR.finditer(question)}


def answers_question(hit: dict, question: str, matched) -> tuple[bool, str]:
    """숫자/날짜/기간이 실제로 들어 있는지 마지막으로 본다."""
    text = str(hit.get("text", ""))
    kinds = {it.kind for it in matched}
    if "수치" in kinds and not _NUM.search(text):
        return False, "근거에 숫자가 없습니다"
    if "날짜" in kinds and not (_DATE.search(text) or _NUM.search(text)):
        return False, "근거에 날짜가 없습니다"
    years = question_years(question)
    if years:
        where = (str(hit.get("rcept_dt", "")) + str(hit.get("report_nm", "")) + text[:3000])
        if not any(y in where for y in years):
            return False, (f"질문이 짚은 시점({'·'.join(sorted(years))})의 공시를 "
                           f"찾지 못했습니다")
    return True, ""


# ---------------------------------------------------------------------------
# 세 겹을 한 번에
# ---------------------------------------------------------------------------
def screen(question: str, hits: list[dict], *, corp: str | None = None,
           scope_note: str = "") -> tuple[list[dict], Verdict]:
    """근거 후보를 걸러 **통과한 것만** 돌려준다.

    돌려주는 값: (통과한 근거 목록, 판정). 목록이 비면 판정의 `reason`을 그대로
    답변에 쓴다 — 지어내지 않고 "확인되지 않음 + 왜"를 말하는 것이 철칙 3이다."""
    matched, bad = known_items(question)
    if bad is not None:
        return [], bad

    kept, fails = [], []
    for h in hits:
        owners = [it for it in matched if owns(h, it)]
        if not owners:
            fails.append("담당자리불일치")
            continue
        if not corp_matches(h, corp):
            fails.append("기업불일치")
            continue
        if not any(item_in_titles(h, it) for it in owners):
            fails.append("근거불일치")
            continue
        ok, why = answers_question(h, question, owners)
        if not ok:
            fails.append("기간불일치" if "시점" in why else "근거불일치")
            continue
        kept.append(h)

    if kept:
        return kept, Verdict(True, "통과", items=matched)

    # **가장 점수가 높은 후보가 어디서 막혔는지**를 사유로 쓴다. 마지막 후보의 사유를
    # 쓰면 "엉뚱한 공시가 하나 끼어 있었다"는 말만 남아 사람이 원인을 못 찾는다.
    stage = fails[0] if fails else "검색결과없음"
    names = ", ".join(it.name for it in matched)
    where = "·".join(sorted({c for it in matched for c in it.categories})) or "전체 유형"
    secs = "·".join(IT.item_sections(matched)) or "해당 섹션"
    reason = {
        "담당자리불일치": (f"'{names}' 항목은 {where} 공시(정기보고서는 {secs})에 적히는 "
                      f"항목인데, 그 자리에서 해당 내용을 찾지 못했습니다."),
        "기간불일치": f"'{names}' 항목을 질문이 짚은 시점의 공시에서 찾지 못했습니다.",
        "근거불일치": f"'{names}' 항목이 적힌 표·섹션을 찾지 못했습니다.",
        "기업불일치": f"'{names}' 항목을 질문한 기업의 공시에서 찾지 못했습니다.",
        "검색결과없음": (f"검색 범위에서 질문의 내용어가 들어간 공시 조각을 찾지 못했습니다 "
                    f"('{names}' 항목의 담당 자리: {where} / {secs})."),
    }[stage]
    return [], Verdict(False, stage, "  이유: " + reason
                       + (f"\n  검색 범위: {scope_note}" if scope_note else ""),
                       items=matched)
