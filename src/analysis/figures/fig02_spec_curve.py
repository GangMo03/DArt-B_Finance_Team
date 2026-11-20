# -*- coding: utf-8 -*-
"""② 명세 곡선 — 핵심 결론 3개가 **설정을 바꿔도 버티는가**.

왜 이 그림이 필요한가: 심사에서 "그 결과는 그렇게 잘라서 나온 것 아닙니까"가 반드시
나온다. 설정을 하나씩 바꿔 가며 같은 결론을 다시 계산해 **한 장에 늘어놓는 것**이
그 질문에 대한 답이다. 결론이 어느 축에서 뒤집히는지도 **같이 보인다** — 뒤집히는
축을 숨기면 질의응답에서 더 크게 걸린다.

**한 번에 한 축만 바꾼다**(one-at-a-time). 조합을 다 돌리면 40개가 넘어 읽히지 않고,
어느 축이 결과를 움직였는지도 가려진다.

| 축 | 기준 | 바꿔 보는 것 |
|---|---|---|
| 모형 | 시장조정 (ADR-015 주 결과) | 알파0 시장모형 · 시장모형 |
| 자회사 공시 | 포함 | 제외 · 별도 가족 (결정 B-3 대기) |
| 겹침 | 포함 | ±2거래일 겹친 사건 제외 (ADR-016) |
| 후속 공시 | 포함 | 같은 유형 후속 공시 제외 (결정 B-1 대기) |
| 재무 공개일 | 원공시일 + 원문값 | 재무 API 기준 |

결론 3개
  C1  CAR(0,+1) 평균          — 군집 보정 t (ADR-016)
  C2  CAR(+2,+20) 평균        — 공시 뒤 추가 움직임
  C3  부채비율 × 유형 교차항   — **교차항만** 묶은 F 검정 (유형마다 재무 효과가 다른가)

실행
    python src/analysis/figures/fig02_spec_curve.py            # 기본 축 전부
    python src/analysis/figures/fig02_spec_curve.py --skip-공개일   # 패널 재생성 생략
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import style as S
import keys                                              # noqa: E402
from event_study import _cluster_test, _cum_wide, cross_section_regression  # noqa: E402

RISK = "debt_ratio"
BASE_GROUP = "지분변동"
AXES = ["모형", "자회사 공시", "겹침", "후속 공시", "재무 공개일"]


# ---------------------------------------------------------------- 결론 계산
def _joint_p(reg, prefix: str) -> float | None:
    """`prefix`로 시작하는 항만 묶어 F 검정. **교차항만** 보기 위해서다.

    `cross_section_regression`의 `joint_x`는 설명변수 **전체**를 묶는다. 교차항이
    공동으로 의미 있는지는 그것과 다른 질문이라 여기서 따로 센다.
    """
    fit = reg.attrs.get("fit")
    if fit is None:
        return None
    names = list(fit.model.exog_names)
    idx = [i for i, n in enumerate(names) if n.startswith(prefix)]
    if not idx:
        return None
    R = np.zeros((len(idx), len(names)))
    R[range(len(idx)), idx] = 1.0
    return float(np.squeeze(fit.f_test(R).pvalue))


def conclusions(d: pd.DataFrame, car_2_20: pd.Series) -> dict:
    """설정 하나에 대한 결론 3개. **계산은 event_study의 함수가 한다**(철칙 2)."""
    out = {}
    x1 = pd.to_numeric(d["CAR_0_1"], errors="coerce").dropna()
    g1 = d.loc[x1.index, "event_date"].astype(str).to_numpy()
    n, mean, _, p, _ = _cluster_test(x1.to_numpy(float), g1)
    out["C1"] = {"n": n, "est": mean, "p": p, "se": abs(mean) / 1.0}
    _, m1, t1, p1, _ = _cluster_test(x1.to_numpy(float), g1)
    out["C1"]["se"] = abs(m1 / t1) if t1 else np.nan

    x2 = car_2_20.reindex(d["rcept_no"]).dropna()
    g2 = d.set_index("rcept_no").loc[x2.index, "event_date"].astype(str).to_numpy()
    n2, m2, _, _, _ = _cluster_test(x2.to_numpy(float), g2)
    _, _, t2, p2, _ = _cluster_test(x2.to_numpy(float), g2)
    out["C2"] = {"n": n2, "est": m2, "p": p2, "se": abs(m2 / t2) if t2 else np.nan}

    out["C3"] = {"n": 0, "est": np.nan, "p": np.nan, "se": np.nan}
    try:
        dd = d.copy()
        groups = [g for g in sorted(dd["category_group"].dropna().unique()) if g != BASE_GROUP]
        gcols, icols = [], []
        for g in groups:
            dd[f"G_{g}"] = (dd["category_group"] == g).astype(float)
            dd[f"GxR_{g}"] = dd[f"G_{g}"] * pd.to_numeric(dd[RISK], errors="coerce")
            gcols.append(f"G_{g}")
            icols.append(f"GxR_{g}")
        x = gcols + [RISK] + icols + ["log_assets", "CAR_-5_-1"]
        r = cross_section_regression(dd, y="CAR_0_1", x=x, fe=("year",), cluster="corp_code")
        out["C3"] = {"n": r.attrs["N"], "est": np.nan, "se": np.nan,
                     "p": _joint_p(r, "GxR_")}
    except Exception as ex:                                   # noqa: BLE001
        out["C3"]["note"] = f"{type(ex).__name__}: {ex}"
    return out


# ---------------------------------------------------------------- 설정 만들기
def load_panel(adir: Path) -> pd.DataFrame:
    d = keys.read_table(adir / "event_panel.csv", keep_stock_code=True)
    d["event_date"] = pd.to_datetime(d["event_date"])
    for c in ("CAR_0_1", "CAR_0_5", "CAR_-5_-1", "sigma_pre", RISK, "log_assets"):
        if c in d:
            d[c] = pd.to_numeric(d[c], errors="coerce")
    d["corp_code"] = d["corp_code"].astype(str)
    return d


def load_cum(adir: Path, start: int = 2, end: int = 20) -> pd.Series:
    ar = pd.read_csv(adir / "ar_panel.csv.gz", dtype={"rcept_no": str}, encoding="utf-8-sig")
    _, cum = _cum_wide(ar, start, end)
    return cum[end]


def alt_panel(root: Path, src_analysis: str, tag: str, extra: list[str]) -> Path:
    """`car_table.csv`만 복사한 임시 폴더에 패널을 다시 만든다 — **정본을 건드리지 않는다**."""
    # **프로세스마다 다른 이름을 쓴다.** 같은 이름이면 두 번 돌릴 때 서로의 폴더를
    # 지워서 "폴더가 없다"로 죽는다 (2026-11-19에 실제로 겪었다).
    dst = root / f"_tmp_spec_{tag}_{os.getpid()}"
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(root / src_analysis / "car_table.csv", dst / "car_table.csv")
    for name in ("ar_panel.csv.gz",):
        s = root / src_analysis / name
        if s.exists() and not (dst / name).exists():
            shutil.copy2(s, dst / name)
    cmd = [sys.executable, str(HERE.parent / "build_event_panel.py"),
           "--data", str(root), "--analysis", dst.name, *extra]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(f"  ! 패널 재생성 실패({tag}): {(r.stderr or r.stdout)[-400:]}")
        return None
    return dst


def build_specs(root: Path, base_analysis: str, do_openday: bool) -> list[dict]:
    base_dir = root / base_analysis
    base = load_panel(base_dir)
    cum = load_cum(base_dir)
    specs = [{"축": "기준", "라벨": "기준 설정\n(시장조정·전부 포함)", "d": base, "cum": cum,
              "기준": True}]

    # 1) 모형 — car_table·ar_panel이 모형별로 따로 있다
    for name, adir_name in (("알파0 시장모형", "analysis_market_beta"),
                            ("시장모형(알파 추정)", "analysis")):
        adir = root / adir_name
        if not (adir / "car_table.csv").exists():
            continue
        tag = adir_name.replace("analysis", "mdl").replace("_", "")
        dst = alt_panel(root, adir_name, tag, [])
        if dst is None:
            continue
        specs.append({"축": "모형", "라벨": name, "d": load_panel(dst),
                      "cum": load_cum(adir), "tmp": dst})

    # 2) 자회사 공시
    sub = base["is_subsidiary"].astype(str).str.lower() == "true"
    d_ex = base[~sub].copy()
    specs.append({"축": "자회사 공시", "라벨": f"제외 ({int(sub.sum()):,}건)",
                  "d": d_ex, "cum": cum})
    d_sep = base.copy()
    d_sep.loc[sub, "category_group"] = "자회사-" + d_sep.loc[sub, "category_group"].astype(str)
    specs.append({"축": "자회사 공시", "라벨": "별도 가족", "d": d_sep, "cum": cum})

    # 3) 겹침 — ±2거래일 (ADR-016의 세 기준 중 가운데)
    if "overlap_2" in base:
        ov = base["overlap_2"].astype(str).str.lower() == "true"
        specs.append({"축": "겹침", "라벨": f"±2일 겹친 사건 제외\n({int(ov.sum()):,}건)",
                      "d": base[~ov].copy(), "cum": cum})

    # 4) 후속 공시 — is_original_event가 False면 같은 유형 앞선 공시가 있다
    if "is_original_event" in base:
        orig = base["is_original_event"].astype(str).str.lower() == "true"
        specs.append({"축": "후속 공시", "라벨": f"후속 공시 제외\n({int((~orig).sum()):,}건)",
                      "d": base[orig].copy(), "cum": cum})

    # 5) 재무 공개일 — 패널을 다시 만들어야 한다(느리다)
    if do_openday:
        dst = alt_panel(root, base_analysis, "finapi",
                        ["--available-from", "api", "--restated-values", "api"])
        if dst is not None:
            specs.append({"축": "재무 공개일", "라벨": "재무 API 기준", "d": load_panel(dst),
                          "cum": cum, "tmp": dst})
    return specs


# ---------------------------------------------------------------- 그림
PANELS = [("C1", "C1  CAR(0,+1) 평균", True),
          ("C2", "C2  CAR(+2,+20) 평균", True),
          ("C3", "C3  부채비율 × 유형 교차항\n(교차항만 묶은 F 검정 p)", False)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="② 명세 곡선")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    ap.add_argument("--skip-공개일", dest="skip_open", action="store_true",
                    help="재무 공개일 축을 건너뛴다 (패널 재생성이 느릴 때)")
    a = ap.parse_args(argv)
    root = S.data_root(a.data)
    specs = build_specs(root, a.analysis, not a.skip_open)

    rows = []
    for sp in specs:
        res = conclusions(sp["d"], sp["cum"])
        rows.append({"축": sp["축"], "라벨": sp["라벨"], "기준": sp.get("기준", False), **res})
        print(f"  {sp['축']:8s} {sp['라벨'][:22]:24s} "
              f"C1 {res['C1']['est']:+.5f} p={res['C1']['p']:.3g} n={res['C1']['n']:,} | "
              f"C2 {res['C2']['est']:+.5f} p={res['C2']['p']:.3g} | "
              f"C3 p={res['C3']['p']}")
    for sp in specs:                                   # 임시 폴더 치우기
        if sp.get("tmp"):
            shutil.rmtree(sp["tmp"], ignore_errors=True)

    S.use_style()
    x = np.arange(len(rows))
    fig, axes = plt.subplots(4, 1, figsize=(max(8.4, 1.05 * len(rows) + 3.0), 9.0),
                             gridspec_kw={"height_ratios": [1, 1, 1, 0.85]}, sharex=True)
    for ax, (key, title, is_mean) in zip(axes, PANELS):
        ax.axhline(0 if is_mean else 0.05, color=S.MID,
                   linestyle="-" if is_mean else "--", linewidth=1.0)
        if is_mean:
            est = np.array([r[key]["est"] * 100 for r in rows], float)
            se = np.array([r[key]["se"] * 100 for r in rows], float)
            sig = np.array([(r[key]["p"] or 1) < 0.05 for r in rows])
            ax.errorbar(x, est, yerr=1.96 * se, fmt="none", ecolor=S.FAINT, elinewidth=1.6)
            ax.scatter(x[~sig], est[~sig], s=46, facecolor="white", edgecolor=S.INK,
                       zorder=3, label="5%에서 유의하지 않음")
            ax.scatter(x[sig], est[sig], s=46, color=S.INK, zorder=3, label="5% 유의")
            ax.set_ylabel("평균 (%)")
            for xi, (e, r) in enumerate(zip(est, rows)):
                ax.annotate(f"{e:+.2f}", (xi, e), textcoords="offset points",
                            xytext=(0, 9), ha="center", fontsize=7, color=S.MID)
        else:
            p = np.array([r[key]["p"] if r[key]["p"] is not None else np.nan for r in rows], float)
            bars = ax.bar(x, p, color=[S.INK if v < 0.05 else S.FAINT for v in p], width=0.5)
            ax.set_ylabel("공동 유의 p")
            ax.set_ylim(0, max(0.2, float(np.nanmax(p)) * 1.25) if np.isfinite(p).any() else 1)
            ax.text(len(rows) - 0.4, 0.052, "p = 0.05", fontsize=7.5, color=S.MID, ha="right")
            for b, v in zip(bars, p):
                if v == v:
                    ax.text(b.get_x() + b.get_width() / 2, v, f"{v:.3f}", ha="center",
                            va="bottom", fontsize=7.5, color=S.INK)
        ax.set_title(title, fontsize=10.5, loc="left")
    axes[0].legend(loc="upper right", fontsize=8, ncol=2)

    # 아래 — 어느 설정인지 점으로 (명세 곡선의 '명세 행렬')
    axm = axes[3]
    axm.set_ylim(-0.6, len(AXES) - 0.4)
    axm.set_yticks(range(len(AXES)), AXES, fontsize=8.5)
    axm.invert_yaxis()
    axm.grid(False)
    for xi, r in enumerate(rows):
        for yi, ax_name in enumerate(AXES):
            on = (r["축"] == ax_name)
            axm.plot(xi, yi, "o", markersize=7 if on else 3.5,
                     color=S.INK if on else S.PALE)
        if r["기준"]:
            axm.axvspan(xi - 0.45, xi + 0.45, color=S.PALE, zorder=0)
    axm.set_xticks(x, [r["라벨"] for r in rows], fontsize=7.5, rotation=0)
    axm.set_title("바꾼 축 (한 번에 하나만)", fontsize=10.5, loc="left")
    for lab in axm.get_xticklabels():
        lab.set_linespacing(1.3)

    fig.suptitle("명세 곡선 — 설정을 바꿔도 결론이 버티는가", y=0.995, fontsize=13,
                 fontweight="bold", color=S.INK)
    fig.tight_layout(rect=(0, 0.075, 1, 0.975))
    fig.text(0.005, 0.024,
             "수염 = 공시일 군집 보정 95% 구간(ADR-016). 가운데가 빈 점 = 5%에서 유의하지 않음. "
             "회색 세로 띠 = 기준 설정.\n"
             "C3는 **교차항만** 묶은 F 검정이다 — 설명변수 전체를 묶은 joint_x와 다른 질문이다.",
             fontsize=7.5, color=S.MID, va="bottom", linespacing=1.6)

    S.save(fig, "02_명세곡선", title="② 강건성 — 명세 곡선",
           inputs=[f"{a.analysis}/event_panel.csv", f"{a.analysis}/ar_panel.csv.gz",
                   "analysis_market_beta/car_table.csv", "analysis/car_table.csv"],
           n={r["라벨"].replace("\n", " "): r["C1"]["n"] for r in rows},
           note="한 번에 한 축만 변경",
           reading="CAR(0,+1)은 어느 설정에서도 5%에서 유의하지 않고, CAR(+2,+20)과 교차항은 설정에 따라 판정이 갈린다 — 갈리는 축을 그대로 보여 준다.")

    # 요약표도 같이 남긴다 (발표 부록용)
    tab = pd.DataFrame([{"축": r["축"], "설정": r["라벨"].replace("\n", " "),
                         "C1_평균": r["C1"]["est"], "C1_p": r["C1"]["p"], "C1_n": r["C1"]["n"],
                         "C2_평균": r["C2"]["est"], "C2_p": r["C2"]["p"], "C2_n": r["C2"]["n"],
                         "C3_교차항_p": r["C3"]["p"], "C3_n": r["C3"]["n"]} for r in rows])
    out = S.OUT_DIR / "02_명세곡선_요약표.csv"
    tab.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"[figures] 저장 {out.relative_to(S.REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
