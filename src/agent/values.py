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
_UNIT_IN_CAPTION = re.compile(r"\(\s*단위\s*[:：]?\s*([가-힣a-zA-Z%,\s]+?)\s*\)")
_UNIT_IN_LABEL = re.compile(r"\(\s*([가-힣a-zA-Z%]+)\s*\)\s*$")
_EXPLICIT_UNITS = {"%", "주", "명", "대", "년", "GWh", "MWh"}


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
    tokens = [t for t in re.split(r"[,\s]+", m.group(1).strip()) if t]
    if len(tokens) == 1 and (tokens[0] in SCALE or tokens[0] in _EXPLICIT_UNITS):
        return tokens[0]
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


def _label_flat(cell: str) -> str:
    """행 제목을 비교용으로 다듬는다: 번호("6.")·끝의 괄호 단위("(원)")·공백을 뗀다."""
    t = re.sub(r"^\s*(?:[-·ㆍ]\s*|\d+[.)]\s*)", "", cell)
    t = re.sub(r"(?:\s*[(（][^()（）]{0,12}[)）])+\s*$", "", t)
    return re.sub(r"\s+", "", t).lower()


def _alias_hit(cell: str, item) -> str | None:
    """표 칸이 이 항목의 행 제목인가. 맞으면 맞은 별칭을 돌려준다.

    **제목이 별칭으로 끝나야 한다**(`6. 신주 발행가액` ✓, `계약금액(원)` ✓). 문구 한가운데에
    별칭이 들어 있는 칸(`최종 발행가액확정`, `발행가 산정방법`)은 제목이 아니라 설명이다 —
    그런 줄의 숫자를 읽으면 시설자금 3,541억원을 발행가로 말하게 된다."""
    flat = _label_flat(cell)
    recognized = IT.find_items(cell)
    if recognized and item not in recognized:
        return None
    for a in item.aliases:
        if a in IT.STOPWORDS:
            continue
        af = re.sub(r"\s+", "", a).lower()
        # 별칭으로 끝나고 **앞에 붙은 말이 짧을 때만** 제목이다. 앞말이 길면 다른 개념의 행이다
        # (`직전 사업연도말 이후 자기주식 취득금액`은 취득금액 한도 계산의 한 줄이지 취득예정금액이 아니다).
        if flat == af or (flat.endswith(af) and len(flat) - len(af) <= 8):
            return a
    return None


def _strip_no(cell: str) -> str:
    """"5. 계약기간" -> "계약기간" (행 번호를 뗀다)."""
    return re.sub(r"^\s*\d+[.)]\s*", "", cell)


def label_hit(cells: list[str], item) -> tuple[int, str] | None:
    """표 한 줄에서 이 항목의 **행 제목이 끝나는 칸 번호**와 제목 글자를 찾는다.

    공시 표의 제목은 앞쪽 세 칸 안에 있고 모양이 여러 가지다.
      - 한 칸: `계약금액(원) | 1,533,...`
      - 두 칸에 나뉨: `5. 계약기간 | 종료일 | 2028-04-15` (소제목이 두 번째 칸)
      - 병합 셀이 반복됨: `2. 계약기간 | 2. 계약기간 | 시작일 | 2026년 03월 10일 | ...`
    그래서 앞 세 칸을 차례로 보고, 두 칸을 이은 "계약기간 종료일"도 본다.
    **짧은 칸만** 제목으로 본다 — 본문 문장 속에 항목 이름이 들어 있는 줄(기타사항 서술)을
    제목으로 착각해 '값이 비어 있다'고 말하지 않으려는 것이다."""
    for i, c in enumerate(cells[:3]):
        if c and len(c) <= 40 and _alias_hit(c, item):
            # `시작일`·`종료일`만 적힌 소제목 칸은 묶음 이름이 계약기간일 때만 계약 기간이다
            # (`5. 소각을 위한 취득 예정기간 | 시작일`은 계약 기간이 아니다).
            if i > 0 and re.sub(r"\s+", "", c) in ("시작일", "종료일", "개시일")                     and item.name in ("계약시작일", "계약종료일", "신탁계약기간")                     and "계약" not in cells[0]:
                continue
            return i, c
    if len(cells) >= 3 and cells[0] and cells[1] and cells[0] != cells[1]:
        joined = _strip_no(cells[0]) + " " + cells[1]
        if len(joined) <= 40 and _alias_hit(joined, item):
            return 1, joined
    return None


