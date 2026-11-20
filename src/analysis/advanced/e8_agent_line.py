#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E8. 에이전트 연결 — "이 기업의 재무위험 수준에서의 조건부 반응"을 한 줄로.

이 스크립트가 답하는 질문: **리포트 "자세히 보기"에 조건부 반응을 한 줄 넣으려면
무엇을 계산해 두고, 언제 판정을 하지 말아야 하나?**

    "부채비율이 이 기업 수준인 자본조달 공시는 과거 평균 −1.04%
     (95% 구간 −2.68 ~ +1.04%, 기업 23곳·56건)"

**판정을 하지 않는 조건을 사전에 고정했다**(ADR-020 9절).
    칸 표본 < 30건  또는  기업 수 < 10곳   → 조건부 비교 자체를 하지 않는다
    BH 보정 후 비유의                      → 범위는 주되 **"통계적으로 0과 구분되지 않음"**을 붙인다

95% 구간은 **기업 단위 군집 부트스트랩**(E3)이다. iid 구간이 아니다 — 같은 기업의 공시는
잔차가 함께 움직여서, 사건을 독립으로 재표본하면 구간이 실제보다 좁게 나온다.

**점 예측을 하지 않는다**(작업 철칙 4). 이 문장은 "과거 유사 공시에서는 이랬다"까지만 말한다.
E7에서 어떤 학습 모형도 기준선을 이기지 못했다는 것이 이 설계의 근거다.

쓰는 법
    python src/analysis/advanced/e8_agent_line.py          # 조회표 생성
    python src/analysis/advanced/e8_agent_line.py --demo   # 생성 + 예시 문장 출력

다른 코드에서:
    from e8_agent_line import load_table, conditional_line
    line = conditional_line(load_table(), "자본조달", debt_ratio=1.9)

근거: ADR-020 9절(사전계획) · ADR-016(단독 사건) · ADR-018(3분위 기준선) · 철칙 4
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import common as C  # noqa: E402
from event_study import _cluster_test  # noqa: E402

TABLE_NAME = "e8_conditional.json"
DETAIL_NAME = "e8_detail.json"   # F4-2: 세부 조건별 과거 분포
# ADR-018의 학습기간 3분위 기준선. 조회할 때 이 값으로 기업을 분위에 넣는다.
TERTILE_CUTS = (0.798, 1.663)
TERTILE_LABELS = ("하(낮은위험)", "중", "상(높은위험)")
NO_JUDGE = "통계적으로 구분되지 않음"
# ADR-025 4절 — 방향 판단 유보 문구와 기준 (N_eff < 10 또는 Holm p >= 0.05)
HOLD = "통계적 방향성 미확립 / 소수 기업 집중 유형 — 방향 판단 유보"
NEFF_MIN, TOP3_MAX = 10.0, 0.50


def tertile(debt_ratio: float | None) -> str | None:
    if debt_ratio is None or not np.isfinite(debt_ratio):
        return None
    if debt_ratio <= TERTILE_CUTS[0]:
        return TERTILE_LABELS[0]
    return TERTILE_LABELS[1] if debt_ratio <= TERTILE_CUTS[1] else TERTILE_LABELS[2]


