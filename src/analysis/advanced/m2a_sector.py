#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ADR-029 축 a — 시장 + 업종 2요인 (업종을 시장에 직교화).

이 스크립트가 답하는 질문: **업종 공통 움직임을 걷어내면 같은 가설의 표준오차가 줄어드는가?**

**사전등록과 달라진 점**(ADR-029 6절에 기록): ADR은 업종지수를 FinanceDataReader의
KRX 업종지수로 받기로 했다. 그런데 이 환경의 FDR(0.9.202)은 업종지수 **목록만** 주고
(`SnapDataReader('KRX/INDEX/LIST')` 171개) **시계열은 KRX 엔드포인트가 막혀** 받지 못한다.
`StockListing('KRX-DESC')`의 `Sector`도 코스피 구간이 전부 결측이다.

그래서 업종 요인을 **우리 50종목의 leave-one-out 동일가중 업종 포트폴리오**로 대체한다.

    업종 = universe.csv의 `induty_code`(KSIC) **앞 2자리**
    업종요인 R_s,t(i) = 같은 업종에서 **사건 기업 i를 뺀** 나머지의 동일가중 수익률
    그룹에 다른 기업이 2개 미만이면 업종요인을 만들지 않고 **시장조정 유지 + 미매핑 표시**

사건 기업을 빼는 이유: 안 빼면 업종요인에 그 기업의 수익률이 들어가 **자기 자신으로
자기 자신을 설명**한다. 그러면 AR이 기계적으로 0에 가까워져 SE가 "줄어든" 것처럼 보인다.

    추정기간:  R_s⊥,t = R_s,t − (a + b·R_m,t) 의 잔차          ← 시장에 직교화
               R_i,t = α + β_m·R_m,t + β_s·R_s⊥,t + e_i,t
    사건창:    AR_i,t = R_i,t − (β̂_m·R_m,t + β̂_s·R_s⊥,t)      ← α는 쓰지 않는다 (ADR-015)

쓰는 법
    python src/analysis/advanced/m2a_sector.py

산출
    m2a_sector_map.csv   기업–업종 매핑 표 (50개 전부, 매핑 여부 포함)
    m2a_axis_a.csv       확인검정 4개 — 기준 SE vs 2요인 SE
    m2a_sector.json      요약

근거: ADR-029 · ADR-001(추정기간) · ADR-015(α 미사용) · ADR-012(거래정지)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import common as C  # noqa: E402
import keys  # noqa: E402
import m1_scar as M1  # noqa: E402
from event_study import stock_returns  # noqa: E402

EST_LO, EST_HI = -250, -30          # 추정기간 (ADR-001)
MIN_EST = 120                        # 최소 추정일수 (ADR-001)
MIN_PEERS = 2                        # 업종요인을 만들 최소 동료 기업 수
MAIN_L = M1.MAIN_L
BASELINE = M1.BASELINE
CONFIRM = M1.CONFIRM


def sector_map(root: Path) -> pd.DataFrame:
    """universe.csv의 KSIC 앞 2자리로 업종 그룹. 매핑 표를 그대로 산출물로 낸다."""
    uni = keys.read_table(root / "meta" / "universe.csv", keep_stock_code=True)
    m = uni[["stock_code", "name", "corp_code", "induty_code", "market"]].copy()
    m["업종그룹"] = m["induty_code"].astype(str).str[:2]
    cnt = m["업종그룹"].value_counts()
    m["그룹_기업수"] = m["업종그룹"].map(cnt)
    m["매핑"] = m["그룹_기업수"] >= MIN_PEERS + 1
    return m.sort_values(["업종그룹", "stock_code"])


