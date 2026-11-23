#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""N1. 보조변수 사건 표 — 200개 기업 사건마다 재무상태·공시 내용 크기·시장 통제변수를 붙인다.

이 스크립트가 답하는 질문
  - 사건(기업 × 공시일 × 세부유형)마다 **그때 알 수 있었던** 재무상태·공시 크기·시장 상황은 무엇이었나?
  - 각 보조변수가 유형별로 몇 건이나 채워지나(검정이 가능한 크기인가)?

**이 스크립트는 반응(CAR)과 보조변수의 관계를 계산하지 않는다.** 사전등록(ADR-032 초안)이 확정되기 전에
결과를 보지 않으려고, 산출물에는 채움률·건수만 보고한다. 관계 검정은 등록 뒤 N2에서 한다.

변수 (전부 사건일 0일 **이전**에 공개된 정보만 — 철칙 1)
  재무상태  개별 비율은 그 기업의 보고서 공개 다음 거래일. 상대점수는 4가설 검정의
           비교표본 기준 공개일을 적용한다(재무비율_사용가능시점.csv).
  공시 크기  공급계약 매출액 대비 비율 / 유상증자 희석률(신주÷기존 주식) / 자기주식 금액÷시가총액 /
           타법인 취득·시설투자·채무보증·금전대여 자기자본 대비 비율 / 시가배당률 / 잠정실적 영업이익 증감률
           — 드라이브 `data_parsed/observations.csv`(공시 표에서 읽은 값) + `load_earnings_basis()`
  시장 통제  사전 흐름 CAR(−5,−1)(시장조정) / 직전 20거래일 평균 거래대금(log) / 직전 20거래일 코스피 일간 σ /
           사건일 이전 거래일의 시가총액(선택 입력) /
           업종(KSIC 앞 2자리) / 연도 / 같은 날 다른 공시 겹침

쓰는 법
    python src/analysis/advanced/n1_aux_dataset.py            # 사건 표 + 채움률 보고서
    python src/analysis/advanced/n1_aux_dataset.py --out DIR

산출 (git에 올리지 않는 사건 표 / 올리는 보고서)
    <데이터 루트>/analysis_200/n1_aux_events.csv     사건 표 (사건 × 변수)
    docs/analysis/n1-보조변수-채움률.md               유형별 채움률·건수 (반응 값 없음)

근거: ADR-031(200개 전환) · 가설검정_4가설/00_사전고정_찐최종.md(재무 사용 시점) · ADR-012(거래정지 결측) ·
      ADR-015(시장조정모형) · ADR-016(사건 단위)
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "src" / "agent"))
sys.path.insert(0, str(REPO / "src" / "analysis"))

import datasets_200 as D2  # noqa: E402
import final_data  # noqa: E402
from final_financials import HISTORY_FILE, history_asof, load_history  # noqa: E402

AS_OF = "2026-10-30"
RATIO_COLS = ("영업이익률", "매출성장률", "부채/총자산", "유동비율", "영업현금흐름/총자산", "현금성자산/총자산")
AVAIL = REPO / "research" / "datasets_200" / "가설검정_4가설" / "결과" / "재무" / "재무비율_사용가능시점.csv"
REPORT = REPO / "docs" / "analysis" / "n1-보조변수-채움률.md"

# 공시 크기: (변수 이름, 대상 셀 접두(base), 설명)
SIZE_VARS = {
    "계약_매출대비": ("CON", "공급계약 계약금액 ÷ 최근 매출액(%) — 공시 표의 '매출액 대비' 칸"),
    "증자_희석률": ("SEO", "신주 수 ÷ 증자 전 발행주식총수(%)"),
    "자사주_시총대비": (("BUY", "SELL", "CANCEL", "TRUST"), "자기주식 취득·처분·소각 예정금액 ÷ 직전 거래일 시가총액(%)"),
    "자기자본대비": (("STAKE", "CAPEX", "GUAR", "LOAN"), "거래금액 ÷ 자기자본(%) — 공시 표의 '자기자본 대비' 칸"),
    "시가배당률": ("DIV", "공시 표의 시가배당률(%)"),
    "영업이익_증감률": ("EARN", "잠정실적 영업이익 전년 같은 기간 대비 증감률 — load_earnings_basis()"),
}