def build(root: Path, analysis: str, b: int = C.BOOT_B) -> dict:
    d = C.load_panel(root, analysis)
    solo = d[(d["n_merged"] == 1) & d["debt_q3"].notna()].copy()
    print(f"  단독 사건 {len(solo):,}건 (ADR-016) · 부채 분위 있는 건만")

    cells, pvals, keys = {}, [], []
    for (fam, q), g in solo.groupby(["category_group", "debt_q3"], observed=True):
        gg = g.dropna(subset=[C.MAIN_Y])
        if not len(gg):
            continue
        n, n_firm = len(gg), int(gg["corp_code"].nunique())
        _, mean, _, p_cl, n_days = _cluster_test(
            gg[C.MAIN_Y].to_numpy(), gg["event_date"].astype(str).to_numpy())
        ci = C.cluster_bootstrap_ci(gg, C.MAIN_Y, "mean", b=b, seed=C.BOOT_SEED)
        key = f"{fam}|{q}"
        # ADR-025 2절 — 실질 기업 수. 사건 수가 아니라 **몇 기업의 반복인지**를 본다.
        share = gg["corp_code"].astype(str).value_counts(normalize=True).to_numpy()
        n_eff = float(1.0 / np.sum(share ** 2))
        top3 = float(np.sort(share)[::-1][:3].sum())
        x = gg[C.MAIN_Y]
        cells[key] = {"가족": fam, "분위": str(q), "n": n, "기업수": n_firm,
                      "N_eff": n_eff, "상위3사": top3,
                      "공시일수": n_days, "평균": float(mean),
                      "중앙값": float(x.median()),
                      "p10": float(x.quantile(0.10)), "p25": float(x.quantile(0.25)),
                      "p75": float(x.quantile(0.75)),
                      "ci_lo": ci["lo"], "ci_hi": ci["hi"],
                      "p_군집": float(p_cl) if p_cl == p_cl else None,
                      "집중": bool(n_eff < NEFF_MIN or top3 >= TOP3_MAX),
                      **_lofo_caution(gg, ci),
                      "P_하락3%": float((gg[C.MAIN_Y] < -0.03).mean()),
                      "표본충분": bool(n >= C.MIN_CELL and n_firm >= C.MIN_FIRMS_CELL)}
        if n >= C.MIN_CELL:
            pvals.append(p_cl)
            keys.append(key)

    # BH 보정 — 족은 **표본 30건 이상인 칸 전체**
    rej5, adj = C.bh_fdr(np.array(pvals), q=0.05)
    for k, r, q_ in zip(keys, rej5, adj):
        cells[k]["p_BH"] = float(q_) if q_ == q_ else None
        cells[k]["BH_유의"] = bool(r)
    for k, v in cells.items():
        v.setdefault("p_BH", None)
        v.setdefault("BH_유의", False)

    # ADR-028 STEP 4 — **방향 등급 A/B/C를 제거한다.** 2026 평가에서 어느 등급도
    # 다수부호 기준선을 넘지 못했고, 확신도가 높은 등급이 오히려 더 틀렸다.
    # 대신 **하방 꼬리위험 등급**만 남긴다 — 이쪽은 학습/평가에서 순서가 유지된다.
    crash_vals = [v["P_하락3%"] for v in cells.values()
                  if v["n"] >= C.MIN_CELL and v.get("P_하락3%") is not None]
    cut = float(np.median(crash_vals)) if crash_vals else 0.2
    for v in cells.values():
        pc = v.get("P_하락3%")
        v["꼬리위험"] = ("판정 불가" if v["n"] < C.MIN_CELL or pc is None
                     else ("높음" if pc >= cut else "보통"))
    
    glob = solo[C.MAIN_Y].dropna()
    return {"생성일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
            "전역_중앙값": float(glob.median()), "전역_n": int(len(glob)),
            "ICC": _load_icc(root, analysis),
            "창": C.MAIN_Y, "표본": "단독 사건(n_merged==1)",
            "구간": f"기업 단위 군집 부트스트랩 95% (B={b:,}, seed={C.BOOT_SEED})",
            "분위기준선": list(TERTILE_CUTS),
            "판정보류_조건": {"최소_표본": C.MIN_CELL, "최소_기업수": C.MIN_FIRMS_CELL,
                         "BH_q": 0.05},
            "족크기": len(keys),
            "BH_유의_칸수": int(sum(rej5)),
            "칸": cells,
            "근거": "ADR-020 9절 · ADR-016 · ADR-018 · 작업 철칙 4(점 예측 금지)"}


