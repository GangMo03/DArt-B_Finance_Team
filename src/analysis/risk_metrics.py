"""
재무위험 지표 계산 모듈 — DART 재무제표 API(financials_api.csv) → 기업 × 보고서 × 지표 테이블.

이 모듈이 답하는 질문
  - 각 기업의 보고서 시점별 부채비율·이자보상배율·유동비율·현금흐름 지표는?
  - 그 수치는 언제부터 시장이 알 수 있었나? (available_from = 보고서 공시일)
  - 이벤트 시점에 알 수 있었던 가장 최신 재무위험은? (as_of)

사용 예
  import pandas as pd
  from risk_metrics import build_metrics, as_of
  fin = pd.read_csv("meta/financials_api.csv", dtype=str)
  filings = pd.read_csv("meta/filings_selected.csv", dtype=str)
  m = build_metrics(fin, filings)                 # 기업×보고서 지표
  ev_with_risk = as_of(events, m, date_col="event_date")   # 이벤트 시점 기준 최신 지표만 붙음

주의
  - 손익·현금흐름은 '연초부터 누적(YTD)' 값으로 통일한다. 분기 3개월 값과 섞지 않기 위해서다.
  - 이자비용은 재무제표 본문에 따로 없는 경우가 많아 '이자의 지급(현금흐름표)'을 우선 쓰고,
    없으면 '금융원가'로 대체한다(이 경우 외환손실 등이 섞여 과대). 어떤 값을 썼는지 interest_source에 남긴다.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

REPRT_ORDER = {"11013": 1, "11012": 2, "11014": 3, "11011": 4}   # 1분기, 반기, 3분기, 사업보고서
REPRT_MONTH = {"11013": 3, "11012": 6, "11014": 9, "11011": 12}

# **당기순이익은 계정명으로 고르지 않는다 — account_id로 고른다** (ADR-019).
#
# 왜: DART API의 `account_nm`은 공시 작성자가 쓴 말이라 믿을 수 없다. SK이노베이션
# 20250514001177은 **지배기업 소유주 귀속분** 행의 이름이 그냥 `분기순이익`이고
# (−228,953,594,000), 연결 총액 행의 이름은 `분기연결순이익`이었다(−125,616,620,000).
# 계정명만 보면 지배주주분을 총액으로 집는다 — 실제로 집었다.
#
# 또 하나: 같은 `ifrs-full_ProfitLoss` id가 **자본변동표(SCE)**에도 쓰인다. 거기서는
# 지배지분·비지배지분·총계가 **각각 한 행**이라 값이 여러 개 나온다. 두산에너빌리티
# 20240327001230의 +102,068,509,827이 그 비지배지분 행이었다. 그래서 `sj_div`를
# 손익계산서(IS·CIS)로 묶는 것이 id 못지않게 중요하다.
#
# 우리가 쓰는 당기순이익 = **연결 총 당기순이익(지배 + 비지배)**이다. 근거:
# `_workspace/p2_기열혁진_파싱불일치_회계판단_답변.md` (기열·혁진, 2026-11-19).
NET_INCOME_IDS = ("ifrs-full_ProfitLoss", "ifrs_ProfitLoss")
NET_INCOME_EXCLUDE_IDS = (
    "ifrs-full_ProfitLossAttributableToOwnersOfParent",
    "ifrs-full_ProfitLossAttributableToNoncontrollingInterests",
    "ifrs_ProfitLossAttributableToOwnersOfParent",
    "ifrs_ProfitLossAttributableToNoncontrollingInterests",
    "ifrs-full_ProfitLossFromContinuingOperationsAttributableToNoncontrollingInterests",
    "ifrs-full_ProfitLossFromContinuingOperationsAttributableToOrdinaryEquityHoldersOfParentEntity",
    "ifrs-full_ProfitLossFromDiscontinuedOperationsAttributableToNoncontrollingInterests",
    "ifrs-full_ProfitLossFromDiscontinuedOperationsAttributableToOrdinaryEquityHoldersOfParentEntity",
    "ifrs-full_ProfitLossBeforeTax", "ifrs_ProfitLossBeforeTax",
    "dart_ProfitLossForStatementOfCashFlows",     # 현금흐름표 출발점 — 손익계산서 값이 아니다
)
# 계정명으로 되돌아갈 때도 **지배/비지배가 적힌 행은 쓰지 않는다**. `-표준계정코드
# 미사용-`인 공시(실측 203행)가 있어서 되돌아갈 길은 남겨 둔다.
NET_INCOME_EXCLUDE_NAME = re.compile(r"지배|비지배|소유주|주당|법인세")

# (표준 이름, 재무제표 구분, account_id 후보, 계정명 정규식 후보)
ACCOUNTS = [
    ("revenue", ("IS", "CIS"), ["ifrs-full_Revenue"], [r"^매출액$", r"^수익\(매출액\)$", r"^영업수익$", r"^매출$"]),
    ("op_income", ("IS", "CIS"), ["dart_OperatingIncomeLoss"], [r"^영업이익(\(손실\))?$", r"^영업손익$"]),
    ("net_income", ("IS", "CIS"), list(NET_INCOME_IDS),
     [r"^(연결)?(총)?(당기|분기|반기)?순이익(\(손실\))?$", r"^(연결)?(당기|분기|반기)순손익$"]),
    ("finance_costs", ("IS", "CIS"), ["ifrs-full_FinanceCosts"], [r"^금융(원가|비용)$"]),
    # 자산 합계를 '부채와자본총계'·'자본과부채총계'로 쓰는 양식이 있다 (별칭 — ADR-019).
    # 재무상태표 항등식(자산 = 부채 + 자본)상 같은 값이다.
    ("total_assets", ("BS",), ["ifrs-full_Assets"],
     [r"^(연결)?자산총계$", r"^부채와자본총계$", r"^자본과부채총계$", r"^부채및자본총계$", r"^자본및부채총계$"]),
    ("total_liabilities", ("BS",), ["ifrs-full_Liabilities"], [r"^부채총계$"]),
    ("total_equity", ("BS",), ["ifrs-full_Equity"], [r"^자본총계$"]),
    ("current_assets", ("BS",), ["ifrs-full_CurrentAssets"], [r"^유동자산$"]),
    ("current_liabilities", ("BS",), ["ifrs-full_CurrentLiabilities"], [r"^유동부채$"]),
    ("cash", ("BS",), ["ifrs-full_CashAndCashEquivalents"], [r"^현금및현금성자산$"]),
    ("ocf", ("CF",), ["ifrs-full_CashFlowsFromUsedInOperatingActivities"], [r"^영업활동(으로인한|)현금흐름$"]),
    ("interest_paid", ("CF",), ["ifrs-full_InterestPaidClassifiedAsOperatingActivities",
                                "ifrs-full_InterestPaidClassifiedAsFinancingActivities"], [r"^이자(의)?지급$"]),
]
BORROWING_NAME = r"^(?:단기|장기|유동성장기)?차입금$|^(?:유동성|장기|단기)?사채$"   # 차입금·사채 계정 합산 (근사)
FLOW_ACCOUNTS = {"revenue", "op_income", "net_income", "finance_costs", "ocf", "interest_paid"}


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.astype(str).str.replace(",", "").str.strip().replace({"": None, "-": None, "nan": None}),
                         errors="coerce")


def _pick_amount(df: pd.DataFrame, flow: bool) -> pd.Series:
    """흐름 계정은 누적값(thstrm_add_amount)이 있으면 그것을, 없으면 당기값을 쓴다."""
    cur = _num(df["thstrm_amount"])
    if flow and "thstrm_add_amount" in df.columns:
        add = _num(df["thstrm_add_amount"])
        return add.where(add.notna(), cur)
    return cur


def pick_account_rows(g: pd.DataFrame, sj: tuple[str, ...], ids: list[str],
                      pats: list[str], *, name_col: str = "acc_nm") -> pd.DataFrame:
    """재무 API long 테이블에서 **한 계정의 행만** 고른다 — 검증과 계산이 같은 기준을 쓰게.

    순서
      1. `sj_div`로 재무제표를 묶는다 (손익계산서 값을 자본변동표에서 집지 않게)
      2. `account_id`가 맞는 행 (제외 id는 먼저 뺀다)
      3. id가 하나도 없으면(`-표준계정코드 미사용-`) **계정명**으로 되돌아간다

    `dart_parse.py`의 validate 단계도 이 함수를 쓴다 — 기준이 두 곳에 갈라지면
    "검증은 통과했는데 지표는 다른 값" 같은 사고가 난다 (ADR-019).
    """
    cand = g[g["sj_div"].isin(sj)] if "sj_div" in g else g
    if "account_id" in cand:
        cand = cand[~cand["account_id"].isin(NET_INCOME_EXCLUDE_IDS)]
        hit = cand[cand["account_id"].isin(ids)]
        if not hit.empty:
            return hit
    pat = "|".join(f"(?:{p})" for p in pats)
    hit = cand[cand[name_col].str.fullmatch(pat, na=False)]
    if not hit.empty and name_col in hit:
        hit = hit[~hit[name_col].str.contains(NET_INCOME_EXCLUDE_NAME, na=False)]
    return hit


def extract_accounts(fin: pd.DataFrame, fs_pref: tuple[str, ...] = ("CFS", "OFS")) -> pd.DataFrame:
    """long 형식 재무 API → 기업 × 연도 × 보고서 wide (연결 우선, 없으면 별도)."""
    fin = fin.copy()
    fin["acc_nm"] = fin["account_nm"].astype(str).str.replace(r"\s", "", regex=True)
    keys = ["corp_code", "bsns_year", "reprt_code"]
    out = []
    for (corp, year, rc), g in fin.groupby(keys):
        fs = next((f for f in fs_pref if (g["fs_div"] == f).any()), None)
        if fs is None:
            continue
        g = g[g["fs_div"] == fs]
        row = {"corp_code": corp, "bsns_year": str(year), "reprt_code": str(rc), "fs_div": fs,
               "rcept_no": g["rcept_no"].iloc[0] if "rcept_no" in g else ""}
        for name, sj, ids, pats in ACCOUNTS:
            hit = pick_account_rows(g, sj, ids, pats)
            vals = _pick_amount(hit, name in FLOW_ACCOUNTS).dropna()
            row[name] = float(vals.iloc[0]) if len(vals) else np.nan
            if name == "interest_paid" and len(vals) > 1:    # 영업·재무활동에 나뉘어 있으면 합산
                row[name] = float(vals.abs().sum())
        bs = g[g["sj_div"] == "BS"] if "sj_div" in g else g
        bor = bs[bs["acc_nm"].str.contains(BORROWING_NAME, regex=True, na=False)]
        row["borrowings"] = float(_pick_amount(bor, False).sum()) if len(bor) else np.nan
        out.append(row)
    return pd.DataFrame(out)


def _div(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = a / b
    r[~np.isfinite(r)] = np.nan
    return r


def compute_ratios(w: pd.DataFrame) -> pd.DataFrame:
    w = w.copy()
    eq = w["total_equity"]
    w["capital_impaired"] = eq <= 0                                # 완전자본잠식(자본 ≤ 0)
    w["debt_ratio"] = np.where(eq > 0, _div(w["total_liabilities"], eq), np.nan)  # 자본잠식이면 비교 불가 → NaN
    w["liab_to_assets"] = _div(w["total_liabilities"], w["total_assets"])         # 자본잠식 기업까지 비교 가능
    w["borrowing_dependence"] = _div(w["borrowings"], w["total_assets"])
    w["current_ratio"] = _div(w["current_assets"], w["current_liabilities"])
    w["cash_to_assets"] = _div(w["cash"], w["total_assets"])
    w["op_margin"] = _div(w["op_income"], w["revenue"])
    w["net_margin"] = _div(w["net_income"], w["revenue"])
    w["roa_ytd"] = _div(w["net_income"], w["total_assets"])
    w["ocf_to_assets_ytd"] = _div(w["ocf"], w["total_assets"])
    w["ocf_to_liab_ytd"] = _div(w["ocf"], w["total_liabilities"])
    interest = w["interest_paid"].abs().where(w["interest_paid"].abs() > 0, np.nan)
    w["interest_source"] = np.where(interest.notna(), "이자의지급(CF)", "")
    fc = w["finance_costs"].abs().where(w["finance_costs"].abs() > 0, np.nan)
    w.loc[interest.isna() & fc.notna(), "interest_source"] = "금융원가(근사)"
    interest = interest.fillna(fc)
    w["interest_expense"] = interest
    w["icr"] = _div(w["op_income"], interest)          # 이자비용 0/결측이면 NaN (무한대로 두지 않음)
    w["no_interest"] = interest.isna()
    w["log_assets"] = np.log(w["total_assets"].where(w["total_assets"] > 0))
    return w


def flag_marginal(w: pd.DataFrame, years: int = 3) -> pd.DataFrame:
    """한계기업 플래그: 사업보고서 기준 이자보상배율 < 1이 years년 연속(한국은행 정의와 같은 방식).
    해당 연도 사업보고서 행과, 그 이후 같은 해 분기 행에는 붙이지 않는다(그 시점엔 아직 모름)."""
    w = w.copy()
    w["marginal"] = False
    annual = w[w["reprt_code"] == "11011"].sort_values(["corp_code", "bsns_year"])
    for corp, g in annual.groupby("corp_code"):
        g = g.set_index(g["bsns_year"].astype(int))
        for y in g.index:
            span = [y - k for k in range(years)]
            if all(s in g.index and g.loc[s, "icr"] < 1 for s in span):
                w.loc[(w["corp_code"] == corp) & (w["bsns_year"] == str(y)) & (w["reprt_code"] == "11011"), "marginal"] = True
    return w


def attach_available_from(w: pd.DataFrame, filings: pd.DataFrame,
                          *, prefer_original: bool = False) -> pd.DataFrame:
    """각 보고서 지표가 공개된 날짜. API의 rcept_no로 찾고, 없으면(정정 등) 같은 기간 정기보고서 중 가장 이른 공시일.

    **`prefer_original=True`면 같은 기간 정기보고서의 최초 공시일을 먼저 쓴다.**

    왜 옵션인가: 재무 API는 그 기간의 **마지막 정정본 접수번호**를 준다. 정정이
    늦게 난 보고서는 공개일이 미래로 밀려(실측 760행 중 94행, 지연 중앙값 27일·
    최대 1,253일) 그 사이 사건의 재무가 전부 결측이 된다. 고려아연은 사건 166건 중
    5건에만 부채비율이 붙었다. 최초 공시일로 바꾸면 결측이 471 → 288건으로 준다.

    **그런데 공짜가 아니다.** API 수치는 정정 후 재작성값이라, 원공시일에 그 값을
    쓰면 그날 시장이 몰랐던 숫자를 쓰는 셈이다(철칙 1). 그래서 기본값은 기존
    동작(False)이고, 켜면 `restated` 열로 **어느 행이 재작성본인지 표시**해
    민감도로 분리할 수 있게 한다. 결정은 `_workspace/p5_경모_재무결측과-사건정의_회의자료.md`.
    """
    f = filings.copy()
    f["rcept_dt"] = pd.to_datetime(f["rcept_dt"].astype(str))
    by_no = dict(zip(f["rcept_no"].astype(str), f["rcept_dt"]))
    per = f["report_nm"].astype(str).str.extract(r"\((\d{4})\.(\d{2})\)")
    f["p_year"], f["p_month"] = per[0], pd.to_numeric(per[1], errors="coerce")
    f["kind"] = f["report_nm"].astype(str).str.replace(r"^(\[[^\]]+\]\s*)+", "", regex=True).str.extract(r"^(사업보고서|반기보고서|분기보고서)")[0]
    w = w.copy()
    av, restated = [], []
    for r in w.itertuples(index=False):
        api_d = by_no.get(str(r.rcept_no))
        m = REPRT_MONTH[str(r.reprt_code)]
        kind = {"11011": "사업보고서", "11012": "반기보고서"}.get(str(r.reprt_code), "분기보고서")
        hit = f[(f["corp_code"] == r.corp_code) & (f["p_year"] == str(r.bsns_year))
                & (f["p_month"] == m) & (f["kind"] == kind)]
        first_d = hit["rcept_dt"].min() if len(hit) else pd.NaT
        if prefer_original and not pd.isna(first_d):
            d = first_d
        else:
            d = api_d if (api_d is not None and not pd.isna(api_d)) else first_d
        # 재작성본인가 — API가 가리키는 공시가 그 기간의 최초 공시보다 늦다
        restated.append(bool(api_d is not None and not pd.isna(api_d)
                             and not pd.isna(first_d) and api_d > first_d))
        av.append(d)
    w["available_from"] = pd.to_datetime(av)
    w["restated"] = restated
    return w


ORIGINAL_VALUE_ACCOUNTS = ("부채총계", "자본총계")


def original_parsed_values(validation: pd.DataFrame) -> pd.DataFrame:
    """정정 재작성본 접수번호 → **그 기간 최초 공시 원문**의 부채총계·자본총계.

    `parsed/validation.csv`의 `대조기준 == "정정비교"` 행을 쓴다. 그 행은
    "원문 표에서 파싱한 값(parsed_value, 공시 당시 숫자)"과 "재무 API 값
    (api_values, 마지막 정정본의 재작성 숫자)"을 나란히 담고 있어서,
    **그날 시장이 실제로 본 숫자**를 되살릴 수 있는 유일한 자료다.

    한 정정본이 원공시 + 중간 정정 여러 건과 대조될 수 있다(실측 최대 3건).
    그중 **접수번호가 가장 이른 것**(= 최초 공시)만 남긴다.

    반환: api_rcept_no · orig_rcept_no · 부채총계 · 자본총계 · 두 계정의 대조 status
    """
    v = validation.copy()
    v.columns = [str(c).lstrip("﻿") for c in v.columns]
    if "대조기준" not in v.columns:
        raise ValueError("validation.csv에 '대조기준' 열이 없습니다 — 재파싱본인지 확인하세요")
    v = v[(v["대조기준"] == "정정비교") & (v["account"].isin(ORIGINAL_VALUE_ACCOUNTS))].copy()
    if v.empty:
        return pd.DataFrame(columns=["api_rcept_no", "orig_rcept_no", *ORIGINAL_VALUE_ACCOUNTS])
    v["parsed_value"] = _num(v["parsed_value"])
    v["api_rcept_no"] = v["api_rcept_no"].astype(str)
    v["rcept_no"] = v["rcept_no"].astype(str)
    first = v.groupby("api_rcept_no")["rcept_no"].min().rename("orig_rcept_no")
    v = v.merge(first, on="api_rcept_no")
    v = v[v["rcept_no"] == v["orig_rcept_no"]]
    val = v.pivot_table(index="api_rcept_no", columns="account", values="parsed_value", aggfunc="first")
    st = v.pivot_table(index="api_rcept_no", columns="account", values="status", aggfunc="first")
    st.columns = [f"status_{c}" for c in st.columns]
    out = val.join(st).join(first).reset_index()
    for c in ORIGINAL_VALUE_ACCOUNTS:
        if c not in out.columns:
            out[c] = np.nan
    return out.dropna(subset=list(ORIGINAL_VALUE_ACCOUNTS))


def apply_original_values(w: pd.DataFrame, validation: pd.DataFrame, *, tol: float = 1e-4) -> pd.DataFrame:
    """`restated` 행의 **부채비율만** 최초 공시 원문 파싱값으로 다시 계산한다.

    왜: `prefer_original=True`는 공개일만 앞당긴다. 수치는 여전히 API가 준
    재작성값이라, 원공시일에 그 값을 쓰면 그날 몰랐던 숫자를 쓰는 셈이다
    (철칙 1). 원문 파싱값으로 바꾸면 날짜와 숫자가 둘 다 그 시점 것이 된다.

    `tol`보다 작은 차이는 **바꾸지 않는다** — 원문 표는 백만원 단위로 반올림돼
    있어 같은 숫자여도 끝자리가 다르다(실측 64행 중 55행이 0.01%p 미만 차이).
    단위 반올림 때문에 정밀도를 떨어뜨릴 이유가 없다.

    부채비율만 바꾸는 이유: validation.csv가 대조하는 계정이 여섯 개뿐이고
    그중 재무상태표 계정이 자산·부채·자본총계다. 이자보상배율·유동비율은
    원문 대조값이 없어 손대지 않는다 — 섞어 쓰면 어떤 행이 어느 시점 숫자인지
    말할 수 없게 된다.

    열 추가: `debt_ratio_api`(바꾸기 전 값) · `debt_ratio_source`
    (`api` / `원공시파싱`) · `orig_rcept_no`
    """
    w = w.copy()
    if "restated" not in w.columns:
        raise ValueError("restated 열이 없습니다 — attach_available_from을 먼저 돌리세요")
    w["debt_ratio_api"] = w["debt_ratio"]
    w["debt_ratio_source"] = "api"
    w["orig_rcept_no"] = ""
    src = original_parsed_values(validation)
    if src.empty:
        return w
    key = w["rcept_no"].astype(str)
    hit = key.map(src.set_index("api_rcept_no")["orig_rcept_no"])
    liab = key.map(src.set_index("api_rcept_no")["부채총계"])
    eq = key.map(src.set_index("api_rcept_no")["자본총계"])
    dr = pd.Series(np.where(eq > 0, _div(liab, eq), np.nan), index=w.index)
    use = w["restated"] & dr.notna() & w["debt_ratio"].notna() & ((dr - w["debt_ratio"]).abs() > tol)
    w.loc[use, "debt_ratio"] = dr[use]
    w.loc[use, "debt_ratio_source"] = "원공시파싱"
    w.loc[use, "orig_rcept_no"] = hit[use]
    return w


def build_metrics(fin: pd.DataFrame, filings: pd.DataFrame,
                  *, prefer_original_date: bool = False,
                  validation: pd.DataFrame | None = None, tol: float = 1e-4) -> pd.DataFrame:
    """기업 × 보고서 지표. `validation`을 주면 재작성 행의 부채비율을 원문값으로 되돌린다."""
    w = compute_ratios(extract_accounts(fin))
    w = flag_marginal(w)
    w = attach_available_from(w, filings, prefer_original=prefer_original_date)
    if validation is not None:
        w = apply_original_values(w, validation, tol=tol)
    w["period_order"] = w["bsns_year"].astype(int) * 10 + w["reprt_code"].map(REPRT_ORDER)
    return w.sort_values(["corp_code", "period_order"]).reset_index(drop=True)


def as_of(events: pd.DataFrame, metrics: pd.DataFrame, date_col: str = "event_date",
          key: str = "corp_code", cols: list[str] | None = None) -> pd.DataFrame:
    """이벤트 시점에 '이미 공개된' 가장 최신 재무지표를 붙인다 (공시일 당일 공개분은 제외 — 같은 날 시각을 모르므로).
    available_from이 없는 지표 행은 붙이지 않는다."""
    cols = cols or ["debt_ratio", "liab_to_assets", "borrowing_dependence", "current_ratio", "op_margin",
                    "roa_ytd", "ocf_to_assets_ytd", "icr", "interest_source", "marginal", "capital_impaired",
                    "log_assets", "bsns_year", "reprt_code", "available_from"]
    m = metrics.dropna(subset=["available_from"]).sort_values("available_from")
    e = events.copy()
    e[date_col] = pd.to_datetime(e[date_col])
    e = e.sort_values(date_col)
    out = pd.merge_asof(e, m[[key] + cols], left_on=date_col, right_on="available_from", by=key,
                        allow_exact_matches=False, direction="backward")
    return out.rename(columns={"bsns_year": "fin_year", "reprt_code": "fin_reprt"})
