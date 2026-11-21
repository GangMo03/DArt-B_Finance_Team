"""
서술·주석 추출기 - 표 한 칸이 아니라 **문장·주석**에서 값과 그 역할을 읽는다.

이 모듈이 답하는 질문
  - "약 7,000억원은 주주가치 제고 목적으로, 약 3,000억원은 주식기준보상 등의 목적으로"에서
    금액과 **목적(역할)**을 어떻게 함께 읽는가?
  - 표 칸이 `-`일 때 그것이 미확정·비공개·해당없음 중 무엇인지 공시의 주석으로 가를 수 있는가?
  - 같은 값이 정정 전·후로 나란히 적힌 **정정표**의 칸을 어떻게 알아보는가?

원칙
  - 숫자의 **역할**을 문장 속 근거(`은/는 ~ 목적`, `총 ~ 규모`, `이 중 ~`)로 읽을 수 있을 때만
    값을 낸다. 역할을 정할 근거가 없으면 첫 숫자를 가져오지 않고 아무것도 내지 않는다.
  - 의미를 가를 근거가 없으면 원문 표기를 그대로 두고 분류를 붙이지 않는다.
  - 특정 기업·질문에 맞춘 예외가 없다. 같은 문장 꼴이면 다른 기업 공시에도 적용된다.
"""
from __future__ import annotations

import re

_AMT = (r"(?:\d[\d,]*(?:\.\d+)?\s*조)?\s*(?:\d[\d,]*(?:\.\d+)?\s*억)?\s*"
        r"(?:\d[\d,]*(?:\.\d+)?\s*만)?\s*원")
_KOR = re.compile(r"(?:(?P<jo>\d[\d,]*(?:\.\d+)?)\s*조)?\s*(?:(?P<eok>\d[\d,]*(?:\.\d+)?)\s*억)?\s*"
                  r"(?:(?P<man>\d[\d,]*(?:\.\d+)?)\s*만)?\s*원")
_FLAT_WS = re.compile(r"\s+")


def kor_to_won(text: str):
    """`7,000억원`·`10조원`·`2조 4,520억원` -> 원 단위 정수. 조/억/만이 없으면 None."""
    m = _KOR.fullmatch(text.strip())
    if not m or not any(m.group(g) for g in ("jo", "eok", "man")):
        return None
    f = lambda s: float(str(s).replace(",", "")) if s else 0.0
    v = f(m.group("jo")) * 1e12 + f(m.group("eok")) * 1e8 + f(m.group("man")) * 1e4
    return int(round(v))


# ---------------------------------------------------------------------------
# 목적(역할)이 붙은 금액: "약 7,000억원은 주주가치 제고 목적으로"
# ---------------------------------------------------------------------------
_PURPOSE = re.compile(r"(?:약\s*)?(" + _AMT + r")\s*(?:은|는|이|가)?\s*"
                      r"([^,.;()\d]{2,30}?)\s*(?:을\s*)?(?:위한\s*)?(?:목적|용도)")


def purpose_amounts(text: str) -> list[dict]:
    """`<금액>은 <목적> 목적으로` 꼴의 문장에서 (목적, 금액)을 읽는다.

    목적 이름은 문장에 적힌 그대로 쓴다(끝의 조사 `의`만 뗀다)."""
    flat = _FLAT_WS.sub(" ", text)
    out = []
    for m in _PURPOSE.finditer(flat):
        won = kor_to_won(m.group(1))
        purpose = re.sub(r"(?:등\s*)?의$", "", m.group(2).strip()).strip()
        if won is None or not purpose or purpose in ("본", "상기"):
            continue
        out.append({"값": won, "목적": purpose, "원문표기": m.group(0).strip()})
    return out


