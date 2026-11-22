#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E1~E8 공통 — 확장 패널 만들기, 사전 고정 상수, 다중검정 보정, 부트스트랩.

이 모듈이 답하는 질문: **고도화 분석 스크립트들이 공유하는 표본·변수·상수는 무엇인가?**

`src/analysis/event_study.py`가 계산의 정본이고, 이 모듈은 그 위에서
(1) 증분 구간 CAR을 `ar_panel`에서 합산하고
(2) ADR-020이 사전 고정한 변수 변환(log·순위·윈저)을 적용하고
(3) BH FDR 보정과 기업 단위 군집 부트스트랩을 제공한다.

**회귀 자체는 여기서 하지 않는다** — `event_study.cross_section_regression()` 하나로만 돌린다
(팀 규약: 팀원이 각자 다른 방식으로 회귀를 돌리면 계수를 합칠 수 없다).

근거: ADR-020(사전계획) · ADR-004(사건창) · ADR-018(재무위험)
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import numpy as np
import pandas as pd

import keys
from paths import data_dir

# ---------------------------------------------------------------- 사전 고정 상수 (ADR-020)
TRAIN_END = pd.Timestamp("2025-12-31")
MAIN_Y = "CAR_0_1"
INCR_WINDOWS = ((2, 5), (6, 10), (11, 20))          # 서로 겹치지 않는 증분 구간 (H3)
ALL_Y = ("CAR_0_1", "CAR_2_5", "CAR_6_10", "CAR_11_20")
APPENDIX_Y = "CAR_-1_1"                              # 선행연구 비교용(부록)
RISK = "log_debt"                                    # 주 재무위험 변수
RISK_RAW = "debt_ratio"
BASE_GROUP = "지분변동"                                # 더미 기준 범주 (ADR-018과 동일)
MIN_CELL = 30                                        # 이보다 작은 칸은 해석하지 않는다 (ADR-018)
MIN_FIRMS_CELL = 10                                  # 에이전트 판정 문장의 최소 기업 수 (ADR-020 9절)
BOOT_B = 2000
BOOT_SEED = 20261119
FDR_Q = 0.05                                         # 주. 0.10을 병기한다
SMD_LIMIT = 0.25                                     # 불균형 판정선
WINSOR = 0.01                                        # 극단값 민감도 분위
# RCS 매듭 — log(1+debt_ratio) 스케일, 학습기간 5/35/65/95 백분위에서 사전 고정 (ADR-020 6절)
RCS_KNOTS = (0.1775, 0.5880, 0.9593, 1.5141)
# 해석 단위용 부채비율 분위값 — 학습기간 1/3·2/3 분위 (ADR-018 기준선과 동일)
DEBT_Q1, DEBT_Q3 = 0.798, 1.663

CONTROLS = ["log_assets", "roa_ytd", "sigma_pre", "CAR_-5_-1"]

NUMERIC = ["CAR_-5_-1", "CAR_-1_1", "CAR_0_1", "CAR_0_5", "CAR_0_20", "BHAR_0_20", "BHAR_0_60",
           "sigma", "sigma_pre", "beta", "n_est", "obs_max_rel_day", "n_merged",
           "debt_ratio", "liab_to_assets", "current_ratio", "op_margin", "roa_ytd",
           "ocf_to_assets_ytd", "icr", "log_assets", "debt_ratio_firm_mean",
           "debt_ratio_demeaned", "year"]
# overlap_*는 "True"/"False" 문자열이다 — NUMERIC에 넣으면 to_numeric이 전부 NaN으로
# 만들고, 그걸 모르고 `overlap_2 == 0`으로 거르면 표본이 조용히 0건이 된다. 불린으로 읽는다.
BOOLS = ("is_subsidiary", "later_corrected", "marginal", "capital_impaired",
         "overlap_1", "overlap_2", "overlap_20")


def find_root(arg: str | None = None) -> Path:
    root = Path(arg) if arg else data_dir()
    if not (root / "meta").exists():
        for cand in (root / "DArtB_공시데이터", Path("data/DArtB_공시데이터"),
                     Path("/opt/dartb/DArtB_공시데이터")):
            if (cand / "meta").exists():
                return cand
    if not (root / "meta").exists():
        raise SystemExit(f"{root}/meta 가 없습니다.")
    return root


