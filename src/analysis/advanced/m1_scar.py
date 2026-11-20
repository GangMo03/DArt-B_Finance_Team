#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ADR-029 주 명세 — 표준화 CAR(SCAR) + BMP + Kolari–Pynnönen.

이 스크립트가 답하는 질문: **사건별 변동성으로 표준화하고 횡단면 상관을 보정하면,
같은 가설의 표준오차가 얼마나 줄어드는가?**

명세는 [ADR-029](../../../docs/decisions/ADR-029-잡음-축소-주명세와-강건성축.md)에
**계산 전에 고정**했다. 새 가설을 만들지 않는다 — 기존 대상 6개를 다시 추정한다.

    SCAR_i = CAR_i / (σ_pre,i × √L)                     σ_pre = [−60,−11]거래일 AR 표준편차
    t_BMP  = mean(SCAR) / (sd(SCAR)/√N)                 Boehmer·Musumeci·Poulsen (1991)
    t_KP   = t_BMP × √((1 − r̄)/(1 + (N−1) r̄))          Kolari·Pynnönen (2010)
             r̄ ≤ 0이면 보정하지 않는다 (ADR-029 1-2절)

쓰는 법
    python src/analysis/advanced/m1_scar.py                # 전체
    python src/analysis/advanced/m1_scar.py --no-cache     # 하위유형 라벨 다시 스캔

산출 (`<데이터>/analysis_market_adj/advanced/`)
    m0_labeled.csv        사건 단위 패널 + sub_g1 라벨 (m2가 재사용하는 캐시)
    m1_ar_matrix.csv.gz   기업 × 날짜 시장조정 AR (KP r̄·Corrado 순위용)
    m1_confirmatory.csv   확인검정 4개 — 기준 SE vs SCAR SE
    m1_rbar.csv           연도별 r̄
    m1_scar.json          요약

근거: ADR-029 · ADR-015(시장조정) · ADR-016(군집) · ADR-017(σ_pre) · ADR-023(확인검정)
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
from scipy import stats as st  # noqa: E402

import common as C  # noqa: E402
import keys  # noqa: E402
from event_study import _cluster_test, assign_event_dates, stock_returns  # noqa: E402

# ---------------------------------------------------------------- 사전 고정 (ADR-029)
MAIN_Y = "CAR_0_1"
MAIN_L = 2                       # 창 (0,+1) 길이
SEC_Y = "CAR_0_5"
SEC_L = 6
MIN_SIGMA_OBS = 20               # σ_pre 관측 최소 일수
ANALYSIS_END = "20260831"
TRAIN_END = pd.Timestamp("2025-12-31")
TEST_END = pd.Timestamp("2026-06-30")
# ADR-029 3-2절 기준값 — **사후 변경 금지**
BASELINE = {
    "공급계약-규모상": dict(예상="+", n=186, 기업=24, 평균=0.009862, SE=0.002517, p_Holm=0.001379),
    "실적-영업이익감소": dict(예상="-", n=92, 기업=29, 평균=-0.013267, SE=0.004464, p_Holm=0.009025),
    "공급계약-규모하": dict(예상="+", n=228, 기업=23, 평균=0.002727, SE=0.001661, p_Holm=0.114887),
    "실적-영업이익증가": dict(예상="+", n=145, 기업=35, 평균=0.010271, SE=0.006535, p_Holm=0.114887),
}
CONFIRM = list(BASELINE)


def holm(p: np.ndarray) -> np.ndarray:
    """Holm–Bonferroni. g1_subtype.holm과 같은 규칙(족 = 그 축의 확인검정 4개)."""
    p = np.asarray(p, float)
    m = len(p)
    order = np.argsort(p)
    adj = np.empty(m)
    run = 0.0
    for i, j in enumerate(order):
        run = max(run, (m - i) * p[j])
        adj[j] = min(1.0, run)
    return adj