def _first_rcept(xs) -> str | None:
    return next((x for x in xs if re.fullmatch(r"\d{14}", str(x))), None)


def market_controls(ev: pd.DataFrame, historical_cap: pd.DataFrame | None = None) -> pd.DataFrame:
    """사전 흐름 CAR(−5,−1)·거래대금·코스피 σ·직전 거래일 시총. 0일 = event_date(거래일). 0일 값은 쓰지 않는다."""
    px = D2.load_prices(ev["stock_code"].unique().tolist())
    px["ret"] = px.sort_values("date").groupby("stock_code")["close"].pct_change()
    px.loc[px["halted"], "ret"] = np.nan                                   # ADR-012
    px["tv"] = px["close"] * px["volume"]
    ix = D2.load_index("KOSPI").sort_values("date")
    ix["mret"] = ix["close"].pct_change()
    px = px.merge(ix[["date", "mret"]], on="date", how="left")
    px["ar"] = px["ret"] - px["mret"]                                     # 시장조정모형(ADR-015)
    cap = (historical_cap.set_index(["stock_code", "date"])["market_cap"]
           if historical_cap is not None else None)

    out = []
    by = {k: g.set_index("date").sort_index() for k, g in px.groupby("stock_code")}
    mk = ix.set_index("date")["mret"]
    for r in ev[["stock_code", "event_date"]].drop_duplicates().itertuples(index=False):
        g = by.get(r.stock_code)
        row = {"stock_code": r.stock_code, "event_date": r.event_date}
        if g is not None:
            pre = g.loc[g.index < r.event_date]
            p5, p20 = pre.tail(5), pre.tail(20)
            row["사전CAR_5_1"] = p5["ar"].sum(min_count=4) if len(p5) == 5 else np.nan
            row["log_거래대금20"] = np.log(p20["tv"].mean()) if len(p20) >= 15 and p20["tv"].mean() > 0 else np.nan
            previous = mk.index[mk.index < r.event_date]
            if cap is not None and len(previous):
                row["직전시총"] = cap.get((r.stock_code, previous[-1]), np.nan)
        m20 = mk.loc[mk.index < r.event_date].tail(20)
        row["코스피_σ20"] = m20.std() if len(m20) >= 15 else np.nan
        out.append(row)
    m = pd.DataFrame(out)
    if "직전시총" not in m:
        m["직전시총"] = np.nan
    m["log_직전시총"] = np.log(m["직전시총"].where(m["직전시총"].gt(0)))
    return m


