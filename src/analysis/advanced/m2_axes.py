#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ADR-029 강건성 축 b~e + 방향 적중률(D1) + 분포 예측 pinball(P1).

이 스크립트가 답하는 질문: **잡음원을 하나씩 걷어내면 같은 가설의 표준오차·구간 폭·
손실이 얼마나 줄어드는가 — 그리고 표본을 얼마나 잃는가?**

기준·필터·분위는 [ADR-029](../../../docs/decisions/ADR-029-잡음-축소-주명세와-강건성축.md)에
**계산 전에 고정**했다. 축은 **서로 쌓지 않는다**(최적 조합 찾기 = p-hacking).

    b  깨끗한 표본   overlap_2==0 · n_merged==1 · +1~+5일 후속 공시 없음 · 실적시즌 표시
    c  중요도 필터   공급계약 매출액대비 상위 1/3 · 실적 |영업이익증감율| 상위 1/3 (학습기간 분위)
    d  강건 통계     중앙값 · 10% 절사평균 (기업군집 부트스트랩) · Corrado(1989) 순위검정
    e  축소 추정     하위유형 변량효과 MixedLM 부분 풀링 (ADR-026 틀)
    D1 방향 적중률   학습 중앙값 부호로 2026-01~06 부호 맞히기
    P1 분포 예측     pinball q∈{.10,.25,.50,.75,.90}, σ_pre 표준화 분위

쓰는 법
    python src/analysis/advanced/m2_axes.py

산출 (`<데이터>/analysis_market_adj/advanced/`)
    m2_axis_b.csv  m2_axis_c.csv  m2_axis_d.csv  m2_axis_e.csv
    m2_direction.csv  m2_pinball.csv  m2_axes.json

근거: ADR-029 · ADR-016 · ADR-018 · ADR-023 · ADR-026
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
import m1_scar as M1  # noqa: E402

TRAIN_END = M1.TRAIN_END
TEST_END = M1.TEST_END
MAIN_Y = M1.MAIN_Y
CONFIRM = M1.CONFIRM
BASELINE = M1.BASELINE
RANK_LO, RANK_HI = -250, 5          # Corrado 순위 구간 (사전 고정)
TRIM = 0.10                          # 절사평균 (사전 고정)
IMPORTANCE_Q = 2 / 3                 # 상위 1/3 = 학습기간 2/3 분위 이상 (사전 고정)
PINBALL_Q = (0.10, 0.25, 0.50, 0.75, 0.90)


# ---------------------------------------------------------------- 공통
def summarize(g: pd.DataFrame, y: str, label: str, stp: str) -> dict:
    """한 칸의 (n, 기업, 평균, 군집 SE, t, 기준 대비 축소율)."""
    cl = M1.cluster_firm(g, y)
    base = BASELINE[stp]
    red = 1 - cl["SE"] / base["SE"] if base["SE"] and cl["SE"] == cl["SE"] else np.nan
    return {"축": label, "하위유형": stp, "n": cl["n"], "기업": cl["기업"],
            "평균": cl["평균"], "SE": cl["SE"], "t": cl["t"],
            "기준_n": base["n"], "기준_SE": base["SE"],
            "표본유지율": cl["n"] / base["n"] if base["n"] else np.nan,
            "SE_축소율": red}


def earnings_season(d: pd.DataFrame) -> pd.Series:
    """학습기간 정기보고서 공시가 분기마다 가장 몰린 **2주**를 실적시즌으로 표시한다.

    걸러내지 않는다 — 실적 공시가 분석 대상이라 걸러내면 표본이 사라진다(ADR-029 2-b).
    """
    reg = d[(d["category_group"] == "정기보고서") & (d["event_date"] <= TRAIN_END)]
    weeks = set()
    if len(reg):
        wk = reg["event_date"].dt.isocalendar()
        cnt = pd.Series(1, index=reg.index).groupby([wk["week"]]).sum()
        for q, lo, hi in ((1, 1, 13), (2, 14, 26), (3, 27, 39), (4, 40, 53)):
            sub = cnt[(cnt.index >= lo) & (cnt.index <= hi)]
            weeks.update(int(w) for w in sub.nlargest(2).index)
    w = d["event_date"].dt.isocalendar()["week"].astype(int)
    return w.isin(weeks)