def incremental_cars(ar: pd.DataFrame, windows=INCR_WINDOWS) -> pd.DataFrame:
    """`ar_panel`에서 증분 구간 CAR을 합산한다. **구간이 전부 관측된 사건만** 값을 준다.

    왜 부분 관측을 버리나: 구간 4일 중 2일만 더한 값을 같은 열에 섞으면 평균이 창 길이가
    다른 값들의 혼합이 된다. 관측이 모자란 사건은 NaN으로 두고 표본 수를 따로 보고한다.

    반환: event_id 색인, `CAR_2_5` 등 + `n_days_2_5`(실제 관측 일수)
    """
    a = ar[["event_id", "rel_day", "ar"]].copy()
    a["rel_day"] = pd.to_numeric(a["rel_day"], errors="coerce")
    a["ar"] = pd.to_numeric(a["ar"], errors="coerce")
    out = []
    for lo, hi in windows:
        w = a[(a["rel_day"] >= lo) & (a["rel_day"] <= hi)]
        g = w.groupby("event_id")["ar"].agg(["sum", "count"])
        full = hi - lo + 1
        name = f"CAR_{lo}_{hi}"
        g = g.rename(columns={"sum": name, "count": f"n_days_{lo}_{hi}"})
        g.loc[g[f"n_days_{lo}_{hi}"] < full, name] = np.nan   # 부분 관측은 버린다
        out.append(g)
    return pd.concat(out, axis=1)


def winsorize(s: pd.Series, lo_q: float, hi_q: float,
              ref: pd.Series | None = None) -> pd.Series:
    """분위를 `ref`(기본: 자기 자신)에서 뽑아 양끝을 자른다. 학습 표본 분위를 쓰려면 ref로 넘긴다."""
    r = s if ref is None else ref
    lo, hi = r.quantile(lo_q), r.quantile(hi_q)
    return s.clip(lower=lo, upper=hi)


def load_panel(root: Path, analysis: str = "analysis_market_adj",
               verbose: bool = True) -> pd.DataFrame:
    """`event_panel.csv` + 증분 구간 CAR + ADR-020 변수 변환 = **고도화 분석의 확장 패널**.

    `event_panel.csv`가 정본 표본이고(4,643사건), 여기서 행을 늘리거나 줄이지 않는다.
    """
    adir = root / analysis
    d = keys.read_table(adir / "event_panel.csv", keep_stock_code=True)
    d["event_date"] = pd.to_datetime(d["event_date"])
    for c in NUMERIC:
        if c in d:
            d[c] = pd.to_numeric(d[c], errors="coerce")
    d["corp_code"] = d["corp_code"].astype("object").astype(str)
    for c in BOOLS:
        if c in d:
            d[c] = d[c].astype(str).str.lower().isin(["true", "1", "y", "yes"])
    n0 = len(d)

    # 증분 구간 CAR
    ar = pd.read_csv(adir / "ar_panel.csv.gz",
                     dtype={"rcept_no": str, "corp_code": str, "event_id": str})
    inc = incremental_cars(ar)
    d = d.merge(inc, left_on="event_id", right_index=True, how="left")
    assert len(d) == n0, "증분 구간 조인에서 행 수가 바뀌었다 — event_id 중복 확인"

    # ADR-020 변수 변환. **분위·기준값은 학습기간에서만 뽑는다** (누수 방지, 철칙 1)
    tr = d["event_date"] <= TRAIN_END
    d["log_debt"] = np.log1p(d["debt_ratio"])
    ref = d.loc[tr, "debt_ratio"].dropna()
    d["debt_rank"] = d["debt_ratio"].apply(
        lambda v: np.nan if pd.isna(v) else float((ref <= v).mean()))
    d["icr_w"] = winsorize(d["icr"], WINSOR, 1 - WINSOR, ref=d.loc[tr, "icr"])
    d["log_debt_sq"] = d["log_debt"] ** 2
    d["period"] = np.where(tr, "학습", "검증")

    if verbose:
        got = int(d[RISK].notna().sum())
        print(f"  확장 패널 {len(d):,}사건 · 기업 {d['corp_code'].nunique()}개 · "
              f"{RISK} {got:,}건({got / len(d):.1%})")
        for y in ALL_Y:
            print(f"    {y:<12} 관측 {int(d[y].notna().sum()):,}건")
    return d


