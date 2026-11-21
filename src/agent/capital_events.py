"""
증자 사건 식별 - 같은 기업의 **서로 다른 유상증자 사건**을 구분하고, 정정 공시를 원 사건에 연결한다.

이 모듈이 답하는 질문
  - 한 기업이 2025년에 유상증자를 두 번 했을 때(주주배정, 제3자배정) 어느 공시가 어느 사건인가?
  - 정정 공시는 어느 사건의 정정인가? (같은 회사·같은 날·같은 유형이라는 이유로 묶지 않는다)

사건을 가르는 근거 (모두 공시 원문 표에 적힌 값이다)
  1. 증자방식 행 (`5. 증자방식 | 제3자배정증자` / `주주배정후 실권주 일반공모`)
  2. 이사회결의일(결정일) 행의 날짜들 (본문 값과 정정표의 정정 전·후 값)
정정 연결 규칙
  - 정정 공시(`[기재정정]...`)는 **증자방식이 같고 결의일 날짜가 하나라도 겹치는, 같은 날 또는 먼저 접수된
    공시**에 연결한다. 이어 붙은 정정은 결의일이 바뀌어도(03-20 -> 04-08 -> 04-30) 앞 정정이 그 날짜를
    정정 전·후에 적고 있으므로 연결이 이어진다.
  - 원 공시(정정이 아닌 공시)끼리는 연결하지 않는다. 증자방식이나 결의일이 다르면 연결하지 않는다.
  - 근거가 없으면 연결하지 않고 따로 둔다(다른 사건으로 취급).
종속회사 공시(`...(종속회사의주요경영사항)`)는 발행 회사가 다르므로 모회사의 사건에 넣지 않는다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import events as EV

_ISO = re.compile(r"((?:19|20)\d{2})[-.]\s?(\d{1,2})[-.]\s?(\d{1,2})")
_KOR = re.compile(r"((?:19|20)\d{2})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일")
_SUB = re.compile(r"(종속회사|자회사)의\s*주요\s*경영\s*사항")
METHODS = ("제3자배정", "주주배정", "일반공모", "주주우선공모", "공모")


def _dates(text: str) -> set[str]:
    out = set()
    for rx in (_ISO, _KOR):
        for m in rx.finditer(text):
            out.add(f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}")
    return out


def _rows(text: str):
    for ln in str(text).splitlines():
        if ln.lstrip().startswith("|"):
            yield [c.strip() for c in ln.strip().strip("|").split("|")]


@dataclass
class Filing:
    rcept_no: str
    rcept_dt: str
    report_nm: str
    method: str = ""
    decision_dates: set = field(default_factory=set)
    correction: bool = False
    subsidiary: bool = False


@dataclass
class CapitalEvent:
    event_id: str
    method: str
    first_decision: str
    filings: list[Filing] = field(default_factory=list)

    @property
    def label(self) -> str:
        return f"{self.method or '증자방식 미기재'} 증자 (최초 결의일 {self.first_decision or '미확인'})"


def profile(rcept_no: str, meta: dict, chunks: list[dict]) -> Filing:
    m = meta.get(rcept_no, {})
    f = Filing(rcept_no, str(m.get("rcept_dt", "")), str(m.get("report_nm", "")))
    f.correction = EV.is_correction(f.report_nm)
    f.subsidiary = bool(_SUB.search(f.report_nm))
    for c in chunks:
        for cells in _rows(c.get("text", "")):
            head = " ".join(cells[:2])
            if "증자방식" in head and not f.method:
                vals = [x for x in cells[1:] if x and "증자방식" not in x]
                if vals:
                    f.method = re.sub(r"\s+", "", vals[0])
            if "이사회결의일" in head or "결정일" in re.sub(r"\s+", "", cells[0] if cells else ""):
                for x in cells[1:]:
                    f.decision_dates |= _dates(x)
    return f


def cluster(filings: list[Filing]) -> list[CapitalEvent]:
    """정정 규칙에 따라 공시를 사건으로 묶는다 (모듈 설명 참고)."""
    fs = sorted([f for f in filings if not f.subsidiary], key=lambda f: (f.rcept_dt, f.rcept_no))
    parent = {f.rcept_no: f.rcept_no for f in fs}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, x in enumerate(fs):
        if not x.correction:
            continue
        for y in fs[:i] + [z for z in fs[i + 1:] if z.rcept_dt == x.rcept_dt]:
            if y.rcept_dt > x.rcept_dt:
                continue
            if x.method and y.method and x.method == y.method and (x.decision_dates & y.decision_dates):
                parent[find(x.rcept_no)] = find(y.rcept_no)
    groups: dict[str, list[Filing]] = {}
    for f in fs:
        groups.setdefault(find(f.rcept_no), []).append(f)
    events = []
    for i, g in enumerate(sorted(groups.values(), key=lambda g: min(f.rcept_dt for f in g)), 1):
        dates = sorted(d for f in g for d in f.decision_dates)
        methods = [f.method for f in g if f.method]
        events.append(CapitalEvent(f"EV{i}", methods[0] if methods else "", dates[0] if dates else "",
                                   sorted(g, key=lambda f: (f.rcept_dt, f.rcept_no))))
    return events


def method_matches(method: str, qualifiers: set[str]) -> bool:
    """공시의 증자방식 칸이 질문의 한정어를 모두 포함하는가 (공백 없는 비교)."""
    flat = re.sub(r"\s+", "", method)
    return bool(qualifiers) and all(q in flat for q in qualifiers)


def qualifiers_in(question: str) -> set[str]:
    return {re.sub(r"\s+", "", m) for m in re.findall(r"제3자\s*배정|주주\s*배정|일반\s*공모", question)}