def financial_asof(ev: pd.DataFrame) -> pd.DataFrame:
    """사건 당시 공개된 개별 비율과 비교 표본을 이용하는 상대점수의 시작일을 따로 적용한다."""
    r = pd.read_csv(D2.ROOT / "재무비율" / "재무비율_200.csv", dtype=str)
    for c in RATIO_COLS + ("재무위험상대점수",):
        r[c] = pd.to_numeric(r[c], errors="coerce")
    r = r[r["기간"].eq("연간")].copy()
    calendar = pd.DatetimeIndex(D2.load_calendar()).sort_values()
    reported = pd.to_datetime(r["available_from"], errors="coerce")
    positions = calendar.searchsorted(reported, side="right")
    live = reported.notna() & (positions < len(calendar))
    raw = r.loc[live, ["corp_code", "분석연도", *RATIO_COLS]].copy()
    raw["재무사용시작"] = calendar.take(positions[live])
    left = ev[["corp_code", "event_date"]].drop_duplicates().dropna().sort_values("event_date")
    joined = pd.merge_asof(left, raw.sort_values("재무사용시작"), left_on="event_date",
                           right_on="재무사용시작", by="corp_code", direction="backward")
    availability = pd.read_csv(AVAIL, dtype=str).rename(columns={"year": "분석연도", "avail": "위험점수사용시작"})
    availability["위험점수사용시작"] = pd.to_datetime(availability["위험점수사용시작"], errors="coerce")
    scores = r[["corp_code", "분석연도", "재무위험상대점수"]].merge(
        availability[["corp_code", "분석연도", "위험점수사용시작"]], on=["corp_code", "분석연도"], validate="one_to_one")
    scores = scores.dropna(subset=["위험점수사용시작"]).drop(columns="분석연도").sort_values("위험점수사용시작")
    joined = pd.merge_asof(joined, scores, left_on="event_date", right_on="위험점수사용시작",
                           by="corp_code", direction="backward")
    history_path = final_data.DATA_DIR / HISTORY_FILE
    if history_path.is_file():
        history = load_history(final_data.load().catalog, history_path)
        missing = joined[joined["부채/총자산"].isna() & joined["event_date"].dt.year.eq(2023)]
        keys = ["corp_code", "event_date"]
        candidates = ev.rename(columns={"stock_code": "stock"}).merge(missing[keys], on=keys, how="inner")
        older = history_asof(candidates, history)
        if not older.empty:
            older = older.rename(columns={"receipt": "부채_보고서접수번호", "date": "부채_공개일",
                                          "period_end": "부채_보고기간말", "basis": "부채_재무제표기준"})
            fields = ["부채_보고서접수번호", "부채_공개일", "부채_보고기간말", "부채_재무제표기준"]
            joined = joined.merge(older[keys + fields + ["debt_assets_pct"]], on=keys, how="left", validate="one_to_one")
            joined["부채/총자산"] = joined["부채/총자산"].fillna(joined.pop("debt_assets_pct"))
    return joined.rename(columns={"분석연도": "재무연도"})


def size_vars(ev: pd.DataFrame, mcap: pd.DataFrame) -> pd.DataFrame:
    """공시 크기 변수 — 사건의 첫 접수번호 기준. 값이 여럿이면 중앙값."""
    obs = D2.load_observations(
        fields=["revenue_ratio_pct", "issue_shares", "shares_before_issue", "treasury_budget",
                "equity_ratio_pct", "dividend_yield_pct"],
        rcept_nos=ev["rcept_no"].dropna().unique().tolist(), end=AS_OF)
    obs = obs[obs["snapshot_role"].isin(["current", "after"]) & obs["value_num"].notna()]
    wide = obs.groupby(["rcept_no", "field_id"])["value_num"].median().unstack()
    x = ev[["rcept_no", "stock_code", "event_date", "cell"]].merge(wide, left_on="rcept_no", right_index=True, how="left")
    x = x.merge(mcap[["stock_code", "event_date", "직전시총"]], on=["stock_code", "event_date"], how="left")
    base = x["cell"].str.split("_").str[0]

    def pick(prefix, col):
        pre = (prefix,) if isinstance(prefix, str) else prefix
        return x[col].where(base.isin(pre)) if col in x else np.nan

    out = x[["rcept_no", "stock_code", "event_date", "cell"]].copy()
    out["증자_희석률"] = np.nan
    out["자사주_시총대비"] = np.nan
    out["계약_매출대비"] = pick("CON", "revenue_ratio_pct")
    if {"issue_shares", "shares_before_issue"} <= set(x):
        out["증자_희석률"] = (x["issue_shares"] / x["shares_before_issue"].where(x["shares_before_issue"].gt(0)) * 100).where(base.eq("SEO"))
    if "treasury_budget" in x:
        out["자사주_시총대비"] = (x["treasury_budget"] / x["직전시총"] * 100).where(
            base.isin(SIZE_VARS["자사주_시총대비"][0]))
    out["자기자본대비"] = pick(SIZE_VARS["자기자본대비"][0], "equity_ratio_pct")
    out["시가배당률"] = pick("DIV", "dividend_yield_pct")
    eb = D2.load_earnings_basis()[["rcept_no", "change"]].rename(columns={"change": "영업이익_증감률"})
    out = out.merge(eb, on="rcept_no", how="left")
    out.loc[~base.eq("EARN").values, "영업이익_증감률"] = np.nan
    return out.drop_duplicates(["rcept_no", "stock_code", "event_date", "cell"])


