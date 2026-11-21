"""
사건 해석 - 질문에서 **(기업, 날짜) 사건**을 뽑고, 그 사건의 공시를 정한다.

이 모듈이 답하는 질문
  - "HD현대중공업 2024-01-31 계약과 LS ELECTRIC 2025-11-10 계약"처럼 기업과 날짜가 여럿인
    질문에서 어느 기업의 어느 날 공시를 읽어야 하는가?
  - 질문이 **최초 공시 / 특정 날짜 / 정정 이후 확정값** 중 무엇을 묻는가?

왜 따로 두나
  BM25 검색은 질문 하나에 기업 하나를 가정한다. 기업이 둘이거나 날짜가 여럿이면 한쪽
  사건만 검색되어 "질문에 명시된 모든 날짜의 근거를 찾지 못했다"로 끝난다. 사건을 먼저
  확정하면 그 사건의 공시만 색인하면 되고(수 건), 공시 유형을 몰라도 된다.

규칙 (특정 질문에 맞춘 예외가 아니라 구조 규칙이다)
  - 날짜 `YYYY-MM-DD` 뒤에 나오는 `MM-DD`는 앞 날짜의 연도를 따른다.
  - 날짜는 **바로 앞에 나온 기업**의 사건이다. 앞에 기업이 없으면 바로 뒤에 나온 기업이다.
  - 사건의 공시는 접수일(`rcept_dt`)이 그 날짜인 공시다. 없으면 그 사건은 '찾지 못함'으로
    남기고 다른 날짜의 공시로 대신하지 않는다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_FULL = re.compile(r"(?<!\d)((?:19|20)\d{2})-(\d{2})-(\d{2})(?!\d)")
_SHORT = re.compile(r"(?<![\d-])(\d{1,2})-(\d{2})(?![\d-])")


@dataclass
class Event:
    corp: str
    date: str                                   # YYYYMMDD
    rcepts: list[str] = field(default_factory=list)

    @property
    def iso(self) -> str:
        return f"{self.date[:4]}-{self.date[4:6]}-{self.date[6:]}"


def parse_dates(question: str) -> list[tuple[int, str]]:
    """질문 속 날짜 `(위치, YYYYMMDD)`. `MM-DD`는 앞(없으면 뒤) 날짜의 연도를 쓴다."""
    out = [(m.start(), f"{m[1]}{m[2]}{m[3]}") for m in _FULL.finditer(question)]
    full_spans = [(m.start(), m.end()) for m in _FULL.finditer(question)]
    for m in _SHORT.finditer(question):
        if any(a <= m.start() < b for a, b in full_spans):
            continue
        mm, dd = int(m[1]), int(m[2])
        if not (1 <= mm <= 12 and 1 <= dd <= 31):
            continue
        before = [d for p, d in out if p < m.start()]
        after = [d for p, d in out if p > m.start()]
        year = (before[-1] if before else after[0] if after else "")[:4]
        if year:
            out.append((m.start(), f"{year}{mm:02d}{dd:02d}"))
    return sorted(out)


def assign(corps: list[tuple[int, str]], dates: list[tuple[int, str]]) -> list[Event]:
    """날짜마다 기업을 붙인다. `corps`는 `(위치, 기업)`. 같은 (기업,날짜)는 한 사건이다."""
    if not corps or not dates:
        return []
    events: list[Event] = []
    for pos, d in dates:
        prev = [c for p, c in corps if p <= pos]
        corp = prev[-1] if prev else min(corps)[1]
        if not any(e.corp == corp and e.date == d for e in events):
            events.append(Event(corp, d))
    return events


def attach_filings(events: list[Event], meta: dict) -> None:
    """각 사건의 접수일 공시를 붙인다. 접수일이 다른 공시로 대신하지 않는다."""
    for e in events:
        e.rcepts = sorted(r for r, m in meta.items()
                          if m["corp_name"] == e.corp and m["rcept_dt"] == e.date)


# ---------------------------------------------------------------------------
# 질문이 어느 시점의 정보를 묻는가
# ---------------------------------------------------------------------------
_CORRECTION = re.compile(r"정정\s*(?:후|이후|표|공시|된)|(?<!미)확정(?!\s*(?:됐|되|됨|여부|예정|전|단계))|최종|변경\s*후|최신")
_INITIAL = re.compile(r"최초|결정\s*(?:당시|단계)|발표\s*당시|당시|정정\s*전")
_BOTH = re.compile(r"정정\s*전후|전후|변화|달라|바뀌|비교")


def version_intent(question: str) -> str:
    """`initial`(최초·당시) / `corrected`(정정 이후 확정) / `any`(둘 다 보이거나 지정 없음).

    지정이 없거나 전후를 함께 묻는 질문에는 한쪽을 고르지 않는다 — 어느 쪽이 답인지
    질문이 말하지 않았기 때문이다."""
    if _BOTH.search(question):
        return "any"
    c, i = bool(_CORRECTION.search(question)), bool(_INITIAL.search(question))
    if c and not i:
        return "corrected"
    if i and not c:
        return "initial"
    return "any"


_CORRECTED_REPORT = re.compile(r"^\s*\[?\s*(?:기재|첨부|발행조건)?\s*정정|정정\s*\)?\s*주요사항|\[정정\]|\[기재정정\]|\[첨부정정\]")


def is_correction(report_nm: str) -> bool:
    """공시명이 정정 공시를 가리키는가 (`[기재정정]주요사항보고서(...)`, `(정정)...`)."""
    s = str(report_nm)
    return bool(_CORRECTED_REPORT.search(s)) or s.lstrip().startswith("(정정)")