def from_table(hit: dict, item) -> list[dict]:
    """행 제목 뒤에 수치가 하나뿐인 경우에만 추출한다."""
    text = str(hit.get("text", ""))
    cap = caption_unit(text)
    out = []
    rows = _rows(text)
    for row_number, cells in enumerate(rows, 1):
        found = label_hit(cells, item)
        if found is None:
            continue
        label_index, label = found
        unit = None
        m = _UNIT_IN_LABEL.search(label)
        if m and (m.group(1) in SCALE or m.group(1) in _EXPLICIT_UNITS):
            unit = m.group(1)                        # 계약금액(원) 처럼 제목에 단위가 있다
        unit = unit or cap or item.unit
        if item.name in {"공급물량", "취득수량", "평균근속연수"} and not unit:
            continue
        if item.unit == "원" and str(unit) in {"주", "%", "명", "대", "배", "년"}:
            continue                       # 금액 항목인데 칸의 단위가 주·%·명이면 다른 표다
        candidates = [(i, c, _num(c)) for i, c in enumerate(cells)
                      if i > label_index and re.fullmatch(r"\s*-?\d[\d,]*(?:\.\d+)?\s*%?\s*", c)]
        # 파서가 병합된 셀을 반복해 둔 공시는 같은 값이 연속 출력된다.
        # 시기·회계기준 열이 있으면 동일 숫자여도 어느 열인지 정하지 않는다.
        headers = " ".join(rows[0]) if rows else ""
        if len(candidates) > 1 and len({c for _, c, _ in candidates}) == 1 \
                and not re.search(r"당기|전기|전년|당해|연결|별도|정정전|정정후|20\d{2}", headers):
            candidates = candidates[:1]
        if len(candidates) != 1:
            continue
        # 값 앞의 짧은 글자 칸이 소제목이다 (`6. 신주 발행가액 | 확정발행가 | 보통주식 (원) | 140,000`)
        subs = [x.strip() for x in cells[label_index + 1:candidates[0][0]]
                if x.strip() and x.strip() != cells[0] and x.strip() != label
                and x.strip() not in ("-", "--") and not _NUM.fullmatch(x.strip().replace(",", ""))]
        sub = " ".join(dict.fromkeys(subs))[:30] if subs else ""
        for col, c, v in candidates:
            scale = SCALE.get(str(unit))
            if scale and scale > 1:                  # 백만원 -> 원 (원문 표기는 남긴다)
                out.append({"항목": item.name, "값": v * scale, "단위": "원",
                            "rcept_no": str(hit.get("rcept_no", "")),
                            "table_id": str(hit.get("table_id", "")),
                            "원문표기": f"{c} (단위: {unit})", "행제목": label,
                            "소제목": sub, "행번호": row_number, "열번호": col + 1})
            else:
                out.append({"항목": item.name, "값": v, "단위": str(unit or ""),
                            "rcept_no": str(hit.get("rcept_no", "")),
                            "table_id": str(hit.get("table_id", "")),
                            "원문표기": c, "행제목": label,
                            "소제목": sub, "행번호": row_number, "열번호": col + 1})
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


_ENERGY = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(GWh|MWh)", re.I)


def from_energy_text(hit: dict, item) -> list[dict]:
    """`총 4.8GWh 규모의 ESS 배터리를 공급`처럼 **숫자 뒤에 단위가 붙는** 공급물량 서술.

    표에 `공급물량` 행이 없는 공급계약 공시는 기타사항 서술에 물량을 적는다. 서로 다른
    값이 둘 이상이면(예: 총량과 연도별 물량) 어느 것인지 정할 수 없으므로 읽지 않는다."""
    text = re.sub(r"\s+", " ", str(hit.get("text", "")))
    found = {(m.group(1), m.group(2).upper().replace("GWH", "GWh").replace("MWH", "MWh"))
             for m in _ENERGY.finditer(text)}
    if len(found) != 1:
        return []
    raw, unit = next(iter(found))
    v = _num(raw)
    if v is None:
        return []
    return [{"항목": item.name, "값": v, "단위": unit,
             "rcept_no": str(hit.get("rcept_no", "")), "table_id": str(hit.get("table_id", "")),
             "원문표기": f"{raw}{unit}", "행제목": "기타사항 서술"}]


_OTHER_QUANTITY = re.compile(r"금액|가격|가액|총액|규모|비율|수량|이행|환산")


def _unit_ok(item, unit: str) -> bool:
    """항목의 단위와 서술에서 읽은 단위가 맞는가. `계약금액은 매출액의 2.5%를 초과`의 2.5%를
    계약금액으로 읽지 않는다."""
    if not item.unit:
        return True
    if item.unit == "원":
        return unit in SCALE
    return unit == item.unit