# ---------------------------------------------------------------- 하위유형 라벨
def labeled_panel(root: Path, analysis: str, use_cache: bool = True,
                  verbose: bool = True) -> pd.DataFrame:
    """확장 패널 + `sub_g1` 하위유형 라벨. g1_subtype의 분류를 그대로 재사용한다.

    왜 g1을 import 하나: 분류 규칙을 베껴 쓰면 두 곳이 달라진다. ADR-023의 분류는
    g1_subtype.py가 정본이고 이 모듈은 라벨을 받아 쓴다.
    """
    out = C.advanced_dir(root, analysis)
    cache = out / "m0_labeled.csv"
    if use_cache and cache.exists():
        d = keys.read_table(cache, keep_stock_code=True)
        d["event_date"] = pd.to_datetime(d["event_date"])
        for c in C.NUMERIC + ["SCAR_0_1", "SCAR_0_5", "_ratio", "_opchg"]:
            if c in d:
                d[c] = pd.to_numeric(d[c], errors="coerce")
        for c in C.BOOLS:
            if c in d:
                d[c] = d[c].astype(str).str.lower().isin(["true", "1", "y", "yes"])
        if verbose:
            print(f"  라벨 캐시 사용: {cache.name} ({len(d):,}행)")
        return d

    import g1_subtype as G1

    d = C.load_panel(root, analysis, verbose=False)
    fs = pd.read_csv(root / "meta" / "filings_selected.csv", dtype=str)
    fs = fs[(fs["is_correction"].str.lower() != "true") & (fs["rcept_dt"] <= ANALYSIS_END)]
    ft = pd.read_csv(root / "meta" / "filing_terms.csv", dtype={"rcept_no": str})
    fs = fs.merge(ft[["rcept_no", "증자방식"]], on="rcept_no", how="left")

    want = {r.rcept_no: r.category for r in fs.itertuples()
            if r.category in ("공급계약", "배당", "실적")}
    if verbose:
        print(f"  tables.jsonl 스캔 ({len(want):,}건 대상) — 2GB라 몇 분 걸린다")
    ex = G1.scan_tables(root, want)

    cr = fs[(fs["category"] == "공급계약") & (fs["rcept_dt"] <= "20251231")]
    vals = [v for v in (ex.get(r, {}).get("매출액대비") for r in cr["rcept_no"]) if v is not None]
    med_ratio = float(np.median(vals)) if vals else np.nan

    fs["subtype_g1"] = [G1.subtype_of(r, ex.get(r["rcept_no"], {}), med_ratio)
                        for _, r in fs.iterrows()]
    lab = fs.dropna(subset=["subtype_g1"]).copy().rename(columns={"subtype_g1": "subtype"})
    cal = pd.DatetimeIndex(pd.read_csv(root / "market" / "calendar.csv")["date"].astype(str))
    lab = assign_event_dates(lab, cal.sort_values(), lag=0)
    lab = lab[lab["event_pos"] >= 0]
    lab["event_date"] = pd.to_datetime(lab["event_date"])
    lab["corp_code"] = lab["corp_code"].astype(str)
    uniq = (lab.groupby(["corp_code", "event_date"])["subtype"]
            .agg(lambda s: s.iloc[0] if s.nunique() == 1 else None)
            .rename("sub_g1").reset_index())

    # 중요도 필터(축 c)용 원시값도 사건 단위로 붙인다 — 분위는 m2가 학습기간에서 뽑는다
    lab["_ratio"] = lab["rcept_no"].map(lambda r: (ex.get(r, {}) or {}).get("매출액대비"))
    lab["_opchg"] = lab["rcept_no"].map(
        lambda r: (ex.get(r, {}) or {}).get("영업이익_전년동기증감율"))
    raw = (lab.groupby(["corp_code", "event_date"])[["_ratio", "_opchg"]]
           .agg(lambda s: s.dropna().iloc[0] if s.notna().any() else np.nan).reset_index())

    n0 = len(d)
    d = d.merge(uniq, on=["corp_code", "event_date"], how="left")
    d = d.merge(raw, on=["corp_code", "event_date"], how="left")
    assert len(d) == n0, "라벨 조인에서 행 수가 바뀌었다"
    d = add_scar(d)
    d.to_csv(cache, index=False, encoding="utf-8-sig")
    if verbose:
        print(f"  공급계약 매출액대비 학습기간 중앙값 {med_ratio:.2f}% · "
              f"라벨 {int(d['sub_g1'].notna().sum()):,}건 → 캐시 저장")
    return d


