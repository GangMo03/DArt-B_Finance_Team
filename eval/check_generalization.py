#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""골든셋에 없는 실제 공시로 에이전트의 추출 규칙이 일반화되는지 점검한다 (공식 채점 아님).

이 스크립트가 답하는 질문
  - 골든셋 밖의 다른 기업·다른 공시에서도 같은 규칙이 **원문과 같은 값**을 내는가?

방법
  1. `docs_index.csv`에서 공시 유형별로 무작위(시드 고정) 공시를 뽑는다. 골든셋 문항의 공시는 뺀다.
  2. 공시 원문 표에서 **에이전트 코드와 무관하게** 값을 읽는다(행 제목 정규식 + 첫 값 칸).
  3. "<기업>의 <날짜> <유형> <항목>은?" 질문을 만들어 에이전트에 넣고, 읽은 값이 원문 값과 같은지 본다.
  원문 값을 읽을 수 없는 공시(표 꼴이 다름)는 대조 대상에서 뺀다 - 정답을 짐작하지 않는다.

    python eval/check_generalization.py --n 12 --seed 7 --out eval/results/20261121/generalization
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import random
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:                                    # pragma: no cover
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "agent"))
DATA = ROOT / "data" / "DArtB_공시데이터" / "parsed"

# (공시 유형, 질문 조각, 항목 이름, 원문 행 제목 정규식, 값 종류)
SPECS = [
    ("공급계약", "공급계약 계약금액은?", "계약금액", r"^계약금액\(원\)$", "num"),
    ("공급계약", "공급계약 계약 종료일은?", "계약종료일", r"^종료일$", "date"),
    ("증자감자", "유상증자 신주 수는?", "신주수", r"^1\. 신주의 종류와 수$", "num", "유상증자결정"),
    ("자기주식", "자기주식 취득 결정의 취득예정금액은?", "자기주식취득금액", r"^2\. 취득예정금액\(원\)$", "num"),
]


def num(s: str):
    s = s.replace(",", "").strip()
    return int(s) if re.fullmatch(r"\d+", s) else None


_OFFS: dict = {}


def chunks_of(rcept: str) -> list[dict]:
    """접수번호의 청크를 오프셋 색인으로 읽는다 (전체 파일을 훑지 않는다)."""
    if not _OFFS:
        _OFFS.update(json.loads((DATA / "chunks.offsets.json").read_text(encoding="utf-8")))
    out = []
    with open(DATA / "chunks.jsonl", "rb") as f:
        for pos, n in _OFFS.get(rcept, []):
            f.seek(pos)
            out.append(json.loads(f.read(n).decode("utf-8")))
    return out


def raw_values(rcept: str, label_re: str, kind: str) -> set:
    """원문 표에서 행 제목이 `label_re`인 줄의 값 칸을 모은다 (에이전트 코드를 쓰지 않는다)."""
    out = set()
    for c in chunks_of(rcept):
        for ln in c["text"].splitlines():
            if not ln.startswith("|"):
                continue
            cells = [x.strip() for x in ln.strip().strip("|").split("|")]
            if not [x for x in cells[:3] if re.search(label_re, x)]:
                continue
            for x in cells:
                if re.search(label_re, x):
                    continue
                if kind == "num" and num(x) is not None:
                    out.add(num(x))
                if kind == "date":
                    m = re.fullmatch(r"(\d{4})[-.년]\s*(\d{1,2})[-.월]\s*(\d{1,2})일?", x)
                    if m:
                        out.add(f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}")
    return out


def main(argv=None) -> int:
    import answer as A
    from retrieve import read_docs_index

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=12, help="유형별 표본 수")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    meta = read_docs_index(DATA / "docs_index.csv")
    gold = [json.loads(x) for x in (ROOT / "eval" / "golden_set.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    skip_dates = {(e.get("company"), e.get("published_date", "").replace("-", "")) for g in gold for e in g.get("evidence", [])}
    chunks = DATA / "chunks.jsonl"
    rnd = random.Random(a.seed)
    rows = []
    for spec in SPECS:
        cat, qtail, item, label_re, kind = spec[:5]
        name_re = spec[5] if len(spec) > 5 else ""
        pool = [r for r, m in meta.items() if m["category"] == cat and not m["report_nm"].startswith("[") and name_re in m["report_nm"]
                and (m["corp_name"], m["rcept_dt"]) not in skip_dates]
        rnd.shuffle(pool)
        tried = 0
        for rno in pool:
            if tried >= a.n:
                break
            m = meta[rno]
            # 같은 기업·날짜의 공시가 여럿이면 원문 값 집합에 합친다
            sibling = [r for r, mm in meta.items() if mm["corp_name"] == m["corp_name"] and mm["rcept_dt"] == m["rcept_dt"]
                       and mm["category"] == cat]
            raw = set().union(*(raw_values(r, label_re, kind) for r in sibling))
            if not raw:
                continue                                  # 원문에서 읽을 수 없는 꼴 - 대조 제외
            tried += 1
            d = m["rcept_dt"]
            q = f"{m['corp_name']}의 {d[:4]}-{d[4:6]}-{d[6:]} {qtail}"
            idx = A.scoped_index(q, chunks, meta, verbose=False)
            r = A.answer(q, index=idx)
            got = {v["값"] for v in r.values if v["항목"] == item} | {f["값"] for f in r.fields if f["항목"] == item and f.get("상태") == "기재"}
            if kind == "date":
                got = {re.sub(r"(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일", lambda x: f"{x[1]}-{int(x[2]):02d}-{int(x[3]):02d}", str(v)) for v in got}
            verdict = ("답함·일치" if got and got <= raw else "답함·불일치" if got else "확인불가·되묻기")
            rows.append({"유형": cat, "항목": item, "기업": m["corp_name"], "날짜": d, "공시": sibling,
                         "route": r.kind, "stage": r.stage, "에이전트값": sorted(map(str, got)),
                         "원문값": sorted(map(str, raw))[:6], "판정": verdict})
    from collections import Counter
    c = Counter((r["유형"], r["항목"], r["판정"]) for r in rows)
    summary = {f"{k[0]}/{k[1]}/{k[2]}": v for k, v in sorted(c.items())}
    tot = Counter(r["판정"] for r in rows)
    out = Path(a.out)
    out.with_suffix(".json").write_text(json.dumps({"summary": dict(tot), "by_item": summary, "rows": rows},
                                                  ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    L = ["# 골든셋 밖 실제 공시 일반화 점검 (보조 — 공식 채점 아님)", "",
         "원문 값은 에이전트 코드와 무관한 표 읽기로 얻었다. 원문에서 읽을 수 없는 공시는 뺐다.", "",
         f"전체: {dict(tot)}", "", "| 유형/항목/판정 | 건수 |", "|---|---:|"] + [f"| {k} | {v} |" for k, v in summary.items()] + [
         "", "| 기업 | 날짜 | 항목 | 판정 | 에이전트 값 | 원문 값 |", "|---|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['기업']} | {r['날짜']} | {r['항목']} | {r['판정']} | {', '.join(r['에이전트값'])[:60]} | {', '.join(r['원문값'])[:60]} |")
    out.with_suffix(".md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(json.dumps(dict(tot), ensure_ascii=False))
    for k, v in summary.items():
        print(k, v)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