def from_text(hit: dict, item) -> list[dict]:
    """본문 청크에서 `항목 ... 숫자 단위` 꼴을 찾는다. 표가 없을 때의 보조 수단."""
    text = re.sub(r"\s+", " ", str(hit.get("text", "")))
    for a in item.aliases:
        if a in IT.STOPWORDS:
            continue
        # 한국식 금액 표기를 먼저 본다 ("4조 3,000억원"을 4원으로 읽지 않으려고)
        for m in re.finditer(re.escape(a) + r"[^0-9]{0,12}", text):
            if _OTHER_QUANTITY.search(text[m.start() + len(a):m.end()]):
                continue                       # 항목 이름과 숫자 사이에 다른 수량 이름이 끼어 있다
            tail = text[m.end():m.end() + 40]
            amount = _KOR_AMOUNT.match(tail)
            v, raw = kor_amount(amount.group()) if amount else (None, None)
            if v is not None:
                return [{"항목": item.name, "값": v, "단위": "원",
                         "rcept_no": str(hit.get("rcept_no", "")),
                         "table_id": str(hit.get("table_id", "")),
                         "원문표기": raw, "행제목": a}]
        for m in re.finditer(re.escape(a) + r"[^0-9]{0,12}(-?\d[\d,]*(?:\.\d+)?)\s*(원|주|%|배|명|대|GWh|억원|백만원|조원)?", text):
            # 범위의 하한을 확정값으로 출력하지 않는다.
            if re.match(r"\s*(?:~|∼|〜|\b부터\b|–|—)\s*", text[m.end():]):
                continue
            v = _num(m.group(1))
            if v is None:
                continue
            # 서술에서 읽을 때는 **숫자 바로 뒤에 단위가 적힌 것만** 쓴다. 단위 없는 숫자(연도·
            # 조항 번호 `2023`, `2.`)를 항목 기본 단위로 읽으면 `발행가 2,023원` 같은 값이 나온다.
            unit = m.group(2) or ""
            if not unit:
                continue
            # 항목 이름과 숫자 사이에 다른 수량 이름(이행금액·규모 등)이 있으면 그 숫자는 다른 값이다
            if _OTHER_QUANTITY.search(text[m.start() + len(a):m.start(1)]):
                continue
            if not _unit_ok(item, unit):
                continue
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


def looks_like_table(h: dict) -> bool:
    """표 조각인가. `kind`가 text여도 `| a | b |` 줄이 둘 이상이면 표가 섞인 조각이다
    (`유상증자결정(종속회사...)`처럼 제목 줄 뒤에 표가 바로 이어지는 공시)."""
    text = str(h.get("text", ""))
    return (str(h.get("kind", "")) == "table" or text.lstrip().startswith("[표]")
            or sum(1 for ln in text.splitlines() if ln.lstrip().startswith("|")) >= 2)


def _cells(text: str) -> list[str]:
    """표 청크를 칸 단위로 푼다 (문장형 칸을 따로 읽으려는 용도)."""
    out = []
    for line in str(text).splitlines():
        if line.strip().startswith("|"):
            out.extend(c.strip() for c in line.strip().strip("|").split("|"))
        else:
            out.append(line.strip())
    return [c for c in out if c]


def _row(item, value, unit, hit, label, **extra) -> dict:
    d = {"항목": item.name, "값": value, "단위": unit, "rcept_no": str(hit.get("rcept_no", "")),
         "table_id": str(hit.get("table_id", "")), "원문표기": extra.pop("원문표기", str(value)),
         "행제목": label}
    d.update(extra)
    return d


def from_roles(hit: dict, item) -> list[dict]:
    """문장에서 **역할이 붙은** 금액을 읽는다 (`extractors.py`). 역할은 `소제목`으로 둔다."""
    import extractors as EX
    text = str(hit.get("text", ""))
    out = []
    if item.name == "자기주식목적별금액":
        for r in EX.purpose_amounts(text):
            out.append(_row(item, r["값"], "원", hit, "목적별 금액", 소제목=r["목적"], 원문표기=r["원문표기"]))
    elif item.name == "자기주식취득금액":
        for r in EX.total_and_part(text):
            out.append(_row(item, r["값"], "원", hit, "매입 계획", 소제목=r["역할"], 원문표기=r["원문표기"]))
    return out


