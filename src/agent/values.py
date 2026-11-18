"""
수치 구조화 - 답변 속 숫자를 **기계가 채점할 수 있는 형태**로 뽑는다.

이 모듈이 답하는 질문
  - 답변에 쓴 숫자가 어느 공시의 어느 표에서 왔는가?
  - 그 숫자를 자동 채점기(`eval/score.py`)가 비교할 수 있는 형태로 어떻게 내보내나?

출력 한 칸의 형태 (개선 ③)
    {"항목": "계약금액", "값": 1533700000000, "단위": "원",
     "rcept_no": "20240131800443", "table_id": "20240131800443_00_t0003",
     "원문표기": "1,533,700,000,000", "행제목": "계약금액(원)"}

규칙
  - **여기서 계산하지 않는다**(철칙 2). 공시 표에 적힌 수를 그대로 읽는다.
    단위 환산(백만원 -> 원)만 한다 — 10의 거듭제곱 곱셈이고, 원문 표기를
    `원문표기`에 남겨 사람이 역추적할 수 있게 한다.
  - 숫자마다 `rcept_no`가 반드시 붙는다. 출처 없는 숫자는 내보내지 않는다(철칙 3).
  - 못 찾으면 **빈 목록**을 돌려준다. 지어내지 않는다.
"""
from __future__ import annotations

import re

import items as IT

# 공시 표에 흔한 금액 단위와 원 환산 배수
SCALE = {"원": 1, "천원": 1_000, "백만원": 1_000_000, "억원": 100_000_000,
         "십억원": 1_000_000_000, "조원": 1_000_000_000_000}
_NUM = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
_UNIT_IN_CAPTION = re.compile(r"\(\s*단위\s*[:：]?\s*([가-힣%,\s]+?)\s*\)")
_UNIT_IN_LABEL = re.compile(r"\(\s*([가-힣%]+)\s*\)\s*$")


