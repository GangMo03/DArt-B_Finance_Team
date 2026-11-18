#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""조건별 반응 차이(횡단면 회귀)와 2026년 홀드아웃 커버리지 검증.

이 스크립트가 답하는 질문
  - **재무 상태가 공시 반응을 바꾸는가?**  (조건별 회귀)
  - **과거로 만든 예상 범위가 새 공시에서도 맞았는가?**  (커버리지)

중간점검(2026-11-13)에서 "`cross_section_regression()`과 `coverage()`를 한 번도 호출한 적이
없다"로 적힌 공백을 메운다. 우리가 내세운 차별점 세 개 중 두 개가 여기서 나온다.

    build_event_panel.py → event_panel.csv
                                ↓  (이 스크립트)
                    regression_*.csv  coverage_*.csv  conditional.json

## 사전에 고정한 설계 (ADR-018) — 결과를 보고 바꾸지 않는다

회귀식
    CAR(0,+1) ~ 유형묶음 더미 + 부채비율 + 유형묶음×부채비율
                + log(자산) + CAR(−5,−1) + 연도 고정효과
    표준오차: **기업 단위 군집** (같은 기업 공시는 잔차가 함께 움직인다)
    민감도:   기업×공시일 이중 군집 / 기업 내 편차(demeaned) / 보조지표(이자보상배율)

  · `CAR(−5,−1)`을 넣는 이유: 공시 전 유출을 통제한다. 넣지 않으면 유출이 큰 사건의
    반응이 작아 보이는 것이 재무 상태 효과로 잘못 읽힌다.
  · 교차항이 핵심이다. 선행연구는 "재무 상태의 효과는 공시 유형마다 다르다"고 한다
    (무상증자는 설명했지만 주식분할은 못 했다). 교차항이 그 질문에 직접 답한다.

커버리지
    학습 = 2023-01 ~ 2025-12 공시, 검증 = 2026-01 ~ 2026-08 공시(반기보고서 포함, ADR-003)
    범위 = 학습 분포의 10~90분위 → 명목 80%
    **표준화 범위를 주 결과로 쓴다**: CAR ÷ `sigma_pre`(사건 직전 변동성)로 범위를 만들고
    쓸 때 그 사건의 `sigma_pre`를 곱해 원단위로 돌린다. 검증 기간 변동성이 몇 배라
    원단위 범위를 그대로 쓰면 체제 차이 때문에 커버리지가 무너진다(ADR-017).
    비교 기준선 = **조건 구분 없는 전체 범위**. 커버리지가 비슷한데 범위가 더 좁으면
    조건별 범위가 실제로 정보를 더한다는 근거가 된다.

쓰는 법
    python src/analysis/run_conditional.py
    python src/analysis/run_conditional.py --analysis analysis    # 시장모형 산출물로
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import keys  # noqa: E402
from event_study import _cluster_test, _cs_test, ar_vol_multiple, coverage, cross_section_regression  # noqa: E402
from paths import data_dir  # noqa: E402

MAIN_Y = "CAR_0_1"               # 주 결과 (ADR-004)
COV_WINDOWS = ("CAR_0_1", "CAR_0_5")
RISK = "debt_ratio"
AUX_RISK = "icr"
TRAIN_END = "2025-12-31"
Q = (0.10, 0.90)                 # 명목 80%
MIN_TRAIN = 20
MIN_CELL = 30                    # 이보다 작은 칸은 해석하지 않는다
BASE_GROUP = "지분변동"           # 더미 기준 범주 (표본이 가장 많은 묶음)


def find_root(arg: str | None) -> Path:
    root = Path(arg) if arg else data_dir()
    if not (root / "meta").exists():
        for cand in (root / "DArtB_공시데이터", Path("data/DArtB_공시데이터"),
                     Path("/opt/dartb/DArtB_공시데이터")):
            if (cand / "meta").exists():
                return cand
    if not (root / "meta").exists():
        raise SystemExit(f"{root}/meta 가 없습니다.")
    return root


