"""공시그널의 최종 자료 질의. 공시별 CAR와 전체 공시 목록은 최종자료들 폴더만 읽는다."""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

import agent200 as language
import aliases
import interpret
import plain_answer
from answer import Answer
from consumer_terms import definitions, examples
from final_data import AS_OF, WINDOWS, Dataset, FinalDataError, load
from fetch_final_data import COMMAND, FOLDER_URL

# 엑셀 ③·④의 그룹 코드. 제목 필터는 질문과 공시명 모두에서 확인 가능한 세부 조건에만 쓴다.
GROUPS = {
    "R01": r"잠정\s*실적|실적\s*(?:발표|공시)|영업\s*실적|실적이",
    "R02": r"손익\s*구조|매출액\s*또는\s*손익",
    "R03": r"실적\s*전망|가이던스", "R04": r"사업\s*계획|경영\s*계획",
    "R05": r"공급\s*계약|공급·서비스|단일\s*판매", "R06": r"수주|우선\s*협상",
    "R07": r"기술\s*계약|기술료|기술\s*이전", "R08": r"타법인|지분\s*(?:거래|취득|처분)",
    "R09": r"시설\s*투자|유형\s*자산", "R10": r"합병|회사\s*분할|영업\s*양수",
    "R11": r"채무\s*보증|담보", "R12": r"차입|금전\s*대여", "R13": r"선급금",
    "R14": r"유상\s*증자", "R15": r"채무\s*증권|사채\s*발행|전환\s*사채|교환\s*사채|\b(?:cb|eb)\b",
    "R18": r"(?<!주식)배당(?:\s*결정|금|을|이|은|이후|하면|\s|$)", "R19": r"배당\s*기준일",
    "R20": r"자사주|자기\s*주식", "R21": r"소각|분할|병합",
    "R22": r"무상\s*증자|감자", "R23": r"계열\s*편입|계열사\s*변동", "R24": r"최대\s*주주|경영권",
    "R25": r"임원.*거래\s*계획", "R26": r"스톡\s*옵션|주식\s*매수\s*선택권",
    "R27": r"공개\s*매수", "R28": r"이사회|주주총회|정관",
    "R29": r"소송|가처분|판결", "R30": r"거래\s*정지|거래소\s*조치|불성실\s*공시",
    "R31": r"횡령|배임|벌금", "R32": r"회생|파산|해산",
    "R33": r"생산\s*중단|영업\s*정지|거래처\s*중단", "R34": r"재해|산업\s*안전",
    "R35": r"파생상품\s*손실", "R36": r"풍문|조회\s*공시|보도\s*해명",
    "R37": r"임상|연구\s*개발", "R38": r"인허가|인증", "R39": r"특허|지식\s*재산",
    "R40": r"상장\s*폐지|해외\s*상장", "R41": r"출연|기부",
}
RECEIPT = re.compile(r"(?<!\d)\d{14}(?!\d)")
TITLE_FIELDS = re.compile(r"내용|본문|원문|항목|요약|얼마|상대방|금액|목적|사유|언제.*(?:끝|종료)|영업이익|주요\s*사업|계약\s*(?:시작|종료|개시|일자|기간)|배당금")
UNAVAILABLE_SPLIT = re.compile(
    r"대형|소형|대규모|소규모|규모.{0,10}(?:다르|따라|비교|별)|(?:큰|작은)\s*(?:공급\s*)?계약|매출\s*대비|주주\s*배정|제\s*3자|"
    r"실적.{0,12}(?:증가|감소|개선|악화|흑자|적자)|(?:승소|패소|피소)|(?:부채|빚).{0,5}(?:많|높)"
)
MIN_CASES = 30
METHOD_NOTE = ("시장모형 CAR는 공시 전 거래로 추정한 주가 움직임과 실제 움직임의 차이를 더한 값이에요. "
               "같은 종목의 사건일이 겹칠 수 있어 공시 자체의 효과를 뜻하지는 않아요.")
DART_URL = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={}"


def readiness() -> str | None:
    try:
        load()
    except FinalDataError as exc:
        return str(exc)
    return None


