"""
KOSPI 비금융 시총 상위 200개 기업의 일별 주가 패널을 만든다 (팀 `market/prices_krx.csv`와 같은 형식).

이 스크립트가 답하는 질문
  - 200개 기업의 수정주가 패널을 어떻게 받고, 2026-09-14 이후 KRX 정규장 값과 어떻게 맞추나?

단계
  1. FinanceDataReader(네이버 시세)로 종목별 수정주가 일봉을 받는다 (2021-11-01 ~ 2026-11-06)
     - 네이버 시세는 수정주가다(액면분할·무상증자 등이 과거 가격에 반영됨)
     - 거래정지일은 시가·고가·저가 0, 거래량 0, 종가는 직전 값 — 팀 패널과 같은 표기
  2. 2026-09-14 이후 고가·저가·종가를 KRX 정규장 값(수정주가 환산)으로 바꾼다
     - 네이버가 이 시기부터 KRX+NXT 통합 시세를 주는 것으로 추정(팀 보고서 research/market/KRX-정규장-교체-제안-20261120.md)
     - 방법은 팀 `src/pipeline/krx_fix_prices.py`와 같다(함수를 그대로 옮겨 왔다)
  3. 검증 후 CSV와 엑셀 마스터 파일(시트1 기업, 시트2 주가)을 쓴다. 검증이 하나라도 실패하면 멈춘다

사용
  python collect_prices_200.py --companies ../기업.csv --krx-raw <krx_raw 폴더> --out ..
  - <krx_raw 폴더>: KRX OpenAPI 유가증권 일별매매정보 원본(YYYYMMDD.json, 2026-09-11 ~ 11-06).
    팀 데이터 폴더 `market/krx_raw/`에 있다. 새로 받으려면 팀 리포 `krx_fix_prices.py fetch` (KRX_AUTH_KEY 필요).
  - 받은 FDR 원본은 --cache 폴더에 종목별 CSV로 남아 다시 실행하면 이어 받는다.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

START, END = "2021-11-01", "2026-11-06"      # prices_krx.csv와 같은 기간
FIX_START = "2026-09-14"                       # KRX와 달라지기 시작한 날
COLS = ["date", "stock_code", "close", "volume", "open", "high", "low"]
FIX_COLS = ("high", "low", "close")
KRX_COL = {"open": "TDD_OPNPRC", "high": "TDD_HGPRC", "low": "TDD_LWPRC", "close": "TDD_CLSPRC"}
FACTOR_TOL, MATCH_TOL = 1e-4, 0.0005
ENC = "utf-8-sig"


# 1. FDR 수집 -------------------------------------------------------------------
def fetch_fdr(codes: list[str], cache: Path, pause: float = 0.3) -> pd.DataFrame:
    import FinanceDataReader as fdr
    cache.mkdir(parents=True, exist_ok=True)
    frames = []
    for i, code in enumerate(codes, 1):
        f = cache / f"{code}.csv"
        if not f.exists():
            for k in range(4):
                try:
                    d = fdr.DataReader(code, START, END)
                    break
                except Exception as e:          # 네트워크 일시 오류 재시도
                    if k == 3:
                        raise SystemExit(f"{code} 수집 실패: {e}")
                    time.sleep(2 + 3 * k)
            d.to_csv(f, encoding=ENC)
            time.sleep(pause)
        d = pd.read_csv(f, encoding=ENC, parse_dates=["Date"])
        d = d[(d["Date"] >= START) & (d["Date"] <= END)]
        frames.append(pd.DataFrame({
            "date": d["Date"].dt.strftime("%Y-%m-%d"), "stock_code": code,
            "close": d["Close"], "volume": d["Volume"], "open": d["Open"], "high": d["High"], "low": d["Low"]}))
        if i % 25 == 0:
            print(f"  [fdr] {i}/{len(codes)}", flush=True)
    p = pd.concat(frames, ignore_index=True).dropna(subset=["close"])
    for c in COLS[2:]:
        p[c] = p[c].round().astype("int64")
    return p.sort_values(["stock_code", "date"]).reset_index(drop=True)[COLS]


# 2. KRX 환산 (팀 krx_fix_prices.py와 같은 방법) ------------------------------------
def load_krx(dates: list[str], codes: set[str], src: Path) -> pd.DataFrame:
    rows = []
    for d in dates:
        f = src / f"{d.replace('-', '')}.json"
        if not f.exists():
            raise SystemExit(f"KRX 원본이 없습니다: {f}")
        for r in json.loads(f.read_text(encoding="utf-8"))["OutBlock_1"]:
            if r["ISU_CD"] in codes:
                rows.append({"date": d, "stock_code": r["ISU_CD"],
                             **{k: float(r[v].replace(",", "")) for k, v in KRX_COL.items()},
                             "volume_k": float(r["ACC_TRDVOL"].replace(",", "")),
                             "prev_diff": float(r["CMPPREVDD_PRC"].replace(",", ""))})
    return pd.DataFrame(rows)


def adjust(k: pd.DataFrame) -> pd.DataFrame:
    """KRX 원시가 → 마지막 날 = 1 기준 수정가. 거래정지(원시 종가 0)는 계수 1, 가격 NaN."""
    out = []
    for _, g in k.sort_values("date").groupby("stock_code"):
        g = g.copy()
        traded = g["close"] > 0
        last_close = g["close"].where(traded).ffill().shift(1)
        base = g["close"] - g["prev_diff"]
        fac = (base / last_close).where(traded & last_close.notna(), 1.0)
        fac = fac.where((fac - 1).abs() > FACTOR_TOL, 1.0)
        cum = fac[::-1].cumprod()[::-1].shift(-1).fillna(1.0)
        g["factor"], g["cum"] = fac.values, cum.values
        for c in KRX_COL:
            g[f"{c}_adj"] = (g[c] * g["cum"]).where(traded)
        out.append(g)
    return pd.concat(out, ignore_index=True)


def fix(panel: pd.DataFrame, adj: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    new = panel.copy()
    m = panel.reset_index().merge(adj, on=["date", "stock_code"], how="left", suffixes=("", "_k"))
    zone = (m["date"] >= FIX_START) & m["close_adj"].notna()
    ch = []
    for c in FIX_COLS:
        old, cand = m[c].astype(float), np.floor(m[f"{c}_adj"] + 0.5)
        diff = zone & (cand != old)
        new.loc[m.loc[diff, "index"], c] = cand[diff].astype("int64").values
        ch.append(pd.DataFrame({"date": m.loc[diff, "date"], "stock_code": m.loc[diff, "stock_code"], "column": c,
                                "old": old[diff].astype("int64"), "new": cand[diff].astype("int64"),
                                "diff_pct": ((old[diff] / cand[diff] - 1) * 100).round(4)}))
    return new, pd.concat(ch, ignore_index=True).sort_values(["date", "stock_code", "column"])


# 3. 검증 -----------------------------------------------------------------------
def checks(raw: pd.DataFrame, new: pd.DataFrame, adj: pd.DataFrame, codes: list[str]) -> dict:
    c = {}
    c["200종목 전부 있음"] = set(new["stock_code"]) == set(codes)
    c["(날짜, 종목) 중복 없음"] = not new.duplicated(["date", "stock_code"]).any()
    c["결측 없음"] = int(new.isna().sum().sum()) == 0
    c[f"기간 {START} ~ {END} 안"] = new["date"].min() >= START and new["date"].max() <= END
    # 거래일 달력: 종목마다 첫 날~마지막 날 사이 KOSPI 거래일이 빠짐없이 있어야 한다
    cal = sorted(new["date"].unique())
    pos = {d: i for i, d in enumerate(cal)}
    gap = new.groupby("stock_code")["date"].agg(lambda s: pos[s.max()] - pos[s.min()] + 1 - len(s))
    c["종목별 거래일 빠짐 없음"] = int(gap.sum()) == 0
    c[f"{FIX_START} 이전 칸 그대로"] = new[new.date < FIX_START].equals(raw[raw.date < FIX_START])
    z = new.merge(adj, on=["date", "stock_code"], suffixes=("", "_k"))
    zt = z[(z["date"] >= FIX_START) & z["close_adj"].notna()]
    for col in ("close", "high", "low", "open"):
        r = (zt[col] / zt[f"{col}_adj"] - 1).abs()
        c[f"구간 {col} KRX 일치(≤0.05%) {int((r <= MATCH_TOL).sum())}/{len(zt)}"] = bool((r <= MATCH_TOL).all())
    # 거래량은 KRX 원시 값과 그대로 비교한다 (구간 안 액면분할 종목은 수정 거래량이라 제외)
    vz = zt[zt["cum"] == 1.0]
    c[f"구간 거래량 KRX 일치 {int((vz['volume'] == vz['volume_k']).sum())}/{len(vz)}"] = bool((vz["volume"] == vz["volume_k"]).all())
    anchor = z[z["date"] == adj.loc[adj["date"] < FIX_START, "date"].max()]
    ra = (anchor["close"] / anchor["close_adj"] - 1).abs()
    c[f"기준일 전날({anchor['date'].iloc[0]}) 종가 KRX 일치 {int((ra <= MATCH_TOL).sum())}/{len(anchor)}"] = bool((ra <= MATCH_TOL).all())
    # 네이버 수정주가는 열마다 따로 환산·반올림해서 종가가 고가보다 1~10원 높은 날이 드물게 있다
    # (팀 prices_krx.csv에도 6건). 원본을 고치지 않고 0.1% 이내면 허용, 건수를 보고한다
    t = new[new["volume"] > 0]
    over = pd.concat([(t["close"] - t["high"]) / t["close"], (t["low"] - t["close"]) / t["close"]], axis=1).max(axis=1)
    c[f"거래일 저가 ≤ 종가 ≤ 고가 (0.1% 허용, 반올림 차이 {int((over > 0).sum())}건)"] = bool((over <= 0.001).all())
    ret = new.sort_values(["stock_code", "date"]).groupby("stock_code")["close"].pct_change().abs().dropna()
    c[f"일간 수익률 ±30.5% 초과 없음(미수정 분할 의심) — 최대 {ret.max():.1%}"] = bool((ret <= 0.305).all())
    return c


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--companies", required=True, help="기업 CSV (티커 열)")
    ap.add_argument("--krx-raw", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cache", default=None, help="FDR 원본 보관 폴더 (기본 <out>/_cache_fdr)")
    a = ap.parse_args()
    out = Path(a.out)
    comp = pd.read_csv(a.companies, dtype=str, encoding=ENC)
    codes = comp["티커"].str.zfill(6).tolist()

    print(f"[1/3] FDR 수정주가 {len(codes)}종목 {START} ~ {END}")
    raw = fetch_fdr(codes, Path(a.cache) if a.cache else out / "_cache_fdr")
    print(f"      {len(raw):,}행")

    print(f"[2/3] {FIX_START} 이후 고가·저가·종가 → KRX 정규장")
    dates = sorted(raw["date"].unique())
    i = dates.index(next(d for d in dates if d >= FIX_START))
    adj = adjust(load_krx(dates[i - 1:], set(codes), Path(a.krx_raw)))
    new, ch = fix(raw, adj)
    print(f"      바꾼 칸 {len(ch):,} — " + ", ".join(f"{c} {int((ch.column == c).sum())}" for c in FIX_COLS))
    ev = adj[(adj["factor"] != 1.0) & (adj["date"] >= FIX_START)]
    print("      구간 안 수정 사건: " + (", ".join(f"{r.stock_code} {r.date} 계수 {r.factor:.4f}" for r in ev.itertuples()) or "없음"))

    print("[3/3] 검증")
    res = checks(raw, new, adj, codes)
    for k, v in res.items():
        print(f"      {'통과' if v else '실패'}  {k}")
    if not all(res.values()):
        print("검증 실패 — 파일을 쓰지 않았습니다.")
        return 1
    new.to_csv(out / "prices_krx_200.csv", index=False, encoding=ENC)
    ch.to_csv(out / "prices_krx_200_changes.csv", index=False, encoding=ENC)
    print(f"완료: {out / 'prices_krx_200.csv'} ({len(new):,}행)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
