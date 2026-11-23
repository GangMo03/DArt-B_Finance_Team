# -*- coding: utf-8 -*-
"""200개 기업 재무비율·재무위험 상대점수 — 공시 EZ 화면용 로더와 쉬운 말 설명.

이 문서가 답하는 질문
  - 공시가 나온 그날, 그 회사의 재무 체력은 어땠나? (그날까지 공개된 보고서 기준만 — 미래 정보 누수 금지, 철칙 1)
  - "삼성전자 재무비율 알려줘", "재무위험 높은 기업은?" 같은 질문에 무엇으로 답하나?

정본: `_workspace/200개기업_재무비율_위험점수_최종.xlsx` '전체 연도 상세' 시트(김기열 정리, 2026-11-23).
  - 2023~2025 연간 + 2026 상반기, 6개 비율(영업이익률·매출성장률·부채/총자산·유동비율·영업현금흐름/총자산·현금성자산/총자산)
  - 위험백분위(0~100, 높을수록 표본 안 상대 위험 신호가 큼) · 재무위험상대점수(6개 평균) · 위험순위(1위 = 점수 최고)
  - 계산은 엑셀이 정본이다. 여기서는 읽어서 보여 주기만 한다(철칙 2).
언제부터 쓸 수 있나: 연간 Y = 그 회사의 '사업보고서 (Y.MM)' 최초 접수일, 2026 상반기 = '반기보고서 (2026.MM)' 최초 접수일.
  목록에서 못 찾으면 늦게 잡는다(연간 Y+1-04-01, 상반기 Y-09-01) — 빨리 잡아 누수가 생기는 쪽을 피한다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[2]
SOURCE_GLOB = "_workspace/*재무비율_위험점수*.xlsx"
SHEET, HEADER = "전체 연도 상세", 5

# (엑셀 열, 쉬운 이름, 무엇을 뜻하나, 위험 백분위 열)
RATIOS = (
    ("영업이익률", "남는 이익", "매출 100원 중 본업으로 남긴 이익", "영업이익률_위험백분위"),
    ("매출성장률", "매출 성장", "매출이 1년 전 같은 기간보다 늘어난 정도", "매출성장률_위험백분위"),
    ("부채/총자산", "빚 비중", "가진 재산 중 빚이 차지하는 비중", "부채/총자산_위험백분위"),
    ("유동비율", "단기 지급 여력", "1년 안에 갚을 빚 대비 금방 현금으로 바꿀 수 있는 자산", "유동비율_위험백분위"),
    ("영업현금흐름/총자산", "현금 버는 힘", "장사로 실제 들어온 현금이 재산 대비 얼마인지", "영업현금흐름/총자산_위험백분위"),
    ("현금성자산/총자산", "현금 여유", "바로 쓸 수 있는 현금이 재산 중 얼마인지", "현금성자산/총자산_위험백분위"),
)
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


def _available_date(catalog: pd.DataFrame | None, stock: str, year: int, period: str) -> str:
    """이 기간 재무비율을 쓸 수 있게 된 날 — 보고서 최초 접수일. 못 찾으면 늦게 잡는다."""
    if catalog is not None and not catalog.empty:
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
        values={c: _num(row[c]) for c, *_ in RATIOS},
        risk={c: _num(row[r]) for c, _, _, r in RATIOS},
        score=_num(row["재무위험상대점수"]),
        rank=int(_num(row["위험순위"])) if _num(row["위험순위"]) is not None else None,
        peers=int(_num(row["비교표본수"])) if _num(row["비교표본수"]) is not None else None,
        available=_available_date(catalog, row["종목코드"], int(row["분석연도"]), str(row["기간"])),
        link=str(row.get("원문링크") or ""))


def history(stock: str, catalog: pd.DataFrame | None = None) -> list[Snapshot]:
    d = table()
    rows = d[d["종목코드"].eq(str(stock))]
    snaps = [_snapshot(r, catalog) for _, r in rows.iterrows()]
    return sorted(snaps, key=lambda s: s.available)


def as_of(stock: str, date, catalog: pd.DataFrame | None = None) -> Snapshot | None:
    """그날까지 공개된 가장 최근 재무비율(보고서 접수일 ≤ date). 없으면 None — 나중 보고서는 쓰지 않는다."""
    day = pd.Timestamp(date).date().isoformat()
    ready = [s for s in history(stock, catalog) if s.available <= day]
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
    """비율 6개를 쉬운 이름 + 값 + 위치로."""
    out = [f"{plain}({col}) {fmt(s.values[col])} — {level(s.risk[col])}" for col, plain, _, _ in RATIOS]
    if s.score is not None and s.rank is not None:
        out.append(f"재무위험 상대점수 {s.score:.1f}점 · 위험 높은 순 {s.rank}위/{s.peers or 200}곳")
    out.append(f"{'연결' if s.basis == 'CFS' else '별도'} 재무제표 · {s.available}에 공개된 보고서 기준")
    return out


def ranking(year: int | None = None, period: str | None = None, *, top: int = 10, ascending: bool = False) -> tuple[str, pd.DataFrame]:
    """재무위험 상대점수 순위 — 기본은 가장 최근 기간(2026 상반기)."""
    d = table()
    if year is None:
        latest = d.sort_values(["분석연도"]).iloc[-1]
        year, period = int(latest["분석연도"]), str(latest["기간"])
    rows = d[d["분석연도"].eq(year) & (d["기간"].eq(period) if period else True)].copy()
    rows["score"] = pd.to_numeric(rows["재무위험상대점수"], errors="coerce")
    rows = rows.dropna(subset=["score"]).sort_values("score", ascending=ascending).head(top)
    label = f"{year}년 {'상반기' if period == '상반기' else '연간'}"
    return label, rows