def add_scar(d: pd.DataFrame) -> pd.DataFrame:
    """SCAR 열을 더한다. σ_pre 결측·관측 부족은 NaN (ADR-029 1-1절)."""
    d = d.copy()
    sp = pd.to_numeric(d["sigma_pre"], errors="coerce")
    ok = sp.notna() & (sp > 0)
    if "n_est" in d:
        ok &= pd.to_numeric(d["n_est"], errors="coerce").fillna(0) >= MIN_SIGMA_OBS
    for y, L in ((MAIN_Y, MAIN_L), (SEC_Y, SEC_L)):
        if y in d:
            v = pd.to_numeric(d[y], errors="coerce") / (sp * np.sqrt(L))
            d[f"SCAR_{y.split('_', 1)[1]}"] = v.where(ok)
    return d


# ---------------------------------------------------------------- AR 행렬과 r̄
def ar_matrix(root: Path, out: Path, use_cache: bool = True,
              verbose: bool = True) -> pd.DataFrame:
    """기업 × 날짜 **시장조정 AR** 행렬. KP의 r̄와 Corrado 순위에 쓴다.

    `ar_panel.csv.gz`는 rel_day −5~+60만 담아 추정기간이 없다. 시장조정모형은
    `AR = R − Rm`이라 사건과 무관하게 한 번 만들어 둘 수 있다(ADR-015).
    거래정지일은 `stock_returns`가 거래량 0을 결측으로 돌린다(ADR-012).
    """
    cache = out / "m1_ar_matrix.csv.gz"
    if use_cache and cache.exists():
        m = pd.read_csv(cache, index_col=0)
        m.index = pd.to_datetime(m.index)
        if verbose:
            print(f"  AR 행렬 캐시 사용 ({m.shape[0]:,}일 × {m.shape[1]}종목)")
        return m
    # **prices.csv를 직접 읽는다.** `panel.load_standard_panel`은 prices에서 `volume`을
    # 떼어 내므로(panel.py:292) 그걸 쓰면 `stock_returns`의 거래정지 처리가 조용히 꺼진다
    # — ADR-012가 적용되지 않는다. 여기서는 volume을 살려 넘긴다.
    # (주 파이프라인의 car_table은 이 처리가 빠진 상태다. CAR(0,+1) 창에 정지일이 걸린
    #  사건 9건·CAR(0,+5) 12건 — `_workspace/p6_경모_ADR012-미적용_판단요청.md`)
    pr = pd.read_csv(root / "market" / "prices.csv", dtype=str, encoding="utf-8-sig")
    pr["date"] = pd.to_datetime(pr["date"], errors="coerce")
    pr["stock_code"] = pr["stock_code"].astype(str).str.zfill(6)
    for c in ("close", "volume"):
        pr[c] = pd.to_numeric(pr[c].str.replace(",", "", regex=False), errors="coerce")
    idx = pd.read_csv(root / "market" / "indices.csv", dtype=str, encoding="utf-8-sig")
    idx["date"] = pd.to_datetime(idx["date"], errors="coerce")
    idx["close"] = pd.to_numeric(idx["close"].str.replace(",", "", regex=False), errors="coerce")
    mof = keys.read_table(root / "market" / "market_of.csv", keep_stock_code=True)
    sret = stock_returns(pr[["date", "stock_code", "close", "volume"]])   # ADR-012 적용
    mret = stock_returns(idx[["date", "index_code", "close"]], key="index_code",
                         halt_col=None)
    mp = dict(zip(mof["stock_code"].astype(str), mof["index_code"].astype(str)))
    cols = {}
    for sc in sret.columns:
        ic = mp.get(str(sc))
        if ic is None or ic not in mret.columns:
            continue
        cols[sc] = sret[sc] - mret[ic]
    m = pd.DataFrame(cols).sort_index()
    m.to_csv(cache, encoding="utf-8")
    if verbose:
        print(f"  AR 행렬 {m.shape[0]:,}일 × {m.shape[1]}종목 → 캐시 저장")
    return m


