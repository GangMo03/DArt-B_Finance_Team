"""Build evidence-backed, receipt-keyed agent inputs for all 33 parser families."""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from zipfile import BadZipFile

from dart_xml import cell_text, compact, date_value, decimal_value, get_rows, index_zips, key, load_document, parse_zip, tag
from field_rules import FIN_METRICS, LEGACY, PURPOSE_KEYS, SUPPLEMENTAL_KEYS, TABLE, kind

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SCHEMA = json.loads((DATA / "parser_schema.json").read_text(encoding="utf-8"))["labels"]
H_TYPES = json.loads((DATA / "h_types.json").read_text(encoding="utf-8"))

COLUMNS = ["rcept_no","parser_family","field_id","value","unit","snapshot_role","context","report_period",
           "economic_scope","economic_subject","origin","source_field_id","source_label","raw_value","raw_unit",
           "document_member","table","row","column","source_sha256","source_receipt"]
COMMON = {"event_title":"evidence_title","event_content":"evidence_text","event_date":"evidence_date"}
EXTRA = {"reporting_basis","recent_sales_krw","payment_date","purpose","project_type","budget_amount",
         "interest_start_date","interest_end_date","termination_date","payment_form","equity_base","equity_ratio_pct",
         "counterparty","method","shares_cumulative", *PURPOSE_KEYS}
H_ROUTES = {
    "PERFORMANCE":{"preliminary":"H01","earnings_change":"H02"}, "OUTLOOK":{"forecast":"H03"},
    "BUSINESS_PLAN":{"plan":"H03"},"COMMERCIAL_CONTRACT":{"agreement":"H04","terminate":"H04"},
    "STAKE_DEAL":{"acquire":"H07","dispose":"H07"}, "ASSET_PROJECT":{"invest":"H08","acquire":"H08","dispose":"H08"},
    "CAPITAL_CHANGE":{"paid_issue":"H12","mixed":"H12","bonus_issue":"H18","reduction":"H18"},
    "SHARE_TRADE":{"insider_plan":"H20"},"OWNERSHIP":{"controller":"H22"},"DISCLOSURE_RESPONSE":{"clarification":"H30"},
}

UNIT_MAP = {"원":("KRW",1),"천원":("KRW",10**3),"백만원":("KRW",10**6),"억원":("KRW",10**8),
            "조원":("KRW",10**12),"달러":("USD",1),"USD":("USD",1),"KRW":("KRW",1),
            "EUR":("EUR",1),"JPY":("JPY",1),"CNY":("CNY",1)}
UNIT_PAT = "|".join(sorted(UNIT_MAP, key=len, reverse=True))
UNIT_GROUP = rf"({UNIT_PAT})"
UNIT_LABEL = re.compile(rf"\((?:단위[:：]?)?{UNIT_GROUP}(?:/(?:1DR|주))?\)", re.I)
MISSING = {"","-","–","—","해당없음","미정","미기재","비공개","미확정","n/a"}


def read_csv(path):
    opener = gzip.open if Path(path).suffix == ".gz" else open
    with opener(path,"rt",encoding="utf-8-sig",newline="") as f:
        yield from csv.DictReader(f)


def write_csv(path, header, rows):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path,"wt",encoding="utf-8-sig",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=header,extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def safe_json(value):
    if isinstance(value, dict):
        return value
    return json.loads(value) if value else {}


def allowed(family, field):
    return (field in SCHEMA.get(family,{}).get("fields",{}) or field in EXTRA or field in SUPPLEMENTAL_KEYS)


def label_key(s):
    value = key(s)
    value = re.sub(r"^[가-하][.]", "", value)
    return re.sub(r"\((?:\b단위)?(?:원|천원|백만원|억원|조원|주|%|명|사|통화단위|국내|해외)\)$", "", value)


ALIASES = {
    family: {label_key(a):f for f, opts in fields.items() for a in opts.split("|")}
    for family, fields in TABLE.items()
}
ALIASES["PREPAYMENT"].update(지급상대="payee", 거래일자="payment_date", 지급의목적="reason")
ALIASES["ACCIDENT"].update(재해발생장소="worksite", 재해발생내용="incident", 재해발생일자="event_date")
ALIASES["DR"].update(해외예탁기관="depository", **{"1dr당원주전환비율":"conversion_ratio"})
ALIASES["RIGHT_EXERCISE"].update(구분="right_type", 행사주식수누계="shares_cumulative")
ALIASES["MARKET_STATUS"].update(불성실공시유형="action", 불성실공시내용="reason", 지정부과일자="start_date")
ALIASES["MISCONDUCT"].update(사실확인금액="amount", 사실확인내용="event")