# 세부 조건별 과거 분포 — 어떤 조건을 "같은 조건"으로 볼 것인가 (F4-2)
#   자본조달 : 자금조달 목적 (채무상환/운영/시설/타법인) — DP 지수의 가장 큰 구성 요소
#   주주환원 : 소각 포함 여부 — H2'의 분기 기준
# 조건을 더 잘게 쪼개면 칸이 비어 범위를 못 준다. **2개만** 쓴다.
DETAIL_KEY = {"자본조달": "자금조달목적_최대", "주주환원": "소각포함"}
DETAIL_LABEL = {"채무상환": "채무상환 목적", "운영": "운영자금 목적",
                "시설": "시설투자 목적", "타법인": "타법인 취득 목적",
                "영업양수": "영업양수 목적", "기타": "기타 목적",
                "1.0": "자기주식 소각 포함", "0.0": "소각 없음(취득·처분·배당)",
                "1": "자기주식 소각 포함", "0": "소각 없음(취득·처분·배당)"}
MIN_DETAIL_N = 10          # 이보다 적으면 사분위 범위를 주지 않는다


def build_detail(root: Path, analysis: str) -> dict:
    """가족 x 세부조건 x 재무위험 분위별 **과거 CAR 사분위 범위**.

    평균이 아니라 **25~75% 사분위**를 주는 이유: E3에서 어떤 칸도 평균이 0과
    구분되지 않았다. 평균을 말하면 없는 신호를 말하는 것이 되고, 사분위 범위는
    "과거에 실제로 이 범위에 있었다"는 **기술적 사실**이라 비유의해도 참이다.
    """
    import f3_retest as F3
    d = C.load_panel(root, analysis, verbose=False)
    d = F3.attach_terms(d, root, how="mean")
    cells = {}
    for fam, key in DETAIL_KEY.items():
        sub = d[(d["category_group"] == fam) & d[key].notna()].copy()
        if key == "소각포함":
            sub[key] = sub[key].astype(float).astype(str)
        sub = sub[sub[key].astype(str) != ""]
        for (val, q), g in sub.groupby([key, "debt_q3"], observed=True):
            gg = g.dropna(subset=[C.MAIN_Y])
            if not len(gg):
                continue
            cells[f"{fam}|{val}|{q}"] = {
                "가족": fam, "조건": str(val), "분위": str(q),
                "n": len(gg), "기업수": int(gg["corp_code"].nunique()),
                "p25": float(gg[C.MAIN_Y].quantile(0.25)),
                "p50": float(gg[C.MAIN_Y].median()),
                "p75": float(gg[C.MAIN_Y].quantile(0.75))}
        # 분위를 묶은(조건만 맞춘) 칸도 둔다 — 분위까지 맞추면 표본이 금방 마른다
        for val, g in sub.groupby(key, observed=True):
            gg = g.dropna(subset=[C.MAIN_Y])
            if not len(gg):
                continue
            cells[f"{fam}|{val}|전체"] = {
                "가족": fam, "조건": str(val), "분위": "전체",
                "n": len(gg), "기업수": int(gg["corp_code"].nunique()),
                "p25": float(gg[C.MAIN_Y].quantile(0.25)),
                "p50": float(gg[C.MAIN_Y].median()),
                "p75": float(gg[C.MAIN_Y].quantile(0.75))}
    return {"생성일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
            "창": C.MAIN_Y, "조건키": DETAIL_KEY, "최소표본": MIN_DETAIL_N,
            "지표": "25/50/75 분위 (평균이 아니다 — 비유의해도 참인 기술 통계)",
            "칸": cells,
            "근거": "ADR-021 F4-2 · E3(평균은 0과 구분되지 않음) · 철칙 4"}