# ---------------------------------------------------------------------------
# 총계획과 그중 일부: "총 10조원 규모의 ... 계획을 발표하고, 이 중 3조원은"
# ---------------------------------------------------------------------------
_TOTAL = re.compile(r"총\s*(?:약\s*)?(" + _AMT + r")\s*규모의?\s*([^.]{0,40}?)(?:계획|예정)")
_PART = re.compile(r"이\s*중\s*(?:약\s*)?(" + _AMT + r")(?:은|는|을|를)?\s*([^,.]{0,40})")


def total_and_part(text: str) -> list[dict]:
    """`총 X 규모 ... 계획`(역할: 총 규모)과 `이 중 Y`(역할: 그중 일부)를 **같은 문장 안에서**만 읽는다.

    두 표현이 같은 문장에 없으면 서로 다른 이야기일 수 있어 읽지 않는다."""
    flat = _FLAT_WS.sub(" ", text)
    out = []
    for sent in re.split(r"(?<=[.다])\s+(?=[가-힣A-Z0-9「(])", flat):
        t = _TOTAL.search(sent)
        if not t:
            continue
        tv = kor_to_won(t.group(1))
        if tv is None:
            continue
        out.append({"값": tv, "역할": "총 규모", "원문표기": t.group(0).strip()})
        for p in _PART.finditer(sent):
            pv = kor_to_won(p.group(1))
            if pv is not None:
                out.append({"값": pv, "역할": "그중 일부",
                            "원문표기": p.group(0).strip()})
    return out


# ---------------------------------------------------------------------------
# 날짜가 앞에 붙은 목록: 관련공시, 제출이력
# ---------------------------------------------------------------------------
_DATE = re.compile(r"(?:19|20)\d{2}[-.]\d{2}[-.]\d{2}|(?:19|20)\d{2}\s*년\s*\d{1,2}\s*월\s*\d{1,2}\s*일")


def dated_entries(cell: str) -> list[str]:
    """한 칸에 날짜+내용이 이어 붙은 목록을 날짜 단위로 쪼갠다.
    `2024-02-05 조회공시 요구 ... 2024-03-04 답변(미확정)` -> 두 항목."""
    ms = list(_DATE.finditer(cell))
    out = []
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(cell)
        out.append(_FLAT_WS.sub(" ", cell[m.start():end]).strip())
    return out


def dated_rows(cells: list[str]) -> str | None:
    """첫 칸이 날짜이고 뒤에 설명 칸이 있는 표 줄 -> `날짜 — 설명 — 설명`. 아니면 None."""
    if len(cells) >= 2 and _DATE.fullmatch(cells[0].strip()):
        rest = [c.strip() for c in cells[1:] if c.strip()]
        if rest:
            return " — ".join([cells[0].strip()] + list(dict.fromkeys(rest)))
    return None


# ---------------------------------------------------------------------------
# 주석과 `-`의 의미
# ---------------------------------------------------------------------------
_STATE = [
    ("미확정", re.compile(r"확정되지|미확정|확정\s*전|확정\s*후|추후\s*확정|결정되는\s*대로|정해지|범위\s*확정|변동될\s*수")),
    ("비공개(공시유보)", re.compile(r"비밀유지|공시\s*유보|유보|비공개")),
    ("해당없음", re.compile(r"해당\s*사항\s*없|해당\s*없|해당하지\s*않")),
]
_CORR_HEAD = re.compile(r"정\s*정\s*전|정\s*정\s*후")


def is_correction_table(text: str) -> bool:
    """정정 전·후가 나란히 적힌 **정정표** 조각인가 (`항목 | 정정사유 | 정정전 | 정정후`)."""
    return bool(_CORR_HEAD.search(text)) and bool(re.search(r"정\s*정\s*사\s*유|기재\s*정정", text))


def _segments(text: str) -> list[str]:
    parts = re.split(r"\n|\|", text)
    out = []
    for p in parts:
        p = p.strip()
        if not p or set(p) <= set("-: "):
            continue
        # 한 칸에 `- 상기 ... - 상기 ...`처럼 이어 붙은 주석은 항목 단위로 쪼갠다
        out.extend(x.strip() for x in re.split(r"\s+(?=-\s*상기|※)", p) if x.strip())
    return out