IN_TEXT = {
    family: [
        (field, re.compile(r"^\s*(" + r"\s*".join(map(re.escape, alias)) + r")\s*[:：]?\s+(.+)$"))
        for field, names in TABLE[family].items() for alias in names.split("|")
    ]
    for family in ("DONATION","PRODUCT_MILESTONE","GOVERNANCE","IP","COMMERCIAL_CONTRACT")
}


def inline_pairs(family, value):
    if family not in IN_TEXT or not re.search(r"\d[.)]\s*[가-힣]|[:：]", value):
        return
    pieces=re.split(r"(?<!\d)\d{1,2}[.)]\s*(?=[가-힣])|\s+[가나다라마바사아자차카타파하][.)]\s*", value)
    for part in pieces:
        m=re.match(r"\s*([^:：]{1,34})\s*[:：]\s*(.*)",part)
        if m:
            label,val=m.groups()
            ky=label_key(label)
            if family=="DONATION" and ky in {"기부처","출연기관","수혜기관"}:
                yield "recipient",label,val
                continue
            if ky in ALIASES[family]:
                yield ALIASES[family][ky],label,val
                continue
        for field,pattern in IN_TEXT[family]:
            matched=pattern.match(part)
            if matched:
                yield field,*matched.groups()
                break


def legacy_field(row, family, subtype):
    fid = row["field_id"]
    ctx = safe_json(row.get("context"))
    unit = row.get("unit") or ""
    mapped = LEGACY.get(family,{}).get(fid) or COMMON.get(fid)
    if family == "PERFORMANCE" and fid in FIN_METRICS:
        comparison = ctx.get("comparison")
        if unit == "%" and fid == "operating_indicator" and comparison not in {"yoy","qoq_or_mom","change","pct"}:
            mapped = "previous_value" if comparison in {"prior_period","prior_year"} else "period_value"
        elif unit == "%":
            mapped = "change_pct"
        else:
            mapped = "previous_value" if comparison in {"prior_period","prior_year","prior","previous"} else "period_value"
        ctx = {"metric":fid, **ctx}
    elif family == "OUTLOOK" and mapped == "forecast_value":
        ctx = {"metric":fid.removeprefix("forecast_"),**ctx}
    elif family == "OWNERSHIP" and fid in {"holdings","holding_pct"}:
        phase = ctx.get("controller_phase")
        if phase in {"before","after"}:
            mapped = ("shares_" if fid=="holdings" else "holding_") + phase + ("_pct" if fid=="holding_pct" else "")
    elif family == "CAPITAL_CHANGE" and subtype == "cancellation" and fid == "treasury_shares":
        mapped = "shares_changed"
    if family in {"CAPITAL_CHANGE","BOND","DR"} and fid in PURPOSE_KEYS:
        mapped = fid
    if mapped in {"amount","transaction_amount","price"} and row.get("label"):
        label = compact(row["label"])
        if family=="CREDIT_SUPPORT":
            roles=[(name,x) for name,x in [("guaranteed","보증"),("collateral","담보"),("assumed","인수"),("debt","채무")] if x in label]
            if roles:ctx={**ctx,"amount_kind":roles[0][0]}
        if family=="COMMERCIAL_CONTRACT":
            ctx={**ctx,"amount_kind":"termination" if "해지" in label or subtype=="terminate" else
                 ("proposed" if any(s in label for s in ("예상","예정")) or subtype in {"selection","preliminary_agreement"} else "reported")}
        if family=="CAPITAL_CHANGE" and mapped=="price":
            ctx={**ctx,"price_kind":fid.removeprefix("issue_price_")}
    return mapped, ctx


def field_record(rid, family, fid, value, unit, context, origin, **evidence):
    row = dict.fromkeys(COLUMNS,"")
    row.update(rcept_no=rid,parser_family=family,field_id=fid,value=str(value),unit=unit or "",
               context=json.dumps(context,ensure_ascii=False,sort_keys=True,separators=(",",":")),
               snapshot_role="current",origin=origin)
    row.update(evidence)
    return row