def family_dummies(d: pd.DataFrame, col: str = "category_group", base: str = BASE_GROUP,
                   interact: str | None = None):
    """사건 가족 더미(+ 교차항)를 만든다. 기준 범주는 계수에서 빠진다.

    `cross_section_regression`의 `fe`에 넣지 않는 이유: 교차항이 필요하고, fe로 넣으면
    결과표에서 term_type이 'fe'로 묶여 가족 효과를 따로 읽을 수 없다(run_conditional.py와 같은 이유).
    """
    d = d.copy()
    groups = [g for g in sorted(d[col].dropna().unique()) if g != base]
    gcols, icols = [], []
    for g in groups:
        k = f"G_{g}"
        d[k] = (d[col] == g).astype(float)
        gcols.append(k)
        if interact:
            ki = f"GxR_{g}"
            d[ki] = d[k] * d[interact]
            icols.append(ki)
    return d, gcols, icols, groups


def rcs_basis(x: pd.Series, knots=RCS_KNOTS) -> pd.DataFrame:
    """제한 3차 스플라인(restricted cubic spline) 기저. 매듭 k개 → 항 k−1개(선형 1 + 비선형 k−2).

    Harrell(2015)의 표준 꼴. 양 끝에서 선형으로 제한되므로 외삽이 폭주하지 않는다 —
    기업 50개 표본에서 자연 3차 스플라인보다 안전하다.
    """
    k = np.asarray(knots, float)
    K = len(k)
    if K < 3:
        raise ValueError("매듭이 3개 이상 필요하다")
    v = pd.to_numeric(x, errors="coerce").to_numpy(float)
    denom = (k[-1] - k[0]) ** 2
    cols = {"rcs1": v}
    for j in range(1, K - 1):                       # j = 1 .. K-2
        def pos(t):
            return np.where(v > t, (v - t) ** 3, 0.0)
        term = (pos(k[j - 1])
                - pos(k[K - 2]) * (k[-1] - k[j - 1]) / (k[-1] - k[K - 2])
                + pos(k[-1]) * (k[K - 2] - k[j - 1]) / (k[-1] - k[K - 2]))
        cols[f"rcs{j + 1}"] = term / denom
    return pd.DataFrame(cols, index=x.index)


def bh_fdr(p: np.ndarray | pd.Series, q: float = FDR_Q):
    """Benjamini–Hochberg. 반환: (기각 여부 bool 배열, 보정 p값(q-value)).

    족(family) 구성은 **호출하는 쪽이 사전에 정한 칸 목록**이다(ADR-020 4절).
    30건 미만 칸을 족에 넣으면 해석하지도 않을 칸이 보정 강도를 올리므로 미리 걸러서 넘긴다.
    """
    p = np.asarray(pd.Series(p), float)
    ok = ~np.isnan(p)
    m = int(ok.sum())
    rej = np.zeros_like(p, dtype=bool)
    adj = np.full_like(p, np.nan, dtype=float)
    if m == 0:
        return rej, adj
    idx = np.where(ok)[0]
    order = idx[np.argsort(p[idx])]
    ranked = p[order]
    # q-value = min over j>=i of (m/j)*p_j  (단조 보정)
    qv = ranked * m / np.arange(1, m + 1)
    qv = np.minimum.accumulate(qv[::-1])[::-1]
    qv = np.clip(qv, 0, 1)
    adj[order] = qv
    rej[order] = qv <= q
    return rej, adj