def group_dummies(d: pd.DataFrame, col: str = "category_group", base: str = BASE_GROUP):
    """유형 묶음 더미 + 부채비율 교차항을 만든다. 기준 범주는 `base`(계수에서 빠진다).

    `cross_section_regression`의 `fe`에 넣지 않고 직접 더미로 만드는 이유: **교차항이
    필요하고**, fe로 넣으면 결과표에서 term_type이 'fe'로 묶여 유형 효과를 읽기 어렵다."""
    groups = [g for g in sorted(d[col].dropna().unique()) if g != base]
    cols = []
    for g in groups:
        k = f"G_{g}"
        d[k] = (d[col] == g).astype(float)
        cols.append(k)
    return d, cols, groups


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="조건별 회귀 + 커버리지 검증")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    ap.add_argument("--subsidiary", choices=("include", "exclude", "separate"),
                    default="include",
                    help="자회사·종속회사 주요경영사항 공시 처리 (결정 B-3 대기). "
                         "include(기본, 지금까지의 결과) / exclude(빼고 본다) / "
                         "separate(유형 묶음을 '자회사-' 접두사로 분리). "
                         "비교표는 _workspace/p5_경모_재무결측과-사건정의_회의자료.md 2절")
    a = ap.parse_args(argv)

    root = find_root(a.data)
    adir = root / a.analysis
    p = adir / "event_panel.csv"
    if not p.exists():
        raise SystemExit(f"{p} 가 없습니다. 먼저 build_event_panel.py 를 돌리세요.")
    print(f"데이터: {root}\n분석:   {adir}\n")

    d = keys.read_table(p, keep_stock_code=True)
    d["event_date"] = pd.to_datetime(d["event_date"])
    for c in ("CAR_0_1", "CAR_0_5", "CAR_-5_-1", "sigma_pre", RISK, AUX_RISK,
              "log_assets", "debt_ratio_demeaned"):
        if c in d:
            d[c] = pd.to_numeric(d[c], errors="coerce")
    d["corp_code"] = d["corp_code"].astype("object").astype(str)
    # 자회사 공시 처리 — **기본값은 지금까지의 결과(include)다.** 결정 전까지
    # 숫자가 조용히 바뀌지 않게 하고, 회의에서 3안을 비교할 때만 켠다.
    if "is_subsidiary" in d:
        sub = d["is_subsidiary"].astype(str).str.lower() == "true"
        if a.subsidiary == "exclude":
            print(f"  자회사 공시 {int(sub.sum()):,}행 제외 (--subsidiary exclude)")
            d = d[~sub]
        elif a.subsidiary == "separate":
            n = int(sub.sum())
            d.loc[sub, "category_group"] = "자회사-" + d.loc[sub, "category_group"].astype(str)
            print(f"  자회사 공시 {n:,}행을 별도 유형 묶음으로 분리 (--subsidiary separate)")
    elif a.subsidiary != "include":
        raise SystemExit("event_panel에 is_subsidiary 열이 없습니다 — build_event_panel.py를 다시 돌리세요")
    out_json_sub = a.subsidiary

    print(f"이벤트 패널 {len(d):,}행 / {RISK} 있는 행 {int(d[RISK].notna().sum()):,}")

    out_json: dict = {"설정": {"y": MAIN_Y, "risk": RISK, "train_end": TRAIN_END,
                              "subsidiary": out_json_sub,
                              "nominal_coverage": Q[1] - Q[0], "min_cell": MIN_CELL}}

    # ------------------------------------------------------------------
    # 1. 조건별 회귀
    # ------------------------------------------------------------------
    print("\n" + "=" * 70)
    print("[1/3] 조건별 회귀 — 재무 상태가 반응을 바꾸는가")
    print("=" * 70)
    d, gcols, groups = group_dummies(d)
    icols = []
    for g in groups:                       # 교차항: 유형묶음 × 부채비율
        k = f"GxR_{g}"
        d[k] = d[f"G_{g}"] * d[RISK]
        icols.append(k)
    x_main = gcols + [RISK] + icols + ["log_assets", "CAR_-5_-1"]

    regs = {}
    specs = [
        ("주모형", dict(y=MAIN_Y, x=x_main, cluster="corp_code")),
        ("교차항없음", dict(y=MAIN_Y, x=gcols + [RISK, "log_assets", "CAR_-5_-1"],
                       cluster="corp_code")),
        ("이중군집", dict(y=MAIN_Y, x=x_main, cluster=["corp_code", "event_date"])),
        ("기업내편차", dict(y=MAIN_Y, x=gcols + ["debt_ratio_demeaned", "log_assets", "CAR_-5_-1"],
                       cluster="corp_code")),
        ("보조지표_이자보상배율", dict(y=MAIN_Y, x=gcols + [AUX_RISK, "log_assets", "CAR_-5_-1"],
                             cluster="corp_code")),
    ]
    for name, kw in specs:
        try:
            r = cross_section_regression(d, fe=("year",), **kw)
        except Exception as ex:                      # 변수가 전부 결측인 보조 모형 등
            print(f"\n[{name}] 실패: {type(ex).__name__}: {ex}")
            continue
        regs[name] = r
        xr = r[r["term_type"] == "x"]
        print(f"\n[{name}]  N={r.attrs['N']:,}  군집={r.attrs['n_clusters']}  "
              f"R²={r.attrs['r2']:.4f}  공동유의 p={r.attrs['joint_x']['p']:.3g}")
        print(xr[["coef", "se", "t", "p"]].to_string(
            formatters={"coef": "{:+.5f}".format, "se": "{:.5f}".format,
                        "t": "{:+.2f}".format, "p": "{:.3g}".format}))
        for w in r.attrs["warnings"]:
            print(f"  ⚠ {w}")
        r.drop(columns=[]).to_csv(adir / f"regression_{name}.csv", encoding="utf-8-sig")

    if "주모형" in regs:
        r = regs["주모형"]
        sig = r[(r["term_type"] == "x") & (r["p"] < 0.05)]
        print("\n주모형에서 5% 유의한 항: " + (", ".join(sig.index) if len(sig) else "없음"))
        out_json["회귀"] = {
            "주모형": {"N": r.attrs["N"], "r2": r.attrs["r2"],
                     "joint_p": r.attrs["joint_x"]["p"],
                     "n_clusters": r.attrs["n_clusters"],
                     "유의항_5%": list(sig.index),
                     f"{RISK}_coef": float(r.loc[RISK, "coef"]) if RISK in r.index else None,
                     f"{RISK}_p": float(r.loc[RISK, "p"]) if RISK in r.index else None,
                     "warnings": r.attrs["warnings"]},
        }
        # 교차항이 공동으로 의미 있나 — 유형별로 재무 효과가 다른지에 대한 답
        if "교차항없음" in regs:
            out_json["회귀"]["교차항_공동유의_p"] = float(
                regs["주모형"].attrs["joint_x"]["p"])

    # 그림·표용: 유형묶음 × 3분위 평균 (연속값 회귀와 별도로 제시 — ADR-018)
    print("\n유형 묶음 × 부채비율 3분위 평균 CAR(0,+1)  (칸 표본 30건 미만은 '-')")
    rows = []
    for (g, q), sub in d.groupby(["category_group", "debt_q3"], observed=True):
        x = sub[MAIN_Y].to_numpy()
        n, mean, t, pv = _cs_test(x)
        _, _, tc, pc, G = _cluster_test(x, sub["event_date"].astype(str).to_numpy())
        rows.append({"category_group": g, "debt_q3": q, "n": n, "mean": mean,
                     "t": t, "p": pv, "t_cl": tc, "p_cl": pc, "n_days": G,
                     "해석가능": n >= MIN_CELL})
    cellstat = pd.DataFrame(rows)
    if len(cellstat):
        cellstat.to_csv(adir / "by_group_q3.csv", index=False, encoding="utf-8-sig")
        piv = cellstat.pivot(index="category_group", columns="debt_q3", values="mean")
        npiv = cellstat.pivot(index="category_group", columns="debt_q3", values="n")
        show = piv.where(npiv >= MIN_CELL).map(lambda v: f"{v:+.3%}" if pd.notna(v) else "-")
        print(show.to_string())

    # ------------------------------------------------------------------
    # 2. 커버리지 — 2026 홀드아웃
    # ------------------------------------------------------------------
    print("\n" + "=" * 70)
    print("[2/3] 커버리지 검증 — 과거로 만든 범위가 2026년 공시에 맞았나")
    print("=" * 70)
    d["cell"] = d["category_group"].astype(str) + "×" + d["debt_q3"].astype(str)
    d["전체"] = "전체"
    tr = d[d["event_date"] <= pd.Timestamp(TRAIN_END)]
    te = d[d["event_date"] > pd.Timestamp(TRAIN_END)]
    print(f"학습 {len(tr):,}건 (~{TRAIN_END})  /  검증 {len(te):,}건 "
          f"({te['event_date'].min():%Y-%m-%d} ~ {te['event_date'].max():%Y-%m-%d})")

    cov_out = {}
    for win in COV_WINDOWS:
        if win not in d:
            continue
        for by, label in (("category_group", "유형묶음"), ("cell", "유형×분위"), ("전체", "기준선")):
            for scale in ("sigma_pre", None):
                tag = f"{win}_{label}_{'표준화' if scale else '원단위'}"
                sub_tr = tr.dropna(subset=[win] + ([scale] if scale else []))
                sub_te = te.dropna(subset=[win] + ([scale] if scale else []))
                if not len(sub_te):
                    continue
                summ, det = coverage(sub_tr, sub_te, win, by=by, q=Q,
                                     min_train=MIN_TRAIN, scale=scale)
                summ.to_csv(adir / f"coverage_{tag}.csv", encoding="utf-8-sig")
                tot = summ.loc["전체"]
                cov_out[tag] = {"n_test": int(tot["n_test"]),
                                "coverage": float(tot["coverage"]) if tot["coverage"] == tot["coverage"] else None,
                                "nominal": Q[1] - Q[0], "dropped_scale": summ.attrs["dropped_scale"]}
                if by == "cell" and scale == "sigma_pre":
                    cov_cell_detail = det
    print("\n커버리지 요약 (명목 80%)")
    cov_tab = pd.DataFrame(cov_out).T
    print(cov_tab.to_string(formatters={"coverage": lambda v: f"{v:.1%}" if pd.notna(v) else "-"}))
    out_json["커버리지"] = cov_out

    # 범위 폭 비교 — 조건별 범위가 기준선보다 좁은가 (좁으면 정보를 더한 것)
    width = {}
    for by, label in (("category_group", "유형묶음"), ("cell", "유형×분위"), ("전체", "기준선")):
        summ, det = coverage(tr.dropna(subset=[MAIN_Y, "sigma_pre"]),
                             te.dropna(subset=[MAIN_Y, "sigma_pre"]), MAIN_Y, by=by, q=Q,
                             min_train=MIN_TRAIN, scale="sigma_pre")
        if "hi_raw" in det and len(det):
            width[label] = {"범위폭_중앙_원단위": float((det["hi_raw"] - det["lo_raw"]).median()),
                            "커버리지": float(det["covered"].mean()), "n": int(len(det))}
    if width:
        print("\n범위 폭 비교 (같은 검증 표본, 표준화 범위를 원단위로 돌린 폭의 중앙값)")
        w = pd.DataFrame(width).T
        print(w.to_string(formatters={"범위폭_중앙_원단위": "{:.2%}".format,
                                      "커버리지": "{:.1%}".format}))
        out_json["범위폭"] = width

    # ------------------------------------------------------------------
    # 3. 변동성 체제 — 커버리지를 해석할 숫자 (AR 변동성 배수)
    # ------------------------------------------------------------------
    print("\n" + "=" * 70)
    print("[3/3] 학습/검증 변동성 비교 — 커버리지 해석에 **반드시** 같이 싣는다")
    print("=" * 70)
    vm = ar_vol_multiple(d, value=MAIN_Y, date_col="event_date", train_end=TRAIN_END,
                         sigma_col="sigma_pre")
    print(f"  {MAIN_Y} 표준편차:  학습 {vm['car_sd_train']:.4%} → 검증 {vm['car_sd_test']:.4%}"
          f"  = **{vm['car_sd_multiple']:.2f}배**")
    print(f"  사건 직전 σ 평균:   학습 {vm['sigma_pre_mean_train']:.4%} → "
          f"검증 {vm['sigma_pre_mean_test']:.4%}  = **{vm['sigma_pre_mean_multiple']:.2f}배**")
    print("  ← 커버리지를 설명하는 숫자는 이 **AR 변동성 배수**다. "
          "시장 변동성 3.35배(ADR-014)는 배경 설명이다.")
    out_json["변동성배수"] = vm
    pd.DataFrame([vm]).to_csv(adir / "ar_vol_multiple.csv", index=False, encoding="utf-8-sig")

    out_json["실행일"] = pd.Timestamp.now().strftime("%Y-%m-%d %H:%M")
    out_json["근거"] = "ADR-003(홀드아웃) ADR-004(사건창) ADR-016(군집) ADR-017(표준화) ADR-018(재무위험)"
    json.dump(out_json, open(adir / "conditional.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2,
              default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))
    print(f"\n저장: {adir / 'conditional.json'}  + regression_*.csv / coverage_*.csv / "
          "by_group_q3.csv / ar_vol_multiple.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