def find_notes(texts: list[str], aliases: list[str], limit: int = 2) -> list[str]:
    """항목 이름(별칭)을 **앞머리에서** 언급하는 주석 문장(`상기 2. 계약금액은 ...`, `※ ...`)."""
    flat_aliases = [re.sub(r"\s+", "", a).lower() for a in aliases if a]
    out: list[str] = []
    for t in texts:
        for seg in _segments(t):
            if not re.match(r"^[-·]?\s*상기", seg):
                continue
            head = re.sub(r"\s+", "", seg[:32]).lower()
            if any(a and a in head and len(re.sub(r"\s+", "", seg)) >= len(a) + 8 for a in flat_aliases):
                if seg[:160] not in out:
                    out.append(seg[:160])
                if len(out) >= limit:
                    return out
    return out


def find_note(texts: list[str], aliases: list[str]) -> str | None:
    notes = find_notes(texts, aliases, 1)
    return notes[0] if notes else None


def classify_blank(texts: list[str], aliases: list[str], reserve_reason: str | None = None) -> tuple[str, str]:
    """`-` 칸의 의미를 공시 안의 근거로 가른다. `(분류, 근거 문장)`.

    분류는 근거 문장이 있을 때만 붙인다. 없으면 `("원문표기 '-' (사유 확인 불가)", "")`."""
    if reserve_reason:                       # `유보사유` 행에 사유가 적혀 있다 (공급계약 공시)
        return "비공개(공시유보)", f"공시유보 사유: {reserve_reason}"
    notes = find_notes(texts, aliases)
    if notes:
        for label, rx in _STATE:
            hit = next((n for n in notes if rx.search(n)), None)
            if hit:
                return label, hit
        return "원문표기 '-' (주석 있으나 의미 불명)", notes[0]
    return "원문표기 '-' (사유 확인 불가)", ""


def reserve_reason(texts: list[str]) -> str | None:
    """공급계약 공시의 `공시유보 관련내용 | 유보사유 | ...` 행에 적힌 사유."""
    for t in texts:
        for line in t.splitlines():
            if "유보사유" in line:
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                vals = [c for c in cells if c and "유보사유" not in c and "공시유보" not in c
                        and set(c) - set("-: ")]
                if vals:
                    return vals[-1]
    return None


# ---------------------------------------------------------------------------
# 부문별 대상회사: "[전기판매부문] 대상회사 : 한국전력공사"
# ---------------------------------------------------------------------------
_SEGMENT = re.compile(r"\[([^\[\]]{2,30})\]\s*대상회사\s*[:：]\s*([^\s\[\]()\d]+(?:\s+(?!가\.|나\.|다\.|\d)[^\s\[\]()]+)?)")


def segment_companies(text: str) -> list[dict]:
    """`[부문] 대상회사 : 회사` 문장에서 (부문, 회사)를 읽는다. 부문 이름은 문장에 적힌 그대로다."""
    flat = _FLAT_WS.sub(" ", text)
    out = []
    for m in _SEGMENT.finditer(flat):
        company = re.sub(r"\s+(?:가|나|다)\.?$", "", m.group(2).strip())
        out.append({"부문": m.group(1).strip(), "회사": company, "원문표기": m.group(0).strip()})
    return out


# ---------------------------------------------------------------------------
# 한정어(제3자배정 등)가 붙은 서술에서 사건 사실 읽기
# ---------------------------------------------------------------------------
_DATE_KOR = r"(?:19|20)\d{2}\s*년\s*\d{1,2}\s*월\s*\d{1,2}\s*일"


def _iso(s: str) -> str:
    m = re.search(r"((?:19|20)\d{2})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일", s)
    return f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}" if m else ""