def cluster_bootstrap_ci(d: pd.DataFrame, value: str, stat: str = "mean",
                         cluster: str = "corp_code", b: int = BOOT_B,
                         seed: int = BOOT_SEED, conf: float = 0.95):
    """**기업을 통째로 복원추출**하는 군집 부트스트랩 신뢰구간 (ADR-020 4절).

    왜 사건 단위 부트스트랩으로는 안 되나: 같은 기업의 공시는 잔차가 함께 움직인다.
    사건을 독립으로 재표본하면 그 상관을 없애 버려 구간이 실제보다 좁게 나온다.
    기업째로 뽑으면 "기업 50개를 다시 뽑았다면 이 평균이 얼마나 달라졌겠나"를 센다.

    반환: dict(stat, lo, hi, n, n_clusters, se_boot, width)
    """
    x = pd.to_numeric(d[value], errors="coerce")
    sub = d.loc[x.notna(), [cluster]].assign(_v=x[x.notna()])
    if not len(sub):
        return {"stat": np.nan, "lo": np.nan, "hi": np.nan, "n": 0, "n_clusters": 0,
                "se_boot": np.nan, "width": np.nan}
    fn = np.mean if stat == "mean" else np.median
    groups = [g["_v"].to_numpy() for _, g in sub.groupby(cluster, observed=True)]
    G = len(groups)
    rng = np.random.default_rng(seed)
    draws = np.empty(b)
    for i in range(b):
        pick = rng.integers(0, G, G)
        draws[i] = fn(np.concatenate([groups[j] for j in pick]))
    a = (1 - conf) / 2
    lo, hi = np.nanpercentile(draws, [a * 100, (1 - a) * 100])
    return {"stat": float(fn(sub["_v"].to_numpy())), "lo": float(lo), "hi": float(hi),
            "n": int(len(sub)), "n_clusters": G, "se_boot": float(np.nanstd(draws, ddof=1)),
            "width": float(hi - lo)}


def iid_bootstrap_ci(d: pd.DataFrame, value: str, stat: str = "mean",
                     b: int = BOOT_B, seed: int = BOOT_SEED, conf: float = 0.95):
    """사건 단위 일반(iid) 부트스트랩 — 군집 구간과 **폭을 비교하기 위한 대조군**."""
    x = pd.to_numeric(d[value], errors="coerce").dropna().to_numpy()
    if not len(x):
        return {"stat": np.nan, "lo": np.nan, "hi": np.nan, "n": 0, "width": np.nan}
    fn = np.mean if stat == "mean" else np.median
    rng = np.random.default_rng(seed)
    draws = np.array([fn(rng.choice(x, len(x), replace=True)) for _ in range(b)])
    a = (1 - conf) / 2
    lo, hi = np.nanpercentile(draws, [a * 100, (1 - a) * 100])
    return {"stat": float(fn(x)), "lo": float(lo), "hi": float(hi), "n": int(len(x)),
            "width": float(hi - lo)}


def q1q3_effect(coef: float, se: float = np.nan) -> tuple[float, float]:
    """계수를 "부채비율 1분위값 → 3분위값" 변화량으로 바꾼다 (ADR-020 2-1).

    log_debt 스케일이므로 Δx = log(1+Q3) − log(1+Q1). 비전공 심사위원이 읽을 수 있는 단위다.
    """
    dx = np.log1p(DEBT_Q3) - np.log1p(DEBT_Q1)
    return coef * dx, se * dx


def smd(a: pd.Series, b: pd.Series) -> float:
    """표준화 평균 차이. |SMD| > 0.25면 불균형으로 본다 (ADR-020 7절)."""
    a = pd.to_numeric(a, errors="coerce").dropna()
    b = pd.to_numeric(b, errors="coerce").dropna()
    if len(a) < 2 or len(b) < 2:
        return np.nan
    sp = np.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 2)
    return float((a.mean() - b.mean()) / sp) if sp > 0 else np.nan


def psd_check(r: pd.DataFrame) -> list[str]:
    """이중 군집 공분산이 **음의 분산**을 낸 항 목록. 빈 목록이면 정상.

    왜 필요한가: 이중(기업×공시일) 군집 공분산은 `V₁ + V₂ − V₁₂`로 만들어지므로
    **양정부호가 보장되지 않는다.** 대각이 음수가 되면 그 항의 SE가 NaN이 되고 검정이 무효다.
    numpy는 `invalid value encountered in sqrt` 경고만 남기고 지나가므로, 우리가 직접 보고
    **그 항이 관심 계수인지 고정효과 잡항인지**를 밝힌다.
    """
    fit = r.attrs.get("fit")
    if fit is None:
        return []
    v = np.diag(fit.cov_params())
    return [str(t) for t, x in zip(r.index, v) if x < 0]


def advanced_dir(root: Path, analysis: str = "analysis_market_adj") -> Path:
    p = root / analysis / "advanced"
    p.mkdir(parents=True, exist_ok=True)
    return p