def followup(d: pd.DataFrame, cal: pd.DatetimeIndex) -> pd.Series:
    """사건일 +1~+5거래일에 **같은 기업의 다른 공시**가 있으면 True."""
    pos = pd.Series(cal.searchsorted(d["event_date"].to_numpy()), index=d.index)
    byfirm: dict[str, np.ndarray] = {
        k: np.sort(v.to_numpy()) for k, v in pos.groupby(d["corp_code"].to_numpy())}
    out = []
    for i, p in pos.items():
        arr = byfirm[d.at[i, "corp_code"]]
        lo, hi = np.searchsorted(arr, p + 1), np.searchsorted(arr, p + 5, side="right")
        out.append(hi > lo)
    return pd.Series(out, index=d.index)


# ---------------------------------------------------------------- 축 d
def trimmed_mean(x: np.ndarray, p: float = TRIM) -> float:
    v = np.sort(np.asarray(x, float)[~np.isnan(x)])
    k = int(np.floor(len(v) * p))
    return float(v[k:len(v) - k].mean()) if len(v) - 2 * k > 0 else np.nan


def corrado(g: pd.DataFrame, armat: pd.DataFrame, cal: pd.DatetimeIndex,
            L: int = 2) -> dict:
    """Corrado(1989) 순위검정. 순위 구간 [−250, +5]거래일 (ADR-029 2-d 고정).

    사건별로 그 기업의 AR을 순위 구간 안에서 순위화하고, **표준화 순위**
    `U = K/(T+1) − 0.5`의 사건창 평균을 사건 단위 통계량으로 쓴다. 분포 가정이 없다.
    횡단면 SE는 사건 간 표준편차(기업 군집 보정은 `_cluster_test`로 따로 계산).
    """
    vals, firms = [], []
    pos = cal.searchsorted(g["event_date"].to_numpy())
    for (i, row), p in zip(g.iterrows(), pos):
        sc = str(row.get("stock_code") or "").zfill(6)
        if sc not in armat.columns:
            continue
        lo, hi = p + RANK_LO, p + RANK_HI
        if lo < 0 or hi >= len(cal):
            continue
        ser = armat[sc].iloc[lo:hi + 1].dropna()
        T = len(ser)
        if T < 120:
            continue
        rk = ser.rank()
        u = rk / (T + 1) - 0.5
        win = armat[sc].iloc[p:p + L].dropna().index
        uw = u.reindex(win).dropna()
        if not len(uw):
            continue
        vals.append(float(uw.mean()))
        firms.append(row["corp_code"])
    v = np.asarray(vals, float)
    if v.size < 3:
        return dict(n=int(v.size), mean=np.nan, se=np.nan, t=np.nan, p=np.nan)
    gg = pd.DataFrame({"u": v, "corp_code": firms})
    cl = M1.cluster_firm(gg.rename(columns={"u": "y"}), "y")
    return dict(n=cl["n"], 기업=cl["기업"], mean=cl["평균"], se=cl["SE"],
                t=cl["t"], p=cl["p"])


# ---------------------------------------------------------------- D1 · P1
def direction_hit(d: pd.DataFrame, col: str, y: str = MAIN_Y, min_n: int = 30) -> dict:
    """학습기간 중앙값 부호로 검증기간 부호를 맞힌 비율 + 다수부호 기준선."""
    tr = d[(d["event_date"] <= TRAIN_END) & d[col].notna() & d[y].notna()]
    te = d[(d["event_date"] > TRAIN_END) & (d["event_date"] <= TEST_END)
           & d[col].notna() & d[y].notna()]
    med = tr.groupby(col)[y].agg(["median", "size"])
    ok = med[med["size"] >= min_n]
    te = te[te[col].isin(ok.index)]
    if not len(te):
        return dict(학습n=len(tr), 검증n=0, 적중률=np.nan, ci_lo=np.nan, ci_hi=np.nan,
                    기준선=np.nan, 기업=0)
    pred = np.sign(te[col].map(ok["median"]))
    hit = (np.sign(te[y]) == pred).to_numpy(float)
    p = float(hit.mean())
    lo, hi = st.beta.ppf([0.025, 0.975], hit.sum() + 0.5, len(hit) - hit.sum() + 0.5)
    base = float(max((te[y] > 0).mean(), (te[y] <= 0).mean()))
    return dict(학습n=len(tr), 검증n=int(len(te)), 기업=int(te["corp_code"].nunique()),
                적중률=p, ci_lo=float(lo), ci_hi=float(hi), 기준선=base)