def add_legacy(data, row, filings, origin):
    rid = row.get("rcept_no")
    if rid not in filings or row.get("value") in ("",None):
        return
    if row.get("field_status",row.get("value_status","observed")) != "observed":
        return
    family = filings[rid]["parser_family"]
    mapped, context = legacy_field(row, family, filings[rid]["event_subtype"])
    if family=="REVIEW" or not mapped or not allowed(family,mapped):
        return
    raw = {k:row.get(k) or "" for k in ["report_period","economic_scope","economic_subject","raw_value","raw_unit",
                                             "document_member","table","row","column","source_sha256"]}
    raw["snapshot_role"] = row.get("snapshot_role") or "current"
    raw["source_field_id"] = row["field_id"]
    raw["source_label"] = row.get("label") or ""
    data[rid].append(field_record(rid,family,mapped,row["value"],row.get("unit"),context,origin,**raw))


def normalize_text(field, value, label="", header="", trailing="", *, family=""):
    value = compact(value)
    if not value or label_key(value) in MISSING:
        return None
    dtype = kind(field)
    if dtype=="text":
        if label_key(value)==label_key(label) or len(value)>4000:
            return None
        return value,""
    if dtype=="date":
        parsed=date_value(value)
        return (parsed,"date") if parsed else None
    if dtype in {"money","price"}:
        cleaned=re.sub(r"\s+", "", value)
        value_match=re.fullmatch(rf"([+-]?[0-9][0-9.,]*){UNIT_GROUP}",cleaned,re.I)
        source_label=re.sub(r"\s+", "", label)
        table_header=re.sub(r"\s+", "", header)
        label_unit=UNIT_LABEL.search(source_label)
        head_unit=re.search(rf"단위[:：]{UNIT_GROUP}",table_header,re.I)
        rest_unit=re.match(r"(KRW|USD|EUR|JPY|CNY)(?:[/ \t:]|$)",trailing,re.I)
        explicit=[m.group(1).upper() for m in (label_unit,rest_unit) if m]
        if value_match:
            explicit.append(value_match.group(2).upper())
        if len({UNIT_MAP[u] for u in explicit})>1:
            return None
        unit_key=(explicit[0] if explicit else (head_unit.group(1).upper() if head_unit else ""))
        if not unit_key:
            return None
        unit, factor=UNIT_MAP[unit_key]
        if dtype=="price":
            unit+="/DR" if family=="DR" else "/share"
        num=decimal_value(value_match.group(1) if value_match else value)
    else:
        suffix={"shares":r"(?:주|주식)","DR":r"(?:DR|좌)","pct":"%"}[dtype]
        unit={"shares":"shares","DR":"DR","pct":"%"}[dtype]
        factor=1
        num=decimal_value(re.sub(rf"\s*{suffix}$","",value,flags=re.I))
    if num is None or (dtype in {"shares","DR"} and (num!=int(num) or num<0)):
        return None
    normalized=num*factor
    return ("0" if normalized==0 else format(normalized.normalize(),"f")),unit


def choose_documents(paths, receipt):
    found={}
    for path in paths:
        try:
            root, member, digest=load_document(path,receipt)
        except (OSError,ValueError,RuntimeError,BadZipFile):
            continue
        found.setdefault(digest,(root,member,digest,path))
    if len(found)==1:
        return next(iter(found.values())), "read"
    return None, ("ambiguous_zip" if found else ("unreadable_zip" if paths else "zip_not_in_input"))


def legacy_from_zip(paths, filing, data):
    family=filing["parser_family"]
    rid=filing["rcept_no"]
    code=H_ROUTES.get(family,{}).get(filing["event_subtype"])
    if not code or filing["extraction_mode"]!="original":
        return
    for row in parse_zip(paths, {"group_code":code,"rcept_no":rid,"report_name":filing["report_title"]}, H_TYPES[code])[0]:
        row=dict(row,rcept_no=rid)
        add_legacy(data,row,{rid:filing},"direct_zip_specialized")