def _num(text: str):
    """표 칸의 문자열을 수로. 쉼표를 떼고, 숫자가 아니면 None."""
    m = _NUM.fullmatch(text.strip().replace(" ", ""))
    if m is None:
        m = _NUM.search(text)
        if m is None or len(re.sub(r"[\d,.\-]", "", text.strip())) > 4:
            return None                     # 숫자 아닌 글자가 많으면 값이 아니다
    s = m.group().replace(",", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return int(v) if v.is_integer() else v


def caption_unit(text: str) -> str | None:
    """표 머리의 `(단위: 백만원)` 표기. 여러 개면 첫 번째."""
    m = _UNIT_IN_CAPTION.search(text[:400])
    if not m:
        return None
    for token in re.split(r"[,\s]+", m.group(1).strip()):
        if token in SCALE or token == "%":
            return token
    return None


def _rows(text: str) -> list[list[str]]:
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if cells and set("".join(cells)) <= set("-: "):
            continue
        out.append(cells)
    return out


def _alias_hit(cell: str, item) -> str | None:
    """표 칸이 이 항목의 행 제목인가. 맞으면 맞은 별칭을 돌려준다."""
    flat = re.sub(r"\s+", "", cell).lower()
    for a in item.aliases:
        if a in IT.STOPWORDS:
            continue
        if re.sub(r"\s+", "", a).lower() in flat:
            return a
    return None


def from_table(hit: dict, item) -> list[dict]:
    """표 청크에서 이 항목의 값을 뽑는다. 행 제목이 맞는 줄의 **첫 숫자 칸**을 쓴다."""
    text = str(hit.get("text", ""))
    cap = caption_unit(text)
    out = []
    for cells in _rows(text):
        label = next((c for c in cells[:2] if _alias_hit(c, item)), None)
        if label is None:
            continue
        unit = None
        m = _UNIT_IN_LABEL.search(label)
        if m and (m.group(1) in SCALE or m.group(1) == "%"):
            unit = m.group(1)                        # 계약금액(원) 처럼 제목에 단위가 있다
        unit = unit or cap or item.unit
        for c in cells[1:]:
            v = _num(c)
            if v is None or v == 0:
                continue
            scale = SCALE.get(str(unit))
            if scale and scale > 1:                  # 백만원 -> 원 (원문 표기는 남긴다)
                out.append({"항목": item.name, "값": v * scale, "단위": "원",
                            "rcept_no": str(hit.get("rcept_no", "")),
                            "table_id": str(hit.get("table_id", "")),
                            "원문표기": f"{c} (단위: {unit})", "행제목": label})
            else:
                out.append({"항목": item.name, "값": v, "단위": str(unit or ""),
                            "rcept_no": str(hit.get("rcept_no", "")),
                            "table_id": str(hit.get("table_id", "")),
                            "원문표기": c, "행제목": label})
            break
        if len(out) >= 4:                            # 한 표에서 너무 많이 가져오지 않는다
            break
    return out


# "4조 3,000억원", "92조 1,400억원", "2,452억원" 같은 한국식 금액 표기.
# 공시 본문(표가 아닌 서술)에 흔하고, 그냥 첫 숫자만 읽으면 4조를 4원으로 적게 된다.
_KOR_AMOUNT = re.compile(
    r"(?:(?P<jo>\d[\d,]*(?:\.\d+)?)\s*조)?\s*"
    r"(?:(?P<eok>\d[\d,]*(?:\.\d+)?)\s*억)?\s*"
    r"(?:(?P<man>\d[\d,]*(?:\.\d+)?)\s*만)?\s*원")


def kor_amount(text: str):
    """한국식 금액 표기를 원 단위 수로. 조/억/만이 하나도 없으면 None.

    10의 거듭제곱 환산만 한다(철칙 2의 '계산'이 아니라 단위 해석이다)."""
    m = _KOR_AMOUNT.search(text)
    if not m or not any(m.group(g) for g in ("jo", "eok", "man")):
        return None, None
    f = lambda s: float(str(s).replace(",", "")) if s else 0.0
    v = (f(m.group("jo")) * 1_000_000_000_000 + f(m.group("eok")) * 100_000_000
         + f(m.group("man")) * 10_000)
    return (int(v) if float(v).is_integer() else v), m.group().strip()


def from_text(hit: dict, item) -> list[dict]:
    """본문 청크에서 `항목 ... 숫자 단위` 꼴을 찾는다. 표가 없을 때의 보조 수단."""
    text = re.sub(r"\s+", " ", str(hit.get("text", "")))
    for a in item.aliases:
        if a in IT.STOPWORDS:
            continue
        # 한국식 금액 표기를 먼저 본다 ("4조 3,000억원"을 4원으로 읽지 않으려고)
        for m in re.finditer(re.escape(a) + r"[^0-9]{0,12}", text):
            v, raw = kor_amount(text[m.end():m.end() + 40])
            if v is not None:
                return [{"항목": item.name, "값": v, "단위": "원",
                         "rcept_no": str(hit.get("rcept_no", "")),
                         "table_id": str(hit.get("table_id", "")),
                         "원문표기": raw, "행제목": a}]
        for m in re.finditer(re.escape(a) + r"[^0-9]{0,12}(-?\d[\d,]*(?:\.\d+)?)\s*(원|주|%|배|명|대|GWh|억원|백만원|조원)?", text):
            v = _num(m.group(1))
            if v is None:
                continue
            unit = m.group(2) or item.unit or ""
            scale = SCALE.get(unit)
            if scale and scale > 1:
                return [{"항목": item.name, "값": v * scale, "단위": "원",
                         "rcept_no": str(hit.get("rcept_no", "")),
                         "table_id": str(hit.get("table_id", "")),
                         "원문표기": f"{m.group(1)}{unit}", "행제목": a}]
            return [{"항목": item.name, "값": v, "단위": str(unit),
                     "rcept_no": str(hit.get("rcept_no", "")),
                     "table_id": str(hit.get("table_id", "")),
                     "원문표기": f"{m.group(1)}{unit}".strip(), "행제목": a}]
    return []


def extract(hits: list[dict], matched_items) -> list[dict]:
    """근거들에서 수치 항목 값을 모은다. 같은 (항목, 값)은 한 번만."""
    out: list[dict] = []
    seen = set()
    for item in [it for it in matched_items if it.kind == "수치"]:
        for h in hits:
            got = from_table(h, item) or from_text(h, item)
            for g in got:
                key = (g["항목"], g["값"], g["단위"], g["rcept_no"])
                if key in seen:
                    continue
                seen.add(key)
                out.append(g)
    return out


def format_values(values: list[dict]) -> str:
    """사람이 읽는 한 줄짜리 목록. 숫자마다 접수번호를 붙인다(철칙 3)."""
    if not values:
        return ""
    lines = []
    for v in values:
        num = f"{v['값']:,}" if isinstance(v["값"], int) else f"{v['값']:,.4g}"
        src = v.get("원문표기") or ""
        lines.append(f"  - {v['항목']}: {num} {v['단위']}".rstrip()
                     + (f"  [원문 {src}]" if src and src != num else "")
                     + f"  (접수번호 {v['rcept_no']})")
    return "\n".join(lines)
