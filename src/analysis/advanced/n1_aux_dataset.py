#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""N1. 보조변수 사건 표 — 200개 기업 사건마다 재무상태·공시 내용 크기·시장 통제변수를 붙인다.

이 스크립트가 답하는 질문
  - 사건(기업 × 공시일 × 세부유형)마다 **그때 알 수 있었던** 재무상태·공시 크기·시장 상황은 무엇이었나?
  - 각 보조변수가 유형별로 몇 건이나 채워지나(검정이 가능한 크기인가)?

**이 스크립트는 반응(CAR)과 보조변수의 관계를 계산하지 않는다.** 사전등록(ADR-032 초안)이 확정되기 전에
결과를 보지 않으려고, 산출물에는 채움률·건수만 보고한다. 관계 검정은 등록 뒤 N2에서 한다.

변수 (전부 사건일 0일 **이전**에 공개된 정보만 — 철칙 1)
  재무상태  6개 비율 + 재무위험상대점수 — `재무비율_200.csv`, 사용 시작은 4가설 검정의
           `재무비율_사용가능시점.csv`(max(자기 보고서 공시일, 같은 해 95% 공시일) 다음 거래일)를 그대로 쓴다
  공시 크기  공급계약 매출액 대비 비율 / 유상증자 희석률(신주÷기존 주식) / 자기주식 금액÷시가총액 /
           타법인 취득·시설투자·채무보증·금전대여 자기자본 대비 비율 / 시가배당률 / 잠정실적 영업이익 증감률
           — 드라이브 `data_parsed/observations.csv`(공시 표에서 읽은 값) + `load_earnings_basis()`
  시장 통제  사전 흐름 CAR(−5,−1)(시장조정) / 직전 20거래일 평균 거래대금(log) / 직전 20거래일 코스피 일간 σ /
           근사 시가총액(log, 사건일 종가 × 2026-10-30 주식 수 — 주식 수만 나중 값이라 '근사'로 표시) /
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

AS_OF = "2026-10-30"
RATIO_COLS = ("영업이익률", "매출성장률", "부채/총자산", "유동비율", "영업현금흐름/총자산", "현금성자산/총자산")
AVAIL = REPO / "research" / "datasets_200" / "가설검정_4가설" / "결과" / "재무" / "재무비율_사용가능시점.csv"
REPORT = REPO / "docs" / "analysis" / "n1-보조변수-채움률.md"

# 공시 크기: (변수 이름, 대상 셀 접두(base), 설명)
SIZE_VARS = {
    "계약_매출대비": ("CON", "공급계약 계약금액 ÷ 최근 매출액(%) — 공시 표의 '매출액 대비' 칸"),
    "증자_희석률": ("SEO", "신주 수 ÷ 증자 전 발행주식총수(%)"),
    "자사주_시총대비": (("BUY", "SELL", "CANCEL", "TRUST"), "자기주식 취득·처분·소각 예정금액 ÷ 근사 시가총액(%)"),
    "자기자본대비": (("STAKE", "CAPEX", "GUAR", "LOAN"), "거래금액 ÷ 자기자본(%) — 공시 표의 '자기자본 대비' 칸"),
    "시가배당률": ("DIV", "공시 표의 시가배당률(%)"),
    "영업이익_증감률": ("EARN", "잠정실적 영업이익 전년 같은 기간 대비 증감률 — load_earnings_basis()"),
}


def _first_rcept(xs) -> str | None:
    return next((x for x in xs if re.fullmatch(r"\d{14}", str(x))), None)


def market_controls(ev: pd.DataFrame) -> pd.DataFrame:
    """사전 흐름 CAR(−5,−1)·거래대금·코스피 σ·근사 시총. 0일 = event_date(거래일). 0일 값은 쓰지 않는다."""
    px = D2.load_prices(ev["stock_code"].unique().tolist())
    px["ret"] = px.sort_values("date").groupby("stock_code")["close"].pct_change()
    px.loc[px["halted"], "ret"] = np.nan                                   # ADR-012
    px["tv"] = px["close"] * px["volume"]
    ix = D2.load_index("KOSPI").sort_values("date")
    ix["mret"] = ix["close"].pct_change()
    px = px.merge(ix[["date", "mret"]], on="date", how="left")
    px["ar"] = px["ret"] - px["mret"]                                     # 시장조정모형(ADR-015)
    snap = pd.read_csv(D2.PANEL / "기업_200.csv", dtype=str)                 # 2026-10-30 스냅샷(시총·종가)
    shares = pd.to_numeric(snap["시가총액"], errors="coerce") / pd.to_numeric(snap["종가"], errors="coerce")
    shares = pd.Series(shares.values, index=snap["티커"].str.zfill(6))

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
            day0 = g.loc[g.index == r.event_date, "close"]
            sh = shares.get(r.stock_code, np.nan)
            row["근사시총"] = float(day0.iloc[0]) * sh if len(day0) and pd.notna(sh) else np.nan
        m20 = mk.loc[mk.index < r.event_date].tail(20)
        row["코스피_σ20"] = m20.std() if len(m20) >= 15 else np.nan
        out.append(row)
    m = pd.DataFrame(out)
    m["log_근사시총"] = np.log(m["근사시총"])
    return m