def parse_raw(filing, document):
    family=filing["parser_family"]; rid=filing["rcept_no"]
    root, member, digest, path=document
    aliases=ALIASES.get(family,{})
    output=[]
    mode=filing["extraction_mode"]

    def emit(field,label,value,table_no,row_no,col,header="",trailing="",role="current",ctx=None):
        norm=normalize_text(field,value,label,header,trailing,family=family)
        if norm:
            output.append(field_record(rid,family,field,*norm,ctx or {},"direct_zip",
                                       snapshot_role=role,source_label=label,raw_value=value,document_member=member,
                                       table=table_no,row=row_no,column=col,source_sha256=digest))

    for table_no,t in enumerate((n for n in root.iter() if tag(n)=="table"),1):
        rows=list(get_rows(t))
        strs=[" ".join(value for _,value in cells) for cells,_,_ in rows[:5]]
        header=" ".join(s for s in strs if "단위" in s)
        correction=None
        for cells,_,_ in rows[:6]:
            pre=[c for c,v in cells if label_key(v)=="정정전"]
            post=[c for c,v in cells if label_key(v)=="정정후"]
            if pre and post:
                correction=(pre[0],post[0])
                break
        if family=="RIGHT_EXERCISE" and mode=="original":
            table_exercise = {
                "청구일":"exercise_date","행사일":"exercise_date","회차":"tranche","종류":"right_type",
                "청구금액":"amount","행사금액":"amount","교환가액":"price","전환가액":"price","행사가액":"price",
                "교환주식수":"shares","전환주식수":"shares","행사주식수":"shares",
            }
            header_cols = {}
            for row_no,(cells,_,grid) in enumerate(rows,1):
                columns={c:table_exercise[label_key(v)] for c,v in cells if label_key(v) in table_exercise}
                if {"exercise_date","shares","amount"} <= set(columns.values()):
                    header_cols.update(columns)
                    continue
                if not header_cols or not date_value(cells[0][1] if cells else ""):
                    continue
                previous=t.getprevious()
                external_unit=cell_text(previous) if previous is not None and tag(previous)=="table" else ""
                for column,field in header_cols.items():
                    if column in grid:
                        label=next((v for v,k in table_exercise.items() if k==field),field)
                        emit(field,label,grid[column][1],table_no,row_no,column,
                             header=header+" "+external_unit,ctx={"exercise_row":row_no})
        for row_no,(cells,carry,grid) in enumerate(rows,1):
            if len(cells)<2:
                continue
            if correction:
                first=correction[0]
                labels=[(c,v) for c,v in cells if c<first and label_key(v) in aliases]
                if labels:
                    c,label=labels[-1]
                    for column,stage in zip(correction,("before","after")):
                        old=grid.get(column)
                        if old and old[0] not in carry:
                            emit(aliases[label_key(label)],label,old[1],table_no,row_no,column,header,role=stage)
                continue
            if family == "CREDIT_SUPPORT" and label_key(cells[0][1]) == "채무자" and label_key(cells[1][1]) in {
                "관계", "보증제공처(금융기관등)", "채권자",
            }:
                continue
            # Use the rightmost known row label. Explicit sublabels keep share class and amount role.
            anchors=[(i,c,label) for i,(c,label) in enumerate(cells[:-1]) if label_key(label) in aliases]
            if family=="RIGHT_EXERCISE" and cells[0][1].startswith("2. 행사주식수 누계"):
                col,val=cells[1]
                emit("shares_cumulative",cells[0][1],val,table_no,row_no,col)
            if anchors:
                i,_,label=anchors[-1]
                field=aliases[label_key(label)]
                col,val=cells[i+1]
                qualifiers={}
                if label_key(val) in {"보통주식","종류주식","우선주식"} and i+2<len(cells):
                    qualifiers["share_class"]=val
                    col,val=cells[i+2]
                if family == "COMMERCIAL_CONTRACT" and field == "terms" and i + 2 < len(cells):
                    if label_key(val) in {"계약금선급금유무", "대금지급조건등", "대금지급조건"}:
                        label = val
                        col, val = cells[i+2]
                trailing=cells[-1][1] if col!=cells[-1][0] else ""
                if family=="COMMERCIAL_CONTRACT" and field=="amount":
                    qualifiers["amount_kind"]=("termination" if "해지" in label or filing["event_subtype"]=="terminate" else
                        ("proposed" if any(s in label for s in ("예정","예상")) or filing["event_subtype"] in {"selection","preliminary_agreement"} else "reported"))
                if family=="CREDIT_SUPPORT" and field=="amount":
                    qualifiers["amount_kind"]=next((role for token,role in (("보증","guaranteed"),("담보","collateral"),
                        ("인수","assumed"),("채무","debt")) if token in label),"unspecified")
                if family=="DR" and field=="listing_date":
                    qualifiers["listing_target"]="DR" if any("해외상장의경우" in label_key(w) for _,w in cells[:i]) else "unspecified"
                if family=="GROUP_MEMBERSHIP" and label_key(label)=="자산총액비중":
                    qualifiers["ownership_phase"]=next((s for _, v in cells[:i] for s in ("전","후") if label_key(v).endswith(s)),"unspecified")
                emit(field,label,val,table_no,row_no,col,header,trailing,ctx=qualifiers)
            for col,value in cells:
                for field,label,val in inline_pairs(family,value):
                    emit(field,label,val,table_no,row_no,col,header)
    return output