def detail_line(detail: dict, terms: dict | None, family: str,
                debt_ratio: float | None) -> dict:
    """이 공시의 **세부 조건 요약 1~2줄** + 같은 조건 과거 사례의 25~75% 범위.

    `terms`는 `meta/filing_terms.csv`의 그 공시 행(dict). 없으면 조건 요약을 비운다.
    **점 예측을 하지 않는다**(철칙 4) — 과거 분포만 말한다.
    """
    key = DETAIL_KEY.get(family)
    if key is None:
        return {"조건요약": "", "범위문장": "", "근거": {}}
    bits, val = [], None
    if terms:
        if family == "자본조달":
            val = (terms.get("자금조달목적_최대") or "") or None
            if val:
                bits.append(DETAIL_LABEL.get(val, val))
            if terms.get("증자방식"):
                bits.append(str(terms["증자방식"]))
            dr = terms.get("할인율")
            if dr is not None and dr == dr and dr > 0:
                bits.append(f"할인율 {dr:g}%")
            if str(terms.get("리픽싱", "")).lower() in ("true", "1", "1.0"):
                bits.append("전환가액 조정(리픽싱) 조항")
        else:
            burn = str(terms.get("소각포함", "")).lower() in ("true", "1", "1.0")
            val = "1.0" if burn else "0.0"
            bits.append(DETAIL_LABEL[val])
            if terms.get("취득처분구분"):
                bits.append(str(terms["취득처분구분"]))
    summary = " · ".join(bits)
    if val is None:
        return {"조건요약": summary, "범위문장":
                "이 공시에서는 세부 조건을 추출하지 못해 조건별 비교를 하지 않습니다.",
                "근거": {}}
    q = tertile(debt_ratio)
    cell = detail["칸"].get(f"{family}|{val}|{q}") if q else None
    scope = f"재무위험 {q}"
    if cell is None or cell["n"] < MIN_DETAIL_N:
        cell = detail["칸"].get(f"{family}|{val}|전체")
        scope = "재무위험 구분 없이"
    if cell is None or cell["n"] < MIN_DETAIL_N:
        return {"조건요약": summary, "범위문장":
                f"같은 조건({DETAIL_LABEL.get(val, val)})의 과거 사례가 "
                f"{(cell or {}).get('n', 0)}건뿐이라 범위를 제시하지 않습니다 "
                f"(기준 {MIN_DETAIL_N}건).", "근거": cell or {}}
    s = (f"같은 조건({DETAIL_LABEL.get(val, val)})의 과거 공시 {cell['n']}건"
         f"(기업 {cell['기업수']}곳, {scope})에서 CAR(0,+1)은 "
         f"**{cell['p25'] * 100:+.2f}% ~ {cell['p75'] * 100:+.2f}%** 사이였습니다"
         f" (중앙값 {cell['p50'] * 100:+.2f}%).")
    # 팀 규약의 해석 가능 최소 표본은 30건이다(ADR-018). 그보다 적으면 범위를 주되
    # **참고용임을 문장 안에 박아 둔다** — 캡션에만 적으면 복사해 갈 때 떨어져 나간다.
    if cell["n"] < C.MIN_CELL:
        s += (f" 다만 표본이 {C.MIN_CELL}건 미만이라 **참고용**입니다 "
              "(비슷한 사례가 과거에 어디쯤 있었는지만 보여 줍니다).")
    return {"조건요약": summary, "범위문장": s, "근거": cell}



# ---------------------------------------------------------------- ADR-026 P3 보조
def _lofo_caution(gg, ci) -> dict:
    """LOFO 변동폭과 3축 주의 수준 (ADR-026 1절)을 칸에 붙인다."""
    import h2_independence as H2
    import i1_hierarchical as I1
    ind = H2.independence(gg, C.MAIN_Y)
    alt = []
    for w in ("CAR_-1_1", "CAR_2_10"):
        if w in gg and gg[w].notna().any():
            sg = np.sign(gg[w].mean())
            if sg != 0:
                alt.append(sg)
    alt = (alt + [np.sign(ind["평균"])]) if alt else None
    c = I1.caution(ind, (ci["lo"], ci["hi"]), alt)
    return {"LOFO_최대변동": ind["LOFO_최대변동"],
            "LOFO_부호역전": ind["LOFO_부호역전"],
            "LOFO_유의역전": ind["LOFO_유의역전"], **c}