def build(historical_cap: pd.DataFrame | None = None) -> pd.DataFrame:
    ev = D2.load_event_reactions(analysis_only=False)
    complete = D2.load_calendar().loc[lambda s: s <= pd.Timestamp(AS_OF)].max()
    ev = ev[ev["실질"] & ev["event_date"].lt(complete)].copy()
    ev["rcept_no"] = ev["rcept_no_list"].map(_first_rcept)
    tt = D2.load_type_table()[["셀코드", "유형명", "대분류"]].drop_duplicates("셀코드")
    ev = ev.merge(tt, left_on="cell", right_on="셀코드", how="left").drop(columns=["셀코드"])
    comp = D2.load_companies()
    ev = ev.merge(comp[["stock_code", "induty_code"]], on="stock_code", how="left")
    ev["업종2"] = ev["induty_code"].astype(str).str[:2]
    ev["연도"] = ev["event_date"].dt.year
    mcap = market_controls(ev, historical_cap)
    ev = ev.merge(mcap, on=["stock_code", "event_date"], how="left")
    ev = ev.merge(financial_asof(ev), on=["corp_code", "event_date"], how="left")
    ev = ev.merge(size_vars(ev, mcap), on=["rcept_no", "stock_code", "event_date", "cell"],
                  how="left", validate="many_to_one")
    for date_col in ("재무사용시작", "위험점수사용시작"):
        assert (ev[date_col].isna() | (ev[date_col] <= ev["event_date"])).all(), f"재무 누수: {date_col}"
    keep = ["stock_code", "corp_code", "firm", "event_date", "연도", "cell", "base", "유형명", "대분류", "업종2",
            "rcept_no", "기간", "겹침", "CAR", "깨끗한CAR",
            "사전CAR_5_1", "log_거래대금20", "코스피_σ20", "log_직전시총",
            "재무연도", "재무사용시작", "위험점수사용시작", *RATIO_COLS, "재무위험상대점수", *SIZE_VARS,
            "부채_보고서접수번호", "부채_공개일", "부채_보고기간말", "부채_재무제표기준"]
    return ev[[c for c in keep if c in ev]]