def rbar(m: pd.DataFrame, lo: str | None = None, hi: str | None = None,
         min_obs: int = 60) -> tuple[float, int]:
    """기업 쌍 AR 상관의 단순 평균 — 구간 진단용. 반환: (평균 상관, 쌍 수).

    **이 값을 KP 보정에 그대로 넣으면 안 된다.** 이것은 "아무 두 기업의 AR이 같은 날
    얼마나 함께 움직이나"이고, KP가 필요한 것은 "**같은 사건창에 든** 사건 쌍의 상관"이다.
    창이 겹치지 않는 사건 쌍의 상관은 0으로 들어가야 한다 — `rbar_events()`가 그 일을 한다.
    """
    x = m.loc[lo:hi] if (lo or hi) else m
    x = x.loc[:, x.notna().sum() >= min_obs]
    if x.shape[1] < 2:
        return float("nan"), 0
    cm = x.corr(min_periods=min_obs).to_numpy(float)
    iu = np.triu_indices_from(cm, k=1)
    v = cm[iu]
    v = v[~np.isnan(v)]
    return (float(v.mean()), int(v.size)) if v.size else (float("nan"), 0)


def corr_by_year(m: pd.DataFrame, min_obs: int = 60) -> dict[int, pd.DataFrame]:
    """연도별 기업 쌍 AR 상관 행렬. 겹치는 사건 쌍은 같은 해이므로 그 해 상관을 쓴다."""
    out = {}
    for yr in sorted({t.year for t in m.index}):
        x = m.loc[f"{yr}-01-01":f"{yr}-12-31"]
        x = x.loc[:, x.notna().sum() >= min_obs]
        if x.shape[1] >= 2:
            out[yr] = x.corr(min_periods=min_obs)
    return out


def rbar_events(g: pd.DataFrame, cmats: dict[int, pd.DataFrame], L: int,
                pos_col: str = "event_pos") -> tuple[float, int, int]:
    """**사건 쌍** 기준 평균 상관 r̄ (ADR-029 1-2절).

    창이 겹치는 쌍만 상관을 더하고, 겹치지 않는 쌍은 0으로 센다. 분모는 전체 쌍 수다.
    창 길이 L이면 시작 위치 차이가 L−1 이하일 때 겹친다.

    반환: (r̄, 겹치는 쌍 수, 전체 쌍 수)
    """
    d = g.dropna(subset=[pos_col]).copy()
    d["pos_i"] = pd.to_numeric(d[pos_col], errors="coerce").astype("Int64")
    d = d.dropna(subset=["pos_i"])
    n = len(d)
    if n < 2:
        return float("nan"), 0, 0
    total = n * (n - 1) // 2
    by_pos: dict[int, list[tuple[str, int]]] = {}
    for r in d.itertuples():
        by_pos.setdefault(int(r.pos_i), []).append((str(r.stock_code), int(r.event_date.year)))
    s, k = 0.0, 0

    def pair_corr(a: str, b: str, yr: int) -> float:
        if a == b:
            return 1.0
        cm = cmats.get(yr)
        if cm is None or a not in cm.index or b not in cm.columns:
            return 0.0
        v = cm.at[a, b]
        return 0.0 if pd.isna(v) else float(v)

    positions = sorted(by_pos)
    for i, p in enumerate(positions):
        here = by_pos[p]
        for a_i in range(len(here)):                      # 같은 시작일 쌍
            for b_i in range(a_i + 1, len(here)):
                s += pair_corr(here[a_i][0], here[b_i][0], here[a_i][1]); k += 1
        for q in positions[i + 1:]:                       # 시작일이 L−1 이내로 다른 쌍
            if q - p > L - 1:
                break
            for a in here:
                for b in by_pos[q]:
                    s += pair_corr(a[0], b[0], a[1]); k += 1
    return (s / total if total else float("nan")), k, total