def extract(hits: list[dict], matched_items) -> list[dict]:
    """근거들에서 수치 항목 값을 모은다. 같은 (항목, 값)은 한 번만."""
    out: list[dict] = []
    seen = set()
    for item in [it for it in matched_items if it.kind == "수치"]:
        for h in hits:
            if not str(h.get("rcept_no", "")).strip():
                continue
            is_table = looks_like_table(h)
            got = from_table(h, item) if is_table else from_text(h, item)
            if not got and is_table:
                # 표 안의 **문장형 칸**(기타사항 주석)에서 `항목 ... 숫자+단위`를 읽는다.
                # 표의 행 제목으로는 못 읽는 값(`확정구매 40대`)이 거기 적혀 있다.
                cand = []
                lines = str(h.get("text", "")).splitlines()
                # 표가 아닌 줄(줄바꿈으로 끊긴 문장 포함)은 이어 붙여 한 문장으로 읽는다
                prose = " ".join(ln.strip() for ln in lines if not ln.lstrip().startswith("|"))
                if len(prose) > 30:
                    cand.extend(from_text({**h, "text": prose}, item))
                for cell in _cells(h.get("text", "")):
                    if len(cell) > 30 and cell not in prose:
                        cand.extend(from_text({**h, "text": cell}, item))
                # 서로 다른 값이 둘 이상이면 어느 것이 답인지 모른다(정정표는 전·후 값이 나란하다)
                # -> 첫 값을 가져오지 않고 아무것도 내지 않는다.
                if len({(c["값"], c["단위"]) for c in cand}) == 1:
                    got = cand[:1]
            if not got and item.name == "공급물량":
                got = from_energy_text(h, item)
            if item.name == "자기주식목적별금액":
                got = from_roles(h, item)
            elif item.name == "자기주식취득금액":
                if str(h.get("category", "")) in IT.PERIODIC:
                    # 정기보고서 서술에서는 **역할(총 규모/그중 일부)이 붙은 값만** 읽는다.
                    # 역할 없이 `3조원`만 읽으면 어느 계획의 금액인지 모른다.
                    got = from_roles(h, item)
                else:
                    got = got + from_roles(h, item)
            for g in got:
                key = (g["항목"], g["값"], g["단위"], g["rcept_no"], g.get("소제목", ""))
                if key in seen:
                    continue
                seen.add(key)
                out.append(g)
    # 같은 공시에 **표에서 읽은 값**이 있으면 서술에서 읽은 값은 버린다. 표 값이 그 항목의 정본이고,
    # 서술(정관 조항·주석)에는 같은 말이 다른 뜻으로 나온다(`발행주식수 ... 1주`가 신주 수로 읽힌 사례).
    # 역할이 붙은 값(목적별·총 규모)은 서술이 정본이라 예외다.
    exempt = {"목적별 금액", "매입 계획", "기타사항 서술"}
    table_keys = {(g["항목"], g["rcept_no"]) for g in out if "행번호" in g}
    return [g for g in out if "행번호" in g or g.get("행제목") in exempt
            or (g["항목"], g["rcept_no"]) not in table_keys]


# ---------------------------------------------------------------------------
# 수치가 아닌 항목(날짜·이름·서술) — 표의 칸을 **글자 그대로** 읽는다
# ---------------------------------------------------------------------------
_BLANK = {"-", "", "해당없음", "해당 없음", "없음", "미정", "미확정", "N/A", "n/a"}


def from_fields(hit: dict, item) -> list[dict]:
    """표에서 이 항목의 값을 글자 그대로 읽는다. 날짜·이름 항목용.

    규칙
      - 행 제목 뒤 칸들에서 제목·병합 반복을 걷어 내고 **값이 하나뿐일 때만** 쓴다.
      - 값이 앞에 짧은 소제목이 하나 있고 그 뒤 값이 하나면 `소제목`으로 붙여 읽는다
        (`5. 계약기간 | 시작일 | 2023-10-31`).
      - 값 칸이 `-`뿐이면 `상태="미기재"` — 공시가 그 칸을 비워 두었다는 사실이 답이다
        (예: 지분처분 결정 단계의 처분금액). 값 칸이 아예 없으면 아무것도 말하지 않는다.
      - 값이 둘 이상이면 어느 열인지 정할 수 없으므로 읽지 않는다."""
    text = str(hit.get("text", ""))
    out = []
    for row_number, cells in enumerate(_rows(text), 1):
        if len(cells) < 2:
            continue
        found = label_hit(cells, item)
        if found is None:
            continue
        idx, label = found
        group = cells[0] if idx > 0 else None
        rest = [c.strip() for c in cells[idx + 1:] if c.strip()]
        rest = [c for c in rest if c != label and c != cells[0]]   # 병합 셀이 반복한 제목
        uniq = list(dict.fromkeys(rest))
        sub = None
        if len(uniq) == 2 and not re.search(r"\d", uniq[0]) and len(uniq[0]) <= 40:
            sub, uniq = uniq[0], uniq[1:]
        if len(uniq) != 1:
            continue
        value = uniq[0]
        base = {"항목": item.name, "단위": "", "rcept_no": str(hit.get("rcept_no", "")),
                "table_id": str(hit.get("table_id", "")), "행제목": label,
                "행번호": row_number}
        if sub:
            base["소제목"] = sub
        elif idx > 0 and group and _strip_no(group) != label:
            # 제목이 소제목 칸에서 맞았다 -> 앞 칸이 그 소제목의 묶음 이름이다 (계약기간 시작일)
            base["소제목"] = (_strip_no(group) + " " + label).strip()
        if value in _BLANK:
            out.append({**base, "값": None, "원문표기": value or "-", "상태": "미기재"})
        else:
            # `회사명 / 본점소재지 / 대표이사` 머리글에 맞춰 ` / ` 로 이어 쓴 칸은 첫 조각이 이름이다
            if sub and sub.startswith("회사명") and " / " in value:
                value = value.split(" / ")[0].strip()
            out.append({**base, "값": value, "원문표기": value, "상태": "기재"})
        if len(out) >= 4:
            break
    return out


