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
# ADR-018의 학습기간 3분위 기준선. 조회할 때 이 값으로 기업을 분위에 넣는다.
TERTILE_CUTS = (0.798, 1.663)
TERTILE_LABELS = ("하(낮은위험)", "중", "상(높은위험)")
NO_JUDGE = "통계적으로 구분되지 않음"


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
        cells[key] = {"가족": fam, "분위": str(q), "n": n, "기업수": n_firm,
                      "공시일수": n_days, "평균": float(mean),
                      "중앙값": float(gg[C.MAIN_Y].median()),
                      "ci_lo": ci["lo"], "ci_hi": ci["hi"],
                      "p_군집": float(p_cl) if p_cl == p_cl else None,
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

    return {"생성일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
            "창": C.MAIN_Y, "표본": "단독 사건(n_merged==1)",
            "구간": f"기업 단위 군집 부트스트랩 95% (B={b:,}, seed={C.BOOT_SEED})",
            "분위기준선": list(TERTILE_CUTS),
            "판정보류_조건": {"최소_표본": C.MIN_CELL, "최소_기업수": C.MIN_FIRMS_CELL,
                         "BH_q": 0.05},
            "족크기": len(keys),
            "BH_유의_칸수": int(sum(rej5)),
            "칸": cells,
            "근거": "ADR-020 9절 · ADR-016 · ADR-018 · 작업 철칙 4(점 예측 금지)"}


def load_table(root: Path | None = None, analysis: str = "analysis_market_adj") -> dict:
    root = root or C.find_root()
    p = C.advanced_dir(root, analysis) / TABLE_NAME
    if not p.exists():
        raise FileNotFoundError(f"{p} 가 없습니다. e8_agent_line.py 를 먼저 돌리세요.")
    return json.loads(p.read_text(encoding="utf-8"))


def conditional_line(table: dict, family: str, debt_ratio: float | None) -> dict:
    """리포트 '자세히 보기'에 넣을 **한 줄**과 그 근거를 돌려준다.

    반환: {"문장": str, "판정가능": bool, "근거": dict}
    문장은 **점 예측이 아니다** — 과거 유사 공시의 분포를 말할 뿐이다(철칙 4).
    """
    q = tertile(debt_ratio)
    if q is None:
        return {"문장": "이 기업의 사건 시점 재무 수치가 없어 조건부 비교를 하지 않습니다.",
                "판정가능": False, "근거": {"사유": "재무 결측"}}
    cell = table["칸"].get(f"{family}|{q}")
    if cell is None:
        return {"문장": f"'{family}' 공시 중 부채비율이 이 기업 수준({q})인 과거 사례가 "
                      "표본에 없습니다.", "판정가능": False, "근거": {"사유": "칸 없음", "분위": q}}
    if not cell["표본충분"]:
        return {"문장": f"부채비율이 이 기업 수준({q})인 '{family}' 공시는 과거 "
                      f"{cell['n']}건·기업 {cell['기업수']}곳뿐이라 조건부 비교를 하지 않습니다 "
                      f"(기준: {table['판정보류_조건']['최소_표본']}건·"
                      f"{table['판정보류_조건']['최소_기업수']}곳).",
                "판정가능": False, "근거": cell}
    s = (f"부채비율이 이 기업 수준({q})인 '{family}' 공시는 과거 "
         f"평균 {cell['평균'] * 100:+.2f}% "
         f"(95% 구간 {cell['ci_lo'] * 100:+.2f} ~ {cell['ci_hi'] * 100:+.2f}%, "
         f"기업 {cell['기업수']}곳·{cell['n']}건)")
    if not cell["BH_유의"]:
        s += f" — 다만 다중검정 보정 후 **{NO_JUDGE}**입니다."
    return {"문장": s, "판정가능": bool(cell["BH_유의"]), "근거": cell}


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
