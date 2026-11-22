"""
200개 기업 데이터셋 불러오기 — research/datasets_200/ 의 표를 키·형식을 맞춰 한 줄로 읽는다.

이 모듈이 답하는 질문
  - 에이전트가 "이 공시 유형은 과거에 주가가 어떻게 반응했나"에 답하려면 어떤 표를 어떻게 읽나?
  - 공시(접수번호) → 기업(corp_code·stock_code) → 유형 → 유형별 반응을 어떻게 잇나?

쓰는 법
    import sys; sys.path.insert(0, "src/agent")
    import datasets_200 as d2

    eff  = d2.load_type_effects(reliable_only=True)   # 유형별 깨끗한 효과 (결론용)
    disc = d2.load_disclosures()                       # 공시 77,270건 + 유형 + 기업 코드 + 공시 제목
    ev   = d2.load_event_reactions()                   # 사건별 깨끗한 CAR (사례·반응 범위용)
    d2.type_summary("BUY")                             # 유형 하나의 요약 dict (답변 조립용)

    python src/agent/datasets_200.py                   # 자기 점검: 파일·키·조인 확인

원칙
  - 키(corp_code 8자리, stock_code 6자리, rcept_no 14자리)는 문자열로 읽는다
  - 기업 조인은 corp_code, 주가 조인은 stock_code (ADR-013). 기업명으로 조인하지 않는다
  - 수익률 값은 소수다(0.0181 = 1.81%p). 화면에 낼 때 100을 곱한다
  - 계산은 하지 않는다. 이미 계산된 결과를 읽어 형식만 맞춘다(작업 철칙 2)
  - 데이터 설명: research/datasets_200/README.md
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2] / "research" / "datasets_200"
PANEL = ROOT / "기업_주가패널"
SEP = ROOT / "공시유형_주가반응분리"

KEY_DTYPES = {"corp_code": str, "stock_code": str, "rcept_no": str}


def _read(path: Path, **kw) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"{path} 없음 — research/datasets_200/README.md를 보고 리포를 최신으로 받으세요")
    return pd.read_csv(path, dtype=str, **kw)


def _to_bool(s: pd.Series) -> pd.Series:
    return s.astype(str).str.strip().str.lower().map({"true": True, "false": False})


# ---------------------------------------------------------------------------
# 기업·주가
# ---------------------------------------------------------------------------
def load_companies() -> pd.DataFrame:
    """200개 기업: stock_code, corp_code, name, rank_200(비금융 순위 1~200), kospi_rank(코스피 전체 순위),
    marcap(2026-10-30 시가총액, 원), induty_code, size_group(대형 1~50 / 중소형 51~200)."""
    mo = _read(PANEL / "market_of_200.csv")
    uni = _read(PANEL / "universe_200.csv")[["stock_code", "no", "mcap_rank", "marcap", "induty_code"]]
    out = mo.merge(uni, on="stock_code", how="left").rename(columns={"no": "rank_200", "mcap_rank": "kospi_rank"})
    for c in ("rank_200", "kospi_rank", "marcap"):
        out[c] = pd.to_numeric(out[c])
    out["size_group"] = out["rank_200"].map(lambda r: "대형 1~50" if r <= 50 else "중소형 51~200")
    return out.sort_values("rank_200").reset_index(drop=True)


def load_prices(stock_codes: list[str] | None = None) -> pd.DataFrame:
    """일별 수정주가 2021-11-01~2026-11-06. `halted`=거래량 0(거래정지)인 날 — 수익률 계산에서 결측으로 둔다(ADR-012)."""
    p = _read(PANEL / "prices_krx_200.csv")
    if stock_codes is not None:
        p = p[p["stock_code"].isin(set(stock_codes))]
    for c in ("close", "volume", "open", "high", "low"):
        p[c] = pd.to_numeric(p[c])
    p["date"] = pd.to_datetime(p["date"])
    p["halted"] = p["volume"] == 0
    return p.reset_index(drop=True)


def load_index(index_code: str = "KOSPI") -> pd.DataFrame:
    """지수 종가(date, close). KOSPI가 시장조정모형의 기준이다."""
    ix = _read(PANEL / "indices.csv")
    ix = ix[ix["index_code"] == index_code].copy()
    ix["date"] = pd.to_datetime(ix["date"])
    ix["close"] = pd.to_numeric(ix["close"])
    return ix[["date", "close"]].reset_index(drop=True)


def load_calendar() -> pd.Series:
    """거래일 달력."""
    return pd.to_datetime(_read(PANEL / "calendar.csv")["date"])


# ---------------------------------------------------------------------------
# 공시 유형
# ---------------------------------------------------------------------------
def load_type_table() -> pd.DataFrame:
    """유형(셀) 기준표: 셀코드, 대분류, 유형명, 셀설명, 예상부호, 역할(분석/통제), 판정규칙 …"""
    return _read(SEP / "유형분류" / "공시유형표_v3_200.csv")


def load_disclosures() -> pd.DataFrame:
    """공시 77,270건 한 표: 접수번호·접수일·기업 코드·공시 제목 + 유형(cell)과 그 설명.

    열: rcept_no, rcept_dt, corp_code, stock_code, corp_name, form, title, team_rule, is_subsidiary,
        base, cell, cell_basis, 대분류, 유형명, 셀설명, 예상부호, 역할, is_control, direction_undecided
    """
    lst = _read(SEP / "공시목록_200.csv").rename(columns={
        "접수번호": "rcept_no", "접수일": "rcept_dt", "기업": "corp_name", "서식": "form",
        "공시 제목": "title", "규칙": "team_rule", "자회사 공시": "is_subsidiary"})
    lst["is_subsidiary"] = _to_bool(lst["is_subsidiary"])
    cls = _read(SEP / "공시별_유형분류_200기업.csv")[["rcept_no", "base", "cell", "근거"]]
    cls = cls.rename(columns={"근거": "cell_basis"})
    out = lst.merge(cls, on="rcept_no", how="left", validate="one_to_one")
    mo = _read(PANEL / "market_of_200.csv")[["corp_code", "stock_code"]]
    out = out.merge(mo, on="corp_code", how="left")
    tt = load_type_table()[["셀코드", "대분류", "유형명", "셀설명", "예상부호", "역할"]]
    out = out.merge(tt, left_on="cell", right_on="셀코드", how="left").drop(columns="셀코드")
    out["is_control"] = out["cell"].str.startswith("CTL")
    out["direction_undecided"] = out["cell"].str.endswith("_?")
    out["rcept_dt"] = pd.to_datetime(out["rcept_dt"])
    cols = ["rcept_no", "rcept_dt", "corp_code", "stock_code", "corp_name", "form", "title",
            "team_rule", "is_subsidiary", "base", "cell", "cell_basis", "대분류", "유형명", "셀설명",
            "예상부호", "역할", "is_control", "direction_undecided"]
    return out[cols]


# ---------------------------------------------------------------------------
# 주가 반응
# ---------------------------------------------------------------------------
def load_type_effects(reliable_only: bool = False) -> pd.DataFrame:
    """유형별 분리된 주가반응(보고 대상 48개). 결론에는 `③효과`를 쓴다.

    reliable_only=True 이면 `보고 단계`가 ① 신뢰 높음(사건 50건+·검증 V1·V4 통과)인 34개만.
    ② 참고(30~49건)는 참고용, ③ 보류(검증 미통과)는 인용하지 않는다.
    """
    e = pd.read_csv(SEP / "분리된_주가반응_유형별.csv")
    e["보고단계_번호"] = e["보고 단계"].astype(str).str[0].map({"①": 1, "②": 2, "③": 3})
    if reliable_only:
        e = e[e["보고단계_번호"] == 1]
    return e.reset_index(drop=True)


def load_type_effects_all() -> pd.DataFrame:
    """80개 유형 전체(표본 부족·방향 미정 포함). 사건 30건 미만은 결론에 쓰지 않는다 — `보고방식` 열 참고."""
    return pd.read_csv(SEP / "근거" / "4_유형별_깨끗한효과.csv")


def load_event_reactions(analysis_only: bool = True) -> pd.DataFrame:
    """사건별 분리된 주가반응. 한 행 = 기업 × 사건일 × 유형.

    `CAR` = 관측 CAR(0,+1), `깨끗한CAR` = CAR − 겹친 다른 공시들의 몫 − 기준선.
    같은 기업·같은 날 공시가 여러 개면 유형마다 한 행씩 있다 — 날짜 단위로 세거나 더하지 않는다.
    analysis_only=True 이면 결과 대상 유형(실질)·분석 기간(2022-01~2026-08)만 남긴다.
    """
    ev = _read(SEP / "분리된_주가반응_사건별.csv")
    for c in ("실질", "기간", "겹침", "겹침_엄격"):
        ev[c] = _to_bool(ev[c])
    for c in ("CAR", "깨끗한CAR"):
        ev[c] = pd.to_numeric(ev[c])
    ev = ev.rename(columns={"var": "추정변수"})  # 회귀에서 이 사건을 맡은 변수 이름(분산 아님)
    ev["event_date"] = pd.to_datetime(ev["event_date"])
    if analysis_only:
        ev = ev[ev["실질"] & ev["기간"]]
    mo = _read(PANEL / "market_of_200.csv")[["stock_code", "corp_code"]]
    ev = ev.merge(mo, on="stock_code", how="left")
    ev["rcept_no_list"] = ev["rcept_nos"].fillna("").str.split(r"[;,|]\s*")
    return ev.reset_index(drop=True)


def type_summary(cell: str) -> dict:
    """유형 하나의 요약 — 에이전트 답변 조립용. 수치는 %p로 바꿔 준다.

    반환: cell, 유형명, 셀설명, 예상부호, 사건수, 효과_pp(③), se_pp, q, 유의성, 보고단계, 인용가능,
          단순평균_pp(①), 단독평균_pp(②), 깨끗한CAR_분위(사건별 10·50·90%, %p). 보고 대상이 아니면 사유만.
    """
    e = load_type_effects()
    row = e[e["셀코드"] == cell]
    if row.empty:
        allx = load_type_effects_all()
        r = allx[allx["셀코드"] == cell]
        why = "유형표에 없는 코드" if r.empty else f"보고 대상 아님({r.iloc[0].get('보고방식')}, 사건 {r.iloc[0].get('사건수')}건)"
        return {"cell": cell, "인용가능": False, "사유": why}
    r = row.iloc[0]
    ev = load_event_reactions()
    q = ev.loc[ev["cell"] == cell, "깨끗한CAR"].dropna().quantile([0.1, 0.5, 0.9]) * 100
    return {
        "cell": cell, "유형명": r["유형명"], "셀설명": r["셀설명"], "예상부호": r["예상부호"],
        "사건수": int(r["사건수"]), "효과_pp": round(float(r["③효과"]) * 100, 2), "se_pp": round(float(r["③SE"]) * 100, 2),
        "q": round(float(r["③경험적q(BH)"]), 3), "유의성": r["유의성"], "보고단계": r["보고 단계"],
        "인용가능": int(r["보고단계_번호"]) == 1,
        "단순평균_pp": round(float(r["①단순평균"]) * 100, 2), "단독평균_pp": round(float(r["②깨끗한표본평균"]) * 100, 2),
        "깨끗한CAR_분위_pp": {f"p{int(k*100)}": round(float(v), 2) for k, v in q.items()},
    }


# ---------------------------------------------------------------------------
# 구조화 파싱 (드라이브 data_parsed/, 2026-11-22 추가) — 리포가 아니라 데이터 루트에 있다
#   python src/pipeline/fetch_data.py --set core 로 받는다. 위치: <데이터 루트>/data_parsed/
# ---------------------------------------------------------------------------
PARSED_DIR = "data_parsed"
# 기본 상한 = 잠금 홀드아웃 직전일. 2026-07-01~08-31은 열람 금지(eval/locked_holdout/README.md, ADR-026·028)이고
# 2026-09 이후는 분석 기간 밖(CLAUDE.md 분석 상한 2026-08-31). 잠금 평가 때만 end=None으로 연다.
ANALYSIS_END = "2026-06-30"
# 남의 PC 절대경로가 들어 있는 열 — 화면·답변에 쓸 일이 없어 기본으로 뺀다
_LOCAL_PATH_COLS = ("raw_path",)


def _parsed_path(name: str) -> Path:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))
    from paths import data_file
    try:
        return data_file(PARSED_DIR, name)
    except FileNotFoundError as e:
        raise FileNotFoundError(f"{e}\n  받는 법: python src/pipeline/fetch_data.py --set core "
                                f"--only {PARSED_DIR}/{name}") from None


def _cut(df: pd.DataFrame, end: str | None) -> pd.DataFrame:
    return df if end is None else df[df["published_date"] <= end]


def load_parsed_filings(end: str | None = ANALYSIS_END, in_scope_only: bool = False) -> pd.DataFrame:
    """공시 메타 85,915건(200개 기업, 2022-01-03~2026-11-18). 한 행 = 접수번호.

    `parse_status`: structured(항목값 추출) / partial / evidence_only(원문 근거만) / out_of_scope(파싱 대상 아님).
    `stage`·`initial_rcept_no`·`previous_rcept_no`로 정정공시를 원공시에 잇는다.
    end: 이 날짜 이후 공시를 버린다(기본 2026-06-30 — 잠금 홀드아웃 직전). 잠금 평가 때만 None으로 연다.
    """
    f = _read(_parsed_path("filings.csv"))
    f = f.drop(columns=[c for c in _LOCAL_PATH_COLS if c in f.columns])
    if in_scope_only:
        f = f[f["parse_status"] != "out_of_scope"]
    return _cut(f, end).reset_index(drop=True)


def load_observations(fields: list[str] | None = None, rcept_nos: list[str] | None = None,
                      end: str | None = ANALYSIS_END, observed_only: bool = True) -> pd.DataFrame:
    """공시에서 뽑은 항목값 52.9만 행. 한 행 = 접수번호 × 항목(field_id) × 맥락.

    field_id 예: contract_amount·revenue_ratio_pct(공급계약), sales·operating_profit(잠정실적),
    holdings·holding_pct(지분), dividend_per_share(배당), treasury_shares(자사주).
    `snapshot_role`: current / before / after / delta. `value_status`가 observed가 아니면 값이 확정되지 않았다.
    160MB라 조각으로 읽으며 거른다(CLAUDE.md: 큰 파일은 통째로 읽지 않는다).
    """
    fs, rs, out = (set(fields) if fields else None), (set(rcept_nos) if rcept_nos else None), []
    for ch in pd.read_csv(_parsed_path("observations.csv"), dtype=str, chunksize=200_000):
        if fs is not None:
            ch = ch[ch["field_id"].isin(fs)]
        if rs is not None:
            ch = ch[ch["rcept_no"].isin(rs)]
        if observed_only:
            ch = ch[ch["value_status"] == "observed"]
        out.append(_cut(ch, end))
    o = pd.concat(out, ignore_index=True)
    o["value_num"] = pd.to_numeric(o["value"], errors="coerce")  # 날짜·문자 항목은 NaN
    return o


def load_changes(end: str | None = ANALYSIS_END) -> pd.DataFrame:
    """정정공시의 항목별 정정 전·후 값(before_value / after_value). 한 행 = 정정 항목."""
    return _cut(_read(_parsed_path("changes.csv")), end).reset_index(drop=True)


def load_review() -> pd.DataFrame:
    """사람이 더 봐야 하는 공시 목록(연결 미확정·원문 미확보 등). 답변 근거로 쓰기 전에 거른다.
    `detail`의 남의 PC 경로는 `<local>`로 가린다."""
    r = _read(_parsed_path("review.csv"))
    r["detail"] = r["detail"].str.replace(r"\\\\\?\\C:\\Users\\[^\\]+", "<local>", regex=True)
    return r


def _check_parsed() -> None:
    try:
        f = load_parsed_filings(end=None)
    except FileNotFoundError:
        print("data_parsed/ 없음 — 구조화 파싱 점검 건너뜀 (fetch_data.py --set core)")
        return
    d = load_disclosures()
    assert f["rcept_no"].is_unique and f["rcept_no"].str.len().eq(14).all()
    assert f["corp_code"].nunique() == 200
    miss = int((~d["rcept_no"].isin(f["rcept_no"])).sum())
    late = int((f["published_date"] > ANALYSIS_END).sum())
    print(f"구조화 파싱 공시 {len(f):,}건 · 유형분류 공시 중 빠진 것 {miss} · 잠금·분석 밖(2026-07 이후) {late:,}건(기본 제외)")
    print("  parse_status", f["parse_status"].value_counts().to_dict())
    assert miss == 0


def _self_check() -> None:
    c = load_companies()
    assert len(c) == 200 and c["stock_code"].str.len().eq(6).all() and c["corp_code"].str.len().eq(8).all()
    p = load_prices()
    assert p["stock_code"].nunique() == 200
    d = load_disclosures()
    assert d["rcept_no"].str.len().eq(14).all() and d["rcept_no"].is_unique
    miss_cell = d["cell"].isna().sum()
    miss_stock = d["stock_code"].isna().sum()
    e = load_type_effects()
    ev = load_event_reactions()
    print(f"기업 {len(c)} · 주가 {len(p):,}행 {p['date'].min().date()}~{p['date'].max().date()} · 거래정지일 {int(p['halted'].sum())}")
    print(f"공시 {len(d):,}건 · 유형 없음 {miss_cell} · stock_code 못 붙임 {miss_stock} · 통제 {int(d['is_control'].sum()):,} · 방향 미정 {int(d['direction_undecided'].sum())}")
    print(f"유형별 {len(e)}개 (① {int((e['보고단계_번호']==1).sum())} · ② {int((e['보고단계_번호']==2).sum())} · ③ {int((e['보고단계_번호']==3).sum())})")
    print(f"사건별(분석 대상) {len(ev):,}행 · 유형 {ev['cell'].nunique()} · corp_code 못 붙임 {int(ev['corp_code'].isna().sum())}")
    print("예) type_summary('BUY') =", type_summary("BUY"))
    assert miss_cell == 0 and miss_stock == 0 and ev["corp_code"].notna().all()
    _check_parsed()
    print("자기 점검 통과")


if __name__ == "__main__":
    _self_check()