def _company_names(data: Dataset, query: str) -> list[str]:
    names = {name.casefold(): stock for stock, name in data.companies.itertuples(index=False, name=None)
             if isinstance(name, str) and name.strip()}
    for alias, official in {**aliases.ALIASES, "삼전": "삼성전자", "현차": "현대차"}.items():
        left, right = alias.casefold(), official.casefold()
        if right in names:
            names.setdefault(left, names[right])
        if left in names:
            names.setdefault(right, names[left])
    pattern = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    matched = (m[0] for m in re.finditer(rf"(?<![a-z0-9])(?:{pattern})(?![a-z0-9])", query.casefold()))
    return list(dict.fromkeys(names[name] for name in matched))


def _group(query: str) -> str | None:
    matches = [(m.start(), -len(m[0]), key) for key, pattern in GROUPS.items()
               if (m := re.search(pattern, query, re.I))]
    return min(matches)[2] if matches else None


def _subtype(query: str, group: str | None) -> tuple[str, str] | None:
    if group == "R20":
        if re.search(r"신탁", query):
            return "신탁", r"신탁"
        if re.search(r"처분|매각", query):
            return "자기주식 처분", r"자기주식처분결정"
        if re.search(r"취득|매입|사들", query):
            return "자기주식 직접 취득", r"자기주식취득결정"
    return None


def _evidence(rows: pd.DataFrame) -> list[dict]:
    return [{"rcept_no": row.receipt, "rcept_dt": row.date.date().isoformat(), "report_nm": row.title}
            for row in rows.itertuples()]


def _display_rows(rows: pd.DataFrame) -> list[dict]:
    return [{"접수일": row.date.date().isoformat(), "기업명": row.name, "공시": row.title,
             "원문": DART_URL.format(row.receipt)} for row in rows.itertuples()]


def _metrics(values: pd.Series) -> dict:
    if values.empty:
        return {"n": 0}
    return {"n": len(values), "median": float(values.median()), "magnitude": float(values.abs().median()),
            "positive": float(values.gt(0).mean()), "lo": float(values.quantile(.10)), "hi": float(values.quantile(.90))}


def _frequency(rows: pd.DataFrame, title: str, *, selected: bool) -> Answer:
    by_year = rows.groupby(rows["date"].dt.year).size()
    source = "최종 엑셀 선별 공시" if selected else "FULL_FINAL 전체 공시 목록"
    msg = f"{title}에서 {len(rows):,}건을 확인했어요."
    return Answer("사실조회", msg, summary=msg, note=f"{source}에서 접수번호 단위로 셌어요.",
                  stats={"table_title": "접수 연도별 건수", "table": [
                      {"접수 연도": int(y), "공시 수": int(n)} for y, n in by_year.items()]})


def _distribution(rows: pd.DataFrame, title: str, window: str) -> Answer:
    if rows.empty:
        return Answer("확인불가", f"{title}에 해당하는 선별 공시를 찾지 못했어요.")
    same, nxt = f"same_{window}", f"next_{window}"
    values = rows[same].dropna()
    paired = rows.dropna(subset=[same, nxt])
    stat = _metrics(values)
    n = stat["n"]
    msg = (f"{title}의 선별 공시 {len(rows):,}건 중 {n:,}건의 CAR를 확인했어요.")
    if n >= MIN_CASES:
        msg += f" 가운데 값은 {stat['median'] * 100:+.2f}%p, 플러스는 {stat['positive']:.1%}였어요."
    elif n:
        msg += f" 유효 사례가 {MIN_CASES}건 미만이라 개별 공시를 참고해 주세요."
    sample = rows.sort_values(["date", "receipt"], ascending=False).head(5)
    result = {"kind": "distribution", "window": window, "label": title, "stat": stat,
              "total": len(rows), "cars": values.tolist(), "paired": [_metrics(paired[col]) for col in (same, nxt)],
              "dates": (rows["date"].min().date().isoformat(), rows["date"].max().date().isoformat()),
              "rows": _display_rows(sample)}
    return Answer("이벤트반응", msg, _evidence(sample), summary=msg, note=METHOD_NOTE,
                  stats={"final_result": result})