def _load_icc(root: Path, analysis: str) -> float:
    """계층 모형의 ICC. 없으면 NaN — 2층을 그릴 수 없다는 뜻이다."""
    p = C.advanced_dir(root, analysis) / "i1_hierarchical.json"
    if p.exists():
        try:
            return float(json.loads(p.read_text(encoding="utf-8"))["ICC"])
        except Exception:
            pass
    return float("nan")


def three_layer(table: dict, family: str, debt_ratio: float | None) -> dict:
    """ADR-026 P3 — **3층 분리 출력**.

      1층 관찰된 과거 사실   : 중앙값·사분위·하위10% + 다차원 신뢰성
      2층 모형 기반 조건부 추정: 계층 모형 수축 추정 + 불확실성 구간
      3층 판단 유보와 근거    : 유보 문구 + 근거를 **항목별로** 나열

    층을 섞지 않는 것이 핵심이다. 1층은 **사실**, 2층은 **모형의 말**, 3층은 **경고**다.
    """
    q = tertile(debt_ratio)
    cell = table["칸"].get(f"{family}|{q}") if q else None
    base = conditional_line(table, family, debt_ratio)
    reasons = []
    if cell is None or not cell.get("표본충분"):
        reasons.append("표본 부족 — 조건부 비교 기준(30건·10기업) 미달")
        return {"1층": base["문장"], "2층": None, "3층": HOLD, "근거": reasons,
                "주의수준": "높음", "판정가능": False}
    neff, top3 = cell.get("N_eff", float(cell["기업수"])), cell.get("상위3사", 0.0)
    lvl = cell.get("주의수준", "보통")
    if neff < NEFF_MIN:
        reasons.append(f"표본 집중도 — 실질 기업 수 N_eff {neff:.1f} (<{NEFF_MIN:.0f})")
    if top3 >= TOP3_MAX:
        reasons.append(f"표본 집중도 — 상위 3개사가 {top3:.0%}를 차지")
    if cell.get("LOFO_부호역전") or cell.get("LOFO_유의역전"):
        reasons.append("기업 영향력 — 기업 한 곳을 빼면 부호 또는 유의성이 뒤집힘")
    if not cell.get("BH_유의", False):
        reasons.append("통계적 근거 — 다중검정 보정 후 0과 구분되지 않음")

    # 2층: 계층 모형 수축. w = n / (n + Var(e)/Var(u)) = n / (n + (1-ICC)/ICC)
    icc = table.get("ICC", float("nan"))
    layer2 = None
    if icc == icc and icc > 0:
        ratio = (1.0 - icc) / icc
        w = cell["n"] / (cell["n"] + ratio)
        est = w * cell["중앙값"] + (1 - w) * table["전역_중앙값"]
        layer2 = (f"계층 모형(기업 랜덤효과) 조건부 추정 **{est * 100:+.2f}%** "
                  f"(불확실성 구간 {cell['ci_lo'] * 100:+.2f} ~ {cell['ci_hi'] * 100:+.2f}%). "
                  f"기업 고유 요인이 설명하는 비중(ICC)이 {icc:.1%}에 그쳐 "
                  f"이 칸의 추정치는 전체 중앙값 쪽으로 **{1 - w:.0%} 끌어당겨졌습니다** "
                  f"— 모형이 칸의 정보를 거의 쓰지 못한다는 뜻입니다.")
        if w < 0.1:
            reasons.append(f"모형 불확실성 — 계층 모형이 이 칸 정보를 {w:.0%}만 반영")
    # ADR-028 STEP 4 — 방향 등급을 쓰지 않는다. 꼬리위험 경고만 낸다.
    tail = cell.get("꼬리위험", "판정 불가")
    pc = cell.get("P_하락3%")
    warn = None
    if tail == "높음" and pc is not None:
        warn = (f"**높은 하방 변동성 주의** — 이 묶음은 과거 "
                f"{pc:.0%}가 3% 넘게 하락했습니다. **방향과 무관한 경고**입니다.")
    reasons.append("방향 예측은 하지 않습니다 — 2026 평가에서 어떤 방향 등급도 "
                   "다수부호 기준선을 넘지 못했습니다 (ADR-028 분석 동결)")
    hold = HOLD if (lvl == "높음" or reasons) else None
    return {"1층": base["문장"], "2층": layer2, "3층": hold, "꼬리경고": warn,
            "근거": reasons, "주의수준": lvl, "꼬리위험": tail,
            "판정가능": bool(hold is None)}