def qualified_prose_facts(text: str, quals: set[str], size: int = 700) -> list[dict]:
    """한정어(제3자배정 등)가 **같은 문단에 있는** 서술에서 결의일·납입 완료일·발행주식총수 변동을 읽는다.

    표의 값은 그 공시가 가리키는 사건의 값이라, 한 공시가 다른 사건의 후속 사실을 서술로만
    언급할 때(예: 주주배정 증자 정정 공시가 제3자배정 납입 완료를 기재) 표 값으로는 답할 수 없다.
    이 함수는 한정어가 나온 자리부터 `size`자 안에서만 읽는다."""
    flat = _FLAT_WS.sub(" ", text)
    out = []
    for q in quals:
        pat = r"\s*".join(re.escape(ch) for ch in q)
        for m in re.finditer(pat, flat):
            win = flat[max(0, m.start() - 200): m.start() + size]
            for rx, item, role in (
                (r"(" + _DATE_KOR + r")\s*이사회\s*결의", "이사회결의일", "결의일"),
                (r"(" + _DATE_KOR + r")\s*자?\s*(?:로|에)?\s*납입이\s*완료", "납입일", "납입 완료일"),
            ):
                d = re.search(rx, win)
                if d:
                    out.append({"항목": item, "값": _iso(d.group(1)), "소제목": f"{q} 서술({role})",
                                "원문표기": d.group(0)[:80]})
            n = re.search(r"발행주식총수는?\s*([\d,]+)\s*주에서\s*([\d,]+)\s*주로\s*변경", win)
            if n:
                for tag, g in (("변경 전", n.group(1)), ("변경 후", n.group(2))):
                    out.append({"항목": "발행주식총수", "값": int(g.replace(",", "")), "단위": "주",
                                "소제목": f"{q} 서술({tag})", "원문표기": n.group(0)[:80]})
    uniq, seen = [], set()
    for o in out:
        k = (o["항목"], o["소제목"], o["값"])
        if k not in seen:
            seen.add(k)
            uniq.append(o)
    return uniq


# ---------------------------------------------------------------------------
# 한 칸에 슬래시로 이어 붙은 발행가: `- / 22,350 / -`
# ---------------------------------------------------------------------------
def slash_price(texts: list[str]) -> dict | None:
    """`6. 신주 발행가액 | 확정발행가 / 예정발행가 | 보통주식 (원) / 기타주식 (원) / ... | - / 22,350 / -` 꼴.

    열 제목은 넷(확정·예정 × 보통·기타)인데 값은 셋이라, 값이 어느 열인지는 **표만으로 정할 수 없다**
    (연속한 `-`가 하나로 합쳐졌을 때 합쳐진 쪽이 앞인지 뒤인지 모른다).
    같은 공시 안에 `예정발행가 보통주식 (원) 21,850`처럼 **열이 이름으로 붙은 서술**(정정표 전·후 값)이
    있고 그 값이 칸의 유일한 숫자와 같으며 한쪽에만 나올 때만 열을 확정한다. 아니면 `role=None`."""
    flat = _FLAT_WS.sub(" ", " ".join(texts))
    for t in texts:
        for ln in str(t).splitlines():
            if not ln.lstrip().startswith("|"):
                continue
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            if len(cells) < 4 or " / " not in cells[1] or "예정발행가" not in cells[1] or "확정발행가" not in cells[1]:
                continue
            segs = [x.strip() for x in cells[3].split(" / ")]
            nums = [x for x in segs if re.fullmatch(r"\d[\d,]*", x)]
            if len(nums) != 1:
                return None
            n = nums[0]
            planned = set(re.findall(r"예정발행가\s*보통주식\s*\(원\)\s*(\d[\d,]*)", flat))
            fixed = set(re.findall(r"확정발행가\s*보통주식\s*\(원\)\s*(\d[\d,]*)", flat))
            role = "예정발행가" if (n in planned and n not in fixed) else "확정발행가" if (n in fixed and n not in planned) else None
            return {"값": int(n.replace(",", "")), "role": role, "원문표기": cells[3], "열제목": cells[1] + " | " + cells[2]}
    return None


