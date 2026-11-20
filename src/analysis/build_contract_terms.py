#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""공급계약 공시에서 **계약 조건**을 뽑아 `meta/contract_terms.csv`로 남긴다.

이 스크립트가 답하는 질문: **공급계약의 "규모"를 사건마다 숫자로 붙일 수 있는가?**
그래야 "큰 계약일수록 반응이 큰가"를 볼 수 있다(그림 ⑦).

규칙
  - **원본을 바꾸지 않는다**(철칙 5). 새 파일 `meta/contract_terms.csv`로 쓰고,
    조인 키는 `rcept_no` 하나다.
  - **새 추출기를 만들지 않는다.** 에이전트가 쓰는 항목 사전(`src/agent/items.py`)과
    수치 추출기(`src/agent/values.py`)를 그대로 쓴다 — 두 벌이 되면 리포트 ②의
    숫자와 그림 ⑦의 숫자가 갈라진다.
  - **못 뽑은 공시는 빈칸으로 둔다.** 추출 성공률을 같이 출력하고 파일에도 적는다.

뽑는 항목 (`items.py`의 공급계약 수치 항목)
  계약금액(원) · 최근매출액(원) · 매출액대비비율(%) · 공급물량(GWh)

쓰는 법
    python src/analysis/build_contract_terms.py                 # 전체 공급계약
    python src/analysis/build_contract_terms.py --limit 50      # 맛보기

필요한 것: `parsed/chunks.jsonl`(+ `chunks.offsets.json`) · `<analysis>/car_table.csv`.
오프셋 색인이 낡았으면 `python src/agent/retrieve.py --build-offsets`를 먼저 돌린다.
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "agent"))

import keys                                   # noqa: E402
from paths import data_dir                    # noqa: E402

import items as IT                            # noqa: E402
import values as V                            # noqa: E402
from report import _usable_value              # noqa: E402  (쓸 수 없는 후보 거르는 규칙)
from retrieve import Index                    # noqa: E402
try:                                          # ADR-019 PR 이후에 생긴다
    from retrieve import offsets_status        # noqa: E402
except ImportError:                           # 없으면 상태를 모른다고 적고 넘어간다
    def offsets_status(_p, _o=None):
        return {"state": "unknown", "reason": "이 버전의 retrieve.py에는 판정 기능이 없습니다"}

CATEGORY = "공급계약"
WANT = ("계약금액", "최근매출액", "매출액대비비율", "공급물량")


def find_root(arg: str | None) -> Path:
    root = Path(arg) if arg else Path(data_dir())
    if not (root / "meta").exists():
        for cand in (root / "DArtB_공시데이터", Path("data/DArtB_공시데이터")):
            if (cand / "meta").exists():
                return cand
        raise SystemExit(f"{root}/meta 가 없습니다.")
    return root