def market_and_sector(root: Path, smap: pd.DataFrame):
    """종목 수익률·시장 수익률·업종(LOO) 수익률을 만든다. 거래정지는 결측(ADR-012)."""
    pr = pd.read_csv(root / "market" / "prices.csv", dtype=str, encoding="utf-8-sig")
    pr["date"] = pd.to_datetime(pr["date"], errors="coerce")
    pr["stock_code"] = pr["stock_code"].astype(str).str.zfill(6)
    for c in ("close", "volume"):
        pr[c] = pd.to_numeric(pr[c].str.replace(",", "", regex=False), errors="coerce")
    idx = pd.read_csv(root / "market" / "indices.csv", dtype=str, encoding="utf-8-sig")
    idx["date"] = pd.to_datetime(idx["date"], errors="coerce")
    idx["close"] = pd.to_numeric(idx["close"].str.replace(",", "", regex=False), errors="coerce")
    mof = keys.read_table(root / "market" / "market_of.csv", keep_stock_code=True)

    sret = stock_returns(pr[["date", "stock_code", "close", "volume"]])
    mret = stock_returns(idx[["date", "index_code", "close"]], key="index_code", halt_col=None)
    mp = dict(zip(mof["stock_code"].astype(str), mof["index_code"].astype(str)))
    grp = dict(zip(smap["stock_code"].astype(str), smap["업종그룹"]))
    return sret, mret, mp, grp


def loo_sector(sret: pd.DataFrame, grp: dict, code: str) -> pd.Series | None:
    """같은 업종에서 `code`를 뺀 동일가중 수익률. 동료가 MIN_PEERS 미만이면 None."""
    g = grp.get(code)
    peers = [c for c in sret.columns if grp.get(str(c)) == g and str(c) != code]
    if g is None or len(peers) < MIN_PEERS:
        return None
    return sret[peers].mean(axis=1, skipna=True)