def _filing_reactions(selected: pd.DataFrame, catalog: pd.DataFrame, full: pd.DataFrame, title: str,
                      window: str, *, order: str, limit: int, exact: bool) -> Answer:
    if catalog.empty:
        return Answer("확인불가", "조건에 맞는 공시를 최종 목록에서 찾지 못했어요.")
    rows = (catalog if exact and order == "최근순" else selected).sort_values(["date", "receipt"], ascending=False)
    same = f"same_{window}"
    if order != "최근순":
        rows = rows.dropna(subset=[same])
        if order == "반응큰순":
            rows = rows.assign(market_size=rows[same].abs()).sort_values("market_size", ascending=False, kind="stable")
        elif order == "상승큰순":
            rows = rows[rows[same].gt(0)].sort_values(same, ascending=False, kind="stable")
        else:
            rows = rows[rows[same].lt(0)].sort_values(same, kind="stable")
        if rows.empty:
            return Answer("확인불가", "해당 조건에서 계산된 CAR를 찾지 못했어요.")
    if rows.empty:
        return Answer("확인불가", "해당 조건의 선별 공시가 없어요.", _evidence(catalog.head(3)))
    rows = rows.head(limit)
    details = selected.set_index("receipt")
    display = _display_rows(rows)
    for row, out in zip(rows.itertuples(), display):
        source = details.loc[row.receipt] if row.receipt in details.index else {}
        out["당일 기준 CAR (%p)"] = round(float(source[same]) * 100, 2) if pd.notna(source.get(same)) else None
        out["다음 거래일 기준 CAR (%p)"] = (round(float(source[f"next_{window}"]) * 100, 2)
                                      if pd.notna(source.get(f"next_{window}")) else None)
        out["상태"] = source.get("same_status", "선별 표본 밖")
        if out["상태"] == "계산 완료" and out["당일 기준 CAR (%p)"] is None:
            out["상태"] = "해당 거래일 구간의 값 없음"
        out["사건 기준 거래일"] = (source["same_day"].date().isoformat()
                             if pd.notna(source.get("same_day")) else "")
    recent = rows.iloc[0]
    others = int((full["stock"].eq(recent["stock"]) & full["date"].eq(recent["date"])
                  & full["receipt"].ne(recent["receipt"])).sum())
    msg = f"{title}의 공시 {len(rows)}건을 찾았어요." if exact else f"{title}의 선별 공시 {len(rows)}건을 보여드려요."
    if len(rows) == 1:
        value = display[0]["당일 기준 CAR (%p)"]
        msg = (f"{recent['name']} 공시의 당일 기준 CAR는 {value:+.2f}%p였어요." if value is not None
               else f"{recent['name']} 공시를 찾았어요. 해당 구간의 CAR는 {display[0]['상태']} 상태예요.")
    focus = details.loc[recent["receipt"]] if recent["receipt"] in details.index else {}
    focus_windows = []
    for w in WINDOWS:
        same_value, next_value = focus.get(f"same_{w}"), focus.get(f"next_{w}")
        if pd.notna(same_value) or pd.notna(next_value):
            focus_windows.append({"window": w, "same": float(same_value) if pd.notna(same_value) else None,
                                  "next": float(next_value) if pd.notna(next_value) else None})
    result = {"kind": "filings", "window": window, "label": title, "rows": display, "focus": focus_windows,
              "focus_source": _evidence(rows.head(1))[0]}
    extra = (f"첫 공시의 접수일에 이 종목의 다른 공시도 {others}건 있었어요. " if others else "")
    return Answer("기업공시반응", msg, _evidence(rows), summary=msg, note=extra + METHOD_NOTE,
                  stats={"corp_name": recent["name"], "final_result": result})


