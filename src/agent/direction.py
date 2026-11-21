# -*- coding: utf-8 -*-
"""방향 화이트리스트 — "보통 오른다/내린다"를 말해도 되는 유형만 통과시킨다.

이 모듈이 답하는 질문
  - 어떤 공시 유형에 대해 **방향**을 말해도 되나? → 사전에 방향을 걸고 검정해서
    보정 후에도 살아남은 하위유형만. 지금은 **2개**뿐이다.
  - 유형 전체로는 왜 방향을 못 말하나? → 기업 군집 보정 t로 5% 유의가 아니어서다.
    그 경우 답변에 **"보통 오른다/내린다고 말할 수 없습니다"**를 명시한다.

왜 화이트리스트인가 (ADR-025 4절)
  방향 예측 기능은 **제거**됐다. 그런데 "방향을 말하지 않는다"와 "방향이 없다"는 다르다.
  사전에 방향을 걸고(선행연구) 다중검정 보정까지 통과한 하위유형이 실제로 있고, 그것을
  숨기면 연구 결과를 깎아 먹는다. 반대로 비유의한 유형에 방향을 붙이면 철칙 4 위반이다.
  그래서 **통과 목록을 산출물에서 읽어** 통과한 것만 방향을 쓰고, 나머지는 못 쓴다.
  목록을 코드에 적지 않는 이유: 분석을 다시 돌리면 목록이 바뀌어야 하는데, 코드에 적어
  두면 산출물과 답변이 조용히 어긋난다.

읽는 산출물 (주 결과 = 시장조정모형, ADR-015)
  advanced/g1_confirmatory.csv   하위유형 확인검정 — 예상 방향·Holm 보정 p·판정 (ADR-023)
  advanced/g1_subtype.json       같은 결과 + 하위유형을 가른 기준값
  by_category.csv                유형 수준 평균·중앙값·양(+)비율·군집보정 t/p

쓰는 법
    python src/agent/direction.py            # 통과 목록과 유형별 판정을 표로
    python src/agent/direction.py 공급계약     # 한 유형의 답변 문장

    import direction as D
    D.whitelist()                 # {"공급계약-규모상": {...}, "실적-영업이익감소": {...}}
    D.lines_for("공급계약")        # 사용자에게 보여 줄 줄 목록
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tools as T  # noqa: E402

ADVANCED = "advanced"
CONFIRMATORY = "g1_confirmatory.csv"
SUBTYPE_JSON = "g1_subtype.json"
BY_CATEGORY = "by_category.csv"

PASS = "방향 지지"          # g1_confirmatory.csv의 판정 문자열 (ADR-023 5절)
ALPHA = 0.05

# 하위유형을 가른 기준을 **사람 말로**. 산출물의 라벨(`공급계약-규모상`)만 보여 주면
# 사용자가 무엇으로 갈랐는지 모른다. 기준값은 산출물에서 읽어 넣는다(아래 `cut_text`).
CUT_TEXT = {
    "공급계약-규모상": "계약금액이 최근 매출액 대비 {cut}% 이상인 공급계약",
    "공급계약-규모하": "계약금액이 최근 매출액 대비 {cut}% 미만인 공급계약",
    "공급계약-해지": "공급계약 해지 공시",
    "실적-영업이익감소": "영업이익이 전년 동기보다 줄어든 잠정실적",
    "실적-영업이익증가": "영업이익이 전년 동기보다 늘어난 잠정실적",
    "자기주식-취득결정": "자기주식 취득 결정",
    "증자감자-주주배정": "주주배정 유상증자",
    "증자감자-제3자배정": "제3자배정 유상증자",
    "증자감자-일반공모": "일반공모 유상증자",
    "사채발행-CB": "전환사채 발행",
}

UP, DOWN = "올랐다", "내렸다"
# 비유의 유형에 쓰는 고정 문구. **문구를 바꾸면 회귀 테스트가 깨진다** — 같은 판정이
# 표현 때문에 다른 점수를 받지 않게 고정한다(answer.py의 거절 문구와 같은 이유).
NO_DIRECTION_CORE = "보통 오른다/내린다고 말할 수 없습니다."
SAY_NO_DIRECTION = "과거 사례만으로는 " + NO_DIRECTION_CORE
SAY_RESERVED = "통계적 방향성 미확립 — 방향 판단을 유보합니다."


def _advanced_file(name: str) -> Path | None:
    """`analysis_market_adj/advanced/`에서 파일 찾기. 주 결과 폴더가 먼저다(ADR-015)."""
    for d in T.CAR_TABLE_DIRS:
        for root in T._data_roots():
            p = Path(root) / d / ADVANCED / name
            if p.exists():
                return p
    return None


def _analysis_file(name: str) -> Path | None:
    """`analysis_market_adj/`(주 결과) 우선으로 산출물 찾기."""
    for d in T.CAR_TABLE_DIRS:
        for root in T._data_roots():
            p = Path(root) / d / name
            if p.exists():
                return p
    return None


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def load_confirmatory() -> list[dict]:
    """하위유형 확인검정 결과. 없으면 빈 목록 — 호출부는 방향을 말하지 않으면 된다."""
    p = _advanced_file(CONFIRMATORY)
    if p is None:
        return []
    import csv
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        out.append({"subtype": (r.get("하위유형") or "").strip(),
                    "expected": (r.get("예상") or "").strip(),
                    "source": (r.get("출처") or "").strip(),
                    "n": int(_num(r.get("n")) or 0),
                    "n_firms": int(_num(r.get("기업수")) or 0),
                    "mean": _num(r.get("평균")),
                    "p_holm": _num(r.get("p_Holm")),
                    "verdict": (r.get("판정") or "").strip(),
                    "caveat": (r.get("비고") or "").strip(),
                    "file": str(p)})
    return out


def cut_value() -> float | None:
    """공급계약 규모를 가른 기준값(매출액 대비 %, 학습기간 중앙값)."""
    p = _advanced_file(SUBTYPE_JSON)
    if p is None:
        return None
    try:
        return _num(json.loads(p.read_text(encoding="utf-8")).get("공급계약_중앙값기준"))
    except Exception:                                    # noqa: BLE001
        return None


def cut_text(subtype: str) -> str:
    """하위유형 라벨 -> 사람 말. 모르는 라벨은 라벨을 그대로 쓴다."""
    t = CUT_TEXT.get(subtype)
    if not t:
        return subtype
    if "{cut}" in t:
        c = cut_value()
        return t.format(cut=f"{c:.2f}") if c is not None else subtype
    return t


def whitelist() -> dict:
    """**방향을 말해도 되는 하위유형만.** 사전 방향 + Holm 보정 후 5% 유의(ADR-023·025).

    `판정` 문자열을 그대로 믿는다 — 판정은 분석 쪽에서 사전 고정한 기준으로 내린 것이고
    (예상 방향 + Wild CB-t Holm 보정), 여기서 p값을 다시 해석하면 기준이 두 곳으로 갈린다.
    """
    out = {}
    for r in load_confirmatory():
        if r["verdict"] == PASS and r["subtype"]:
            out[r["subtype"]] = r
    return out


def whitelist_for(category: str) -> list[dict]:
    """한 유형에 속한 통과 하위유형. `공급계약` -> `공급계약-규모상`."""
    cat = str(category or "").strip()
    if not cat:
        return []
    return [r for s, r in whitelist().items()
            if s == cat or s.startswith(cat + "-")]


def _by_category_rows() -> tuple[list[dict], str]:
    """`by_category.csv` 전체. **전부 읽는 이유는 다중검정 보정을 하기 때문이다.**

    유형 하나만 읽으면 "이 유형은 p=0.03이라 유의하다"로 끝나는데, 유형 16개를 전부
    본 뒤 가장 작은 p를 집어 말하는 것이 된다. 보정은 본 검정의 개수를 알아야 한다.
    """
    p = _analysis_file(BY_CATEGORY)
    if p is None:
        return [], ""
    import csv
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        out.append({"category": (r.get("category") or "").strip(),
                    "n": int(_num(r.get("n")) or 0),
                    "mean": _num(r.get("mean")), "median": _num(r.get("median")),
                    "pos_ratio": _num(r.get("pos_ratio")),
                    "t_cl": _num(r.get("t_cl")), "p_cl": _num(r.get("p_cl")),
                    "p_plain": _num(r.get("p")),
                    # **`G`는 기업 수가 아니라 공시일 군집 수다** (ADR-016). 유니버스가
                    # 50개 기업인데 공급계약 G=364인 것으로 확인했다. "기업 364곳"으로
                    # 쓰면 틀린 말이 된다.
                    "n_clusters": int(_num(r.get("G")) or 0)})
    return out, str(p)


def holm(pvals: list) -> list:
    """Holm-Bonferroni 보정. `None`은 그대로 둔다.

    왜 여기서 보정하나: `by_category.csv`의 p는 유형 16개를 각각 검정한 **생(raw) p**다.
    그중 가장 작은 것을 집어 "유의하다"고 말하면 다중검정에 걸린다(ADR-020에서
    BH 보정 후 유의 칸이 32칸 중 0칸이었던 것과 같은 문제). 보정은 받는 쪽이 아니라
    **보여 주는 쪽에서 한 번** 한다 — 호출부마다 하면 기준이 갈린다.
    """
    idx = [i for i, p in enumerate(pvals) if p is not None]
    m = len(idx)
    out = list(pvals)
    if m == 0:
        return out
    order = sorted(idx, key=lambda i: pvals[i])
    running = 0.0
    for rank, i in enumerate(order):
        adj = min(1.0, (m - rank) * pvals[i])
        running = max(running, adj)                  # 단조 증가로 만든다
        out[i] = running
    return out


def category_level(category: str) -> dict | None:
    """유형 수준 통계 한 줄. `by_category.csv`의 **군집보정 t/p**로 본다(ADR-016).

    독립가정 p(`p`)가 아니라 `p_cl`(공시일 군집 보정)을 쓴다 — 같은 날 여러 기업
    공시가 몰려 있어서 독립가정 t는 유의성을 과대평가한다.

    `significant`는 **Holm 보정 후** 판정이다. 실측(2026-11-21)에서 16개 유형 중
    보정 후 5% 유의는 **0개**다 — 생 p로는 증자감자(0.035)·타법인주식(0.029)이
    걸리지만, 유형 16개를 전부 본 뒤 고른 것이라 보정하면 남지 않는다. 그래서
    **유형 수준에서는 방향을 말하지 않고**, 방향은 `whitelist()`(사전 등록 하위유형)만 쓴다.
    """
    rows, src = _by_category_rows()
    if not rows:
        return None
    adj = holm([r["p_cl"] for r in rows])
    for r, a in zip(rows, adj):
        if r["category"] == str(category).strip():
            mean = r["mean"]
            sig = bool(a is not None and a < ALPHA)
            return {**r, "p_holm": a, "n_tested": len(rows), "significant": sig,
                    "direction": (None if not sig or mean is None
                                  else (UP if mean > 0 else DOWN)),
                    "file": src}
    return None


def _subtype_line(r: dict) -> str:
    """통과 하위유형 한 줄. 규모 기준은 **공시에서 직접 확인하는 법**을 덧붙인다."""
    way = "올라갔습니다" if (r["mean"] or 0) > 0 else "내려갔습니다"
    line = (f"단, {cut_text(r['subtype'])} {r['n']}건(기업 {r['n_firms']}곳)만 따로 보면 "
            f"평균 {r['mean']:+.2%}로 {way} — 여러 번 검정한 것을 보정한 뒤에도 "
            f"유의했습니다(p={r['p_holm']:.3f}).")
    if r["subtype"].startswith("공급계약-규모"):
        line += " 이 조건에 해당하는지는 공시의 '최근 매출액 대비' 칸으로 확인하세요."
    return line


def lines_for(category: str, *, shown_n: int | None = None) -> list[str]:
    """사용자에게 보여 줄 방향 줄. **비유의면 그 사실을 먼저 적는다.**

    세 줄까지 나온다.
      1. 유형 전체 판정 — 유의하지 않으면 `SAY_NO_DIRECTION`
      2. 통과 하위유형이 있으면 한 줄씩 (어떤 조건인지 사람 말로)
      3. 산출물이 없으면 판단 유보

    왜 유형 전체를 먼저 말하나: 사용자가 묻는 것은 보통 유형이다(`공급계약 공시`).
    하위유형이 유의하다는 말만 하면 "공급계약은 오른다"로 읽힌다.

    `shown_n`은 **답변이 보여 주고 있는 분포의 건수**다. 검정은 분석 쪽이 돌려 놓은
    표본(`by_category.csv`, 공급계약 588건)에서 나오고 답변의 분포는 에이전트가 자회사
    공시·계약 해지를 뺀 표본(426건)이라 건수가 다르다. 다르면 **다르다고 적는다** —
    한 답변에 588과 426이 같이 나오면서 설명이 없으면 둘 중 하나가 틀린 것처럼 보인다.
    """
    cat = str(category or "").strip()
    if not cat:
        return []
    lv = category_level(cat)
    lines = []
    if lv is None:
        lines.append(SAY_RESERVED)
    elif lv["significant"] and lv["direction"]:
        side = "위" if lv["direction"] == UP else "아래"
        lines.append(f"{cat} 공시 전체의 평균은 {lv['mean']:+.2%}로 {side}쪽으로 치우쳤고, "
                     f"유형 {lv['n_tested']}개를 함께 검정한 것을 보정한 뒤에도 "
                     f"0과 구분됐습니다(보정 p={lv['p_holm']:.3f}).")
    else:
        # **보정 후 p로 말한다.** 보정 전 p가 0.05보다 작은 유형(증자감자 0.035,
        # 타법인주식 0.029)이 있어서, 보정 전 숫자만 보여 주면 "0과 구분되지 않는다"는
        # 문장과 그 옆의 p=0.035가 서로 어긋나 보인다.
        pa = f"{lv['p_holm']:.3f}" if lv["p_holm"] is not None else "-"
        pc = f"{lv['p_cl']:.3f}" if lv["p_cl"] is not None else "-"
        lines.append(f"{cat} 공시 전체로 보면 {SAY_NO_DIRECTION} "
                     f"{lv['n']}건으로 검정했을 때 평균 {lv['mean']:+.2%}인데, "
                     f"같은 날 공시가 몰린 영향(공시일 {lv['n_clusters']}개 묶음)과 "
                     f"유형 {lv['n_tested']}개를 함께 검정한 것을 보정하면 0과 "
                     f"구분되지 않습니다(보정 p={pa}, 보정 전 {pc}).")
    lines += [_subtype_line(r) for r in whitelist_for(cat)]
    if lv is not None and shown_n is not None and shown_n != lv["n"]:
        lines.append(f"위 분포는 {shown_n}건이고 이 검정은 {lv['n']}건입니다 — 분포 쪽은 "
                     f"질문 범위(기업·하위유형)로 좁히고 자회사 공시와 계약 해지를 뺀 "
                     f"표본이고, 이 검정은 분석 단계에서 유형 전체로 돌려 둔 결과입니다. "
                     f"건수가 달라도 같은 산출물에서 나온 숫자입니다.")
    return lines


def format_direction(category: str, *, shown_n: int | None = None) -> str:
    """답변 블록 한 덩어리. 줄이 없으면 빈 문자열(블록을 빼라는 뜻)."""
    lines = lines_for(category, shown_n=shown_n)
    if not lines:
        return ""
    return "[보통 오르나 내리나]\n" + "\n".join("  " + s for s in lines)


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                    # noqa: BLE001
        pass
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        for cat in args:
            print(format_direction(cat) or f"[{cat}] 산출물을 찾지 못했습니다.")
            print()
        return 0
    wl = whitelist()
    print(f"방향을 말해도 되는 하위유형 {len(wl)}개 "
          f"(사전 방향 + Holm 보정 후 5% 유의, ADR-023·025)")
    for s, r in wl.items():
        print(f"  {s:18s} 예상 {r['expected']}  n={r['n']:4d}  기업 {r['n_firms']:3d}  "
              f"평균 {r['mean']:+.2%}  p_Holm={r['p_holm']:.4f}   <- {cut_text(s)}")
    rest = [r for r in load_confirmatory() if r["verdict"] != PASS]
    if rest:
        print(f"\n검정했지만 통과하지 못한 하위유형 {len(rest)}개 — 방향을 말하지 않는다")
        for r in rest:
            print(f"  {r['subtype']:18s} 예상 {r['expected']}  n={r['n']:4d}  "
                  f"p_Holm={r['p_holm']:.4f}  판정 {r['verdict']}")
    rows, _ = _by_category_rows()
    print(f"\n유형 수준 판정 — 유형 {len(rows)}개를 함께 검정했으므로 Holm 보정 후로 본다")
    n_sig = 0
    for r in rows:
        lv = category_level(r["category"])
        if lv is None:
            continue
        n_sig += bool(lv["significant"])
        mark = "방향 가능" if lv["significant"] else "방향 불가"
        print(f"  {lv['category']:8s} n={lv['n']:4d}  평균 {lv['mean']:+.2%}  "
              f"오른 비율 {lv['pos_ratio']:.1%}  p_cl={lv['p_cl']:.3f}  "
              f"보정 p={lv['p_holm']:.3f}  {mark}")
    print(f"\n  보정 후 유의한 유형 {n_sig}개 — 유형 수준에서는 방향을 말하지 않고, "
          f"방향은 위 화이트리스트(사전 등록 하위유형)만 쓴다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