def financial_asof(ev: pd.DataFrame) -> pd.DataFrame:
    """사건일에 쓸 수 있었던 가장 최근 재무비율. 사용 시작 = 4가설 검정의 avail(다음 거래일 규칙 포함)."""
    r = pd.read_csv(D2.ROOT / "재무비율" / "재무비율_200.csv", dtype=str)
    for c in RATIO_COLS + ("재무위험상대점수",):
        r[c] = pd.to_numeric(r[c], errors="coerce")
    av = pd.read_csv(AVAIL, dtype=str)
    av["avail"] = pd.to_datetime(av["avail"])
    r = r[r["기간"].eq("연간")].merge(av.rename(columns={"year": "분석연도"})[["corp_code", "분석연도", "avail"]],
                                    on=["corp_code", "분석연도"], how="inner")
    r = r.sort_values("avail")[["corp_code", "avail", "분석연도", *RATIO_COLS, "재무위험상대점수"]]
    left = ev[["corp_code", "event_date"]].drop_duplicates().dropna().sort_values("event_date")
    j = pd.merge_asof(left, r, left_on="event_date", right_on="avail", by="corp_code",
                      direction="backward", allow_exact_matches=True)
    return j.rename(columns={"분석연도": "재무연도", "avail": "재무사용시작"})


def size_vars(ev: pd.DataFrame, mcap: pd.DataFrame) -> pd.DataFrame:
    """공시 크기 변수 — 사건의 첫 접수번호 기준. 값이 여럿이면 중앙값."""
    obs = D2.load_observations(
        fields=["revenue_ratio_pct", "issue_shares", "shares_before_issue", "treasury_budget",
                "equity_ratio_pct", "dividend_yield_pct"],
        rcept_nos=ev["rcept_no"].dropna().unique().tolist(), end=AS_OF)
    obs = obs[obs["snapshot_role"].isin(["current", "after"]) & obs["value_num"].notna()]
    wide = obs.groupby(["rcept_no", "field_id"])["value_num"].median().unstack()
    x = ev[["rcept_no", "stock_code", "event_date", "cell"]].merge(wide, left_on="rcept_no", right_index=True, how="left")
    x = x.merge(mcap[["stock_code", "event_date", "근사시총"]], on=["stock_code", "event_date"], how="left")
    base = x["cell"].str.split("_").str[0]

    def pick(prefix, col):
        pre = (prefix,) if isinstance(prefix, str) else prefix
        return x[col].where(base.isin(pre)) if col in x else np.nan

    out = pd.DataFrame({"rcept_no": x["rcept_no"], "cell": x["cell"]})
    out["계약_매출대비"] = pick("CON", "revenue_ratio_pct")
    if {"issue_shares", "shares_before_issue"} <= set(x):
        out["증자_희석률"] = (x["issue_shares"] / x["shares_before_issue"] * 100).where(base.eq("SEO"))
    if "treasury_budget" in x:
        out["자사주_시총대비"] = (x["treasury_budget"] / x["근사시총"] * 100).where(
            base.isin(SIZE_VARS["자사주_시총대비"][0]))
    out["자기자본대비"] = pick(SIZE_VARS["자기자본대비"][0], "equity_ratio_pct")
    out["시가배당률"] = pick("DIV", "dividend_yield_pct")
    eb = D2.load_earnings_basis()[["rcept_no", "change"]].rename(columns={"change": "영업이익_증감률"})
    out = out.merge(eb, on="rcept_no", how="left")
    out.loc[~base.eq("EARN").values, "영업이익_증감률"] = np.nan
    return out.drop(columns=["cell"]).drop_duplicates("rcept_no")