def add_changes(data, filings, path):
    for r in read_csv(path):
        rid=r["rcept_no"]
        if rid not in filings or filings[rid]["extraction_mode"]!="correction_before_after":
            continue
        item=filings[rid]
        family=item["parser_family"]
        if family not in SCHEMA:
            continue
        label=r["field_id"]
        mapped,ctx=legacy_field(r,family,item["event_subtype"])
        mapped=mapped or ALIASES.get(family,{}).get(label_key(label))
        if not mapped or not allowed(family,mapped) or mapped in SUPPLEMENTAL_KEYS:
            continue
        if r.get("before_value")==r.get("after_value"):
            continue
        evidence=safe_json(r.get("evidence"))
        for role in ("before","after"):
            value=r.get(role+"_value") or ""
            status=r.get(role+"_status") or ""
            if not value or status not in {"","observed"}:
                continue
            unit=r.get("unit") or ""
            # Structured comparisons already carry normalized values and explicit units.
            result=(value,unit) if unit and status=="observed" else normalize_text(mapped,value,label,family=family)
            if result:
                data[rid].append(field_record(rid,family,mapped,*result,ctx,"saved_correction_evidence",
                    snapshot_role=role,source_field_id=label,source_label=label,raw_value=value,raw_unit=unit,
                    document_member=evidence.get("document_member",""),table=evidence.get("table",""),row=evidence.get("row",""),
                    column=evidence.get(role+"_column",""),source_receipt=r.get("comparison_rcept_no","") if role=="before" else ""))


def label_inputs(labels, review):
    items = {}
    for row in read_csv(labels):
        rid, family = row["rcept_no"], row["parser_family"]
        if not re.fullmatch(r"[0-9]{14}", rid) or rid in items:
            raise ValueError(f"유효하지 않거나 중복된 접수번호: {rid}")
        if family != "REVIEW" and (family not in SCHEMA or row["event_subtype"] not in SCHEMA[family]["variants"]):
            raise ValueError(f"정의되지 않은 유형 또는 세부 유형: {rid}")
        items[rid] = row
    if not items:
        raise ValueError("라벨 파일이 비어 있습니다.")
    if review:
        seen=set()
        for r in read_csv(review):
            rid=r["rcept_no"]; group=r["parser_family"]; subtype=r["event_subtype"]
            if rid in seen:
                raise ValueError(f"중복 검토 응답: {rid}")
            seen.add(rid)
            if r["decision_status"]!="accepted":
                continue
            if rid not in items or items[rid]["label_status"]=="assigned" or group not in SCHEMA or subtype not in SCHEMA[group]["variants"]:
                raise ValueError(f"검증되지 않은 라벨 변경: {rid}")
            items[rid].update(parser_family=group, parser_family_name=SCHEMA[group]["name"],event_subtype=subtype,
                event_direction=r["event_direction"],label_status="assigned",
                evidence_source=(r.get("review_model") or "LLM") + " 원문 인용",
                evidence_text=r["evidence_quote"])
    return items


def dedupe(rows):
    best={}
    for r in rows:
        k=tuple(str(r[x] or "") for x in ("field_id","value","unit","snapshot_role","context","report_period","economic_scope","economic_subject"))
        best.setdefault(k,r)
    return list(best.values())