def answer(question: str, *, use_llm: bool | None = None, root: Path | None = None) -> Answer:
    q = question.strip()
    lookup = definitions(q)
    if lookup:
        if re.search(r"\bcar\b|시장\s*대비\s*반응", q, re.I):
            lookup = [(term, METHOD_NOTE if term == "시장 대비 반응" else text) for term, text in lookup]
        msg = "\n".join(text for _, text in lookup)
        return Answer("용어설명", msg, summary=msg, stats={"term": " · ".join(term for term, _ in lookup),
                      "glossary_examples": [(t, example) for t, _ in lookup
                                            if t != "시장 대비 반응" and (example := examples(t))]})
    review = language.RECENT_REVIEW.search(q)
    if language.FUTURE_Q.search(q) or language.ADVICE.search(q) or (not review and language.JUDGMENT.search(q)):
        return Answer("거절", "투자 판단과 미래 주가는 답변하지 않아요.",
                      note="공시 뒤 시장과 비교한 과거 주가 움직임을 물어볼 수 있어요.")
    if language.UNSUPPORTED_Q.search(q) or re.search(r"오늘\s*종가|현재\s*(?:주가|시세)|실시간", q):
        return Answer("확인불가", "실시간 시세나 공시 알림은 이 화면에서 조회할 수 없어요.")
    try:
        data = load(root) if root is not None else load()
        period = language.question_period(q)
    except FinalDataError as exc:
        return Answer("확인불가", str(exc), stats={"setup_required": True}, note=f"터미널에서 `{COMMAND}`를 실행해 주세요.")
    except (ValueError, OverflowError):
        return Answer("되묻기", "조회할 날짜나 기간을 다시 확인해 주세요.")
    firms = _company_names(data, q)
    if len(firms) > 1:
        return Answer("되묻기", "한 번에 기업 한 곳을 지정해 주세요.")
    stock = firms[0] if firms else None
    if stock is None and language.OUT_OF_SCOPE.search(q):
        return Answer("거절", "최종 자료에 포함된 코스피 기업의 공시만 조회해요.")
    group = _group(q)
    receipts = list(dict.fromkeys(RECEIPT.findall(q)))
    if len(receipts) > 1:
        return Answer("되묻기", "한 번에 공시 접수번호 한 건을 지정해 주세요.")
    if period and period.start > AS_OF:
        return Answer("확인불가", f"최종 자료의 공시 접수일은 {AS_OF}까지예요.")

    on = use_llm if use_llm is not None else plain_answer.enabled()
    plan = None
    if on and not receipts and not review:
        def resolve(name):
            hits = _company_names(data, name) if isinstance(name, str) else []
            return hits[0] if len(hits) == 1 else None
        plan = interpret.interpret(q, resolve_company=resolve)
        if plan and (plan.get("corp") != stock or plan["intent"] in {"예측요구", "지원안함"}):
            plan = None
    intent = plan["intent"] if plan else None
    if group is None and plan and plan["type"]:
        group = _group(plan["type"])
    leading_entity = re.match(r"^([가-힣A-Za-z0-9&]+?)(?:의|에서)\s", q)
    if not (stock or receipts) and (plan and plan.get("company_raw") or leading_entity and
                                  not _group(leading_entity[1]) and leading_entity[1] not in {"전체", "기업", "공시"}):
        return Answer("되묻기", "최종 목록에서 기업을 특정하지 못했어요. 정식 기업명을 알려 주세요.")
    catalog, selected = data.catalog, data.car
    if stock:
        catalog = catalog[catalog["stock"].eq(stock)]
        selected = selected[selected["stock"].eq(stock)]
    if period:
        catalog = catalog[period.contains(catalog["date"])]
        selected = selected[period.contains(selected["date"])]
    if receipts:
        catalog = catalog[catalog["receipt"].eq(receipts[0])]
        selected = selected[selected["receipt"].eq(receipts[0])]
    label = data.companies.loc[data.companies["stock"].eq(stock), "name"].iloc[0] if stock else None
    subtype = _subtype(q, group)
    if group and not receipts:
        full_group = data.car[data.car["group"].eq(group)]
        selected = selected[selected["group"].eq(group)]
        group_label = subtype[0] if subtype else full_group["label"].iloc[0] if not full_group.empty else group
        label = " · ".join(filter(None, (label, group_label)))
        if subtype:
            selected = selected[selected["title"].str.contains(subtype[1], regex=True, na=False)]
        catalog = catalog[catalog["receipt"].isin(selected["receipt"])]
    # 주체가 요청되면 선별 자료의 명시적 분류로만 고른다.
    if re.search(r"(?:자회사|종속회사)\s*공시|본인\s*공시", q):
        filer = "본인" if "본인" in q else "자회사·종속회사"
        selected = selected[selected["filer"].eq(filer)]
        catalog = catalog[catalog["receipt"].isin(selected["receipt"])]
    title = label or "최종 공시 목록"
    if receipts and not catalog.empty:
        title = catalog.iloc[0]["title"]
    if period:
        title = f"{title} · {period.label}"
    window = next((w for w in WINDOWS if w in re.sub(r"\s+", "", q)), WINDOWS[0])
    if re.search(r"\[[^\]]+,\s*[+-]?\d+\]", q) and not any(w in re.sub(r"\s+", "", q) for w in WINDOWS):
        return Answer("확인불가", f"최종 자료에서 제공하는 구간 중 선택해 주세요. {' · '.join(WINDOWS)}")

    is_price = bool(language.PRICE_REACTION.search(q) or re.search(r"반응|움직|영향|올랐|내렸|지속", q))
    is_count = language.COUNT_Q.search(q) and not re.search(r"최근\s*[1-9]\d?\s*(?:개|건)", q)
    if "공시" in q and (is_count or intent == "데이터현황") and not is_price:
        return _frequency(catalog, title, selected=bool(group))
    limit_match = re.search(r"(?<!\d)([1-9]\d?)\s*(?:건|개)(?!월)", q)
    limit = min(20, int(limit_match[1])) if limit_match else (plan.get("n") if plan else None) or 5
    if language.RATIO_Q.search(q) or intent == "재무위험":
        return Answer("확인불가", "최종 자료에는 기업별 재무제표나 재무비율 표가 없어요.",
                      stats={"corp_name": label})
    if is_price and (UNAVAILABLE_SPLIT.search(q) or language.FIN_COND.search(q)):
        return Answer("확인불가", "요청한 조건별 CAR를 집계할 근거가 최종 자료에 없어요.",
                      note="공시 그룹 전체의 반응이나 특정 접수번호의 반응은 볼 수 있어요.")
    if (not is_price and not review and (TITLE_FIELDS.search(q) or intent in {"본문조회", "항목조회"})):
        candidates = catalog.sort_values(["date", "receipt"], ascending=False)
        if not receipts and ("사업보고서" in q or "감사보고서" in q):
            form = "사업보고서" if "사업보고서" in q else "감사보고서"
            candidates = candidates[candidates["title"].str.contains(form, regex=False)]
        if re.search(r"원문\s*(?:링크|보여|열어)", q) and (stock or receipts) and not candidates.empty:
            rows = candidates.head(limit if not receipts else 1)
            return Answer("사실조회", f"DART 원문으로 이동할 수 있는 공시 {len(rows)}건을 찾았어요.", _evidence(rows),
                          stats={"corp_name": label, "final_result": {"kind": "list", "label": title,
                                                                      "rows": _display_rows(rows)}})
        return Answer("확인불가", "최종 자료의 공시 목록에는 본문이나 표의 값이 없어요.",
                      _evidence(candidates.head(3)) if stock or receipts else [],
                      note="해당 공시의 내용은 아래 DART 원문에서 확인할 수 있어요." if (stock or receipts) and not candidates.empty else "")
    if (stock or receipts) and (is_price or review or intent in {"기업공시반응", "특정공시반응"}):
        ranking = language._rank_order(q) if language.RANK_Q.search(q) and not review else "최근순"
        if plan and plan.get("order") != "최근순" and ranking == "최근순":
            ranking = plan["order"]
        exact = bool(receipts or (period and period.start == period.end))
        if exact or review or ranking != "최근순" or group is None or language.RECENT_REACTION_Q.search(q):
            result = _filing_reactions(selected, catalog, data.catalog, title, window, order=ranking,
                                       limit=1 if receipts else limit, exact=exact)
            if review and result.kind == "기업공시반응":
                result.note = "공시의 긍정·부정 여부와 기록된 주가 반응은 별개예요. " + result.note
            return result
    if group and (is_price or intent == "이벤트반응" or not stock):
        return _distribution(selected, title, window)
    if receipts or (stock and (language.RECENT_Q.search(q) or intent == "최근공시")):
        rows = catalog.sort_values(["date", "receipt"], ascending=False).head(limit)
        if rows.empty:
            return Answer("확인불가", "조건에 맞는 공시를 최종 목록에서 찾지 못했어요.")
        return Answer("사실조회", f"{title}에서 공시 {len(rows)}건을 찾았어요.", _evidence(rows),
                      stats={"corp_name": label, "final_result": {"kind": "list", "label": title,
                                                                  "rows": _display_rows(rows)}})
    return Answer("되묻기", "기업명이나 공시 유형을 조금 더 구체적으로 알려 주세요.",
                  note="예를 들어 ‘삼성전자 최근 공시 반응’이나 ‘공급계약 공시 뒤 주가가 어땠어?’를 물어볼 수 있어요.")