def two_factor_car(ev: pd.DataFrame, sret, mret, mp, grp, cal: pd.DatetimeIndex,
                   L: int = MAIN_L) -> pd.DataFrame:
    """사건별 2요인 CAR(0,+L−1). 추정 불가 사건은 NaN + 사유."""
    rows = []
    cache: dict[str, pd.Series] = {}
    for r in ev.itertuples():
        code = str(getattr(r, "stock_code", "") or "").zfill(6)
        ic = mp.get(code)
        if ic is None or ic not in mret.columns or code not in sret.columns:
            rows.append({"event_id": r.event_id, "CAR2F": np.nan, "사유": "종목·지수 없음"})
            continue
        if code not in cache:
            s = loo_sector(sret, grp, code)
            cache[code] = s if s is not None else pd.Series(dtype=float)
        sec = cache[code]
        if not len(sec):
            rows.append({"event_id": r.event_id, "CAR2F": np.nan, "사유": "미매핑(동료 부족)"})
            continue
        p = int(cal.searchsorted(r.event_date))
        lo, hi = p + EST_LO, p + EST_HI
        if lo < 0:
            rows.append({"event_id": r.event_id, "CAR2F": np.nan, "사유": "추정기간 부족"})
            continue
        dts = cal[lo:hi + 1]
        y = sret[code].reindex(dts)
        xm = mret[ic].reindex(dts)
        xs = sec.reindex(dts)
        ok = y.notna() & xm.notna() & xs.notna()
        if int(ok.sum()) < MIN_EST:
            rows.append({"event_id": r.event_id, "CAR2F": np.nan, "사유": "추정일수 부족"})
            continue
        # 1) 업종을 시장에 직교화
        A = np.column_stack([np.ones(int(ok.sum())), xm[ok].to_numpy(float)])
        b_s = np.linalg.lstsq(A, xs[ok].to_numpy(float), rcond=None)[0]
        xs_perp_est = xs[ok].to_numpy(float) - A @ b_s
        # 2) 2요인 추정
        X = np.column_stack([np.ones(int(ok.sum())), xm[ok].to_numpy(float), xs_perp_est])
        beta = np.linalg.lstsq(X, y[ok].to_numpy(float), rcond=None)[0]
        # 3) 사건창 AR — α 미사용 (ADR-015)
        wdts = cal[p:p + L]
        yw = sret[code].reindex(wdts)
        xmw = mret[ic].reindex(wdts)
        xsw = sec.reindex(wdts)
        okw = yw.notna() & xmw.notna() & xsw.notna()
        if int(okw.sum()) < L:
            rows.append({"event_id": r.event_id, "CAR2F": np.nan, "사유": "사건창 결측"})
            continue
        xsw_perp = xsw[okw].to_numpy(float) - np.column_stack(
            [np.ones(int(okw.sum())), xmw[okw].to_numpy(float)]) @ b_s
        pred = beta[1] * xmw[okw].to_numpy(float) + beta[2] * xsw_perp
        ar = yw[okw].to_numpy(float) - pred
        rows.append({"event_id": r.event_id, "CAR2F": float(ar.sum()),
                     "beta_m": float(beta[1]), "beta_s": float(beta[2]),
                     "n_est": int(ok.sum()), "사유": ""})
    return pd.DataFrame(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ADR-029 축 a — 업종 2요인")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    a = ap.parse_args(argv)

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    print(f"데이터: {root}\n[1/4] 업종 매핑 (KSIC 앞 2자리)")
    smap = sector_map(root)
    smap.to_csv(out / "m2a_sector_map.csv", index=False, encoding="utf-8-sig")
    ok_n = int(smap["매핑"].sum())
    print(f"  업종그룹 {smap['업종그룹'].nunique()}개 · 매핑 가능 기업 {ok_n}/50")
    print(smap.groupby("업종그룹").agg(기업수=("stock_code", "size"),
                                  매핑=("매핑", "first")).T.to_string())

    print("\n[2/4] 수익률·업종요인")
    sret, mret, mp, grp = market_and_sector(root, smap)
    cal = pd.DatetimeIndex(sorted(sret.index))

    print("[3/4] 2요인 CAR")
    d = M1.labeled_panel(root, a.analysis)
    s = M1.solo(d)
    s = s[s["sub_g1"].isin(CONFIRM)].copy()
    if "stock_code" not in s:
        cmap = keys.load_code_map(root / "market" / "market_of.csv")
        s = keys.add_stock_code(s, cmap, on_missing="keep")
    res = two_factor_car(s, sret, mret, mp, grp, cal, L=MAIN_L)
    s = s.merge(res, on="event_id", how="left")
    why = s.loc[s["CAR2F"].isna(), "사유"].value_counts().to_dict()
    print(f"  2요인 CAR 산출 {int(s['CAR2F'].notna().sum()):,}/{len(s):,}건 · 제외 사유 {why}")

    print("\n[4/4] 확인검정 4개 — 기준 vs 2요인")
    rows = []
    for stp in CONFIRM:
        g = s[(s["sub_g1"] == stp) & s["CAR2F"].notna()]
        base = BASELINE[stp]
        if len(g) < 3:
            rows.append({"하위유형": stp, "n": len(g), "기업": g["corp_code"].nunique(),
                         "기준_SE": base["SE"], "SE": np.nan, "SE_축소율": np.nan})
            continue
        cl = M1.cluster_firm(g.rename(columns={"CAR2F": "y2"}), "y2")
        # 같은 표본에서 시장조정 CAR도 다시 재어 "표본 효과"와 "모형 효과"를 분리한다
        cl0 = M1.cluster_firm(g, M1.MAIN_Y)
        rows.append({
            "하위유형": stp, "n": cl["n"], "기업": cl["기업"],
            "기준_SE": base["SE"], "기준_n": base["n"],
            "같은표본_시장조정_평균": cl0["평균"], "같은표본_시장조정_SE": cl0["SE"],
            "2요인_평균": cl["평균"], "2요인_SE": cl["SE"], "2요인_t": cl["t"],
            "beta_s_중앙": float(g["beta_s"].median()),
            "표본유지율": cl["n"] / base["n"],
            "SE_축소율_기준대비": 1 - cl["SE"] / base["SE"],
            "SE_축소율_같은표본대비": 1 - cl["SE"] / cl0["SE"] if cl0["SE"] else np.nan,
        })
    A = pd.DataFrame(rows)
    A.to_csv(out / "m2a_axis_a.csv", index=False, encoding="utf-8-sig")
    with pd.option_context("display.float_format", lambda v: f"{v:,.4f}"):
        print(A.to_string(index=False))

    js = {"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
          "사전등록과_다른점": "FDR이 KRX 업종지수 시계열을 주지 못해(목록만 가능) "
                        "LOO 동일가중 업종 포트폴리오로 대체. KRX-DESC의 Sector는 코스피 전부 결측",
          "업종그룹수": int(smap["업종그룹"].nunique()),
          "매핑기업": ok_n, "제외사유": why,
          "축a": A.to_dict("records"),
          "근거": "ADR-029 · ADR-001 · ADR-015 · ADR-012"}
    (out / "m2a_sector.json").write_text(json.dumps(js, ensure_ascii=False, indent=2,
                                                    default=float), encoding="utf-8")
    print(f"\n산출: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