def bmp_kp(scar: np.ndarray, r: float, one_sided: str | None = None) -> dict:
    """BMP 표준화 횡단면 t + KP 보정. `one_sided`가 '+'/'-'면 단측 p."""
    s = np.asarray(scar, float)
    s = s[~np.isnan(s)]
    n = s.size
    if n < 3:
        return dict(n=n, mean=np.nan, se=np.nan, t_bmp=np.nan, t_kp=np.nan,
                    p=np.nan, kp_factor=np.nan)
    mean = float(s.mean())
    se = float(s.std(ddof=1) / np.sqrt(n))
    t_bmp = mean / se if se > 0 else np.nan
    # KP 보정: r̄ <= 0이면 보정하지 않는다 (ADR-029 1-2절 — 보정으로 t를 키우지 않는다)
    if np.isnan(r) or r <= 0:
        factor = 1.0
    else:
        factor = float(np.sqrt((1 - r) / (1 + (n - 1) * r)))
    t_kp = t_bmp * factor
    df = n - 1
    if one_sided == "+":
        p = float(st.t.sf(t_kp, df))
    elif one_sided == "-":
        p = float(st.t.cdf(t_kp, df))
    else:
        p = float(2 * st.t.sf(abs(t_kp), df))
    return dict(n=n, mean=mean, se=se, t_bmp=t_bmp, t_kp=t_kp, p=p,
                kp_factor=factor, se_eff=se / factor if factor else np.nan)


def cluster_firm(g: pd.DataFrame, y: str) -> dict:
    """기준(baseline)과 같은 방식 — 기업 단위 군집 t (ADR-016).

    `_cluster_test`는 **(n, mean, t, p, G)**를 돌려준다(SE가 아니라 t가 세 번째다).
    SE는 `|mean / t|`로 되돌린다 — g1_subtype.firm_stats와 같은 값이 나온다.
    """
    x = pd.to_numeric(g[y], errors="coerce")
    ok = x.notna()
    n, mean, t, p, nc = _cluster_test(x[ok].to_numpy(float),
                                      g.loc[ok, "corp_code"].to_numpy())
    se = abs(mean / t) if t and t == t and t != 0 else float("nan")
    return dict(n=int(n), 기업=int(nc), 평균=float(mean), SE=float(se),
                t=float(t), p=float(p))


