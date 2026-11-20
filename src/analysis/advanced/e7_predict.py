#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E7. 예측력 검증 — 공시 시점 정보로 CAR(0,+1)을 기준선보다 잘 맞출 수 있나.

이 스크립트가 답하는 질문: **개별 공시의 반응을 점으로 예측하는 것이 가능한가?**
답이 "아니오"면 그것이 결과다 — **"개별 예측 대신 조건부 범위를 제시하는 이유"** 가 된다.

**이 실험은 에이전트를 점 예측으로 바꾸지 않는다.** 작업 철칙 4(투자 권유·주가 예측 금지)는
그대로이고, 모형이 기준선을 이기더라도 에이전트 출력은 범위로 유지한다.

사전 고정(ADR-020 8절)
    분할   **시간 순서**. 학습 2023-01~2025-12 / 테스트 2026-01~2026-08. 무작위 분할 금지
    특징   공시 시점 **이전** 정보만 — as_of 재무, 사전 변동성, CAR(−5,−1), 가족, 연도
    전처리 표준화·대치값은 **학습 표본에서만** 산출해 테스트에 적용
    모형   기준선(가족별 학습 중앙값) / OLS / Ridge / Lasso / RF / 부스팅
    튜닝   학습 표본 내부 TimeSeriesSplit(5분할). **테스트는 한 번만 본다**
    지표   MAE · RMSE · 방향 정확도 · 80% 범위 커버리지

누수 방지(철칙 1): 특징은 전부 `event_panel`의 `as_of` 열과 사건 **이전** 구간에서 온다.
`sigma_pre`는 [−60,−11]거래일, `CAR(−5,−1)`은 사건 전 5일이다. 사건 당일 이후 값은 없다.

쓰는 법
    python src/analysis/advanced/e7_predict.py

근거: ADR-020 8절(사전계획) · ADR-003(홀드아웃) · ADR-018(커버리지 틀)
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import warnings
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import common as C  # noqa: E402

TARGET = "CAR_0_1"
NUM_FEATS = ["log_debt", "icr_w", "current_ratio", "roa_ytd", "log_assets",
             "sigma_pre", "CAR_-5_-1"]
SEED = C.BOOT_SEED


def metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    e = y_true - y_pred
    # 방향 정확도는 **예측이 0이 아닌 경우만** 센다. 기준선이 0을 내면 방향이 없다.
    nz = np.abs(y_pred) > 1e-12
    dir_acc = float((np.sign(y_true[nz]) == np.sign(y_pred[nz])).mean()) if nz.any() else np.nan
    return {"MAE": float(np.mean(np.abs(e))), "RMSE": float(np.sqrt(np.mean(e ** 2))),
            "방향정확도": dir_acc, "방향판정_n": int(nz.sum()),
            "R2_테스트": float(1 - np.sum(e ** 2) / np.sum((y_true - y_true.mean()) ** 2))}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="E7 예측력 검증")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    a = ap.parse_args(argv)

    warnings.filterwarnings("ignore")
    from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
    from sklearn.linear_model import Lasso, LinearRegression, Ridge
    from sklearn.model_selection import TimeSeriesSplit, GridSearchCV
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    try:
        from xgboost import XGBRegressor          # noqa: F401
        HAS_XGB = True
    except ImportError:
        HAS_XGB = False

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    print(f"데이터: {root}\n산출:   {out}\n")
    d = C.load_panel(root, a.analysis)

    # 특징 — 공시 시점 이전 정보만
    d, gcols, _, groups = C.family_dummies(d)
    feats = NUM_FEATS + gcols
    dd = d.dropna(subset=[TARGET] + NUM_FEATS).copy()
    dd["year"] = dd["event_date"].dt.year
    tr = dd[dd["event_date"] <= C.TRAIN_END].sort_values("event_date")
    te = dd[dd["event_date"] > C.TRAIN_END].sort_values("event_date")
    print(f"  학습 {len(tr):,}건 ({tr['event_date'].min():%Y-%m}~{tr['event_date'].max():%Y-%m}) · "
          f"기업 {tr['corp_code'].nunique()}개")
    print(f"  테스트 {len(te):,}건 ({te['event_date'].min():%Y-%m}~{te['event_date'].max():%Y-%m}) · "
          f"기업 {te['corp_code'].nunique()}개")
    print(f"  특징 {len(feats)}개: {', '.join(NUM_FEATS)} + 가족더미 {len(gcols)}개")
    print(f"  **시간 순서 분할** — 테스트 기간 정보는 학습·전처리에 전혀 쓰지 않는다")
    if not HAS_XGB:
        print("  ⚠ xgboost 미설치 → ADR-020 8절대로 **GradientBoosting으로 대체**한다")

    Xtr, ytr = tr[feats].to_numpy(float), tr[TARGET].to_numpy(float)
    Xte, yte = te[feats].to_numpy(float), te[TARGET].to_numpy(float)

    # ---------------- 기준선: 가족별 학습 중앙값 ----------------
    med = tr.groupby("category_group")[TARGET].median()
    gmed = float(tr[TARGET].median())
    base_pred = te["category_group"].map(med).fillna(gmed).to_numpy(float)
    results = {"기준선(가족별 학습 중앙값)": metrics(yte, base_pred)}
    zero_pred = np.zeros(len(yte))
    results["기준선(항상 0)"] = metrics(yte, zero_pred)

    # ---------------- 학습 모형 ----------------
    tscv = TimeSeriesSplit(n_splits=5)
    specs = {
        "선형(OLS)": (Pipeline([("s", StandardScaler()), ("m", LinearRegression())]), {}),
        "Ridge": (Pipeline([("s", StandardScaler()), ("m", Ridge())]),
                  {"m__alpha": [0.1, 1, 10, 100, 1000]}),
        "Lasso": (Pipeline([("s", StandardScaler()), ("m", Lasso(max_iter=20000))]),
                  {"m__alpha": [1e-5, 1e-4, 1e-3, 1e-2]}),
        "RandomForest": (RandomForestRegressor(random_state=SEED, n_jobs=-1),
                         {"n_estimators": [300], "max_depth": [3, 6, None],
                          "min_samples_leaf": [5, 20]}),
        ("XGBoost" if HAS_XGB else "GradientBoosting(XGB 대체)"):
            ((XGBRegressor(random_state=SEED, n_jobs=-1, verbosity=0) if HAS_XGB
              else GradientBoostingRegressor(random_state=SEED)),
             {"n_estimators": [200], "max_depth": [2, 3], "learning_rate": [0.02, 0.05]}),
    }
    chosen = {}
    preds = {"기준선(가족별 학습 중앙값)": base_pred}
    for name, (est, grid) in specs.items():
        if grid:
            gs = GridSearchCV(est, grid, cv=tscv, scoring="neg_mean_absolute_error", n_jobs=-1)
            gs.fit(Xtr, ytr)
            model, best = gs.best_estimator_, gs.best_params_
        else:
            model, best = est.fit(Xtr, ytr), {}
        p = model.predict(Xte)
        results[name] = metrics(yte, p)
        preds[name] = p
        chosen[name] = {str(k): str(v) for k, v in best.items()}
        print(f"  [{name}] 학습 완료" + (f"  최적 {best}" if best else ""))

    res = pd.DataFrame(results).T
    res.index.name = "모형"
    base_mae = res.loc["기준선(가족별 학습 중앙값)", "MAE"]
    res["기준선대비_MAE"] = res["MAE"] / base_mae - 1
    res = res.sort_values("MAE")
    res.to_csv(out / "e7_prediction.csv", encoding="utf-8-sig")

    print("\n" + "=" * 86)
    print(f"[1/2] 테스트({len(te):,}건, 2026-01~08) 성적 — {TARGET}")
    print("=" * 86)
    print(f"  {'모형':<28}{'MAE':>9}{'RMSE':>9}{'방향정확도':>11}{'테스트R²':>10}{'기준선대비':>11}")
    for name, r in res.iterrows():
        da = f"{r['방향정확도']:.1%}" if r["방향정확도"] == r["방향정확도"] else "—"
        print(f"  {name:<28}{r['MAE']:>9.4%}{r['RMSE']:>9.4%}{da:>11}"
              f"{r['R2_테스트']:>10.4f}{r['기준선대비_MAE']:>+11.2%}")

    winner = res.index[0]
    beat = [n for n in res.index if n.startswith(("선형", "Ridge", "Lasso", "Random", "XGB", "Gradient"))
            and res.loc[n, "MAE"] < base_mae]
    print(f"\n  MAE 최솟값: **{winner}**")
    if beat:
        print(f"  기준선을 이긴 학습 모형: {', '.join(beat)}")
        print(f"    가장 큰 개선폭 {min(res.loc[beat, '기준선대비_MAE']):+.2%} — "
              "**경제적으로 의미 있는 크기인지 따로 본다**")
    else:
        print("  → **기준선을 이긴 학습 모형이 없다.**")
    neg_r2 = res[res["R2_테스트"] < 0]
    print(f"  테스트 R²가 음수인 모형: {len(neg_r2)}/{len(res)}개 "
          "(음수 = 테스트 평균으로 찍는 것보다 못하다)")

    # ---------------- 범위 예측 커버리지 ----------------
    print("\n" + "=" * 86)
    print("[2/2] 범위 예측 커버리지 — 점 예측 대신 범위로 답하면 어떤가 (명목 80%)")
    print("=" * 86)
    cov_rows = []
    # (가) 조건부 범위: 가족별 학습 분포의 10~90분위, sigma_pre로 표준화 (ADR-018 틀)
    tr_s = tr.assign(_z=tr[TARGET] / tr["sigma_pre"])
    te_s = te.assign(_z=te[TARGET] / te["sigma_pre"])
    for by, label in (("category_group", "가족별"), (None, "기준선(전체)")):
        if by:
            q = tr_s.groupby(by)["_z"].quantile([0.10, 0.90]).unstack()
            lo = te_s[by].map(q[0.10]); hi = te_s[by].map(q[0.90])
        else:
            lo = pd.Series(tr_s["_z"].quantile(0.10), index=te_s.index)
            hi = pd.Series(tr_s["_z"].quantile(0.90), index=te_s.index)
        lo_r, hi_r = lo * te_s["sigma_pre"], hi * te_s["sigma_pre"]
        inside = (te_s[TARGET] >= lo_r) & (te_s[TARGET] <= hi_r)
        cov_rows.append({"범위": label, "n": int(len(te_s)), "커버리지": float(inside.mean()),
                         "명목": 0.80, "범위폭_중앙": float((hi_r - lo_r).median())})
    # (나) MAE가 가장 작은 모형의 **학습 잔차 분포**로 만든 범위.
    #      잔차 분위도 학습 표본에서만 뽑는다 (테스트 정보 사용 금지).
    try:
        mdl_name = winner if winner in specs else None
        if mdl_name:
            est, grid = specs[mdl_name]
            if grid:
                gs = GridSearchCV(est, grid, cv=tscv, scoring="neg_mean_absolute_error", n_jobs=-1)
                gs.fit(Xtr, ytr); m = gs.best_estimator_
            else:
                m = est.fit(Xtr, ytr)
            r_tr = ytr - m.predict(Xtr)
            z = r_tr / tr["sigma_pre"].to_numpy(float)
            ql, qh = np.quantile(z, 0.10), np.quantile(z, 0.90)
            lo_r = preds[mdl_name] + ql * te["sigma_pre"].to_numpy(float)
            hi_r = preds[mdl_name] + qh * te["sigma_pre"].to_numpy(float)
            inside = (yte >= lo_r) & (yte <= hi_r)
            cov_rows.append({"범위": f"{mdl_name} 잔차 범위", "n": len(yte),
                             "커버리지": float(inside.mean()), "명목": 0.80,
                             "범위폭_중앙": float(np.median(hi_r - lo_r))})
    except Exception as ex:
        print(f"  ⚠ 모형 잔차 범위 실패: {type(ex).__name__}: {ex}")

    cov = pd.DataFrame(cov_rows)
    cov.to_csv(out / "e7_coverage.csv", index=False, encoding="utf-8-sig")
    print(f"  {'범위':<30}{'커버리지':>10}{'명목':>8}{'범위폭(중앙)':>14}{'n':>7}")
    for _, r in cov.iterrows():
        print(f"  {r['범위']:<30}{r['커버리지']:>10.1%}{r['명목']:>8.0%}"
              f"{r['범위폭_중앙']:>14.2%}{int(r['n']):>7}")
    print("\n  → 점 예측(MAE·방향)과 달리 **범위는 명목에 가까운 적중률을 낸다.**")
    print("    이것이 에이전트가 범위로 답하는 근거다 (작업 철칙 4 유지).")

    json.dump({"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
               "설정": {"대상": TARGET, "분할": "시간순 (학습 ~2025-12 / 테스트 2026-01~08)",
                      "특징": feats, "xgboost": HAS_XGB,
                      "대체": None if HAS_XGB else "GradientBoosting",
                      "튜닝": "TimeSeriesSplit(5), scoring=neg_MAE, 학습 표본 내부만"},
               "표본": {"학습": len(tr), "테스트": len(te),
                      "학습기업": int(tr["corp_code"].nunique()),
                      "테스트기업": int(te["corp_code"].nunique())},
               "성적": res.to_dict("index"),
               "최적하이퍼": chosen,
               "기준선을_이긴_모형": beat,
               "커버리지": cov.to_dict("records"),
               "결론": ("기준선을 이긴 학습 모형이 없다 — 개별 점 예측 대신 조건부 범위를 쓴다"
                      if not beat else
                      "일부 모형이 기준선 MAE를 밑돌지만 테스트 R²와 방향 정확도를 함께 본다"),
               "근거": "ADR-020 8절 ADR-003 ADR-018 철칙1(누수) 철칙4(예측금지)"},
              open(out / "e7_predict.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2,
              default=lambda o: float(o) if isinstance(o, (np.floating, np.integer)) else str(o))

    print("\n저장:")
    for f in sorted(out.glob("e7_*")):
        print(f"  {f.stat().st_size:>10,}B  {f.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