def from_list(hit: dict, item) -> list[dict]:
    """날짜가 앞에 붙은 목록 항목(관련공시·제출이력)을 항목 단위로 읽는다."""
    import extractors as EX
    out = []
    text = str(hit.get("text", ""))
    for row_number, cells in enumerate(_rows(text), 1):
        if item.name == "제출이력":
            e = EX.dated_rows(cells)
            if e:
                out.append(_row(item, e, "", hit, "제출이력", 행번호=row_number, 상태="기재"))
        else:
            found = label_hit(cells, item)
            if found:
                idx, label = found
                for cell in dict.fromkeys(c for c in cells[idx + 1:] if c):
                    for e in EX.dated_entries(cell):
                        out.append(_row(item, e, "", hit, label, 행번호=row_number, 상태="기재"))
    return out


def extract_fields(hits: list[dict], matched_items) -> list[dict]:
    """수치가 아닌 항목들의 값을 모은다. 같은 (항목, 소제목, 값)은 한 번만."""
    out: list[dict] = []
    seen = set()
    # 날짜·이름·목록만 읽는다. 서술 항목(소각 정책 등)은 표 칸 하나로 답이 되지 않는다.
    for item in [it for it in matched_items if it.kind in ("날짜", "이름", "목록")]:
        for h in hits:
            if not str(h.get("rcept_no", "")).strip():
                continue
            if item.name == "부문별대상회사":
                import extractors as EX
                for r in EX.segment_companies(str(h.get("text", ""))):
                    g = _row(item, r["회사"], "", h, "대상회사", 소제목=r["부문"], 원문표기=r["원문표기"], 상태="기재")
                    key = (g["항목"], g.get("소제목"), g["값"], g["rcept_no"])
                    if key not in seen:
                        seen.add(key)
                        out.append(g)
                continue
            if "|" not in str(h.get("text", "")):
                continue
            for g in (from_list(h, item) if item.kind == "목록" else from_fields(h, item)):
                key = (g["항목"], g.get("소제목"), g["값"], g["rcept_no"])
                if key in seen:
                    continue
                seen.add(key)
                out.append(g)
    return out


def format_fields(fields: list[dict]) -> str:
    """사람이 읽는 목록. 접수번호를 붙인다(철칙 3)."""
    lines = []
    for f in fields:
        name = f["항목"] + (f" ({f['소제목']})" if f.get("소제목") else "")
        val = f["값"] if f.get("상태") == "기재" else "공시에 값이 적혀 있지 않음(-)"
        lines.append(f"  - {name}: {val}  (접수번호 {f['rcept_no']})")
    return "\n".join(lines)


def format_values(values: list[dict]) -> str:
    """사람이 읽는 한 줄짜리 목록. 숫자마다 접수번호를 붙인다(철칙 3)."""
    if not values:
        return ""
    lines = []
    for v in values:
        if display := v.get("표시값"):
            context = f" ({v['소제목']})" if v.get("소제목") else ""
            lines.append(f"  - {v['항목']}{context}: {display}  (접수번호 {v['rcept_no']})")
            continue
        num = f"{v['값']:,}" if isinstance(v["값"], int) else f"{v['값']:,.4g}"
        src = v.get("원문표기") or ""
        lines.append(f"  - {v['항목']}: {num} {v['단위']}".rstrip()
                     + (f"  [원문 {src}]" if src and src != num else "")
                     + f"  (접수번호 {v['rcept_no']})")
    return "\n".join(lines)
