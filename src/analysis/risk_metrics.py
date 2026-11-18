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

# (표준 이름, 재무제표 구분, account_id 후보, 계정명 정규식 후보)
ACCOUNTS = [
    ("revenue", ("IS", "CIS"), ["ifrs-full_Revenue"], [r"^매출액$", r"^수익\(매출액\)$", r"^영업수익$", r"^매출$"]),
    ("op_income", ("IS", "CIS"), ["dart_OperatingIncomeLoss"], [r"^영업이익(\(손실\))?$", r"^영업손익$"]),
    ("net_income", ("IS", "CIS"), ["ifrs-full_ProfitLoss"], [r"^(당기|분기|반기)?순이익(\(손실\))?$", r"^(당기|분기|반기)순손익$"]),
    ("finance_costs", ("IS", "CIS"), ["ifrs-full_FinanceCosts"], [r"^금융(원가|비용)$"]),
    ("total_assets", ("BS",), ["ifrs-full_Assets"], [r"^자산총계$"]),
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
            cand = g[g["sj_div"].isin(sj)] if "sj_div" in g else g
            hit = cand[cand["account_id"].isin(ids)] if "account_id" in cand else cand.iloc[0:0]
            if hit.empty:
                pat = "|".join(f"(?:{p})" for p in pats)
                hit = cand[cand["acc_nm"].str.fullmatch(pat, na=False)]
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


def build_metrics(fin: pd.DataFrame, filings: pd.DataFrame,
                  *, prefer_original_date: bool = False) -> pd.DataFrame:
    w = compute_ratios(extract_accounts(fin))
    w = flag_marginal(w)
    w = attach_available_from(w, filings, prefer_original=prefer_original_date)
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
