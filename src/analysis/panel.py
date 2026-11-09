"""
주가 패널 로더 — 팀 제출 CSV → 이벤트 스터디 입력(sret·mret·calendar).

이 모듈이 답하는 질문
  - 승문님 `주가.csv`를 `abnormal_returns`에 바로 넣을 수 있는 형태로 어떻게 읽나?
  - 티커 앞자리 0이 빠진 파일을 어떻게 복구하고, 복구가 됐는지 어떻게 확인하나?
  - 조인이 조용히 깨졌을 때 어떻게 **멈추게** 하나?

사용 예
  import sys; sys.path.insert(0, "src/analysis")
  from panel import load_price_panel, load_universe, normalize_code

  p = load_price_panel("data/market/주가.csv", expect_n=50, end="2026-10-31")
  print(p.report)                      # 복구·범위·탈락을 사람이 읽는 형태로
  ar = abnormal_returns(events, p.sret, p.mret, market_of=p.market_of)

  u = load_universe("data/market/기업.csv")
  p = load_price_panel("data/market/주가.csv", expect_codes=u["stock_code"])  # 유니버스와 대조

주의
  - **원본 CSV는 고치지 않는다**(철칙 5). 복구는 읽는 시점에만 한다. 근거: ADR-007
  - `dtype=str`로 읽지 않으면 복구할 수 없다. pandas가 이미 숫자로 바꾼 뒤이기 때문이다
  - `expect_n`·`expect_codes`와 어긋나면 **예외를 던진다.** 티커 손상은 에러를 내지 않고
    기업을 조용히 탈락시키므로, 소리 나게 만드는 장치가 필요하다
  - 분석 상한은 2026-10-31이다(ADR-003). 패널에는 11월 데이터가 있으므로 `end`로 자른다
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

try:
    from event_study import stock_returns
except ImportError:  # 패키지로 import할 때
    from .event_study import stock_returns

# 분석 상한 - 공시는 2026년 반기보고서까지, 주가는 2026-10까지 쓴다 (ADR-003)
ANALYSIS_END = "2026-10-31"

# 팀 제출 CSV의 한글 열 이름 → 표준 이름
PRICE_COLS = {"날짜": "date", "티커": "stock_code", "종목명": "name", "종가": "close"}
UNIVERSE_COLS = {"티커": "stock_code", "종목명": "name", "다트고유번호": "corp_code",
                 "시가총액": "market_cap", "순위": "rank"}
# 지수 열 접두사 → mret의 열 이름
INDEX_COLS = {"코스피_종가": "KOSPI", "코스닥_종가": "KOSDAQ"}


def normalize_code(s, width: int = 6, *, name: str = "code") -> pd.Series:
    """키 열을 고정 자릿수 문자열로 복구한다. `000150` → `150`으로 깨진 것을 되돌린다.

    엑셀이나 `dtype` 없는 `read_csv`가 키를 숫자로 읽으면 앞자리 0이 사라진다.
    `150`, `150.0`, `150.00` 모두 `000150`으로 되돌린다. 자릿수를 **넘는** 값은
    복구가 아니라 다른 문제(열을 잘못 골랐거나 데이터가 섞였다)이므로 예외를 던진다.

    `00088K`(한화3우B)처럼 영문이 섞인 종목코드도 zfill이 올바르게 처리한다."""
    v = pd.Series(s).astype("string").str.strip()
    v = v.replace({"nan": pd.NA, "None": pd.NA, "<NA>": pd.NA, "": pd.NA})
    # 숫자로 읽혀 150.0 꼴이 된 경우 - 소수부가 0일 때만 떼낸다
    v = v.str.replace(r"^(\d+)\.0+$", r"\1", regex=True)
    long = sorted({x for x in v.dropna().tolist() if len(x) > width})
    if long:
        raise ValueError(
            f"{name}: {width}자리를 넘는 값이 {len(long)}종 있습니다 - 앞자리 0 복구로 고칠 수 없습니다. "
            f"열을 잘못 골랐거나 데이터가 섞였는지 확인하세요. 예: {long[:5]}")
    return v.str.zfill(width)


def code_health(s, width: int = 6) -> dict:
    """키 열의 자릿수 분포와 손상 건수. 복구 **전에** 상태를 기록하는 데 쓴다."""
    v = pd.Series(s).astype("string").str.strip()
    nz = v.dropna()
    lens = nz.str.len()
    return {"행": int(len(v)), "빈값": int(v.isna().sum()),
            "자릿수분포": {int(k): int(n) for k, n in sorted(lens.value_counts().items())},
            "손상행": int((lens < width).sum()), "고유값": int(nz.nunique())}


@dataclass
class PricePanel:
    """이벤트 스터디에 바로 넣을 수 있는 주가 패널."""
    prices: pd.DataFrame          # long: date, stock_code, close
    sret: pd.DataFrame            # 날짜 × 종목 일간 수익률
    mret: pd.DataFrame            # 날짜 × 지수 일간 수익률 (KOSPI, KOSDAQ)
    calendar: pd.DatetimeIndex    # 거래일 달력 - assign_event_dates에 넘긴다
    codes: list = field(default_factory=list)
    market_of: dict | None = None  # stock_code → 지수 열 이름. None이면 mret 첫 열 사용
    report: str = ""

    def __str__(self) -> str:
        return self.report


def load_universe(path: str, *, code_col: str = "티커", expect_n: int | None = None) -> pd.DataFrame:
    """기업 목록 CSV를 읽어 `stock_code`(6자리)·`corp_code`(8자리)를 표준화한다."""
    df = pd.read_csv(path, dtype=str, encoding="utf-8-sig").rename(columns=UNIVERSE_COLS)
    key = UNIVERSE_COLS.get(code_col, code_col)
    df["stock_code"] = normalize_code(df[key], 6, name="stock_code")
    if "corp_code" in df:
        df["corp_code"] = normalize_code(df["corp_code"], 8, name="corp_code")
    if expect_n is not None and df["stock_code"].nunique() != expect_n:
        raise ValueError(f"유니버스 종목 수가 {df['stock_code'].nunique()}개입니다 (기대 {expect_n}개): {path}")
    return df


def load_price_panel(
    path: str,
    *,
    expect_n: int | None = None,
    expect_codes=None,
    start: str | None = None,
    end: str | None = None,
    market_of: dict | None = None,
    log_returns: bool = False,
) -> PricePanel:
    """주가 CSV → `PricePanel`. 티커를 복구하고, 복구됐는지 확인하고, 안 되면 멈춘다.

    expect_n     기대 종목 수. 다르면 예외. 손상된 티커를 조용히 넘기지 않기 위한 장치
    expect_codes 기대 종목코드 목록(유니버스). 교집합이 전부가 아니면 예외
    start, end   분석 구간. end는 ANALYSIS_END(2026-10-31)로 주는 것이 기본 (ADR-003)
    market_of    stock_code → "KOSPI"/"KOSDAQ". 없으면 None (mret 첫 열이 쓰인다)
    """
    raw = pd.read_csv(path, dtype=str, encoding="utf-8-sig")
    df = raw.rename(columns=PRICE_COLS)
    for need in ("date", "stock_code", "close"):
        if need not in df:
            raise ValueError(f"필요한 열이 없습니다: {need}. 가진 열: {list(raw.columns)[:12]}")

    lines = [f"주가 패널: {path}"]

    # --- 1. 티커 복구 -------------------------------------------------------
    before = code_health(df["stock_code"], 6)
    df["stock_code"] = normalize_code(df["stock_code"], 6, name="stock_code")
    after = code_health(df["stock_code"], 6)
    lines.append(f"  티커 복구: 손상 {before['손상행']:,}/{before['행']:,}행 "
                 f"(자릿수 {before['자릿수분포']}) → 복구 후 손상 {after['손상행']}행, "
                 f"고유 종목 {after['고유값']}개")
    if after["손상행"]:
        raise ValueError(f"복구 후에도 6자리 미만 티커가 {after['손상행']}행 남았습니다")

    # --- 2. 날짜·수치 변환 --------------------------------------------------
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    if df["date"].isna().any():
        raise ValueError(f"날짜를 못 읽은 행이 {int(df['date'].isna().sum())}건 있습니다")
    df["close"] = pd.to_numeric(df["close"].str.replace(",", "", regex=False), errors="coerce")
    n_bad = int(df["close"].isna().sum())
    if n_bad:
        lines.append(f"  종가 결측·숫자변환 실패 {n_bad:,}행 - 수익률에서 NaN으로 처리됩니다")

    # --- 3. 구간 자르기 (수익률 계산 전에 자른다) ---------------------------
    full_max = df["date"].max()
    if start:
        df = df[df["date"] >= pd.Timestamp(start)]
    if end:
        df = df[df["date"] <= pd.Timestamp(end)]
    elif full_max > pd.Timestamp(ANALYSIS_END):
        lines.append(f"  [주의] {ANALYSIS_END} 이후 데이터가 있습니다(최대 {full_max:%Y-%m-%d}). "
                     f"분석에는 end='{ANALYSIS_END}'로 자르세요 (ADR-003)")
    if df.empty:
        raise ValueError(f"구간을 자르니 데이터가 없습니다: start={start}, end={end}")
    lines.append(f"  구간: {df['date'].min():%Y-%m-%d} ~ {df['date'].max():%Y-%m-%d}, "
                 f"거래일 {df['date'].nunique():,}일, {len(df):,}행")

    # --- 4. 유니버스 대조 ---------------------------------------------------
    codes = sorted(df["stock_code"].dropna().unique())
    if expect_codes is not None:
        want = set(normalize_code(pd.Series(list(expect_codes)), 6, name="expect_codes").dropna())
        missing, extra = sorted(want - set(codes)), sorted(set(codes) - want)
        lines.append(f"  유니버스 대조: 기대 {len(want)}개 중 {len(want & set(codes))}개 매칭")
        if missing or extra:
            raise ValueError(
                f"유니버스와 주가 패널이 어긋납니다 - 주가에 없는 종목 {len(missing)}개{missing[:5]}, "
                f"유니버스에 없는 종목 {len(extra)}개{extra[:5]}. "
                f"티커 복구가 됐는데도 어긋나면 기업 목록 자체가 다릅니다(현황.md 6절)")
    if expect_n is not None and len(codes) != expect_n:
        raise ValueError(f"종목 수가 {len(codes)}개입니다 (기대 {expect_n}개). "
                         f"분석을 진행하지 마세요 - 기업이 조용히 탈락했을 수 있습니다")

    # --- 5. 수익률과 지수 ---------------------------------------------------
    prices = df[["date", "stock_code", "close"]].copy()
    sret = stock_returns(prices, key="stock_code", log=log_returns)

    idx_src = {c: n for c, n in INDEX_COLS.items() if c in raw.columns}
    if not idx_src:
        raise ValueError(f"지수 열이 없습니다. 기대: {list(INDEX_COLS)}. 가진 열: {list(raw.columns)}")
    wide = (df.assign(**{n: pd.to_numeric(df[c].str.replace(",", "", regex=False), errors="coerce")
                         for c, n in idx_src.items()})
              .groupby("date")[list(idx_src.values())].first().sort_index())
    mret = wide.pct_change(fill_method=None)
    lines.append(f"  지수: {', '.join(mret.columns)} / 종목 수익률 {sret.shape[1]}개 종목 × {sret.shape[0]}일")

    if market_of is None:
        lines.append("  [확인 필요] 시장 구분(코스피/코스닥)이 패널에 없습니다. market_of를 주지 않으면 "
                     f"전 종목에 {mret.columns[0]}가 쓰입니다 - universe의 corp_cls로 매핑을 만들어 넘기세요")
    else:
        market_of = {normalize_code(pd.Series([k]), 6)[0]: v for k, v in market_of.items()}
        unknown = sorted(set(codes) - set(market_of))
        if unknown:
            raise ValueError(f"market_of에 없는 종목 {len(unknown)}개: {unknown[:5]}")

    return PricePanel(prices=prices, sret=sret, mret=mret, calendar=sret.index,
                      codes=codes, market_of=market_of, report="\n".join(lines))


def load_standard_panel(
    market_dir: str,
    *,
    expect_n: int | None = None,
    expect_codes=None,
    start: str | None = None,
    end: str | None = ANALYSIS_END,
    log_returns: bool = False,
) -> PricePanel:
    """표준 형식 폴더(`market/`) → `PricePanel`. **주가 분석 입력의 정본 로더다(ADR-011).**

    `market_collect.py build` 또는 `market_convert.py`가 만든 파일을 읽는다.

        prices.csv    date, stock_code, close  (필수)
        indices.csv   date, index_code, close  (필수)
        market_of.csv stock_code, market       (있으면 시장 구분을 채운다)

    `load_price_panel`과 같은 멈춤 장치를 쓴다 — 티커를 복구하고, 유니버스와 어긋나면
    예외를 던지고, `end`로 분석 상한을 자른다. 변환기에서 이미 검사했더라도 **읽는
    시점에 다시 검사한다.** 중간 파일이 손으로 수정됐을 수 있기 때문이다.

    `load_price_panel`(원본 `주가.csv`를 직접 읽는 쪽)은 교차 검증용으로 남겨 둔다.
    두 경로는 같은 값을 준다(2026-11-09 대조: 61,150셀 최대 절대차 0).
    """
    mkt = Path(market_dir)
    ppath, ipath = mkt / "prices.csv", mkt / "indices.csv"
    for p in (ppath, ipath):
        if not p.exists():
            raise FileNotFoundError(
                f"{p} 가 없습니다. market_convert.py 또는 market_collect.py build를 먼저 돌리세요")

    lines = [f"표준 주가 패널: {mkt}"]
    df = pd.read_csv(ppath, dtype=str, encoding="utf-8-sig").rename(columns=PRICE_COLS)
    for need in ("date", "stock_code", "close"):
        if need not in df:
            raise ValueError(f"prices.csv에 필요한 열이 없습니다: {need}. 가진 열: {list(df.columns)[:12]}")

    # --- 1. 티커 복구 (중간 파일도 손으로 고쳐졌을 수 있다) -----------------
    before = code_health(df["stock_code"], 6)
    df["stock_code"] = normalize_code(df["stock_code"], 6, name="stock_code")
    after = code_health(df["stock_code"], 6)
    lines.append(f"  티커: 손상 {before['손상행']:,}/{before['행']:,}행 → 복구 후 {after['손상행']}행, "
                 f"고유 종목 {after['고유값']}개")
    if after["손상행"]:
        raise ValueError(f"복구 후에도 6자리 미만 티커가 {after['손상행']}행 남았습니다")

    # --- 2. 날짜·수치 --------------------------------------------------------
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    if df["date"].isna().any():
        raise ValueError(f"prices.csv에서 날짜를 못 읽은 행이 {int(df['date'].isna().sum())}건 있습니다")
    df["close"] = pd.to_numeric(df["close"].str.replace(",", "", regex=False), errors="coerce")
    n_bad = int(df["close"].isna().sum())
    if n_bad:
        lines.append(f"  종가 결측·숫자변환 실패 {n_bad:,}행 - 수익률에서 NaN으로 처리됩니다")

    # --- 3. 구간 자르기 (수익률 계산 전) ------------------------------------
    full_max = df["date"].max()
    if start:
        df = df[df["date"] >= pd.Timestamp(start)]
    if end:
        df = df[df["date"] <= pd.Timestamp(end)]
        if full_max > pd.Timestamp(end):
            lines.append(f"  상한 {end} 적용 (원본 최대 {full_max:%Y-%m-%d}) - ADR-003")
    elif full_max > pd.Timestamp(ANALYSIS_END):
        lines.append(f"  [주의] {ANALYSIS_END} 이후 데이터가 있습니다(최대 {full_max:%Y-%m-%d}). "
                     f"분석에는 end='{ANALYSIS_END}'로 자르세요 (ADR-003)")
    if df.empty:
        raise ValueError(f"구간을 자르니 데이터가 없습니다: start={start}, end={end}")
    lines.append(f"  구간: {df['date'].min():%Y-%m-%d} ~ {df['date'].max():%Y-%m-%d}, "
                 f"거래일 {df['date'].nunique():,}일, {len(df):,}행")

    # --- 4. 유니버스 대조 ---------------------------------------------------
    codes = sorted(df["stock_code"].dropna().unique())
    if expect_codes is not None:
        want = set(normalize_code(pd.Series(list(expect_codes)), 6, name="expect_codes").dropna())
        missing, extra = sorted(want - set(codes)), sorted(set(codes) - want)
        lines.append(f"  유니버스 대조: 기대 {len(want)}개 중 {len(want & set(codes))}개 매칭")
        if missing or extra:
            raise ValueError(
                f"유니버스와 주가 패널이 어긋납니다 - 주가에 없는 종목 {len(missing)}개{missing[:5]}, "
                f"유니버스에 없는 종목 {len(extra)}개{extra[:5]}")
    if expect_n is not None and len(codes) != expect_n:
        raise ValueError(f"종목 수가 {len(codes)}개입니다 (기대 {expect_n}개). "
                         f"분석을 진행하지 마세요 - 기업이 조용히 탈락했을 수 있습니다")

    # --- 5. 수익률과 지수 ---------------------------------------------------
    prices = df[["date", "stock_code", "close"]].copy()
    sret = stock_returns(prices, key="stock_code", log=log_returns)

    ix = pd.read_csv(ipath, dtype=str, encoding="utf-8-sig")
    for need in ("date", "index_code", "close"):
        if need not in ix:
            raise ValueError(f"indices.csv에 필요한 열이 없습니다: {need}. 가진 열: {list(ix.columns)[:12]}")
    ix["date"] = pd.to_datetime(ix["date"], errors="coerce")
    ix["close"] = pd.to_numeric(ix["close"].str.replace(",", "", regex=False), errors="coerce")
    ix = ix[ix["date"].between(prices["date"].min(), prices["date"].max())]
    mret = stock_returns(ix.rename(columns={"index_code": "k"}), key="k", log=log_returns)
    lines.append(f"  지수: {', '.join(mret.columns)} / 종목 수익률 "
                 f"{sret.shape[1]}개 종목 × {sret.shape[0]}일")

    # --- 6. 시장 구분 -------------------------------------------------------
    market_of = None
    mopath = mkt / "market_of.csv"
    if mopath.exists():
        mo = pd.read_csv(mopath, dtype=str, encoding="utf-8-sig")
        mcol = "market" if "market" in mo.columns else None
        if mcol:
            mo["stock_code"] = normalize_code(mo["stock_code"], 6, name="stock_code")
            market_of = dict(zip(mo["stock_code"], mo[mcol]))
            unknown = sorted(set(codes) - set(market_of))
            if unknown:
                raise ValueError(f"market_of.csv에 없는 종목 {len(unknown)}개: {unknown[:5]}")
            lines.append(f"  시장 구분: {mopath.name}에서 {len(market_of)}종목")
    if market_of is None:
        lines.append("  [확인 필요] market_of.csv가 없어 시장 구분을 못 채웠습니다. "
                     f"전 종목에 {mret.columns[0]}가 쓰입니다")

    return PricePanel(prices=prices, sret=sret, mret=mret, calendar=sret.index,
                      codes=codes, market_of=market_of, report="\n".join(lines))


def check_join(left, right, *, width: int = 6, left_name: str = "left",
               right_name: str = "right", raise_on_miss: bool = True) -> dict:
    """두 키 집합을 복구한 뒤 대조한다. 조인 전에 불러 조용한 실패를 막는다.

    반환: 매칭·좌측단독·우측단독 개수와 목록. `raise_on_miss`면 어긋나는 즉시 예외."""
    L = set(normalize_code(pd.Series(list(left)), width, name=left_name).dropna())
    R = set(normalize_code(pd.Series(list(right)), width, name=right_name).dropna())
    out = {"매칭": len(L & R), f"{left_name}만": sorted(L - R), f"{right_name}만": sorted(R - L)}
    if raise_on_miss and (L - R or R - L):
        raise ValueError(f"키가 어긋납니다 - 매칭 {len(L & R)}개 / "
                         f"{left_name}만 {len(L - R)}개 / {right_name}만 {len(R - L)}개")
    return out