def build() -> pd.DataFrame:
    ev = D2.load_event_reactions(analysis_only=False)
    ev = ev[ev["실질"] & (ev["event_date"] <= pd.Timestamp(AS_OF))].copy()
    ev["rcept_no"] = ev["rcept_no_list"].map(_first_rcept)
    tt = D2.load_type_table()[["셀코드", "유형명", "대분류"]].drop_duplicates("셀코드")
    ev = ev.merge(tt, left_on="cell", right_on="셀코드", how="left").drop(columns=["셀코드"])
    comp = D2.load_companies()
    ev = ev.merge(comp[["stock_code", "induty_code"]], on="stock_code", how="left")
    ev["업종2"] = ev["induty_code"].astype(str).str[:2]
    ev["연도"] = ev["event_date"].dt.year
    mcap = market_controls(ev)
    ev = ev.merge(mcap, on=["stock_code", "event_date"], how="left")
    ev = ev.merge(financial_asof(ev), on=["corp_code", "event_date"], how="left")
    ev = ev.merge(size_vars(ev, mcap), on="rcept_no", how="left")
    assert (ev["재무사용시작"].isna() | (ev["재무사용시작"] <= ev["event_date"])).all(), "재무 누수"
    keep = ["stock_code", "corp_code", "firm", "event_date", "연도", "cell", "base", "유형명", "대분류", "업종2",
            "rcept_no", "기간", "겹침", "CAR", "깨끗한CAR",
            "사전CAR_5_1", "log_거래대금20", "코스피_σ20", "log_근사시총",
            "재무연도", "재무사용시작", *RATIO_COLS, "재무위험상대점수", *SIZE_VARS]
    return ev[[c for c in keep if c in ev]]


def coverage(ev: pd.DataFrame) -> str:
    """채움률·건수만. 반응(CAR) 값은 요약하지 않는다(사전등록 전)."""
    train = ev[ev["event_date"] < "2026-01-01"]
    lines = ["# N1 보조변수 채움률 (200개 기업, 반응 값 없음)", "",
             "**이 문서가 답하는 질문:** 사건마다 붙인 보조변수가 유형별로 몇 건이나 채워졌나 — 사전등록한 검정을 "
             "할 수 있는 크기인가? **반응(CAR)과의 관계는 여기서 보지 않는다**(ADR-032 초안 확정 전).", "",
             f"- 생성: `python src/analysis/advanced/n1_aux_dataset.py` · 기준일 {AS_OF}",
             f"- 사건(기업×공시일×세부유형, 결과 대상 유형): 전체 {len(ev):,} · 학습(2022~2025) {len(train):,} · "
             f"2026 {len(ev) - len(train):,}",
             "- 재무비율은 연간 보고서만, 사용 시작은 4가설 검정의 `재무비율_사용가능시점.csv`(다음 거래일 규칙)", "",
             "## 1. 공통 변수 채움률 (전체 사건)", "", "| 변수 | 채움 | 비율 |", "|---|---:|---:|"]
    for c in ["사전CAR_5_1", "log_거래대금20", "코스피_σ20", "log_근사시총", *RATIO_COLS, "재무위험상대점수"]:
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
              "| 유형 | 사건 | 겹침 없음 | 재무 채움 |", "|---|---:|---:|---:|"]
    g = train.groupby("유형명").agg(n=("cell", "size"), solo=("겹침", lambda s: int((~s).sum())),
                                   fin=("재무위험상대점수", lambda s: int(s.notna().sum())))
    for name, r in g[g["n"] >= 30].sort_values("n", ascending=False).iterrows():
        lines.append(f"| {name} | {r.n:,} | {r.solo:,} | {r.fin:,} |")
    lines += ["", "## 4. 읽는 법·한계", "",
              "- '근사 시가총액'은 사건일 종가 × 2026-10-30 주식 수다. 그 사이 증자·소각이 있었으면 어긋난다 — "
              "규모 통제로만 쓰고 결론 변수로 쓰지 않는다.",
              "- 공시 크기 변수는 드라이브 `data_parsed/`의 공시 표 값이다. 못 읽은 공시는 빈칸으로 두고 채움률로 보고한다.",
              "- 사건 하나에 공시가 여럿이면 첫 접수번호의 값을 쓴다."]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=None, help="사건 표를 쓸 폴더 (기본: <데이터 루트>/analysis_200)")
    a = ap.parse_args(argv)
    ev = build()
    out = Path(a.out) if a.out else D2.data_root_200() / "analysis_200"
    out.mkdir(parents=True, exist_ok=True)
    ev.to_csv(out / "n1_aux_events.csv", index=False, encoding="utf-8-sig")
    REPORT.write_text(coverage(ev), encoding="utf-8")
    print(f"사건 {len(ev):,} → {out / 'n1_aux_events.csv'}\n채움률 → {REPORT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
