"""Conservative readers for OpenDART ZIPs containing XML or exchange HTML."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date
from decimal import Decimal
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from lxml import etree, html

MAX_MEMBER_BYTES = 50 * 1024 * 1024
MONEY = {"원": 1, "천원": 1000, "백만원": 1000000, "억원": 100000000, "조원": 1000000000000}
NUMBER = re.compile(r"[+-]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?")
RECEIPT = re.compile(r"(?<![0-9])[0-9]{14}(?![0-9])")


def compact(text):
    return " ".join(text.split())


def key(text):
    text = unicodedata.normalize("NFKC", compact(text))
    text = re.sub(r"^\s*['-]*\s*(?:\d+\s*[.]\s*)?", "", text)
    return re.sub(r"[\sㆍ·:]", "", text).lower()


def date_value(text):
    m = re.fullmatch(r"([12]\d{3})\s*(?:[.\-/년]\s*)?(\d{1,2})\s*(?:[.\-/월]\s*)?(\d{1,2})\s*(?:일|\.)?", text)
    if m:
        try:
            return date(*map(int, m.groups())).isoformat()
        except ValueError:
            pass
    return ""


def decimal_value(text):
    number = text.strip().replace("−", "-").replace("△", "-").replace("▲", "-")
    if number.startswith("(") and number.endswith(")"):
        number = "-" + number[1:-1].strip()
    if NUMBER.fullmatch(number):
        return Decimal(number.replace(",", ""))
    return None


def normalize(text, kind, label="", scale=None):
    text = compact(text)
    if not text or text in {"-", "'-", "－", "–", "—", "해당없음", "해당 없음", "미기재", "미공개", "비공개", "N/A"}:
        return "", "", "not_disclosed"
    if kind == "text":
        return text, "", "observed"
    if kind == "date":
        value = date_value(text)
        return (value, "date", "observed") if value else ("", "", "format_unresolved")
    if kind == "pct":
        unit, factor = "%", 1
        number = decimal_value(re.sub(r"\s*%$", "", text))
    elif kind in {"shares", "price"}:
        unit, factor = ("shares" if kind == "shares" else "KRW/share"), 1
        number = decimal_value(re.sub(r"\s*(?:주|원)$", "", text))
    else:
        unit = "KRW"
        explicit = re.fullmatch(r"(.+?)\s*(조원|억원|백만원|천원|원)", text)
        cell_scale = MONEY[explicit[2]] if explicit else None
        label_match = re.search(r"\((?:단위\s*:\s*)?(조원|억원|백만원|천원|원)\)", label)
        label_scale = MONEY[label_match[1]] if label_match else None
        if explicit and label_scale and cell_scale != label_scale:
            return "", "", "unit_conflict"
        factor = cell_scale or label_scale or scale
        number = decimal_value(explicit[1] if explicit else text)
        if factor is None:
            return "", "", "unit_unresolved"
    if number is None or (kind == "shares" and int(number) != number):
        return "", "", "format_unresolved"
    normalized = number * factor
    return ("0" if normalized == 0 else format(normalized.normalize(), "f")), unit, "observed"


def tag(node):
    return node.tag.rsplit("}", 1)[-1].lower() if isinstance(node.tag, str) else ""


def cell_text(node):
    return compact(" ".join(node.itertext()))


def get_rows(table):
    """Return physical values plus a column grid with carried rowspan cells."""
    spans = {}
    for row in table.xpath("./*[local-name()='TR' or local-name()='tr'] | ./*[local-name()='TBODY' or local-name()='tbody' or local-name()='THEAD' or local-name()='thead']/*[local-name()='TR' or local-name()='tr']"):
        carried = set(spans)
        cells = {col: entry[1] for col, entry in spans.items()}
        spans = {col: (left - 1, cell) for col, (left, cell) in spans.items() if left > 1}
        col = 1
        for node in row:
            if tag(node) not in {"td", "th", "te", "tu"}:
                continue
            while col in cells:
                col += 1
            cv = (col, cell_text(node))
            col_span = node.get("COLSPAN", node.get("colspan", "1"))
            row_span = node.get("ROWSPAN", node.get("rowspan", "1"))
            width = min(int(col_span), 50) if col_span.isdigit() else 1
            height = min(int(row_span), 500) if row_span.isdigit() else 1
            for k in range(col, col + max(width, 1)):
                cells[k] = cv
                if height > 1:
                    spans[k] = (height - 1, cv)
            col += max(width, 1)
        collapsed = list(dict.fromkeys(cells[k] for k in sorted(cells)))
        yield collapsed, carried, cells


def load_document(path, receipt):
    with ZipFile(path) as z:
        entries = [x for x in z.infolist() if not x.is_dir() and 0 < x.file_size <= MAX_MEMBER_BYTES and Path(x.filename).suffix.lower() in {".xml", ".htm", ".html"}]
        entries.sort(key=lambda x: (Path(x.filename).stem != receipt, receipt not in Path(x.filename).stem, -x.file_size))
        for entry in entries:
            buf = z.read(entry)
            raw = None
            for enc in ("utf-8-sig", "cp949"):
                try:
                    raw = buf.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            if raw is None:
                continue
            try:
                if raw.lstrip().lower().startswith(("<html", "<!doctype html")) or Path(entry.filename).suffix.lower() in {".htm", ".html"}:
                    root = html.fromstring(raw.encode("utf-8"), parser=html.HTMLParser(encoding="utf-8", no_network=True))
                else:
                    raw = re.sub(r"^\s*<\?xml[^?]*\?>", "", raw, count=1).replace("&cr;", " ")
                    root = etree.fromstring(raw.encode(), etree.XMLParser(recover=True, resolve_entities=False, no_network=True))
            except (etree.XMLSyntaxError, etree.ParserError, ValueError):
                continue
            if root is not None and any(tag(node) == "table" for node in root.iter()):
                return root, Path(entry.filename.replace("\\", "/")).name, hashlib.sha256(buf).hexdigest()
    raise ValueError("readable_table_missing")


def index_zips(roots, wanted):
    indexes = {}
    for root in roots:
        if not root.is_dir():
            raise FileNotFoundError(root)
        for path in sorted(root.rglob("*")):
            if path.suffix.lower() != ".zip" or not path.is_file():
                continue
            ids = set(RECEIPT.findall(path.stem)) & wanted
            for receipt in ids:
                indexes.setdefault(receipt, []).append(path)
    return indexes


FIN_FIELDS = {
    "매출액": "sales", "영업이익": "operating_profit", "법인세비용차감전계속사업이익": "profit_before_tax",
    "당기순이익": "net_income", "지배기업소유주지분순이익": "parent_net_income",
}


def first_match(cells, aliases):
    for i, (_, value) in enumerate(cells[:-1]):
        clean = key(value)
        if clean in aliases:
            yield i, aliases[clean]


def keys(entries):
    return {key(alias): field for field, aliases in entries.items() for alias in aliases.split("|")}


COMMON = keys({"event_title":"제목", "event_content":"주요내용", "event_date":"이사회결의일(결정일) 또는 사실확인일|결정(확인)일자"})
SIMPLE = {
    "H02": keys({"change_reason":"매출액 또는 손익구조 변동 주요원인"}),
    "H03": keys({"forecast_basis":"전망 또는 예측의 근거", "plan_title":"장래계획 사항", "plan_content":"세부내용", "plan_investment":"예상투자금액(원)"}),
    "H04": keys({"contract_name":"체결계약명|해지계약명", "contract_amount":"계약금액(원)|해지금액(원)|확정 계약금액(원)", "recent_sales_krw":"최근매출액(원)", "revenue_ratio_pct":"매출액대비(%)", "counterparty":"계약상대|계약상대방", "contract_start":"시작일", "contract_end":"종료일", "contract_signed_date":"계약(수주)일자", "termination_date":"해지일자"}),
    "H07": keys({"issuer_name":"회사명", "transacted_shares":"취득주식수(주)|처분주식수(주)|양수주식수(주)|양도주식수(주)", "transaction_amount":"취득금액(원)|처분금액(원)|양수금액(원)|양도금액(원)|양수도금액(원)", "equity_base":"자기자본(원)", "equity_ratio_pct":"자기자본대비(%)", "post_transaction_shares":"소유주식수(주)", "holding_pct":"지분비율(%)", "purpose":"취득목적|처분목적|양수목적|양도목적", "closing_date":"취득예정일자|처분예정일자|양수예정일자|양도예정일자", "counterparty":"거래상대방"}),
    "H08": keys({"asset_or_project":"투자대상|자산명", "project_type":"투자구분", "transaction_amount":"투자금액(원)|취득금액(원)|처분금액(원)", "equity_base":"자기자본(원)", "equity_ratio_pct":"자기자본대비(%)", "purpose":"투자목적|취득목적|처분목적", "period_start":"시작일", "period_end":"종료일", "closing_date":"취득예정일자|처분예정일자"}),
    "H12": keys({"offering_method":"증자방식", "payment_date":"납입일", "record_date":"신주배정기준일", "purpose_facilities_krw":"시설자금(원)", "purpose_opex_krw":"운영자금(원)", "purpose_debt_krw":"채무상환자금(원)", "purpose_securities_krw":"타법인 증권 취득자금(원)", "purpose_other_krw":"기타자금(원)"}),
    "H18": keys({"record_date":"감자기준일|신주배정기준일", "offering_method":"감자방법", "purpose":"감자사유"}),
    "H22": keys({"change_reason":"변경사유", "change_date":"변경일자"}),
    "H30": keys({"rumor_claim":"풍문 또는 보도의 내용", "rumor_source":"풍문 또는 보도의 매체", "rumor_date":"풍문 또는 보도의 발생일자", "company_response":"풍문 또는 보도의 내용에 대한 해명내용|풍문 또는 보도에 대한 해명내용", "reply_deadline":"재공시예정일|공시시한|답변시한", "inquiry_topic":"조회공시요구내용|조회공시 요구내용"}),
}
EQUITY = keys({"issue_shares":"신주의 종류와 수", "shares_before_issue":"증자전 발행주식총수|증자전 발행주식총수 (주)", "issue_price_confirmed":"확정발행가", "issue_price_estimated":"예정발행가", "issue_price_unspecified":"신주 발행가액", "reduction_pct":"감자비율", "reduction_shares":"감자주식의 종류와 수"})
TRADE_FIELDS = ["start_date", "end_date", "trade_method", "security_type", "shares", "planned_price", "trade_amount"]


def period_code(text):
    m = re.search(r"(\d{4}|\d{2})\s*[년.]?\s*([1-4])\s*(?:분기|[Qq])", text)
    if m:
        year = m[1] if len(m[1]) == 4 else "20" + m[1]
        return year + "Q" + m[2]
    return ""


def preliminary_columns(rows):
    for cells, _, _ in rows[:8]:
        columns = {}
        for col, label in cells:
            k = key(label)
            if k == "당기실적":
                columns["current"] = col
            elif k == "전기실적":
                columns["prior_quarter"] = col
            elif k.startswith("전기대비"):
                columns["qoq"] = col
            elif k == "전년동기실적":
                columns["prior_year"] = col
            elif k.startswith("전년동기대비"):
                columns["yoy"] = col
        if len(columns) == 5:
            return columns
    return {}


OPERATING_UNITS = (
    (r"백만(?:불|달러)|백만\s*USD", "USD", 1000000),
    (r"천(?:불|달러)|천\s*USD", "USD", 1000),
    (r"\bUSD\b|달러", "USD", 1),
    (r"천\s*Gcal", "Gcal", 1000),
    (r"\bGcal\b", "Gcal", 1),
    (r"\bGWh\b", "MWh", 1000),
    (r"\bMWh\b", "MWh", 1),
    (r"백만\s*톤", "tonne", 1000000),
    (r"천\s*톤", "tonne", 1000),
    (r"(?<=[(:,\s])톤(?=[),\s])", "tonne", 1),
    (r"천\s*대(?=[),\s])", "vehicles", 1000),
    (r"(?<=[(:,\s])대(?=[),\s])", "vehicles", 1),
    (r"(?<=[(:,\s])명(?=[),\s])", "people", 1),
)


def operating_unit(text):
    for pattern, unit, factor in OPERATING_UNITS:
        if re.search(pattern, text, re.I):
            return unit, factor
    for name, factor in sorted(MONEY.items(), key=lambda item: -len(item[0])):
        if re.search(r"(?<=[(:,\s])" + name + r"(?=[),\s])", text):
            return "KRW", factor
    return None


def month_code(text):
    m = re.search(r"(?<!\d)(20\d{2}|\d{2})\s*[.년]\s*(1[0-2]|0?[1-9])\s*월(?!\s*[~～])", text)
    if m:
        y = m[1] if len(m[1]) == 4 else "20" + m[1]
        return f"{y}-{int(m[2]):02}"
    return period_code(text)


def operational_header(cells):
    roles = {}
    for col, label in cells:
        k = key(label)
        if k.startswith(("당기실적", "당월실적", "당기누적", "당기누계", "당월누적")):
            roles["current"] = (col, label)
        elif k.startswith(("전기실적", "전월실적")):
            roles["prior_period"] = (col, label)
        elif k.startswith(("전기대비", "전월대비")) and "증감액" not in k:
            roles["qoq_or_mom"] = (col, label)
        elif k.startswith(("전년동기", "전년동월")) and "대비" in k and "증감액" not in k:
            roles["yoy"] = (col, label)
        elif k.startswith(("전년동기실적", "전년동월실적", "전년동기누적", "전년동기누계")) and "대비" not in k:
            roles["prior_year"] = (col, label)
    if "current" in roles and len(roles) >= 2:
        return roles
    return {}


def operating_metric(name, unit):
    k = key(name)
    if re.match(r"^(?:수주|누계수주)", k) and unit in {"USD", "KRW"}:
        return "orders"
    if unit == "vehicles" and any(v in k for v in ("내수", "국내", "해외", "판매", "합계", "계(")):
        return "vehicle_sales"
    if unit in {"Gcal", "MWh", "tonne"} and any(v in k for v in ("판매", "물량", "발전", "도시가스", "발전용", "기타", "합계", "계")):
        return "sales_volume"
    if unit == "KRW" and ("매출액" in k or "매출" in k) and k not in {"매출액","매출"}:
        return "segment_sales"
    if unit == "KRW" and "영업이익" in k and k != "영업이익":
        return "segment_operating_profit"
    if unit == "people" and any(v in k for v in ("입장", "방문", "이용객")):
        return "visitors"
    return ""


def parse_zip(path, filing, config):
    code = filing["group_code"]
    receipt = filing["rcept_no"]
    root, member, digest = load_document(path, receipt)
    found = []
    rejected_tables = 0
    encoding_damage = False
    title = filing["report_name"]
    if re.match(r"^\[[^\]]*정정", title):
        return [], "correction_requires_prior_evidence"
    sub_scope = "자회사 또는 종속회사" if re.search(r"(?:자회사|종속회사)의\s*주요경영사항", title) else ""
    accounting_scope = ("연결" if title.startswith("연결") else "")
    for table_no, t in enumerate((el for el in root.iter() if tag(el) == "table"), 1):
        rows = list(get_rows(t))
        lines = [" ".join(v for _, v in row) for row, _, _ in rows]
        local_text = "\n".join(lines)
        encoding_damage |= (local_text.count("�") > 10 or len(re.findall(r"\?{5,}", local_text)) > 10)
        if any(re.search(r"정정\s*전", line) and re.search(r"정정\s*후", line) for line in lines):
            rejected_tables += 1
            continue
        table_markers = "".join(key(s) for s in lines[:7])
        pnl_columns = preliminary_columns(rows) if code == "H01" else {}
        scale_match = re.search(r"단위\s*[:：]\s*(조원|억원|백만원|천원|원)", local_text)
        scale = MONEY[scale_match[1]] if scale_match else None
        explicit_scope = ""
        for cells, _, _ in rows:
            for i, (_, label) in enumerate(cells[:-1]):
                val = cells[i+1][1]
                if key(label) == "재무제표의종류" and val in {"연결", "별도"}:
                    explicit_scope = val
        if not explicit_scope:
            scopes = set(re.findall(r"(연결|별도)\s*기준", local_text))
            if len(scopes) == 1:
                explicit_scope = next(iter(scopes))
        rows_mode = ("fiscal_year" if code == "H02" and "당해사업연도" in table_markers
                     and "직전사업연도" in table_markers and "증감" in table_markers else "")
        periods = {}
        forecast_years = {}
        ops_columns = {}
        ops_unit = None
        ops_category = ""
        ops_ytd = False
        for cells, _, _ in rows[:8]:
            period_hints = [period_code(val) for _, val in cells]
            if sum(bool(p) for p in period_hints) == 3 and not periods:
                periods = dict(zip(("current", "prior_quarter", "prior_year"), filter(None, period_hints)))
            if code == "H03" and cells and key(cells[0][1]).startswith("구분"):
                forecast_years = {col: int(val) for col, val in cells if re.fullmatch(r"20\d\d", val)}
        for row_no, (cells, carried, grid) in enumerate(rows, 1):
            if len(cells) < 2:
                continue

            def emit(field, label, cell, kind=None, context=None, report_period="", role="current", custom_unit=None):
                col, raw = cell
                if col in carried:
                    return
                kind = kind or config["fields"].get(field, "date" if field == "event_date" else "text")
                if custom_unit:
                    unit, factor = custom_unit
                    amount = decimal_value(raw)
                    if amount is None:
                        value, unit, status = normalize(raw, "pct")
                        value, unit = "", ""
                        status = "format_unresolved" if status == "observed" else status
                    else:
                        value, status = format((amount * factor).normalize(), "f"), "observed"
                else:
                    value, unit, status = normalize(raw, kind, label, scale)
                found.append(dict(rcept_no=receipt, field_id=field, snapshot_role=role, context=context or {}, value=value, unit=unit,
                                  field_status=status, report_period=report_period, economic_scope=explicit_scope or accounting_scope or sub_scope,
                                  economic_subject="", label=label, raw_value=raw, raw_unit="", document_member=member,
                                  table=str(table_no), row=str(row_no), column=str(col), source_sha256=digest, source="direct_zip_new"))

            canonical = key(cells[0][1]).split("(")[0]
            metric = FIN_FIELDS.get(canonical)
            if code == "H01":
                header = operational_header(cells)
                if header:
                    ops_columns = header
                    ops_unit = operating_unit(" ".join(text for _, text in cells[:1]))
                    ops_category = ""
                    ops_ytd = False
                elif ops_columns:
                    header_col, period_label = ops_columns["current"]
                    names = [name for col, name in cells if col < header_col and name and name != "-"]
                    label = " ".join(names)
                    if key(label).startswith("구분") and operating_unit(label):
                        ops_unit = operating_unit(label)
                        ops_category = ""
                        ops_ytd = "누적" in label or "누계" in label
                        continue
                    if key(label) in {"국가별매출액", "국가별영업이익", "매출액"} and ops_unit and ops_unit[0] == "KRW" and len(names) == 1 and grid.get(header_col, (0, ""))[1] in {"", "-"}:
                        ops_category = label
                        continue
                    if ops_category and (re.match(r"^\d+[.]\s", label) or "관련공시" in label):
                        ops_category = ""
                    if ops_category and label:
                        label = ops_category + " · " + label
                    actual_unit = operating_unit(label) or ops_unit
                    metric_name = operating_metric(label, actual_unit[0]) if actual_unit else ""
                    if metric_name:
                        basis = "operating_ytd" if ops_ytd or "누계" in label or "누적" in period_label or "누계" in period_label else "operating_period"
                        for comparison, (col, column_label) in ops_columns.items():
                            if col not in grid:
                                continue
                            context = {"metric":metric_name, "series":label, "comparison":comparison, "period_basis":basis,
                                       "reported_column":column_label}
                            emit("operating_indicator", label, grid[col], "pct", context, month_code(column_label),
                                 custom_unit=None if comparison in {"qoq_or_mom","yoy"} else actual_unit)
            if metric and pnl_columns and key(cells[1][1]) in {"당해실적", "당기실적", "누계실적"}:
                basis = "ytd" if "누계" in cells[1][1] else "period"
                for comparison, col in pnl_columns.items():
                    if col in grid:
                        emit(metric, cells[0][1], grid[col], "pct" if comparison in {"qoq", "yoy"} else "money",
                             {"comparison":comparison, "period_basis":basis}, periods.get(comparison, periods.get("current", "")))
            if metric and rows_mode == "fiscal_year" and len(cells) == 5:
                for i, comparison in enumerate(("current", "prior_year", "yoy_difference", "yoy"), 1):
                    emit(metric, cells[0][1], cells[i], "pct" if comparison == "yoy" else "money",
                         {"comparison": comparison, "period_basis":"fiscal_year"})
            mapped_forecast = {"매출액":"forecast_sales", "영업이익":"forecast_operating_profit", "신규수주":"forecast_orders"}
            if forecast_years and canonical in mapped_forecast:
                for col, val in cells[1:]:
                    if col in forecast_years:
                        year = forecast_years[col]
                        emit(mapped_forecast[canonical], cells[0][1], (col,val), context={"forecast_year":year}, report_period=str(year))

            for pos, field in first_match(cells, SIMPLE.get(code, {})):
                label = cells[pos][1]
                if field in {"contract_start", "contract_end", "period_start", "period_end"}:
                    parent = " ".join(key(x[1]) for x in cells[:pos])
                    if ("계약기간" if code == "H04" else "투자기간") not in parent:
                        continue
                if field == "issuer_name" and "발행회사" not in " ".join(v for _, v in cells[:pos]):
                    continue
                if field == "counterparty" and code == "H07" and key(cells[pos+1][1]) in {"회사명(성명)", "회사명"}:
                    continue
                emit(field, label, cells[pos+1])
            if "주요내용" in key(local_text) and "결정" in key(local_text):
                for pos, field in first_match(cells, COMMON):
                    emit(field, cells[pos][1], cells[pos+1])
            if code == "H30" and "조회공시" in key(title) and "답변" in key(title):
                aliases = keys({"inquiry_topic":"제목", "company_response":"내용|답변내용",
                                "reply_deadline":"기한|재공시기한"})
                for pos, field in first_match(cells, aliases):
                    if field != "reply_deadline" or date_value(cells[pos+1][1]):
                        emit(field, cells[pos][1], cells[pos+1])
            if code == "H18" and "매매거래정지" in key(title):
                aliases = keys({"event_content":"매매거래정지 사유", "event_date":"매매거래정지 일시"})
                for pos, field in first_match(cells, aliases):
                    emit(field, cells[pos][1], cells[pos+1])

            if code in {"H12", "H18"}:
                for pos, field in first_match(cells, EQUITY):
                    if field not in config["fields"] or len(cells) != pos + 3:
                        continue
                    if not any(x in key(cells[pos+1][1]) for x in ("보통주", "종류주", "기타주", "우선주")):
                        continue
                    cls = "common" if "보통주" in key(cells[pos+1][1]) else "preferred_or_other"
                    label = cells[pos][1] + " " + cells[pos+1][1]
                    emit(field, label, cells[pos+2], context={"share_class":cls})
            if code == "H20" and len(cells) == 7 and ("거래개시일" in table_markers and "거래종료일" in table_markers) and date_value(cells[0][1]):
                for field, cell in zip(TRADE_FIELDS, cells):
                    emit(field, field, cell, context={"plan_line": row_no})
            if code == "H22" and len(cells) >= 3 and key(cells[0][1]) in {"최대주주등", "소유주식수(주)", "소유비율(%)"}:
                before, after = cells[-2:]
                name = {"소유주식수(주)":"holdings", "소유비율(%)":"holding_pct"}.get(key(cells[0][1]))
                if name and "변경전" in table_markers and "변경후" in table_markers:
                    for side, cell in (("before",before), ("after",after)):
                        emit(name, cells[0][1], cell, context={"controller_phase":side})
                elif not name and "변경전" in table_markers and "변경후" in table_markers:
                    for side, cell in (("before",before), ("after",after)):
                        emit("controller_"+side, cells[0][1], cell)
    reason = "no_group_fields_in_tables" if not found else ""
    if encoding_damage and not found:
        reason = "damaged_text_encoding"
    if rejected_tables and not found:
        reason = "correction_table_only"
    return found, reason


def parse_candidates(paths, filing, config):
    if not paths:
        return [], "zip_not_available"
    # A receipt may have multiple distinct raw archives. Preserve a single source or flag competing versions.
    candidates = {}
    reasons = []
    for path in paths:
        try:
            rows, reason = parse_zip(path, filing, config)
        except (OSError, BadZipFile, RuntimeError, ValueError) as exc:
            reasons.append(str(exc) if str(exc) == "readable_table_missing" else "zip_read_error")
            continue
        if rows:
            candidates[rows[0]["source_sha256"]] = rows
        else:
            reasons.append(reason)
    if len(candidates) == 1:
        return next(iter(candidates.values())), ""
    if candidates:
        return [], "multiple_distinct_documents"
    return [], reasons[0] if reasons else "zip_read_error"