def load_table(root: Path | None = None, analysis: str = "analysis_market_adj") -> dict:
    root = root or C.find_root()
    p = C.advanced_dir(root, analysis) / TABLE_NAME
    if not p.exists():
        raise FileNotFoundError(f"{p} 가 없습니다. e8_agent_line.py 를 먼저 돌리세요.")
    return json.loads(p.read_text(encoding="utf-8"))


def conditional_line(table: dict, family: str, debt_ratio: float | None) -> dict:
    """리포트 '자세히 보기'에 넣을 **한 줄**과 그 근거 (ADR-025 4절).

    **평균을 말하지 않는다.** E3에서 어떤 칸도 평균이 0과 구분되지 않았으므로 평균을
    말하면 없는 신호를 말하는 것이 된다. 중앙값·사분위·하위 10% 꼬리는 비유의해도
    참인 기술 통계다.

    **방향 예측을 하지 않는다**(ADR-025 1·4절). 2026 검증에서 어떤 모형도 다수부호
    기준선(61.2%)을 넘지 못했다 — 방향을 팔 근거가 없다.

    반환: {"문장", "유보", "판정가능", "근거"}
    """
    q = tertile(debt_ratio)
    if q is None:
        return {"문장": "이 기업의 사건 시점 재무 수치가 없어 조건부 비교를 하지 않습니다.",
                "유보": HOLD, "판정가능": False, "근거": {"사유": "재무 결측"}}
    cell = table["칸"].get(f"{family}|{q}")
    if cell is None:
        return {"문장": f"'{family}' 공시 중 부채비율이 이 기업 수준({q})인 과거 사례가 "
                      "표본에 없습니다.", "유보": HOLD, "판정가능": False,
                "근거": {"사유": "칸 없음", "분위": q}}
    if not cell["표본충분"]:
        return {"문장": f"부채비율이 이 기업 수준({q})인 '{family}' 공시는 과거 "
                      f"{cell['n']}건·기업 {cell['기업수']}곳뿐이라 조건부 비교를 하지 않습니다 "
                      f"(기준: {table['판정보류_조건']['최소_표본']}건·"
                      f"{table['판정보류_조건']['최소_기업수']}곳).",
                "유보": HOLD, "판정가능": False, "근거": cell}
    neff = cell.get("N_eff", float(cell["기업수"]))
    top3 = cell.get("상위3사", 0.0)
    s = (f"부채비율이 이 기업 수준({q})인 '{family}' 공시 {cell['n']}건의 과거 "
         f"CAR(0,+1)은 **중앙값 {cell['중앙값'] * 100:+.2f}%**, "
         f"25~75% 구간 {cell['p25'] * 100:+.2f} ~ {cell['p75'] * 100:+.2f}%, "
         f"하위 10%는 {cell['p10'] * 100:+.2f}%였습니다.")
    if cell.get("P_하락3%") is not None:
        s += (f" 과거 이 칸에서 **3% 넘게 빠진 경우가 {cell['P_하락3%']:.0%}**였습니다.")
    s += (f" (표본 신뢰도: 기업 {cell['기업수']}곳 · 실질 기업 수 N_eff {neff:.1f} · "
          f"상위 3개사 비중 {top3:.0%}"
          + (f" · LOFO 최대변동 {cell['LOFO_최대변동'] * 100:.2f}%p"
             if cell.get("LOFO_최대변동") is not None else "") + ")")
    # ADR-025 4절 — 유보 조건
    hold = None
    if neff < NEFF_MIN or top3 >= TOP3_MAX:
        hold = HOLD
    elif not cell.get("BH_유의", False):
        hold = HOLD
    return {"문장": s, "유보": hold, "판정가능": bool(hold is None), "근거": cell}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="E8 에이전트 조건부 반응 한 줄")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    ap.add_argument("--b", type=int, default=C.BOOT_B)
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args(argv)

    root = C.find_root(a.data)
    out = C.advanced_dir(root, a.analysis)
    print(f"데이터: {root}\n산출:   {out}\n")
    tbl = build(root, a.analysis, a.b)
    (out / TABLE_NAME).write_text(json.dumps(tbl, ensure_ascii=False, indent=2),
                                  encoding="utf-8")
    try:
        det = build_detail(root, a.analysis)
        (out / DETAIL_NAME).write_text(json.dumps(det, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
        usable = sum(1 for v in det["칸"].values() if v["n"] >= MIN_DETAIL_N)
        print(f"  세부조건 칸 {len(det['칸'])}개 (표본 {MIN_DETAIL_N}건 이상 {usable}개)"
              f" -> {DETAIL_NAME}")
    except Exception as ex:
        det = None
        print(f"  ⚠ 세부조건 표 생성 실패: {type(ex).__name__}: {ex}")

    print(f"\n  칸 {len(tbl['칸'])}개 · 족 {tbl['족크기']}개 · "
          f"**BH 보정 후 유의한 칸 {tbl['BH_유의_칸수']}개**")
    enough = [v for v in tbl["칸"].values() if v["표본충분"]]
    print(f"  표본 충분(≥{C.MIN_CELL}건·≥{C.MIN_FIRMS_CELL}기업) 칸 {len(enough)}개 / "
          f"{len(tbl['칸'])}개")
    print(f"  → 대부분의 칸에서 에이전트는 범위를 주되 **'{NO_JUDGE}'**을 붙인다.")

    print("\n  칸별 요약")
    print(f"  {'가족':<11}{'분위':<12}{'n':>6}{'기업':>5}{'평균':>9}"
          f"{'95% 군집 BS 구간':>24}{'BH':>6}")
    for k, v in sorted(tbl["칸"].items(), key=lambda kv: (-kv[1]["n"])):
        mark = "유의" if v["BH_유의"] else ("" if v["표본충분"] else "표본부족")
        print(f"  {v['가족']:<11}{v['분위']:<12}{v['n']:>6}{v['기업수']:>5}"
              f"{v['평균']:>+9.3%}  [{v['ci_lo']:+.3%}, {v['ci_hi']:+.3%}]{mark:>6}")

    if a.demo:
        print("\n" + "=" * 86)
        print("예시 문장 — 리포트 '자세히 보기'에 들어갈 한 줄")
        print("=" * 86)
        for fam, dr in (("자본조달", 1.9), ("주주환원", 0.5), ("영업·투자", 1.2),
                        ("구조변경", 2.4), ("기타", 0.3), ("잠정실적", None)):
            r = conditional_line(tbl, fam, dr)
            print(f"\n  [{fam} / 부채비율 {dr}]")
            print(f"    {r['문장']}")
            print(f"    판정가능={r['판정가능']}")

    print(f"\n저장: {out / TABLE_NAME}")
    return 0


if __name__ == "__main__":
    # 콘솔 한글 깨짐 방지. **import 시점이 아니라 스크립트로 돌 때만** 바꾼다 —
    # 이 모듈은 리포트 화면이 import하므로, import만으로 stdout을 갈아끼우면
    # 그 프로세스(스트림릿·pytest)의 출력 캡처가 깨진다.
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    raise SystemExit(main())