def from_saved_excerpts(filing, rows):
    family=filing["parser_family"]
    existing={r["field_id"] for r in rows if r["snapshot_role"]=="current"}
    if family not in IN_TEXT or filing["extraction_mode"]!="original":
        return
    for r in rows:
        if r["field_id"]!="evidence_text" or r["snapshot_role"]!="current":
            continue
        for field,label,value in inline_pairs(family,r["value"]):
            if field in existing or field=="amount" and family=="COMMERCIAL_CONTRACT":
                continue
            normalized=normalize_text(field,value,label,family=family)
            if normalized:
                x=dict(r,field_id=field,value=normalized[0],unit=normalized[1],
                       origin="saved_body_excerpt",source_label=label,raw_value=value,raw_unit="")
                yield x


def team_examples(agents):
    for family in SCHEMA:
        candidates=[r for r in agents if r["parser_family"]==family and r["parse_status"]=="parsed"]
        candidates.sort(key=lambda r:(r["raw_status"]!="read", -int(r["rcept_no"])))
        for row in candidates[:2]:
            values=[x for x in row["fields"] if x["field_id"] not in SUPPLEMENTAL_KEYS][:5]
            yield dict(parser_family=family,parser_family_name=row["parser_family_name"],rcept_no=row["rcept_no"],
                       company=row["company"],report_title=row["report_title"],event_subtype=row["event_subtype"],
                       sample_fields=" | ".join(f"{x['field_id']} [{x['snapshot_role']}] = {x['value'][:90]} {x['unit'] or ''}".rstrip()
                                                for x in values),dart_url=row["dart_url"])