def extract_all(chunks_path: Path, rcepts: list[str]) -> dict[str, dict]:
    """공시 **여러 건을 한 번에** 읽어 항목별 값을 뽑는다.

    한 건씩 `Index.load`를 부르면 색인을 건마다 새로 세운다. 접수번호를 한꺼번에
    넘기면 오프셋 색인이 필요한 줄만 읽고 한 번에 끝난다.
    """
    want_items = [it for it in IT.ITEMS
                  if CATEGORY in (it.categories or ()) and it.kind == "수치"]
    idx = Index.load(path=chunks_path, only_rcept=rcepts)
    by_doc: dict[str, list[dict]] = defaultdict(list)
    for c in idx.chunks:
        by_doc[str(c.get("rcept_no"))].append(c)
    out: dict[str, dict] = {}
    for rno, hits in by_doc.items():
        got = [g for g in V.extract(hits, want_items) if _usable_value(g)]
        row: dict = {}
        for g in got:
            name = g["항목"]
            if name in row:                       # 첫 값만 쓴다 (표 위에서 아래로)
                continue
            row[name] = g["값"]
            row[f"{name}_원문표기"] = g.get("원문표기", "")
        out[rno] = row
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="공급계약 계약 조건 추출")
    ap.add_argument("--data")
    ap.add_argument("--analysis", default="analysis_market_adj")
    ap.add_argument("--limit", type=int, help="앞에서 N건만 (맛보기)")
    ap.add_argument("--out", help="출력 경로 (기본: <data>/meta/contract_terms.csv)")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                        # noqa: BLE001
        pass

    root = find_root(a.data)
    car_p = root / a.analysis / "car_table.csv"
    if not car_p.exists():
        raise SystemExit(f"{car_p} 가 없습니다. run_event_study.py 를 먼저 돌리세요.")
    chunks_p = root / "parsed" / "chunks.jsonl"
    if not chunks_p.exists():
        raise SystemExit(f"{chunks_p} 가 없습니다. fetch_data.py --set core 로 받으세요.")

    st = offsets_status(chunks_p)
    print(f"오프셋 색인: {st['state']} — {st['reason']}")
    if st["state"] in ("stale", "missing"):
        print("  ⚠ 전체 훑기로 돌아갑니다(느립니다). 먼저 돌리세요: "
              "python src/agent/retrieve.py --build-offsets")

    cars = keys.read_table(car_p, keep_stock_code=True)
    sup = cars[cars["category"].astype(str) == CATEGORY].copy()
    if a.limit:
        sup = sup.head(a.limit)
    rcepts = [str(x) for x in sup["rcept_no"]]
    print(f"{CATEGORY} 사건 {len(sup):,}건 — 원문에서 조건을 뽑습니다")

    got = extract_all(chunks_p, rcepts)
    rows = []
    for r in sup.itertuples():
        g = got.get(str(r.rcept_no), {})
        rows.append({"rcept_no": str(r.rcept_no), "corp_code": str(r.corp_code),
                     "corp_name": r.corp_name, "event_date": r.event_date,
                     **{k: g.get(k) for k in WANT},
                     **{f"{k}_원문표기": g.get(f"{k}_원문표기", "") for k in WANT}})
    out = pd.DataFrame(rows)

    # 매출액 대비 비율: 원문에 적혀 있으면 그것을 쓰고, 없고 두 금액이 다 있으면 **계산해서**
    # 넣되 출처를 `ratio_source`에 남긴다 — 어디까지가 원문인지 섞이면 안 된다.
    ratio = pd.to_numeric(out["매출액대비비율"], errors="coerce")
    amt = pd.to_numeric(out["계약금액"], errors="coerce")
    rev = pd.to_numeric(out["최근매출액"], errors="coerce")
    calc = (amt / rev * 100).where(rev > 0)
    out["ratio_pct"] = ratio.where(ratio.notna(), calc)
    out["ratio_source"] = pd.Series(["원문" if x else "" for x in ratio.notna()], index=out.index)
    out.loc[ratio.isna() & calc.notna(), "ratio_source"] = "계약금액÷최근매출액"

    # **말이 안 되는 값은 빼고, 뺐다는 사실을 적는다.** 추출이 틀린 경우가 있다 —
    # 한화에어로 20230914800372의 계약금액이 `2.5`로 잡혀 비율이 3.8e-11%가 됐다.
    # 반대로 **큰 값은 함부로 빼지 않는다**: 포스코퓨처엠 20230426800101의 916.4%는
    # 공시 원문에 그대로 적힌 값이다(30조원 장기 공급계약 / 최근 매출 3.3조원).
    LO, HI = 0.01, 2000.0
    bad = out["ratio_pct"].notna() & ~out["ratio_pct"].between(LO, HI)
    out["ratio_note"] = ""
    out.loc[bad, "ratio_note"] = f"범위 밖({LO}~{HI}%) — 추출 오류로 보고 쓰지 않음"
    out.loc[bad, "ratio_pct"] = pd.NA
    if int(bad.sum()):
        print(f"\n비율이 말이 안 되는 {int(bad.sum())}건을 뺐습니다 (ratio_note에 적음):")
        print(out.loc[bad, ["rcept_no", "corp_name", "계약금액", "최근매출액"]].to_string(index=False))

    dest = Path(a.out) if a.out else root / "meta" / "contract_terms.csv"
    out.to_csv(dest, index=False, encoding="utf-8-sig")

    n = len(out)
    print("\n추출 성공률 (공급계약 사건 기준)")
    for c in WANT:
        ok = pd.to_numeric(out[c], errors="coerce").notna().sum()
        print(f"  {c:10s} {ok:5,}/{n:,}  {ok / n * 100:5.1f}%")
    ok_ratio = out["ratio_pct"].notna().sum()
    print(f"  {'매출액 대비(원문+계산)':10s} {ok_ratio:5,}/{n:,}  {ok_ratio / n * 100:5.1f}%")
    print(out["ratio_source"].value_counts().to_string())
    print(f"\n저장: {dest}  ({n:,}행)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
