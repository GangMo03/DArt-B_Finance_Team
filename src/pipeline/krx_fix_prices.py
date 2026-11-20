"""
주가 패널의 2026-09-14 이후 고가·저가·종가를 KRX 정규장 값으로 바꾼 **새 파일**을 만든다.

이 모듈이 답하는 질문
  - `market/prices.csv`의 2026-09-14 ~ 11-06 고가·저가·종가는 KRX 정규장과 다르다
    (종가 일치 7.6%, research/market/KRX-전수대조-20261117.md). KRX 값으로 바꾼 패널은 어떻게 만드나?
  - 바꾼 칸이 정확히 몇 개이고, 바꾸지 말아야 할 칸(그 이전 기간·시가·거래량)은 정말 그대로인가?

원칙
  - **`prices.csv`는 고치지 않는다**(작업 철칙 5). 결과는 `market/prices_krx.csv`(새 파일)와
    `market/prices_krx_changes.csv`(바꾼 칸 목록: 날짜·종목·열·이전값·새값·차이율)로 따로 쓴다.
  - 바꾸는 범위: **고가·저가·종가, 2026-09-14 ~ 패널 마지막 날.** 시가는 이미 100% 일치하고,
    거래량 차이(보고서 유형 D·E)는 거래정지 판정(ADR-012)을 바꾸지 않아 손대지 않는다
    (경모 의견, `_workspace/p4_경모_주가불일치_영향표본.md` 4절).
  - 분석 입력을 이 파일로 **전환할지는 경모·병익이 정한다.** 이 스크립트는 파일만 만든다.

KRX 값 → 패널 기준(2026-11-06 = 1) 수정주가 환산 (보고서 3-1절과 같은 방법)
  기준가_t = TDD_CLSPRC_t − CMPPREVDD_PRC_t        (KRX가 그날 등락률 계산에 쓴 전일 가격)
  계수_t   = 기준가_t ÷ 원시종가_(t−1)              (|계수−1| ≤ 0.01%면 1로 본다)
  수정가_t = 원시가_t × Π(t보다 뒤 ~ 마지막 날의 계수)   → 패널처럼 원 단위 반올림
  구간 첫날의 계수를 구하려고 바로 앞 거래일(2026-09-11) 원본도 받는다.

쓰는 법
  python src/pipeline/krx_fix_prices.py fetch     # KRX 원본 받기 → market/krx_raw/YYYYMMDD.json
  python src/pipeline/krx_fix_prices.py build     # prices_krx.csv · prices_krx_changes.csv 만들고 검증
  python src/pipeline/krx_fix_prices.py all       # 둘 다

  KRX OpenAPI 인증키는 환경변수 또는 리포 루트 `.env`의 `KRX_AUTH_KEY`에서 읽는다(커밋 금지).
  원본 JSON은 데이터 폴더 아래에 두고 git에 올리지 않는다(ADR-006).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))
from paths import data_file, load_env  # noqa: E402

START = "2026-09-14"          # 불일치가 시작된 날 (09-11까지는 OHLC 100% 일치)
FIX_COLS = ("high", "low", "close")
KRX_COL = {"open": "TDD_OPNPRC", "high": "TDD_HGPRC", "low": "TDD_LWPRC", "close": "TDD_CLSPRC"}
KRX_URL = "https://data-dbg.krx.co.kr/svc/apis/sto/stk_bydd_trd"   # 유가증권 일별매매정보
FACTOR_TOL = 1e-4             # 0.01% — 보고서 3-1절과 같은 수정 사건 판정 기준
MATCH_TOL = 0.0005            # 0.05% — 보고서 3-2절 '일치' 기준 (원 단위 반올림 허용)


# ---------------------------------------------------------------------------
# 경로
# ---------------------------------------------------------------------------
def raw_dir() -> Path:
    return data_file("market", required=True) / "krx_raw"


def read_panel() -> pd.DataFrame:
    return pd.read_csv(data_file("market", "prices.csv"), dtype={"stock_code": str, "date": str},
                       encoding="utf-8-sig")


def needed_dates(panel: pd.DataFrame, start: str = START) -> list[str]:
    """구간 날짜 + 바로 앞 거래일 하나 (첫날 계수 계산용)."""
    dates = sorted(panel["date"].unique())
    i = dates.index(next(d for d in dates if d >= start))
    return dates[max(i - 1, 0):]


# ---------------------------------------------------------------------------
# 1. KRX 원본 받기
# ---------------------------------------------------------------------------
def auth_key() -> str:
    key = os.environ.get("KRX_AUTH_KEY") or load_env().get("KRX_AUTH_KEY")
    if not key:
        raise SystemExit("KRX_AUTH_KEY가 없습니다. 리포 루트 .env에 `KRX_AUTH_KEY=발급받은키` 한 줄을 넣으세요.")
    return key


def fetch(dates: list[str], out: Path, pause: float = 0.3) -> None:
    """날짜마다 KRX 응답을 **받은 그대로** 저장한다. 이미 있으면 건너뛴다(원본 불변)."""
    import requests
    out.mkdir(parents=True, exist_ok=True)
    key = auth_key()
    got = skip = 0
    for d in dates:
        f = out / f"{d.replace('-', '')}.json"
        if f.exists():
            skip += 1
            continue
        r = requests.get(KRX_URL, params={"basDd": d.replace("-", "")}, headers={"AUTH_KEY": key}, timeout=30)
        r.raise_for_status()
        body = r.json()
        if not body.get("OutBlock_1"):
            raise SystemExit(f"{d}: KRX 응답이 비어 있습니다 (휴장일이거나 키 권한 문제). 응답 앞부분: {r.text[:200]}")
        f.write_bytes(r.content)
        got += 1
        time.sleep(pause)
    print(f"[fetch] 받음 {got} · 이미 있음 {skip} · 위치 {out}")


# ---------------------------------------------------------------------------
# 2. 환산
# ---------------------------------------------------------------------------
def load_krx(dates: list[str], codes: set[str], src: Path) -> pd.DataFrame:
    """KRX 원본 → (date, stock_code, open, high, low, close, prev_diff) 표. 패널 종목만."""
    rows = []
    for d in dates:
        f = src / f"{d.replace('-', '')}.json"
        if not f.exists():
            raise SystemExit(f"KRX 원본이 없습니다: {f}\n  먼저 `python src/pipeline/krx_fix_prices.py fetch`")
        for r in json.loads(f.read_text(encoding="utf-8"))["OutBlock_1"]:
            if r["ISU_CD"] in codes:
                rows.append({"date": d, "stock_code": r["ISU_CD"],
                             **{k: float(r[v].replace(",", "")) for k, v in KRX_COL.items()},
                             "prev_diff": float(r["CMPPREVDD_PRC"].replace(",", ""))})
    k = pd.DataFrame(rows)
    missing = {(d, c) for d in dates for c in codes} - set(zip(k["date"], k["stock_code"]))
    if missing:
        raise SystemExit(f"KRX 원본에 없는 (날짜, 종목) {len(missing)}개: {sorted(missing)[:5]} …")
    return k


def adjust(k: pd.DataFrame) -> pd.DataFrame:
    """KRX 원시가 → 마지막 날 = 1 기준 수정가. 거래정지(원시 종가 0)는 계수 1, 가격 NaN."""
    out = []
    for code, g in k.sort_values("date").groupby("stock_code"):
        g = g.copy()
        traded = g["close"] > 0
        last_close = g["close"].where(traded).ffill().shift(1)       # 직전 '거래된 날' 원시 종가
        base = g["close"] - g["prev_diff"]
        fac = (base / last_close).where(traded & last_close.notna(), 1.0)
        fac = fac.where((fac - 1).abs() > FACTOR_TOL, 1.0)
        # 그날보다 뒤 날짜들의 계수 곱 (마지막 날은 1)
        cum = fac[::-1].cumprod()[::-1].shift(-1).fillna(1.0)
        g["factor"], g["cum"] = fac.values, cum.values
        for c in KRX_COL:
            g[f"{c}_adj"] = (g[c] * g["cum"]).where(traded)
        out.append(g)
    return pd.concat(out, ignore_index=True)


def round_half_up(x: pd.Series) -> pd.Series:
    return np.floor(x + 0.5)


# ---------------------------------------------------------------------------
# 3. 새 패널 만들기 + 검증
# ---------------------------------------------------------------------------
def build(panel: pd.DataFrame, adj: pd.DataFrame, start: str = START) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    new = panel.copy()
    m = panel.reset_index().merge(adj, on=["date", "stock_code"], how="left", suffixes=("", "_k"))
    zone = (m["date"] >= start) & m["close_adj"].notna()
    changes = []
    for c in FIX_COLS:
        old = pd.to_numeric(m[c])
        cand = round_half_up(m[f"{c}_adj"])
        diff = zone & (cand != old)
        idx = m.loc[diff, "index"]
        new.loc[idx, c] = cand[diff].astype("int64").values
        changes.append(pd.DataFrame({"date": m.loc[diff, "date"], "stock_code": m.loc[diff, "stock_code"],
                                     "column": c, "old": old[diff].astype("int64"),
                                     "new": cand[diff].astype("int64"),
                                     "diff_pct": ((old[diff] / cand[diff] - 1) * 100).round(4)}))
    ch = pd.concat(changes, ignore_index=True).sort_values(["date", "stock_code", "column"])

    # ----- 검증 (하나라도 어긋나면 멈춘다) -----
    checks = {}
    same_shape = new.shape == panel.shape and (new[["date", "stock_code"]] == panel[["date", "stock_code"]]).all().all()
    checks["행·키 그대로"] = bool(same_shape)
    before = panel["date"] < start
    checks[f"{start} 이전 전 칸 그대로"] = bool((new[before].astype(str) == panel[before].astype(str)).all().all())
    checks["시가·거래량 전 기간 그대로"] = bool((new[["open", "volume"]].astype(str) == panel[["open", "volume"]].astype(str)).all().all())
    checks["결측 늘지 않음"] = int(new.isna().sum().sum()) == int(panel.isna().sum().sum())
    zn = new[new["date"] >= start].astype({c: float for c in ("open", "high", "low", "close")})
    traded = zn["close"] > 0
    checks["구간 종가가 자기 고가~저가 안"] = bool(((zn["close"] <= zn["high"]) & (zn["close"] >= zn["low"]))[traded].all())
    # 방법 확인: 구간 앞날(09-11)은 패널이 KRX와 이미 일치해야 한다 (보고서: 09-11까지 OHLC 100%)
    anchor_day = adj.loc[adj["date"] < start, "date"].max()
    a = panel[panel["date"] == anchor_day].merge(adj[adj["date"] == anchor_day], on=["date", "stock_code"], suffixes=("", "_k"))
    rel = (pd.to_numeric(a["close"]) / a["close_adj"] - 1).abs()
    checks[f"환산 방법 확인: {anchor_day} 종가 {len(a)}종목 KRX와 0.05% 이내"] = bool((rel <= MATCH_TOL).all())
    # 시가는 바꾸지 않았지만, 환산이 맞다면 구간 시가도 KRX와 일치해야 한다 (보고서: 시가 100%)
    zo = m[zone]
    orel = (pd.to_numeric(zo["open"]) / zo["open_adj"] - 1).abs()
    checks["환산 방법 확인: 구간 시가(안 바꾼 열) KRX와 0.05% 이내"] = bool((orel <= MATCH_TOL).all())
    return new, ch, checks


def summary(panel: pd.DataFrame, adj: pd.DataFrame, ch: pd.DataFrame, start: str = START) -> str:
    """보고서 4-3절 숫자를 다시 세서 같은지 보여 준다 + 바꾼 칸 요약."""
    m = panel.merge(adj, on=["date", "stock_code"], suffixes=("", "_k"))
    m = m[(m["date"] >= start) & m["close_adj"].notna()]
    lines = [f"구간 {m['date'].min()} ~ {m['date'].max()} · {m['date'].nunique()}거래일 · {m['stock_code'].nunique()}종목 · {len(m)}행"]
    for c in ("open",) + FIX_COLS:
        r = (pd.to_numeric(m[c]) / m[f"{c}_adj"] - 1).abs()
        lines.append(f"  바꾸기 전 {c:5s} KRX 일치(≤0.05%) {int((r <= MATCH_TOL).sum()):5d}/{len(m)} ({(r <= MATCH_TOL).mean():.1%})")
    r = (pd.to_numeric(m["close"]) / m["close_adj"] - 1).abs()
    lines.append(f"  종가 근소(0.05~0.5%) {int(((r > MATCH_TOL) & (r <= 0.005)).sum())} · 불일치(>0.5%) {int((r > 0.005).sum())}")
    lines.append("바꾼 칸 (원 단위로 달라진 칸 — 0.05% 이내 반올림 차이 포함)")
    for c in FIX_COLS:
        x = ch[ch["column"] == c]
        lines.append(f"  {c:5s} {len(x):5d}칸 · |차이| 중앙값 {x['diff_pct'].abs().median():.2f}% · 최대 {x['diff_pct'].abs().max():.2f}%")
    ev = adj[(adj["factor"] != 1.0) & (adj["date"] >= start)]
    lines.append(f"구간 안 수정 사건: " + (", ".join(f"{r.stock_code} {r.date} 계수 {r.factor:.4f}" for r in ev.itertuples()) or "없음"))
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["fetch", "build", "all"])
    a = ap.parse_args(argv)
    panel = read_panel()
    dates = needed_dates(panel)
    src = raw_dir()
    if a.step in ("fetch", "all"):
        fetch(dates, src)
    if a.step in ("build", "all"):
        adj = adjust(load_krx(dates, set(panel["stock_code"]), src))
        new, ch, checks = build(panel, adj)
        print(summary(panel, adj, ch))
        print("검증")
        for k, ok in checks.items():
            print(f"  [{'O' if ok else 'X'}] {k}")
        if not all(checks.values()):
            print("검증 실패 — 파일을 쓰지 않습니다.")
            return 1
        out = data_file("market", "prices_krx.csv", required=False)
        new.to_csv(out, index=False, encoding="utf-8-sig")
        ch.to_csv(out.with_name("prices_krx_changes.csv"), index=False, encoding="utf-8-sig")
        print(f"[build] 씀: {out}\n        씀: {out.with_name('prices_krx_changes.csv')}  ({len(ch)}칸)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