# ---------------------------------------------------------------------------
# 정정 공시의 정정 대상·사유·정정 전후 값
# ---------------------------------------------------------------------------
def correction_facts(text: str) -> dict:
    """정정 공시 표에서 (정정 대상 제출일, 정정사유, 정정 전·후 값)을 읽는다.

    정정 관계의 근거는 공시가 직접 적은 `정정관련 공시서류제출일`(또는 `정정대상 공시서류의 최초제출일`)이다.
    같은 회사·같은 날·같은 유형이라는 이유만으로는 정정 관계로 보지 않는다."""
    target, reason, changes, in_changes = "", "", [], False
    for ln in str(text).splitlines():
        if not ln.lstrip().startswith("|"):
            in_changes = False
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if not cells or set("".join(cells)) <= set("-: "):
            continue
        head = re.sub(r"\s+", "", cells[0])
        if re.search(r"정정(?:관련|대상)공시서류(?:의)?(?:최초)?제출일", head) and len(cells) > 1:
            ds = sorted(_dates_in(cells[1]))
            target = ds[0] if ds else target
        elif re.match(r"^(?:\d+\.)?정정사유", head) and len(cells) > 1:
            reason = cells[1]
        elif "정정항목" in head and "정정전" in re.sub(r"\s+", "", " ".join(cells)):
            in_changes = True
        elif in_changes:
            if len(cells) >= 3 and cells[1] != cells[2] and len(cells[1]) <= 60 and len(cells[2]) <= 60:
                changes.append({"항목": cells[0], "정정전": cells[1], "정정후": cells[2]})
            elif len(cells) < 3:
                in_changes = False
    return {"target": target, "reason": reason, "changes": changes}


def _dates_in(s: str) -> set[str]:
    out = set()
    for m in re.finditer(r"((?:19|20)\d{2})[-.]\s?(\d{1,2})[-.]\s?(\d{1,2})|((?:19|20)\d{2})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일", s):
        g = m.groups()
        y, mo, d = (g[0], g[1], g[2]) if g[0] else (g[3], g[4], g[5])
        out.add(f"{y}-{int(mo):02d}-{int(d):02d}")
    return out


# ---------------------------------------------------------------------------
# 공개·확정 상태 판정의 근거 (공시유보 행, 계약상대 주석)
# ---------------------------------------------------------------------------
def reserve_info(texts: list[str]) -> dict:
    """`8. 공시유보 관련내용 | 유보사유 | ... / 유보기한 | ...` 행의 사유와 기한. 없으면 빈 dict."""
    out: dict = {}
    for t in texts:
        for ln in str(t).splitlines():
            if not ln.lstrip().startswith("|"):
                continue
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            head = " ".join(cells[:2])
            vals = [c for c in cells[1:] if c and set(c) - set("-: ")
                    and "유보사유" not in c and "유보기한" not in c and "공시유보" not in c]
            if "유보사유" in head and vals and "reason" not in out:
                out["reason"] = vals[-1]
            if "유보기한" in head and vals and "deadline" not in out:
                out["deadline"] = vals[-1]
    return out


_CP_NOTE = re.compile(r"계약\s*상대[^.|]{0,60}?(?:비밀\s*유지|공개될\s*예정|비공개)[^.|]{0,80}")


def counterparty_note(texts: list[str]) -> str | None:
    """계약상대에 대해 **직접** 비밀유지·공개 예정을 말하는 문장. 키워드가 다른 항목 문장에만 있으면 None."""
    flat = _FLAT_WS.sub(" ", " ".join(texts))
    m = _CP_NOTE.search(flat)
    return m.group(0).strip() if m else None