def pinball(d: pd.DataFrame, col: str | None, y: str = MAIN_Y,
            qs=PINBALL_Q, min_n: int = 30) -> dict:
    """σ_pre 표준화 분위로 만든 조건부 분위 예측의 pinball 손실 (ADR-029 3-4절).

    `col=None`이면 조건 없는 전체 기준선. 분위는 **학습기간에서만** 뽑는다(철칙 1).
    """
    need = [y, "sigma_pre"] + ([col] if col else [])
    tr = d[(d["event_date"] <= TRAIN_END)].dropna(subset=need)
    te = d[(d["event_date"] > TRAIN_END) & (d["event_date"] <= TEST_END)].dropna(subset=need)
    tr = tr[tr["sigma_pre"] > 0]
    te = te[te["sigma_pre"] > 0]
    if col:
        big = tr.groupby(col)[y].size()
        keep = set(big[big >= min_n].index)
        tr, te = tr[tr[col].isin(keep)], te[te[col].isin(keep)]
    if not len(te):
        return dict(n=0, pinball=np.nan, 폭=np.nan, 커버리지=np.nan)
    ztr = tr[y] / tr["sigma_pre"]
    loss, widths = [], []
    qhat = {}
    if col:
        for q in qs:
            qhat[q] = ztr.groupby(tr[col]).quantile(q)
    else:
        for q in qs:
            qhat[q] = ztr.quantile(q)
    for q in qs:
        zq = te[col].map(qhat[q]) if col else pd.Series(qhat[q], index=te.index)
        pred = zq * te["sigma_pre"]
        e = te[y] - pred
        loss.append(float(np.maximum(q * e, (q - 1) * e).mean()))
    z10 = te[col].map(qhat[0.10]) if col else pd.Series(qhat[0.10], index=te.index)
    z90 = te[col].map(qhat[0.90]) if col else pd.Series(qhat[0.90], index=te.index)
    lo, hi = z10 * te["sigma_pre"], z90 * te["sigma_pre"]
    widths = (hi - lo)
    cov = float(((te[y] >= lo) & (te[y] <= hi)).mean())
    return dict(n=int(len(te)), 기업=int(te["corp_code"].nunique()),
                pinball=float(np.mean(loss)), 폭=float(widths.median()), 커버리지=cov,
                분위별={f"q{int(q * 100)}": l for q, l in zip(qs, loss)})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ADR-029 강건성 축 b~e · D1 · P1")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    a = ap.parse_args(argv)

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    print(f"데이터: {root}\n[1/7] 패널·AR 행렬")
    d = M1.labeled_panel(root, a.analysis)
    if "SCAR_0_1" not in d:
        d = M1.add_scar(d)
    armat = M1.ar_matrix(root, out)
    cal = pd.DatetimeIndex(sorted(armat.index))
    d["earnings_season"] = earnings_season(d)
    d["has_followup"] = followup(d, cal)
    s = M1.solo(d)
    print(f"  단독·라벨 {len(s):,}사건 · 실적시즌 {int(s['earnings_season'].sum()):,} · "
          f"후속공시 있음 {int(s['has_followup'].sum()):,}")

    js: dict = {"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M")}

    # ---------------- 축 b
    print("[2/7] 축 b — 깨끗한 표본")
    # overlap_2는 불린이다(common.BOOLS) — `== 0`으로 거르면 전부 탈락한다
    clean = s[(~s["overlap_2"]) & (s["n_merged"] == 1) & (~s["has_followup"])]
    rows = []
    for stp in CONFIRM:
        rows.append(summarize(s[s["sub_g1"] == stp], MAIN_Y, "기준(재현)", stp))
        rows.append(summarize(clean[clean["sub_g1"] == stp], MAIN_Y, "b 깨끗한 표본", stp))
        for tag, sub in (("b 시즌 밖", clean[~clean["earnings_season"]]),
                         ("b 시즌 안", clean[clean["earnings_season"]])):
            g = sub[sub["sub_g1"] == stp]
            if len(g) >= 3:
                rows.append(summarize(g, MAIN_Y, tag, stp))
    B = pd.DataFrame(rows)
    B.to_csv(out / "m2_axis_b.csv", index=False, encoding="utf-8-sig")
    print(B[B["축"] != "기준(재현)"][["축", "하위유형", "n", "기업", "SE", "표본유지율",
                                   "SE_축소율"]].to_string(index=False))

    # ---------------- 축 c
    print("\n[3/7] 축 c — 중요도 필터 (학습기간 상위 1/3)")
    cut_ratio = s.loc[s["event_date"] <= TRAIN_END, "_ratio"].quantile(IMPORTANCE_Q)
    s["_opabs"] = s["_opchg"].abs()
    cut_op = s.loc[s["event_date"] <= TRAIN_END, "_opabs"].quantile(IMPORTANCE_Q)
    print(f"  공급계약 매출액대비 상위1/3 기준 {cut_ratio:.2f}% · "
          f"|영업이익증감율| 상위1/3 기준 {cut_op:.1f}%")
    rows = []
    for stp in CONFIRM:
        g = s[s["sub_g1"] == stp]
        key, cut = ("_ratio", cut_ratio) if stp.startswith("공급계약") else ("_opabs", cut_op)
        hi = g[g[key] >= cut]
        if len(hi) >= 3:
            r = summarize(hi, MAIN_Y, "c 중요도 상위1/3", stp)
            r["기준값"] = float(cut)
            rows.append(r)
    Cc = pd.DataFrame(rows)
    Cc.to_csv(out / "m2_axis_c.csv", index=False, encoding="utf-8-sig")
    print(Cc[["하위유형", "n", "기업", "평균", "SE", "표본유지율", "SE_축소율"]]
          .to_string(index=False))
    # g1의 중앙값 2분할과 겹침 — 같은 이름으로 다른 것을 세지 않기 위한 대조 (ADR-029 2-c)
    ov = []
    for stp in ("공급계약-규모상", "공급계약-규모하"):
        g = s[s["sub_g1"] == stp]
        ov.append({"하위유형": stp, "n": len(g),
                   "상위1/3에도 포함": int((g["_ratio"] >= cut_ratio).sum())})
    js["축c_겹침"] = ov
    print("  g1 중앙값 2분할과의 겹침:", ov)

    # ---------------- 축 d
    print("\n[4/7] 축 d — 강건 통계")
    rows = []
    for stp in CONFIRM:
        g = s[s["sub_g1"] == stp]
        base = BASELINE[stp]
        med = C.cluster_bootstrap_ci(g, MAIN_Y, stat="median")
        mn = C.cluster_bootstrap_ci(g, MAIN_Y, stat="mean")
        co = corrado(g, armat, cal, L=M1.MAIN_L)
        rows.append({
            "하위유형": stp, "n": len(g), "기업": g["corp_code"].nunique(),
            "평균": base["평균"], "기준_SE": base["SE"],
            "중앙값": med["stat"], "중앙값_SE": med["se_boot"], "중앙값_폭": med["width"],
            "평균_부트SE": mn["se_boot"],
            "절사평균10%": trimmed_mean(g[MAIN_Y].to_numpy(float)),
            "Corrado_U": co.get("mean"), "Corrado_t": co.get("t"),
            "Corrado_p": co.get("p"), "Corrado_n": co.get("n"),
            "중앙값SE_축소율": 1 - med["se_boot"] / base["SE"] if base["SE"] else np.nan,
        })
    D = pd.DataFrame(rows)
    D.to_csv(out / "m2_axis_d.csv", index=False, encoding="utf-8-sig")
    print(D[["하위유형", "n", "평균", "중앙값", "중앙값_SE", "중앙값SE_축소율",
             "절사평균10%", "Corrado_t", "Corrado_p"]].to_string(index=False))

    # ---------------- 축 e
    print("\n[5/7] 축 e — 축소 추정 (MixedLM, 하위유형 변량효과)")
    E = shrink(s, out)
    if len(E):
        with pd.option_context("display.float_format", lambda v: f"{v:,.3f}"):
            print(E[["하위유형", "n", "학습n", "검증n", "NoPooling_%", "PartialPooling_%",
                     "평균구간_축소율", "커버리지_NP", "커버리지_PP",
                     "커버리지차_%p"]].head(12).to_string(index=False))

    # ---------------- D1
    print("\n[6/7] D1 — 방향 적중률")
    rows = []
    for tag, col, sub in (("기준 하위유형", "sub_g1", s),
                          ("기준 가족", "category_group", s),
                          ("b 깨끗한 표본", "sub_g1", clean),
                          ("c 중요도 상위1/3", "sub_g1",
                           s[((s["_ratio"] >= cut_ratio) | (s["_opabs"] >= cut_op))])):
        r = direction_hit(sub, col)
        r.update({"기준": tag, "분류": col})
        rows.append(r)
    DIR = pd.DataFrame(rows)[["기준", "분류", "학습n", "검증n", "기업", "적중률",
                              "ci_lo", "ci_hi", "기준선"]]
    DIR.to_csv(out / "m2_direction.csv", index=False, encoding="utf-8-sig")
    print(DIR.to_string(index=False))

    # ---------------- P1
    print("\n[7/7] P1 — 분포 예측 pinball")
    rows = []
    for tag, col, sub in (("기준선(조건 없음)", None, s),
                          ("하위유형", "sub_g1", s),
                          ("가족", "category_group", s),
                          ("b 깨끗한 표본 · 하위유형", "sub_g1", clean)):
        r = pinball(sub, col)
        r["기준"] = tag
        rows.append(r)
    P = pd.DataFrame(rows)
    base_pb = P.loc[P["기준"] == "기준선(조건 없음)", "pinball"].iloc[0]
    P["pinball_감소율"] = 1 - P["pinball"] / base_pb
    P[["기준", "n", "기업", "pinball", "pinball_감소율", "폭", "커버리지"]].to_csv(
        out / "m2_pinball.csv", index=False, encoding="utf-8-sig")
    print(P[["기준", "n", "pinball", "pinball_감소율", "폭", "커버리지"]].to_string(index=False))

    js.update({"축b": B.to_dict("records"), "축c": Cc.to_dict("records"),
               "축d": D.to_dict("records"), "축e": E.to_dict("records"), "축e_채택": E.attrs.get("채택"),
               "D1": DIR.to_dict("records"),
               "P1": P.drop(columns=["분위별"]).to_dict("records"),
               "기준값": {"공급계약_매출액대비_상위1/3": float(cut_ratio),
                       "영업이익증감율_절대_상위1/3": float(cut_op)},
               "근거": "ADR-029 · ADR-016 · ADR-018 · ADR-023 · ADR-026"})
    (out / "m2_axes.json").write_text(json.dumps(js, ensure_ascii=False, indent=2,
                                                 default=float), encoding="utf-8")
    print(f"\n산출: {out}")
    return 0


