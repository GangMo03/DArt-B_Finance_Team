"""최종 11개 유형의 검증된 공시 항목을 접수번호로 조회한다."""
from __future__ import annotations

import gzip
import json
import math
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path

import pandas as pd

PACKAGE = Path(__file__).resolve().parents[2] / "opendart_11groups"
RESULTS = PACKAGE / "results"
REPOSITORY = "https://github.com/GangMo03/DArt-B_Finance_Team/tree/main/opendart_11groups/results"

# 별칭이 겹치면 더 긴 표현 우선. 예를 들어 매출액 대비는 매출액과 별개다.
FIELDS = {
    "sales": ("매출액", "매출"), "operating_profit": ("영업이익",), "net_income": ("당기순이익", "순이익"),
    "parent_net_income": ("지배기업 소유주지분 순이익", "지배주주 순이익"),
    "profit_before_tax": ("법인세 차감 전 이익", "세전이익"), "operating_indicator": ("영업 지표", "판매대수", "판매량", "출하량"),
    "change_reason": ("변경 사유", "변동 원인", "사유", "왜 바뀌"),
    "forecast_sales": ("예상 매출액", "매출 전망", "매출액 전망", "매출 가이던스"),
    "forecast_operating_profit": ("예상 영업이익", "영업이익 전망"), "forecast_orders": ("예상 수주액", "수주 전망"),
    "forecast_basis": ("전망 근거", "전망의 근거"), "plan_title": ("계획명",), "plan_content": ("사업계획 내용", "경영계획 내용"),
    "plan_investment": ("계획 투자금액", "계획 투자액"),
    "contract_name": ("계약명", "계약 명칭", "프로젝트 이름"),
    "contract_amount": ("계약금액", "계약 규모", "수주금액", "해지금액", "계약 얼마", "계약액"),
    "recent_sales_krw": ("최근 매출액", "기준 매출액", "최근 매출"),
    "revenue_ratio_pct": ("매출 대비 비율", "매출액 대비", "매출 대비", "매출 비중", "매출의 몇"),
    "counterparty": ("계약상대방", "거래상대방", "상대방", "발주처", "누구와 계약", "누구랑 계약", "어디랑 계약"),
    "contract_start": ("계약 시작일", "계약 개시일", "공급 시작일", "계약 시작"),
    "contract_end": ("계약 종료일", "계약 만료일", "공급 종료일", "계약 종료", "언제 끝"),
    "contract_signed_date": ("계약 체결일", "체결 일자", "계약일"),
    "termination_date": ("해지 일자", "해지일", "언제 해지"),
    "transaction_amount": ("거래금액", "투자금액", "취득금액", "처분금액", "투자액"),
    "issuer_name": ("발행회사", "투자 대상 회사", "투자 대상"), "transacted_shares": ("거래 주식 수", "취득 주식 수", "처분 주식 수"),
    "equity_base": ("기준 자기자본", "자기자본 총액", "자기자본"), "equity_ratio_pct": ("자기자본 대비 비율", "자기자본 대비"),
    "post_transaction_shares": ("거래 후 보유 주식 수", "취득 후 소유 주식 수"),
    "holding_pct": ("지분율", "보유 비율", "소유 비율"), "holdings": ("보유 주식 수", "소유 주식 수"),
    "purpose": ("거래 목적", "투자 목적", "목적"), "closing_date": ("거래 예정일", "취득 예정일", "처분 예정일"),
    "asset_or_project": ("대상 자산·사업", "투자 대상 자산", "유형자산명"), "project_type": ("투자 구분",),
    "period_start": ("투자 시작일", "투자 개시일"), "period_end": ("투자 종료일", "투자 완료일"),
    "issue_shares": ("신주 수", "신주 주식 수", "발행 주식 수"), "shares_before_issue": ("증자 전 발행주식총수", "증자 전 주식 수"),
    "issue_price_confirmed": ("확정 발행가", "확정가"), "issue_price_estimated": ("예정 발행가", "예정가"),
    "issue_price_unspecified": ("발행 단계 미기재 발행가", "단계 미기재 발행가"),
    "offering_method": ("배정 방식", "증자 방식", "발행 방식"), "payment_date": ("납입일", "납입 기일"),
    "record_date": ("신주배정 기준일", "배정 기준일", "기준일"), "proceeds": ("조달금액", "조달 액수"),
    "purpose_facilities_krw": ("시설자금",), "purpose_opex_krw": ("운영자금",), "purpose_debt_krw": ("채무상환자금", "채무 상환"),
    "purpose_securities_krw": ("타법인 증권 취득자금", "타법인 취득자금"), "purpose_other_krw": ("기타자금",),
    "reduction_pct": ("감자 비율", "감자율"), "reduction_shares": ("감자 주식 수",), "reduction_shares_before": ("감자 전 주식 수",),
    "reduction_shares_after": ("감자 후 주식 수",),
    "start_date": ("거래 시작일", "거래 개시일"), "end_date": ("거래 종료일",), "trade_method": ("거래 방식", "거래 방법"),
    "security_type": ("증권 종류", "주식 종류"), "shares": ("거래 계획 주식 수", "거래 수량", "계획 수량"),
    "planned_price": ("거래 예정가", "예정 단가"), "trade_amount": ("거래 계획 금액", "매매 금액", "매매 대금"),
    "controller_before": ("변경 전 최대주주", "이전 최대주주"), "controller_after": ("변경 후 최대주주", "새 최대주주"),
    "change_date": ("최대주주 변경일", "변경일"),
    "rumor_claim": ("풍문·보도 내용", "풍문 내용", "기사 내용", "보도 내용"), "rumor_source": ("보도 매체", "풍문 출처"),
    "rumor_date": ("보도일", "풍문 일자"), "company_response": ("회사 답변", "해명 내용", "회사 입장", "해명했"),
    "reply_deadline": ("답변 기한", "회신 기한"), "inquiry_topic": ("조회공시 대상", "조회공시 내용"),
    "event_title": ("공시에 적힌 제목",), "event_content": ("공시에 적힌 내용",), "event_date": ("결정일", "결의일"),
}
GROUP_TERMS = {
    "H01": r"잠정실적|실적발표|영업실적", "H02": r"손익구조|매출액또는손익",
    "H03": r"실적전망|사업계획|경영계획|가이던스|예상매출|예상영업이익",
    "H04": r"공급계약|단일판매|수주계약|계약해지",
    "H07": r"타법인지분|타법인주식|타법인출자|지분(?:투자|취득|처분)",
    "H08": r"시설투자|유형자산", "H12": r"유상증자", "H18": r"무상증자|감자",
    "H20": r"거래계획|임원매매", "H22": r"최대주주", "H30": r"풍문|조회공시|보도해명",
}
CONTEXT_LABELS = {
    "comparison": "비교 기준", "period_basis": "집계 기간", "forecast_year": "전망 연도",
    "metric": "지표", "series": "구분", "reported_column": "원문 열",
    "share_class": "주식 종류", "controller_phase": "변경 구분", "statement_scope": "재무제표 범위",
    "table_section": "표 구분", "plan_line": "거래계획 행",
}
CONTEXT_VALUES = {
    "current": "이번 기간", "prior_quarter": "직전 분기", "prior_year": "전년 동기", "yoy": "전년 동기 대비",
    "qoq": "직전 분기 대비", "period": "해당 기간", "ytd": "누계", "fiscal_year": "사업연도",
    "common": "보통주", "preferred_or_other": "우선주·기타주", "before": "변경 전", "after": "변경 후",
    "supplementary_disclosure": "추가 공시 표", "vehicle_sales": "차량 판매", "sales_volume": "판매량",
    "segment_sales": "부문 매출",
}
CONTEXT_FILTERS = {
    "comparison": (("전년동기대비", "yoy"), ("전년동기", "prior_year"), ("직전분기대비", "qoq"),
                   ("직전분기", "prior_quarter"), ("전분기", "prior_quarter"), ("이번분기", "current"),
                   ("당기", "current")),
    "period_basis": (("누계", "ytd"), ("누적", "ytd"), ("사업연도", "fiscal_year")),
    "share_class": (("보통주", "common"), ("우선주", "preferred_or_other")),
    "controller_phase": (("변경전", "before"), ("변경후", "after")),
    "statement_scope": (("연결기준", "연결"), ("별도기준", "별도"), ("개별기준", "개별")),
}
UNITS = {"KRW": "원", "KRW/share": "원/주", "shares": "주", "vehicles": "대", "tonne": "톤"}


