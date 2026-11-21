"""
평가 입력 변환 - 에이전트 답변(`Answer`)을 채점기(`eval/score.py`)가 읽는 예측 한 줄로 바꾼다.

이 모듈이 답하는 질문
  - 에이전트가 **실제로 읽어 낸** 수치를 채점기의 `numbers` 칸에 어떻게 넘기나?

원칙 (이걸 어기면 평가가 의미를 잃는다)
  1. 값은 `Answer.values`(공시 표에서 읽은 값)에서만 온다. 골든셋의 정답은 **읽지 않는다.**
  2. 키는 `지표|종목코드|기간`이다. 세 칸이 모두 **검증된 경우에만** 만든다.
       - 지표: 아래 `METRIC` — 항목 정의에서 정해지는 고정 대응(질문·정답과 무관).
       - 종목코드: 값을 읽은 공시 조각의 메타(`stock_code`).
       - 기간: 값을 읽은 공시의 접수일. **질문이 그 날짜를 직접 짚은 경우에만** 쓴다.
  3. 같은 키에 서로 다른 값이 둘 이상이면 그 키는 내보내지 않는다(어느 쪽이 답인지 모른다).
  4. 지표 대응이 없는 항목(예: 시설자금)은 내보내지 않는다. 억지로 이름을 붙이지 않는다.
  5. KIND 문서번호와 DART 접수번호는 **섞지 않는다.** 에이전트는 DART 접수번호만 안다.
     두 번호의 대응이 검증된 기록(골든셋 `dart_mapping_status == "verified"`)이 없으면
     인용은 DART 접수번호 그대로 내보내고, 채점기가 수동 검토로 보낸다.
"""
from __future__ import annotations

import csv
import os
import re
from functools import lru_cache
from pathlib import Path

# 항목 -> (채점기 지표 이름, 채점기 단위). 항목 정의(items.py)에서 정해지는 대응이다.
# 주당 가격 항목은 채점기가 "원/주"로 적는다.
METRIC: dict[str, tuple[str, str]] = {
    "계약금액": ("contract_amount", "원"),
    "신주수": ("issue_shares", "주"),
    "예정발행가": ("issue_price_planned", "원/주"),
    "확정발행가": ("issue_price_final", "원/주"),
    "공개매수가": ("offer_price", "원/주"),
    "매출액대비비율": ("revenue_ratio_pct", "%"),
}
# 공급물량은 단위가 GWh로 읽힌 때만 `volume_gwh`다 (MWh 값을 GWh로 적지 않는다).
_VOLUME = ("volume_gwh", "GWh")

_ISO = re.compile(r"(?<!\d)((?:19|20)\d{2})-(\d{2})-(\d{2})(?!\d)")


@lru_cache(maxsize=1)
def _stock_code_map() -> dict[str, str]:
    """corp_code -> stock_code. `market/market_of.csv`가 정본이다(ADR-013).

    공시 메타(`docs_index.csv`)에는 stock_code가 없어서 여기서 붙인다. 문자열로 읽어 앞자리
    0을 지킨다."""
    root = Path(os.environ.get("DARTB_DATA") or
                Path(__file__).resolve().parents[2] / "data" / "DArtB_공시데이터")
    path = root / "market" / "market_of.csv"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {r["corp_code"].zfill(8): r["stock_code"].zfill(6)
                for r in csv.DictReader(f) if r.get("corp_code") and r.get("stock_code")}


def question_dates(question: str) -> set[str]:
    """질문이 직접 짚은 날짜(YYYY-MM-DD)."""
    return {f"{y}-{m}-{d}" for y, m, d in _ISO.findall(question)}


def _iso(rcept_dt: str) -> str:
    d = re.sub(r"\D", "", str(rcept_dt))
    return f"{d[:4]}-{d[4:6]}-{d[6:8]}" if len(d) == 8 else ""


def numbers_for_scoring(answer, question: str) -> dict:
    """`Answer` -> 채점기 `numbers` 객체 `{"지표|종목코드|기간": {"value":..., "unit":...}}`."""
    dates = question_dates(question)
    by_filing = {str(h.get("rcept_no", "")): h for h in (answer.evidence or [])}
    collected: dict[str, list] = {}
    for v in answer.values or []:
        name = v.get("항목", "")
        if v.get("종속"):
            continue          # 종속회사 사건의 값을 모회사의 값으로 내보내지 않는다
        metric = METRIC.get(name)
        if metric is None and name == "공급물량" and v.get("단위") == "GWh":
            metric = _VOLUME
        if metric is None:
            continue
        hit = by_filing.get(str(v.get("rcept_no", "")))
        if not hit:
            continue
        stock = (str(hit.get("stock_code", "") or "").strip().zfill(6)
                 if str(hit.get("stock_code", "") or "").strip()
                 else _stock_code_map().get(str(hit.get("corp_code", "")).zfill(8), ""))
        period = _iso(hit.get("rcept_dt", ""))
        # 접수일이 질문의 날짜와 같을 때만 기간으로 쓴다 (정정·후속 공시의 값을 원 사건에 붙이지 않는다)
        if not stock or not period or period not in dates:
            continue
        # 표기 단위가 지표 단위와 다르면(%를 원으로 등) 내보내지 않는다
        got = v.get("단위", "")
        want = metric[1].split("/")[0]
        if got != want:
            continue
        collected.setdefault(f"{metric[0]}|{stock}|{period}", []).append((v["값"], metric[1]))
    out = {}
    for key, vals in collected.items():
        distinct = {x[0] for x in vals}
        if len(distinct) == 1:
            out[key] = {"value": vals[0][0], "unit": vals[0][1]}
    return out