def shrink(s: pd.DataFrame, out: Path) -> pd.DataFrame:
    """하위유형을 변량효과로 둔 부분 풀링 (ADR-026 틀, i1_shrinkage와 같은 비교).

    채택 조건은 ADR-029 2-e가 **둘 다** 걸었다 — 폭만 보고 채택하지 않는다.
      ① 구간 폭이 No pooling보다 좁다
      ② 검증기간(2026-01~06) 커버리지가 No pooling 대비 −3%p 이내

    구간은 두 가지를 따로 낸다.
      · **평균 구간**: 하위유형 평균의 95% 구간. 축소하면 반드시 좁아진다(정보를 빌려오므로)
      · **예측 범위**: 학습기간 10~90분위 폭을 중심만 바꿔 씌운 80% 범위.
        에이전트가 쓰는 것은 이쪽이다 — 조건 ②의 커버리지도 이 범위로 센다
    """
    import statsmodels.formula.api as smf

    g = s.dropna(subset=[MAIN_Y, "sub_g1"]).copy()
    big = g.groupby("sub_g1")[MAIN_Y].size()
    g = g[g["sub_g1"].isin(big[big >= 10].index)]
    g["y100"] = g[MAIN_Y] * 100
    try:
        md = smf.mixedlm("y100 ~ 1", g, groups=g["sub_g1"]).fit(reml=True)
        re = {k: float(v.iloc[0]) for k, v in md.random_effects.items()}
        grand = float(md.fe_params.iloc[0])
        tau2 = float(np.asarray(md.cov_re)[0, 0])
    except Exception as e:                                    # noqa: BLE001
        print(f"  MixedLM 실패: {e}")
        return pd.DataFrame()

    tr_m = g["event_date"] <= TRAIN_END
    rows = []
    for stp, gg in g.groupby("sub_g1"):
        tr = gg[gg["event_date"] <= TRAIN_END]
        te = gg[(gg["event_date"] > TRAIN_END) & (gg["event_date"] <= TEST_END)]
        no = float(gg["y100"].mean())
        pp = grand + re.get(stp, 0.0)
        s2 = float(gg["y100"].var(ddof=1))
        n_i = len(gg)
        w = tau2 / (tau2 + s2 / n_i) if (tau2 + s2 / n_i) > 0 else np.nan
        se_np = np.sqrt(s2 / n_i)
        se_pp = np.sqrt(w * s2 / n_i) if w == w else np.nan
        row = {"하위유형": stp, "n": n_i, "기업": gg["corp_code"].nunique(),
               "학습n": len(tr), "검증n": len(te),
               "NoPooling_%": no, "PartialPooling_%": pp, "CompletePooling_%": grand,
               "축소량_%p": abs(no - pp), "수축계수w": w,
               "평균구간폭_NP_%p": 2 * 1.96 * se_np,
               "평균구간폭_PP_%p": 2 * 1.96 * se_pp,
               "평균구간_축소율": 1 - se_pp / se_np if se_np else np.nan}
        # 조건 ② — 예측 범위(학습 10~90분위 폭)를 중심만 바꿔 씌우고 검증 커버리지를 센다
        if len(tr) >= 10 and len(te) >= 5:
            q10, q90 = tr["y100"].quantile([0.10, 0.90])
            tr_mean = float(tr["y100"].mean())
            lo_np, hi_np = q10, q90
            shift = pp - tr_mean
            lo_pp, hi_pp = q10 + shift, q90 + shift
            yv = te["y100"]
            row["커버리지_NP"] = float(((yv >= lo_np) & (yv <= hi_np)).mean())
            row["커버리지_PP"] = float(((yv >= lo_pp) & (yv <= hi_pp)).mean())
            row["커버리지차_%p"] = (row["커버리지_PP"] - row["커버리지_NP"]) * 100
        rows.append(row)
    E = pd.DataFrame(rows).sort_values("n", ascending=False)

    # 사전 고정한 채택 판정 — 둘 다 만족해야 "쓸 수 있다"
    cov = E.dropna(subset=["커버리지차_%p"])
    cond1 = bool((E["평균구간_축소율"] > 0).all())
    cond2 = bool((cov["커버리지차_%p"] >= -3.0).all()) if len(cov) else False
    E.attrs["채택"] = {"조건1_폭이_좁다": cond1, "조건2_커버리지_−3%p이내": cond2,
                     "판정": "에이전트에 쓸 수 있다" if (cond1 and cond2)
                             else "판단 자료로만 쓴다",
                     "커버리지_평가칸수": int(len(cov)),
                     "커버리지차_최악_%p": float(cov["커버리지차_%p"].min()) if len(cov) else None}
    E.to_csv(out / "m2_axis_e.csv", index=False, encoding="utf-8-sig")
    print(f"  τ²={tau2:.4f} · 전체평균 {grand:+.4f}% · 채택 판정: {E.attrs['채택']['판정']} "
          f"(조건1 {cond1} · 조건2 {cond2}, 최악 커버리지차 "
          f"{E.attrs['채택']['커버리지차_최악_%p']})")
    return E


if __name__ == "__main__":
    raise SystemExit(main())
