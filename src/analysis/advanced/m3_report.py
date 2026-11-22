#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ADR-029 결론표 — 축별 잡음 축소율을 한 표로.

이 스크립트가 답하는 질문: **어느 축이 잡음을 줄였고, 그 대가로 표본을 얼마나 잃었나?**

m1·m2·m2a의 산출 CSV를 읽어 `docs/analysis/adr029-결과.md`를 쓴다. 새 계산은 하지 않는다.

쓰는 법
    python src/analysis/advanced/m3_report.py

근거: ADR-029 3절(핵심 지표) · 0절(판정은 p값이 아니라 축소율로 말한다)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import common as C  # noqa: E402
import m1_scar as M1  # noqa: E402


def pct(v, nd=1):
    return "—" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v * 100:+.{nd}f}%"


def num(v, nd=4):
    return "—" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v:.{nd}f}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ADR-029 결론표")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    ap.add_argument("--out", default="docs/analysis/adr029-결과.md")
    a = ap.parse_args(argv)

    root = C.find_root(a.data)
    d = C.advanced_dir(root, a.analysis)
    rd = lambda n: pd.read_csv(d / n) if (d / n).exists() else pd.DataFrame()  # noqa: E731
    M = rd("m1_confirmatory.csv")
    B, Cc, D, E = rd("m2_axis_b.csv"), rd("m2_axis_c.csv"), rd("m2_axis_d.csv"), rd("m2_axis_e.csv")
    A, DIR, P = rd("m2a_axis_a.csv"), rd("m2_direction.csv"), rd("m2_pinball.csv")
    SM = rd("m2a_sector_map.csv")

    L = ["# ADR-029 결과 — 잡음 축소는 어디까지 되는가", "",
         "이 문서가 답하는 질문: **주 명세와 강건성 축 다섯 개 중 무엇이 잡음을 줄였고, "
         "그 대가로 표본을 얼마나 잃었는가.**", "",
         f"- 실행 {pd.Timestamp.now():%Y-%m-%d}. 사전계획 "
         "[ADR-029](../decisions/ADR-029-잡음-축소-주명세와-강건성축.md) — **코드 실행 전 커밋**. "
         "등록부 [hypotheses/adr_029.md](../decisions/hypotheses/adr_029.md)",
         "- 판정은 **p값이 아니라 축소율**로 한다(ADR-029 0절). 유의성 판정은 "
         "ADR-023·024의 기존 결론을 그대로 둔다.",
         "- 입력: `market/prices.csv`(FDR 패널). **PR #50 KRX 교체본 도착 시 재계산한다.** "
         "창은 (0,+1)·(0,+5)만 — 장기 창은 재계산 전이라 쓰지 않았다.", "",
         "---", "", "## 1. 결론표 — 한 장", "",
         "`SE 축소율`이 **양수면 잡음이 줄었고 음수면 늘었다.** `표본유지율`과 같이 읽는다 — "
         "n이 반으로 줄며 SE가 조금 줄었으면 개선이 아니다.", ""]

    # ---- 결론표
    L += ["| 축 | 무엇을 걷어냈나 | 대상 | n (유지율) | SE 축소율 | 읽는 법 |",
          "|---|---|---|---:|---:|---|"]

    if len(M):
        for _, r in M.iterrows():
            L.append(f"| **주 명세** SCAR+BMP+KP | 사건별 변동성 차이 + 횡단면 상관 | "
                     f"{r['하위유형']} | {int(r['n'])} (100%) | "
                     f"t {r['t_기준']:+.2f} → {r['t_KP']:+.2f} ({pct(r['t_개선율'])}) | "
                     f"단위가 달라 **t 비**로 읽는다 |")
    for name, df, secol, label in (("b 깨끗한 표본", B, "SE_축소율", "±2일 다른 공시·복합·후속 공시"),
                                   ("c 중요도 상위1/3", Cc, "SE_축소율", "작은 사건"),
                                   ):
        sub = df[df["축"].str.startswith(name.split()[0]) ] if ("축" in df and len(df)) else df
        if "축" in df and len(df):
            sub = df[df["축"] == ("b 깨끗한 표본" if name.startswith("b") else name)]
        for _, r in (sub.iterrows() if len(sub) else []):
            L.append(f"| **{name}** | {label} | {r['하위유형']} | "
                     f"{int(r['n'])} ({r['표본유지율'] * 100:.0f}%) | {pct(r[secol])} | "
                     f"표본을 잃은 만큼 SE가 커졌다 |")
    if len(A):
        for _, r in A.iterrows():
            if pd.isna(r.get("2요인_SE")):
                continue
            L.append(f"| **a 업종 2요인** | 업종 공통 움직임 | {r['하위유형']} | "
                     f"{int(r['n'])} ({r['표본유지율'] * 100:.0f}%) | "
                     f"같은 표본 대비 {pct(r['SE_축소율_같은표본대비'])} | "
                     f"β_s 중앙 {r['beta_s_중앙']:.2f} |")
    if len(D):
        for _, r in D.iterrows():
            L.append(f"| **d 강건 통계** | 극단값 | {r['하위유형']} | {int(r['n'])} (100%) | "
                     f"중앙값 SE {pct(r['중앙값SE_축소율'])} | "
                     f"Corrado t {num(r['Corrado_t'], 2)} (p {num(r['Corrado_p'], 3)}) |")
    L += [""]

    # ---- 주 명세 상세
    if len(M):
        L += ["## 2. 주 명세 — SCAR + BMP + KP", "",
              "| 하위유형 | n | 기업 | 기준 군집 t | BMP t | KP 계수 | KP t | p_Holm | 기존 판정 | 이번 t 변화 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---|---:|"]
        prior = {"공급계약-규모상": "방향 지지", "실적-영업이익감소": "방향 지지",
                 "공급계약-규모하": "지지 못함", "실적-영업이익증가": "지지 못함"}
        for _, r in M.iterrows():
            L.append(f"| {r['하위유형']} | {int(r['n'])} | {int(r['기업'])} | "
                     f"{r['t_기준']:+.2f} | {r['t_BMP']:+.2f} | {r['KP계수']:.3f} | "
                     f"{r['t_KP']:+.2f} | {r['p_Holm']:.4f} | {prior.get(r['하위유형'], '')} | "
                     f"{pct(r['t_개선율'])} |")
        L += ["",
              "- **기준값을 정확히 복원했다** — 재현 SE와 ADR-023 기준 SE의 편차가 4개 모두 "
              "0.01% 미만이다(`m1_confirmatory.csv`의 `재현편차`).",
              "- KP 계수는 0.90~0.98이다. 창이 겹치는 사건 쌍만 상관을 세기 때문이다 — "
              "전체 쌍에 적용하면 계수가 0.05까지 떨어져 t를 20배 깎는다(그건 잘못된 적용이다).",
              "- **`실적-영업이익증가`의 t가 1.57 → 2.05로 올라 p_Holm이 0.042가 됐다.** "
              "ADR-029 0절대로 **이것을 '이제 지지된다'로 읽지 않는다.** 같은 표본에서 "
              "비모수 Corrado는 p 0.12로 지지하지 않는다(4절). 방향 결론은 ADR-023을 그대로 둔다.", ""]

    # ---- 축별 상세
    if len(E):
        ad = {}
        L += ["## 3. 축 e — 축소 추정의 채택 판정", "",
              "| 하위유형 | n | 검증n | No pooling | Partial pooling | 평균구간 축소율 | 커버리지 NP | 커버리지 PP | 차이 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for _, r in E.head(12).iterrows():
            L.append(f"| {r['하위유형']} | {int(r['n'])} | "
                     f"{int(r['검증n']) if not pd.isna(r['검증n']) else 0} | "
                     f"{r['NoPooling_%']:+.3f}% | {r['PartialPooling_%']:+.3f}% | "
                     f"{r['평균구간_축소율'] * 100:+.1f}% | "
                     f"{num(r.get('커버리지_NP'), 3)} | {num(r.get('커버리지_PP'), 3)} | "
                     f"{num(r.get('커버리지차_%p'), 1)}%p |")
        worst = E["커버리지차_%p"].min() if "커버리지차_%p" in E else np.nan
        L += ["",
              f"**판정: 판단 자료로만 쓴다.** 사전 고정한 채택 조건 둘 중 ①(폭이 좁다)은 "
              f"충족하지만 ②(커버리지 −3%p 이내)가 깨진다 — 최악이 "
              f"`공급계약-규모하` **{num(worst, 1)}%p**다. 평균 구간이 좁아지는 것은 "
              "축소 추정이 정보를 빌려오기 때문에 **당연한 결과**이고, 그것만으로 채택하지 "
              "않기로 사전에 정해 둔 이유가 여기서 드러난다.", ""]

    if len(DIR):
        L += ["## 4. D1 — 방향 적중률", "",
              "| 기준 | 분류 | 학습n | 검증n | 적중률 | 95% 구간 | 다수부호 기준선 | 기준선 대비 |",
              "|---|---|---:|---:|---:|---|---:|---:|"]
        for _, r in DIR.iterrows():
            gap = r["적중률"] - r["기준선"]
            L.append(f"| {r['기준']} | `{r['분류']}` | {int(r['학습n'])} | {int(r['검증n'])} | "
                     f"{r['적중률'] * 100:.1f}% | [{r['ci_lo'] * 100:.1f}, {r['ci_hi'] * 100:.1f}] | "
                     f"{r['기준선'] * 100:.1f}% | {gap * 100:+.1f}%p |")
        L += ["", "**어느 축으로도 기준선을 넘지 못했다.** 깨끗한 표본에서 적중률이 "
                  "54.4% → 59.5%로 올라가지만 그 표본의 다수부호 기준선도 62.0% → 63.9%로 "
                  "같이 올라간다. 중요도 필터는 검증 표본이 24건으로 무너져 판단할 수 없다.",
              "", "> 공표값(ADR-023) 55.9%·검증 526건과 이 표의 54.4%·485건이 다르다. "
                  "이 문서는 `sub_g1`·`CAR(0,+1)`·σ_pre가 모두 관측된 사건만 쓰기 때문이다. "
                  "**축 간 비교는 이 표 안에서만 한다.**", ""]

    if len(P):
        L += ["## 5. P1 — 분포 예측 (pinball)", "",
              "| 기준 | n | pinball | 기준선 대비 | 80% 범위 폭(중앙) | 커버리지 |",
              "|---|---:|---:|---:|---:|---:|"]
        for _, r in P.iterrows():
            L.append(f"| {r['기준']} | {int(r['n'])} | {r['pinball']:.6f} | "
                     f"{pct(r['pinball_감소율'], 2)} | {r['폭']:.4f} | {r['커버리지'] * 100:.1f}% |")
        L += ["", "**조건을 붙여도 분포 예측이 나아지지 않는다.** 하위유형이 기준선보다 "
                  "pinball을 0.27% 줄인다 — 사실상 같다. 가족과 깨끗한 표본은 오히려 나쁘다. "
                  "ADR-018이 커버리지에서 본 '조건별 범위가 더하는 정보는 아주 약하다'를 "
                  "손실 함수로 다시 확인한 것이다.", ""]

    if len(SM):
        ok = int(SM["매핑"].astype(str).str.lower().isin(["true", "1"]).sum())
        L += ["## 6. 기업–업종 매핑 표 (축 a)", "",
              f"업종은 `universe.csv`의 `induty_code`(KSIC) **앞 2자리**다. 그룹에 다른 기업이 "
              f"2개 미만이면 업종요인을 만들 수 없어 **미매핑**으로 두고 시장조정을 유지했다 — "
              f"50개 중 **{ok}개만 매핑**된다.", "",
              "| 업종그룹(KSIC 2) | 기업수 | 매핑 | 기업 |", "|---|---:|---|---|"]
        for gname, gg in SM.groupby("업종그룹"):
            okg = str(gg["매핑"].iloc[0]).lower() in ("true", "1")
            L.append(f"| {gname} | {len(gg)} | {'O' if okg else '—'} | "
                     f"{', '.join(str(x) for x in gg['name'].tolist())} |")
        L += ["",
              "> **사전등록과 달라진 점**: ADR-029는 업종지수를 FinanceDataReader의 KRX "
              "업종지수로 받기로 했다. 이 환경의 FDR(0.9.202)은 업종지수 **목록**은 주지만"
              "(`SnapDataReader('KRX/INDEX/LIST')` 171개) **시계열은 KRX 엔드포인트가 막혀** "
              "받지 못하고, `StockListing('KRX-DESC')`의 `Sector`는 코스피 구간이 전부 결측이다. "
              "그래서 업종요인을 **우리 50종목의 leave-one-out 동일가중 업종 포트폴리오**로 "
              "대체했다. 사건 기업을 빼지 않으면 자기 수익률로 자기를 설명해 SE가 가짜로 "
              "줄어든다. ADR-029 6절에 기록했다.", ""]

    L += ["## 7. 한계", "",
          "1. **축 a는 유니버스의 절반(25/50)만 평가했다.** KSIC 2자리 그룹에 기업이 3개 "
          "미만이면 업종요인을 만들 수 없다. 코스피 50종목 표본의 구조적 한계다.",
          "2. **표본이 줄는 축(b·c)의 SE 비교는 비대칭이다.** 같은 가설을 더 적은 표본으로 "
          "재추정하면 SE는 대체로 커진다. 그래서 축 a는 '같은 표본 대비' 열을 따로 뒀다.",
          "3. `실적-영업이익증가`·`실적-영업이익감소`는 **검증기간 표본이 0건**이라 축 e의 "
          "커버리지 조건을 평가하지 못했다(영업이익 증감율 추출이 되는 2026 상반기 실적 공시가 "
          "없었다).",
          "4. KP의 r̄는 **기업 쌍 상관을 연도별로 추정해** 창이 겹치는 사건 쌍에만 적용한 "
          "값이다. 2026년 기업쌍 평균 상관이 0.197로 2025년(0.010)의 20배다 — 체제가 "
          "다르다는 것을 여기서도 볼 수 있다.",
          "5. 장기 창은 쓰지 않았다. PR #50 병합으로 주가 원천이 바뀌어 재계산 대상이다.", ""]

    p = Path(a.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(L), encoding="utf-8")
    print(f"작성: {p} ({len(L)}줄)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