def coverage(ev: pd.DataFrame) -> str:
    """채움률·건수만. 반응(CAR) 값은 요약하지 않는다(사전등록 전)."""
    train = ev[ev["연도"].between(2023, 2025)]
    lines = ["# N1 보조변수 채움률 (200개 기업, 반응 값 없음)", "",
             "**이 문서가 답하는 질문:** 사건마다 붙인 보조변수가 유형별로 몇 건이나 채워졌나 — 사전등록한 검정을 "
             "할 수 있는 크기인가? **반응(CAR)과의 관계는 여기서 보지 않는다**(ADR-032 초안 확정 전).", "",
             f"- 생성: `python src/analysis/advanced/n1_aux_dataset.py` · 기준일 {AS_OF}",
             f"- 사건(기업×공시일×세부유형, 결과 대상 유형): 전체 {len(ev):,} · 2022 참고 {int(ev["연도"].eq(2022).sum()):,} · 학습(2023~2025) {len(train):,} · "
             f"2026 {int(ev["연도"].eq(2026).sum()):,}",
             "- 개별 재무비율은 해당 기업의 보고서 공개 다음 거래일부터 사용한다. 상대점수는 비교표본 공개 기준을 적용한다.",
             "- 2023년의 부채/총자산 결측은 자료가 있으면 원문에서 추출한 시점 일치 비율로 채운다.", "",
             "## 1. 공통 변수 채움률 (전체 사건)", "", "| 변수 | 채움 | 비율 |", "|---|---:|---:|"]
    for c in ["사전CAR_5_1", "log_거래대금20", "코스피_σ20", "log_직전시총", *RATIO_COLS, "재무위험상대점수"]:
        n = int(ev[c].notna().sum())
        lines.append(f"| {c} | {n:,} | {n / len(ev):.0%} |")
    lines += ["", "## 2. 공시 크기 변수 — 대상 유형 안에서 채움", "",
              "| 변수 | 대상 | 설명 | 대상 사건(학습) | 채움(학습) | 채움(2026) |", "|---|---|---|---:|---:|---:|"]
    for v, (pre, desc) in SIZE_VARS.items():
        pre = (pre,) if isinstance(pre, str) else pre
        tr, te = train[train["base"].isin(pre)], ev[(ev["event_date"] >= "2026-01-01") & ev["base"].isin(pre)]
        lines.append(f"| {v} | {', '.join(pre)} | {desc} | {len(tr):,} | {int(tr[v].notna().sum()):,} | "
                     f"{int(te[v].notna().sum()):,} |")
    lines += ["", "## 3. 유형별 사건 수와 재무 채움 (학습 기간, 30건 이상 유형)", "",
              "| 유형 | 사건 | 겹침 없음 | 부채/총자산 채움 |", "|---|---:|---:|---:|"]
    g = train.groupby("유형명").agg(n=("cell", "size"), solo=("겹침", lambda s: int((~s).sum())),
                                   fin=("부채/총자산", "count"))
    for name, r in g[g["n"] >= 30].sort_values("n", ascending=False).iterrows():
        lines.append(f"| {name} | {r.n:,} | {r.solo:,} | {r.fin:,} |")
    lines += ["", "## 4. 읽는 법·한계", "",
              "- 시가총액은 `--historical-cap`으로 제공한 사건 직전 거래일 값만 쓴다. 파일이 없으면 시총과 자사주 시총 대비 비율은 결측이다.",
              "- 공시 크기 변수는 드라이브 `data_parsed/`의 공시 표 값이다. 못 읽은 공시는 빈칸으로 두고 채움률로 보고한다.",
              "- 사건 하나에 공시가 여럿이면 첫 접수번호의 값을 쓴다."]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--historical-cap", type=Path, help="종목별 거래일 시가총액 CSV (stock_code,date,market_cap)")
    ap.add_argument("--out", default=None, help="사건 표를 쓸 폴더 (기본: <데이터 루트>/analysis_200)")
    a = ap.parse_args(argv)
    cap = None
    if a.historical_cap:
        cap = pd.read_csv(a.historical_cap, dtype={"stock_code": str}, parse_dates=["date"],
                          usecols=["stock_code", "date", "market_cap"])
        cap["market_cap"] = pd.to_numeric(cap["market_cap"], errors="raise")
        if (cap[["stock_code", "date", "market_cap"]].isna().any().any()
                or cap.duplicated(["stock_code", "date"]).any() or not cap["market_cap"].gt(0).all()):
            ap.error("시가총액에는 공란, 중복 종목·날짜, 0 이하 값이 없어야 합니다.")
    ev = build(cap)
    out = Path(a.out) if a.out else D2.data_root_200() / "analysis_200"
    out.mkdir(parents=True, exist_ok=True)
    ev.to_csv(out / "n1_aux_events.csv", index=False, encoding="utf-8-sig")
    REPORT.write_text(coverage(ev), encoding="utf-8")
    print(f"사건 {len(ev):,} → {out / 'n1_aux_events.csv'}\n채움률 → {REPORT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