@dataclass(frozen=True)
class Parsed:
    records: dict[str, dict]
    definitions: dict
    contracts: pd.DataFrame


def _version(path: Path) -> tuple[int, int]:
    info = path.stat()
    return info.st_mtime_ns, info.st_size


@lru_cache(maxsize=2)
def _load(inputs: Path, types: Path, contracts: Path, version: tuple) -> Parsed:
    definitions = json.loads(types.read_text(encoding="utf-8-sig"))
    records = {}
    with gzip.open(inputs, "rt", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            record = json.loads(line)
            receipt = record["rcept_no"]
            if receipt in records or not re.fullmatch(r"\d{14}", receipt) or record["group_code"] not in definitions:
                raise ValueError("파싱자료 접수번호 또는 유형 오류")
            records[receipt] = record
    table = pd.read_csv(contracts, dtype={"rcept_no": str, "reported_sales_ratio_pct": str,
                                         "calculated_sales_ratio_pct": str, "contract_amount_krw": str,
                                         "recent_sales_krw": str}, keep_default_na=False)
    table = table.set_index("rcept_no", verify_integrity=True)
    return Parsed(records, definitions, table)


def load() -> Parsed | None:
    paths = (RESULTS / "agent_input.jsonl.gz", PACKAGE / "config/types.json", RESULTS / "h04_contract_features.csv")
    try:
        return _load(*paths, tuple(_version(p) for p in paths))
    except (OSError, EOFError, ValueError, KeyError):
        return None


def matches(record: dict | None, filing) -> bool:
    """공개 목록과 접수번호·기업·종목·일자를 모두 확인하고 나서 항목을 쓴다."""
    return bool(record and record["rcept_no"] == filing.receipt and record["stock_code"] == filing.stock
                and record["corp_code"] == filing.corp_code and record["rcept_date"] == filing.date.date().isoformat())


def contract_context(parsed: Parsed, filing, catalog: pd.DataFrame) -> dict | None:
    record = parsed.records.get(filing.receipt)
    if not matches(record, filing) or record["group_code"] != "H04" or filing.receipt not in parsed.contracts.index:
        return None
    table = parsed.contracts
    ratios = pd.to_numeric(table["reported_sales_ratio_pct"], errors="coerce")
    valid = ratios.gt(0) & ratios.lt(float("inf")) & table["is_termination"].astype(str).str.lower().eq("false")
    if not valid[filing.receipt]:
        return None
    ratio = float(ratios[filing.receipt])
    prior = catalog[catalog["date"].lt(filing.date) & catalog["date"].ge("2023-01-01")
                    & catalog["receipt"].isin(ratios.index[valid])]
    receipts = [row.receipt for row in prior.itertuples(index=False)
                if (previous := parsed.records.get(row.receipt)) and previous["group_code"] == "H04"
                and matches(previous, row)]
    result = {"ratio": ratio, "n": len(receipts), "before": filing.date.date().isoformat(), "receipt": filing.receipt}
    if len(receipts) >= 30:
        past = ratios.loc[receipts]
        result.update(at_least=int(past.ge(ratio).sum()), median=float(past.median()))
    return result


def compact(query: str) -> str:
    return re.sub(r"\s+", "", query).casefold()


def group_for(query: str) -> str | None:
    q = compact(query)
    matches = [(m.start(), -len(m[0]), code) for code, pattern in GROUP_TERMS.items()
               if (m := re.search(pattern, q))]
    return min(matches)[2] if matches else None


def requested_fields(query: str) -> set[str]:
    q = compact(query)
    names = {compact(name): (field,) for field, labels in FIELDS.items() for name in labels}
    names.update({"발행가": ("issue_price_confirmed", "issue_price_estimated", "issue_price_unspecified"),
                  "계약기간": ("contract_start", "contract_end"), "공급기간": ("contract_start", "contract_end"),
                  "투자기간": ("period_start", "period_end"),
                  "최대주주가누구": ("controller_after",), "누구로바뀌": ("controller_after",)})
    if re.search(r"계약|수주|공급", q):
        names.update({"종료일": ("contract_end",), "만료일": ("contract_end",), "시작일": ("contract_start",),
                      "개시일": ("contract_start",), "금액과기간": ("contract_amount", "contract_start", "contract_end")})
    pattern = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    return {field for match in re.finditer(pattern, q) for field in names[match[0]]}


def select_fields(record: dict, query: str, fields: set[str], *, report_period: str | None = None) -> list[dict]:
    q = compact(query)
    selected = [f for f in record["fields"] if not fields or f["field_id"] in fields]
    if report_period:
        selected = [f for f in selected if f.get("report_period") == report_period]
    if not re.search(r"정정이력|정정전후|변경이력|정정.*비교", q):
        before = "정정전" in q or "기재전" in q
        selected = [f for f in selected if (f["snapshot_role"] == "before") == before]
    for key, options in CONTEXT_FILTERS.items():
        matches = {value for term, value in options if term in q}
        if key == "comparison" and "yoy" in matches:
            matches.discard("prior_year")
        if key == "comparison" and "qoq" in matches:
            matches.discard("prior_quarter")
        if matches:
            # 맥락이 없는 값으로 대신 답하면 잘못된 비교 기간이나 증권 종류를 인용한다.
            matching = [f for f in selected if f["context"].get(key) in matches]
            selected = matching
    return selected


def eligible_groups(parsed: Parsed, fields: set[str]) -> set[str]:
    return {group for group, config in parsed.definitions.items() if fields.intersection(config["fields"])}


# 파서가 숫자로 바꾸지 못해 에이전트 입력에서 빠진 서술형 금액(field_status=format_unresolved).
# 예: 삼성전자 시설투자 공정공시의 '예상투자금액' 칸 "□ 2026년 시설투자 예상 금액: 약 84.4조원 - DS: 76.8조원 - SDC: 3.9조원".
# 계획 공시의 핵심 결과라 원문 글자 그대로(계산·변환 없이) 요약에 쓴다. 지금은 계획 투자금액만.
TEXT_AMOUNT_FIELDS = {"plan_investment"}
_XML_NOISE = re.compile(r"\?javax\.xml\.transform\.[a-z\-]+\?")


@lru_cache(maxsize=2)
def _original_texts(path: Path, version: tuple) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    cols = ["rcept_no", "field_id", "field_status", "label", "raw_value"]
    for chunk in pd.read_csv(path, dtype=str, keep_default_na=False, usecols=cols, chunksize=100_000):
        hit = chunk[chunk["field_status"].eq("format_unresolved") & chunk["field_id"].isin(TEXT_AMOUNT_FIELDS)]
        for r in hit.itertuples():
            text = re.sub(r"\s+", " ", _XML_NOISE.sub(" ", r.raw_value)).strip()
            if text:
                out.setdefault(r.rcept_no, []).append({"field_id": r.field_id, "항목": r.label, "값": text})
    return out


def original_texts(receipt: str) -> list[dict]:
    """접수번호의 서술형 금액 원문(파서가 숫자로 못 바꾼 칸). 파일이 없으면 빈 목록."""
    path = RESULTS / "fields.csv.gz"
    try:
        return _original_texts(path, _version(path)).get(str(receipt), [])
    except (OSError, EOFError, ValueError, KeyError):
        return []


def evidence_case(parsed: Parsed, filing, query: str = "", fields: set[str] | None = None,
                  *, report_period: str | None = None) -> dict | None:
    record = parsed.records.get(filing.receipt)
    if not matches(record, filing):
        return None
    raw = select_fields(record, query, fields or set(), report_period=report_period)
    contracts = parsed.contracts
    features = contracts.loc[filing.receipt].to_dict() if filing.receipt in contracts.index else {}
    terminated = str(features.get("is_termination")).lower() == "true"
    rows = [present(f, filing.receipt, termination=terminated) for f in raw]
    core_names = parsed.definitions[record["group_code"]]["core"]
    core = [row for row in rows if row["field_id"] in core_names]
    contract = []
    for name, label, unit in (
        ("reported_sales_ratio_pct", "공시에 적힌 매출 대비 비율", "%"),
        ("calculated_sales_ratio_pct", "금액과 기준 매출액으로 계산한 비율 (소수 넷째 자리)", "%"),
        ("elapsed_calendar_days", "계약 시작일부터 종료일까지의 일수", "일"),
    ):
        value = features.get(name)
        if value is not None and str(value) and pd.notna(value):
            if name == "calculated_sales_ratio_pct":
                value = f"{Decimal(str(value)):.4f}".rstrip("0").rstrip(".")
            contract.append({"항목": label, "값": display_value(str(value), unit)})
    return {"name": filing.name, "title": filing.title, "receipt": filing.receipt,
            "date": filing.date.date().isoformat(), "group": record["group_name"],
            "stage": record.get("filing_stage"), "status": record["parse_status"],
            "review": record.get("review_code"), "label_review": record.get("has_label_review"),
            "rows": rows, "core": core, "contract": contract, "termination": terminated,
            "original_text": original_texts(filing.receipt)}


def display_value(value: str, unit: str | None) -> str:
    if not unit or unit == "date":
        return str(value)
    try:
        n = Decimal(value)
    except (InvalidOperation, ValueError):
        return str(value)
    symbol = UNITS.get(unit, unit)
    if unit == "%":
        return f"{n:,f}%"
    return f"{n:,f} {symbol}"


def context_label(field: dict) -> str:
    context = field["context"]
    labels = [f"{CONTEXT_LABELS.get(k, k)} {CONTEXT_VALUES.get(str(v), v)}" for k, v in context.items() if v is not None]
    if field.get("report_period"):
        labels.insert(0, str(field["report_period"]))
    if field.get("economic_scope"):
        labels.append(field["economic_scope"])
    if field.get("economic_subject"):
        labels.append(field["economic_subject"])
    if field["snapshot_role"] in {"before", "after", "delta"}:
        labels.append({"before": "정정 전", "after": "정정 후", "delta": "정정 차이"}[field["snapshot_role"]])
    return " · ".join(dict.fromkeys(labels))


def present(field: dict, receipt: str, *, termination: bool = False) -> dict:
    fid = field["field_id"]
    label = "해지금액" if termination and fid == "contract_amount" else FIELDS.get(fid, (fid,))[0]
    return {"field_id": fid, "항목": label, "값": display_value(field["value"], field["unit"]),
            "범위": context_label(field), "value": field["value"], "unit": field["unit"],
            "rcept_no": receipt, "evidence": field["evidence"], "role": field["snapshot_role"],
            "economic_scope": field.get("economic_scope") or ""}


def answer_entries(items: list[dict], *, subsidiary: bool) -> tuple[list[dict], list[dict]]:
    """화면 표시값과 공통 Answer의 수치·텍스트 규약을 함께 유지한다."""
    numbers, text = [], []
    for item in items:
        unit = item["unit"]
        entry = {**item, "상태": "기재", "소제목": item["범위"]}
        if not unit or unit == "date":
            text.append(entry)
            continue
        try:
            decimal = Decimal(item["value"])
        except (InvalidOperation, ValueError):
            continue
        if not decimal.is_finite():
            continue
        value = int(decimal) if decimal == decimal.to_integral_value() else float(decimal)
        if not isinstance(value, int) and not math.isfinite(value):
            continue
        numbers.append({**entry, "값": value, "표시값": item["값"], "단위": UNITS.get(unit, unit),
                        "종속": subsidiary or bool(re.search(r"자회사|종속", item["economic_scope"]))})
    return numbers, text