def solo(d: pd.DataFrame, y: str = MAIN_Y) -> pd.DataFrame:
    """단독 사건 + 하위유형 라벨 + 종속변수 관측 (ADR-016·023)."""
    return d[(d["n_merged"] == 1) & d["sub_g1"].notna() & d[y].notna()].copy()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ADR-029 주 명세 (SCAR·BMP·KP)")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    ap.add_argument("--no-cache", action="store_true")
    a = ap.parse_args(argv)

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    print(f"데이터: {root}\n[1/4] 하위유형 라벨")
    d = labeled_panel(root, a.analysis, use_cache=not a.no_cache)
    if "SCAR_0_1" not in d:
        d = add_scar(d)

    print("[2/4] AR 행렬과 r̄")
    m = ar_matrix(root, out, use_cache=not a.no_cache)
    r_pair, pairs = rbar(m)
    cmats = corr_by_year(m)
    rows = [{"구간": "전체", "기업쌍_평균상관": r_pair, "쌍": pairs}]
    for yr in sorted(cmats):
        rv, pc = rbar(m, f"{yr}-01-01", f"{yr}-12-31")
        rows.append({"구간": str(yr), "기업쌍_평균상관": rv, "쌍": pc})
    R = pd.DataFrame(rows)
    print(f"  기업쌍 평균 상관(전체) = {r_pair:+.4f} (쌍 {pairs:,})")
    for _, r in R.iloc[1:].iterrows():
        print(f"    {r['구간']}: {r['기업쌍_평균상관']:+.4f}")

    # 사건의 거래일 위치 — 창 겹침 판정에 쓴다
    cal = pd.DatetimeIndex(sorted(m.index))
    d["event_pos"] = cal.searchsorted(d["event_date"].to_numpy())
    d.loc[d["event_pos"] >= len(cal), "event_pos"] = np.nan

    print("[3/4] 확인검정 4개 — 기준 SE vs SCAR")
    s = solo(d)
    recs = []
    for stp in CONFIRM:
        g = s[s["sub_g1"] == stp]
        base = BASELINE[stp]
        side = base["예상"]
        cl = cluster_firm(g, MAIN_Y)
        r_ev, k_ov, k_tot = rbar_events(g, cmats, MAIN_L)
        sc = bmp_kp(g["SCAR_0_1"].to_numpy(float), r_ev, one_sided=side)
        sc["r_ev"], sc["겹친쌍"], sc["전체쌍"] = r_ev, k_ov, k_tot
        # 재현 확인: 기준값과 지금 계산한 군집 SE가 어긋나면 입력이 달라진 것이다
        drift = abs(cl["SE"] - base["SE"]) / base["SE"] if base["SE"] else np.nan
        recs.append({
            "하위유형": stp, "예상": side,
            "n": sc["n"], "기업": cl["기업"],
            "기준_평균": base["평균"], "기준_SE": base["SE"], "기준_p_Holm": base["p_Holm"],
            "재현_평균": cl["평균"], "재현_SE": cl["SE"], "재현_t": cl["t"],
            "재현편차": drift,
            "SCAR_평균": sc["mean"], "SCAR_SE": sc["se"],
            "t_BMP": sc["t_bmp"], "t_KP": sc["t_kp"], "KP계수": sc["kp_factor"],
            "r̄_사건쌍": sc["r_ev"], "겹친쌍": sc["겹친쌍"], "전체쌍": sc["전체쌍"],
            "p_단측": sc["p"],
        })
    T = pd.DataFrame(recs)
    T["p_Holm"] = holm(T["p_단측"].to_numpy(float))
    T["판정"] = np.where(T["p_Holm"] < 0.05, "방향 지지", "지지 못함")
    # 잡음 축소율: SCAR은 단위가 다르므로 **t 통계량의 절대값 비**로 읽는다
    T["t_기준"] = T["기준_평균"] / T["기준_SE"]
    T["t_개선율"] = T["t_KP"].abs() / T["t_기준"].abs() - 1
    T.to_csv(out / "m1_confirmatory.csv", index=False, encoding="utf-8-sig")

    with pd.option_context("display.float_format", lambda v: f"{v:,.4f}"):
        print(T[["하위유형", "n", "기업", "기준_SE", "재현_SE", "재현편차",
                 "t_기준", "t_BMP", "KP계수", "t_KP", "p_Holm", "판정"]].to_string(index=False))

    print("\n[4/4] 전체·부 창")
    extra = {}
    for y, scol, L in ((MAIN_Y, "SCAR_0_1", MAIN_L), (SEC_Y, "SCAR_0_5", SEC_L)):
        g = solo(d, y)
        r_ev, k_ov, k_tot = rbar_events(g, cmats, L)
        sc = bmp_kp(g[scol].to_numpy(float), r_ev)
        sc["r_ev"], sc["겹친쌍"], sc["전체쌍"] = r_ev, k_ov, k_tot
        extra[y] = {"군집": cluster_firm(g, y), "SCAR": sc}
        c = extra[y]["군집"]
        print(f"  {y}: 군집 t {c['t']:+.2f} (n={c['n']:,}·기업{c['기업']}) · "
              f"BMP t {sc['t_bmp']:+.2f} → KP t {sc['t_kp']:+.2f} "
              f"(r̄={r_ev:.5f}, 계수 {sc['kp_factor']:.3f}, 겹친쌍 {k_ov:,}/{k_tot:,})")

    R.to_csv(out / "m1_rbar.csv", index=False, encoding="utf-8-sig")
    js = {"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
          "기업쌍_평균상관": {"전체": r_pair, "쌍": pairs,
                        "연도별": {r["구간"]: r["기업쌍_평균상관"]
                                for _, r in R.iloc[1:].iterrows()}},
          "확인검정": T.to_dict("records"),
          "창별": {k: {kk: {k3: (None if isinstance(v3, float) and np.isnan(v3) else v3)
                          for k3, v3 in vv.items()} for kk, vv in v.items()}
                 for k, v in extra.items()},
          "표본": {"라벨": int(d["sub_g1"].notna().sum()),
                 "단독라벨": int(len(solo(d))),
                 "SCAR관측": int(d["SCAR_0_1"].notna().sum())},
          "근거": "ADR-029 · ADR-015 · ADR-016 · ADR-017 · ADR-023"}
    (out / "m1_scar.json").write_text(json.dumps(js, ensure_ascii=False, indent=2,
                                                 default=float), encoding="utf-8")
    print(f"\n산출: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
