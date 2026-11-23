# -*- coding: utf-8 -*-
"""200개 기업 재무비율·재무위험 상대점수 — 공시 EZ 화면용 로더와 쉬운 말 설명.

이 문서가 답하는 질문
  - 공시가 나온 그날, 그 회사의 재무 체력은 어땠나? (그날까지 공개된 보고서 기준만 — 미래 정보 누수 금지, 철칙 1)
  - "삼성전자 재무비율 알려줘", "재무위험 높은 기업은?" 같은 질문에 무엇으로 답하나?

정본: `_workspace/200개기업_재무비율_위험점수_최종.xlsx` '전체 연도 상세' 시트(김기열 정리, 2026-11-23).
  - 2023~2025 연간 + 2026 상반기, 6개 비율(영업이익률·매출성장률·부채/총자산·유동비율·영업현금흐름/총자산·현금성자산/총자산)
  - 위험백분위(0~100, 높을수록 표본 안 상대 위험 신호가 큼) · 재무위험상대점수(6개 평균) · 위험순위(1위 = 점수 최고)
  - 계산은 엑셀이 정본이다. 여기서는 읽어서 보여 주기만 한다(철칙 2).
언제부터 쓸 수 있나: 엑셀 '원문링크'가 가리키는 보고서의 접수일 다음 날부터(같은 날은 접수 시각이 없어 뺀다 —
  final_financials.snapshot과 같은 규칙). 목록에 그 보고서가 없으면 같은 기간 사업·반기보고서 제목으로 찾고,
  그래도 없으면 늦게 잡는다(연간 Y+1-04-01, 상반기 Y-09-01) — 빨리 잡아 누수가 생기는 쪽을 피한다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import pandas as pd

REPO = Path(__file__).resolve().parents[2]
SOURCE_GLOB = "_workspace/*재무비율_위험점수*.xlsx"
SHEET, HEADER = "전체 연도 상세", 5

class Ratio(NamedTuple):
    col: str        # 엑셀 열 = 화면 이름(원래 재무비율 이름 그대로, 2026-11-23 팀 결정)
    meaning: str    # 한 줄 뜻
    risk_col: str   # 위험 백분위 열
    formula: str    # 산식 — 엑셀 '읽는 방법과 산식' 시트 그대로(test_financial_ratios가 대조)
    better: str     # 일반적으로 좋은 방향: '높을수록' · '낮을수록'


RATIOS = (
    Ratio("영업이익률", "본업에서 이익을 많이 남김", "영업이익률_위험백분위",
          "영업이익 ÷ 동기간 매출액 ×100", "높을수록"),
    Ratio("매출성장률", "매출이 빠르게 성장함", "매출성장률_위험백분위",
          "(매출액−전년 동기간 매출액) ÷ 전년 동기간 매출액 ×100", "높을수록"),
    Ratio("부채/총자산", "자산 대비 부채 부담이 작음", "부채/총자산_위험백분위",
          "기말 부채총계 ÷ 기말 총자산 ×100", "낮을수록"),
    Ratio("유동비율", "단기 부채를 갚을 여력이 큼", "유동비율_위험백분위",
          "기말 유동자산 ÷ 기말 유동부채 ×100", "높을수록"),
    Ratio("영업현금흐름/총자산", "자산 대비 영업현금을 많이 창출함", "영업현금흐름/총자산_위험백분위",
          "영업현금흐름 × 연환산배수 ÷ 평균총자산 ×100", "높을수록"),
    Ratio("현금성자산/총자산", "보유 현금의 완충 여력이 큼", "현금성자산/총자산_위험백분위",
          "기말 현금및현금성자산 ÷ 기말 총자산 ×100", "높을수록"),
)
# '의미'는 좋은 방향일 때의 뜻이다(예: 부채/총자산이 낮을수록 '자산 대비 부채 부담이 작음').
FORMULA_NOTE = ("2026년 상반기 영업현금흐름은 6개월치를 1년치로 맞추려고 ×2 했어요(연환산). 평균총자산은 2025년 말과 2026년 6월 말의 평균이에요. "
                "연결재무제표를 먼저 쓰고, 없는 기간은 별도재무제표를 썼어요.")
SCORE_NOTE = ("재무위험 상대점수는 200개 기업 안에서 6개 비율의 위험 순위를 평균한 값(0~100)이에요. "
              "실제 부도 확률이 아니고, 업종 차이도 조정하지 않았어요.")


class RatioDataError(RuntimeError):
    pass


@dataclass(frozen=True)
class Snapshot:
    stock: str
    name: str
    year: int
    period: str            # 연간 · 상반기 · 첫 결산 8개월
    basis: str             # CFS(연결) · OFS(별도)
    values: dict           # 비율 열 → float | None (단위 %)
    risk: dict             # 비율 열 → 위험백분위 float | None
    score: float | None
    rank: int | None
    peers: int | None
    available: str         # 이 값을 쓸 수 있게 된 날(보고서 접수일)
    link: str

    @property
    def period_end(self) -> str:
        """재무상태표 기준일 — 연간은 12월 말, 상반기는 6월 말(12월 결산 기준)."""
        return f"{self.year}-06-30" if self.period == "상반기" else f"{self.year}-12-31"

    @property
    def label(self) -> str:
        return f"{self.year}년 {'상반기' if self.period == '상반기' else '연간'}"


def source() -> Path | None:
    hits = sorted(REPO.glob(SOURCE_GLOB))
    return hits[-1] if hits else None


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(v) else v


@lru_cache(maxsize=2)
def _read(path: Path, mtime: int) -> pd.DataFrame:
    d = pd.read_excel(path, sheet_name=SHEET, header=HEADER, dtype=str)
    d = d[d["종목코드"].fillna("").str.fullmatch(r"\d{6}")].copy()
    d["분석연도"] = d["분석연도"].astype(int)
    return d.reset_index(drop=True)


def table() -> pd.DataFrame:
    path = source()
    if path is None:
        raise RatioDataError("재무비율 엑셀(_workspace/200개기업_재무비율_위험점수_최종.xlsx)이 없어요. git pull 해 주세요.")
    return _read(path, path.stat().st_mtime_ns)


def available() -> bool:
    try:
        table()
        return True
    except (RatioDataError, OSError, ValueError, KeyError):
        return False


def _available_date(catalog: pd.DataFrame | None, stock: str, year: int, period: str, link: str = "") -> str:
    """이 기간 재무비율을 쓸 수 있게 된 날. final_financials.snapshot(경모)과 같은 규칙:
    엑셀 '원문링크'가 가리키는 보고서의 접수일. 그 보고서가 목록에 없으면 같은 기간 보고서 제목으로, 그래도 없으면 늦게 잡는다."""
    if catalog is not None and not catalog.empty:
        receipt = re.search(r"rcpNo=(\d{14})", link or "")
        if receipt and "receipt" in catalog.columns:
            hit = catalog[catalog["receipt"].eq(receipt[1])]
            if not hit.empty:
                return pd.Timestamp(hit["date"].iloc[0]).date().isoformat()
        mine = catalog[catalog["stock"].eq(stock)]
        form = "반기보고서" if period == "상반기" else "사업보고서"
        hit = mine[mine["title"].fillna("").str.contains(rf"{form}\s*\({year}\.\d{{2}}\)", regex=True)]
        if not hit.empty:
            return pd.Timestamp(hit["date"].min()).date().isoformat()
    return f"{year}-09-01" if period == "상반기" else f"{year + 1}-04-01"


def _snapshot(row, catalog) -> Snapshot:
    return Snapshot(
        stock=row["종목코드"], name=row["기업명"], year=int(row["분석연도"]), period=str(row["기간"]),
        basis=str(row["재무제표기준"]),
        values={r.col: _num(row[r.col]) for r in RATIOS},
        risk={r.col: _num(row[r.risk_col]) for r in RATIOS},
        score=_num(row["재무위험상대점수"]),
        rank=int(_num(row["위험순위"])) if _num(row["위험순위"]) is not None else None,
        peers=int(_num(row["비교표본수"])) if _num(row["비교표본수"]) is not None else None,
        available=_available_date(catalog, row["종목코드"], int(row["분석연도"]), str(row["기간"]), str(row.get("원문링크") or "")),
        link=str(row.get("원문링크") or ""))


def history(stock: str, catalog: pd.DataFrame | None = None) -> list[Snapshot]:
    d = table()
    rows = d[d["종목코드"].eq(str(stock))]
    snaps = [_snapshot(r, catalog) for _, r in rows.iterrows()]
    return sorted(snaps, key=lambda s: s.available)


def as_of(stock: str, date, catalog: pd.DataFrame | None = None) -> Snapshot | None:
    """그날 전에 공개된 가장 최근 재무비율(보고서 접수일 < date). 같은 날 보고서는 접수 시각이 없어 뺀다
    (final_financials.snapshot과 같은 규칙). 없으면 None — 나중 보고서는 쓰지 않는다."""
    day = pd.Timestamp(date).date().isoformat()
    ready = [s for s in history(stock, catalog) if s.available < day]
    return ready[-1] if ready else None


def level(risk: float | None) -> str:
    """위험백분위(높을수록 상대 위험 신호) → 200개 기업 안 위치를 쉬운 말로. 좋다·나쁘다가 아니라 표본 안 위치."""
    if risk is None:
        return "값 없음"
    return "위험 신호 낮은 편" if risk < 100 / 3 else "중간" if risk < 200 / 3 else "위험 신호 높은 편"


def fmt(value: float | None) -> str:
    return "값 없음" if value is None else f"{value:,.1f}%"


def one_line(s: Snapshot) -> str:
    """카드 ① 배경에 넣을 한 줄."""
    if s.score is None:
        return f"공시 당시 재무 체력({s.label} 기준)은 6개 비율이 다 계산되지 않아 점수가 없어요."
    return (f"공시 당시 재무 체력({s.label} 기준): 200개 기업 중 {level(s.score)}이에요 "
            f"(재무위험 상대점수 {s.score:.0f}점).")


def lines(s: Snapshot) -> list[str]:
    """비율 6개를 이름 + 값 + 200개 기업 안 위치로."""
    out = [f"{r.col} {fmt(s.values[r.col])} ({r.better} 좋음) — {level(s.risk[r.col])}" for r in RATIOS]
    if s.score is not None and s.rank is not None:
        out.append(f"재무위험 상대점수 {s.score:.1f}점 · 위험 높은 순 {s.rank}위/{s.peers or 200}곳")
    out.append(f"{'연결' if s.basis == 'CFS' else '별도'} 재무제표 · {s.available}에 공개된 보고서 기준")
    return out


RATIO_WORDS = {   # 질문 속 말 → 비율(엑셀 열). '부채비율'은 흔히 부채/자본이지만 이 자료는 부채/총자산이라 그 값으로 답하고 밝힌다
    "영업이익률": r"영업\s*이익률|이익률|마진",
    "매출성장률": r"매출\s*성장|성장률",
    "부채/총자산": r"부채\s*(?:비율|/\s*총자산|비중|많|적|높|낮)|빚",
    "유동비율": r"유동\s*비율",
    "영업현금흐름/총자산": r"영업\s*현금\s*흐름|현금\s*창출",
    "현금성자산/총자산": r"현금성\s*자산\s*(?:비율|비중|/)|현금\s*비중",
}


def asked_ratio(question: str) -> str | None:
    return next((col for col, pattern in RATIO_WORDS.items() if re.search(pattern, question)), None)


def ranking(year: int | None = None, period: str | None = None, *, top: int = 10, ascending: bool = False,
            metric: str | None = None) -> tuple[str, pd.DataFrame]:
    """재무위험 상대점수 순위 — 기본은 가장 최근 기간(2026 상반기)."""
    d = table()
    if year is None:
        latest = d.sort_values(["분석연도"]).iloc[-1]
        year, period = int(latest["분석연도"]), str(latest["기간"])
    rows = d[d["분석연도"].eq(year) & (d["기간"].eq(period) if period else True)].copy()
    rows["score"] = pd.to_numeric(rows[metric or "재무위험상대점수"], errors="coerce")
    rows = rows.dropna(subset=["score"]).sort_values("score", ascending=ascending).head(top)
    label = f"{year}년 {'상반기' if period == '상반기' else '연간'}"
    return label, rows


# 금액(원) — '산식 검증' 시트의 분자·분모. 비율을 만들 때 쓴 원문 금액 그대로(계산하지 않는다).
# (지표, '분자'|'분모') → 계정 이름. 영업현금흐름은 2026 상반기 분자가 연환산(×2)이라 금액으로는 내지 않는다.
ACCOUNTS = {
    "현금및현금성자산": ("현금성자산/총자산", "계산용 분자"),
    "자산총계": ("현금성자산/총자산", "계산용 분모"),
    "부채총계": ("부채/총자산", "계산용 분자"),
    "유동자산": ("유동비율", "계산용 분자"),
    "유동부채": ("유동비율", "계산용 분모"),
    "영업이익": ("영업이익률", "계산용 분자"),
    "매출액": ("영업이익률", "계산용 분모"),
}
ACCOUNT_Q = {
    "현금및현금성자산": r"현금\s*(?:및|과|,)?\s*현금\s*성\s*자산|현금성\s*자산(?!\s*(?:비율|비중|/))|보유\s*현금|현금(?!\s*(?:흐름|배당|ㆍ|·|성|비중|창출))",
    "자산총계": r"자산\s*총계|총\s*자산(?!\s*대비)",
    "부채총계": r"부채\s*총계|총\s*부채|빚(?:이|은)?\s*얼마",
    "유동자산": r"유동\s*자산", "유동부채": r"유동\s*부채",
}


def asked_accounts(question: str) -> list[str]:
    """질문이 비율이 아니라 금액(현금·부채총계 등)을 물으면 그 계정 이름들."""
    return [name for name, pattern in ACCOUNT_Q.items() if re.search(pattern, question)]


@lru_cache(maxsize=2)
def _amount_sheet(path: Path, mtime: int) -> pd.DataFrame:
    d = pd.read_excel(path, sheet_name="산식 검증", header=5, dtype=str)
    d.columns = [str(c).split("\n")[0] for c in d.columns]
    return d


def amounts(s: Snapshot) -> dict[str, int]:
    path = source()
    if path is None:
        return {}
    d = _amount_sheet(path, path.stat().st_mtime_ns)
    mine = d[d["기업명"].eq(s.name) & d["분석연도"].astype(str).eq(str(s.year))]
    out = {}
    for name, (metric, col) in ACCOUNTS.items():
        row = mine[mine["지표"].eq(metric)]
        if not row.empty and _num(row.iloc[0][col]) is not None:
            out[name] = int(float(row.iloc[0][col]))
    return out