def run(labels, out, *, zip_roots=(), observations=None, prior_agent=None, changes=None, seed=None, review=None, progress=True):
    out=Path(out)
    filings=label_inputs(labels,review)
    data=defaultdict(list)
    if seed:
        if Path(seed).resolve()==(out/"fields.csv.gz").resolve():
            raise ValueError("기존 배포본과 별도의 출력 폴더를 사용하세요.")
        for r in read_csv(seed):
            rid=r["rcept_no"]
            if rid in filings and r["parser_family"]==filings[rid]["parser_family"]:
                data[rid].append(r)
    if prior_agent:
        with gzip.open(prior_agent,"rt",encoding="utf-8") as stream:
            for line in stream:
                r=json.loads(line); rid=r["rcept_no"]
                for a in r["fields"]:
                    row=dict(a,rcept_no=rid,**{k:v for k,v in a["evidence"].items() if k in COLUMNS})
                    add_legacy(data,row,filings,"verified_prior_11")
    if observations:
        for row in read_csv(observations):
            add_legacy(data,row,filings,"saved_body_evidence")
    if changes:
        add_changes(data,filings,changes)
    idx=index_zips([Path(p) for p in zip_roots],set(filings))
    raw_status={}
    for i,(rid,paths) in enumerate(idx.items(),1):
        filing=filings[rid]
        if filing["parser_family"]=="REVIEW":
            continue
        doc,status=choose_documents(paths,rid)
        raw_status[rid]=status
        if doc:
            earlier={x["field_id"] for x in data[rid] if x["snapshot_role"]=="current"}
            if not any(x not in SUPPLEMENTAL_KEYS for x in earlier):
                try:
                    legacy_from_zip(doc[-1],filing,data)
                except (OSError,ValueError,RuntimeError,BadZipFile):
                    pass
            existing={x["field_id"] for x in data[rid] if x["snapshot_role"]=="current"}
            candidates=parse_raw(filing,doc)
            data[rid].extend(r for r in candidates if r["snapshot_role"]!="current" or r["field_id"] not in existing)
        if progress and i%1000==0:
            print(f"원문 ZIP {i:,}/{len(idx):,}")
    out.mkdir(parents=True,exist_ok=True)
    metadata=[]; rows=[]; agents=[]; totals=defaultdict(Counter)
    for rid,f in sorted(filings.items()):
        original=data.get(rid,[])
        evidence=dedupe(original+list(from_saved_excerpts(f,original)))
        rows.extend(evidence)
        group=f["parser_family"]
        typed=[x for x in evidence if x["field_id"] not in SUPPLEMENTAL_KEYS]
        before_after={s for x in typed if (s:=x["snapshot_role"]) in {"before","after"}}
        status=("review_label" if group=="REVIEW" else "parsed" if typed else "context_only" if evidence else "needs_source_or_parser")
        raw=("not_parsed_review_label" if group=="REVIEW" and rid in idx else raw_status.get(rid,"zip_not_in_input"))
        details={k:f[k] for k in ("rcept_no","rcept_date","corp_code","stock_code","company","report_title","parser_family",
                    "parser_family_name","event_subtype","event_direction","correction_flag","extraction_mode","dart_url",
                    "original_receipt","previous_receipt","correction_link_status","label_status","evidence_source")}
        details.update(parse_status=status,raw_status=raw,parsed_fields=len(typed),context_fields=len(evidence)-len(typed),
                       before_after_present=("|".join(sorted(before_after))))
        metadata.append(details)
        totals[group][status]+=1
        agents.append(dict(details,fields=[
            dict(field_id=x["field_id"],value=x["value"],unit=x["unit"] or None,
                 snapshot_role=x["snapshot_role"],context=safe_json(x["context"]),report_period=x["report_period"] or None,
                 economic_scope=x["economic_scope"] or None,economic_subject=x["economic_subject"] or None,
                 evidence={k:v for k,v in x.items() if k not in {"rcept_no","parser_family","field_id","value","unit",
                     "snapshot_role","context","report_period","economic_scope","economic_subject"} and v not in ("",None)})
            for x in evidence]))
    write_csv(out/"filings.csv",list(metadata[0]),metadata)
    write_csv(out/"fields.csv.gz",COLUMNS,rows)
    write_csv(out/"needs_source_or_review.csv",list(metadata[0]),(r for r in metadata if r["parse_status"]!="parsed"))
    with gzip.open(out/"agent_input.jsonl.gz","wt",encoding="utf-8") as stream:
        for r in agents:
            stream.write(json.dumps(r,ensure_ascii=False,separators=(",",":"))+"\n")
    report_rows=[]
    for code in [*SCHEMA,"REVIEW"]:
        a=totals[code]
        report_rows.append(dict(parser_family=code,name=SCHEMA.get(code,{}).get("name","검토 대기"),
            filings=sum(a.values()),parsed=a["parsed"],context_only=a["context_only"],
            needs_source_or_parser=a["needs_source_or_parser"],review_label=a["review_label"]))
    write_csv(out/"type_coverage.csv",list(report_rows[0]),report_rows)
    write_csv(out/"agent_examples.csv",("parser_family","parser_family_name","rcept_no","company","report_title",
              "event_subtype","sample_fields","dart_url"),team_examples(agents))
    field_report=Counter((x["parser_family"],x["field_id"],x["rcept_no"]) for x in rows)
    coverage=Counter((k[0],k[1]) for k in field_report)
    write_csv(out/"field_coverage.csv",("parser_family","field_id","filings"),
              (dict(parser_family=g,field_id=f,filings=n) for (g,f),n in sorted(coverage.items())))
    stats={"filings":len(metadata),"types":len(SCHEMA),"types_with_typed_values":sum(r["parsed"]>0 for r in report_rows),
           "normalized_observations":len(rows),"raw_zips_matched":len(idx),
           "parse_status":dict(Counter(r["parse_status"] for r in metadata)),
           "raw_status":dict(Counter(r["raw_status"] for r in metadata)),
           "correction_filings_with_both_roles":sum(r["before_after_present"]=="after|before" for r in metadata),
           "observation_origins":dict(Counter(x["origin"] for x in rows))}
    (out/"summary.json").write_text(json.dumps(stats,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return stats


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--labels",type=Path,default=DATA/"filing_parser_labels.csv")
    p.add_argument("--out",type=Path,default=ROOT/"results_local")
    p.add_argument("--zip-root",action="append",type=Path,default=[])
    for opt in ("observations","prior-agent","changes","seed","review"):
        p.add_argument("--"+opt,type=Path)
    a=p.parse_args()
    print(json.dumps(run(a.labels,a.out,zip_roots=a.zip_root,observations=a.observations,
        prior_agent=a.prior_agent,changes=a.changes,seed=a.seed,review=a.review),ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
