#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""골든셋 50문항을 200개 데이터(`data_parsed/`)와 대조해 **문항마다 왜 못 맞히는지** 원인을 가른다.

이 스크립트가 답하는 질문: 기존 골든셋으로 agent200을 평가할 수 있는가? 못 맞히는 문항은
"에이전트가 못 찾는 것"인가, "데이터에 없는 것"인가, "정답이 50개 분석에 묶인 것"인가?

    python eval/check_golden_vs_200.py            # → eval/results/agent200_골든셋_원인.csv

판정 (사전에 정한 규칙 — 결과를 보고 바꾸지 않는다)
  1) 골든셋 근거(evidence)의 기업·공시일로 data_parsed 공시를 찾는다. `must_cite`는 KIND 문서번호라
     DART 접수번호와 다르다 — 기업(corp_code)·공시일로만 잇는다
  2) 정답 키(`answer_key`)가 그 공시들의 항목값(observations)·정정 전후값(changes)에 있는지 본다.
     숫자는 '3.6조'·'7,000억'·'1,300,840,000,000'을 모두 원 단위로 바꿔 0.5% 안이면 같다고 본다
  3) 원인 분류
     거절규칙     type == 거절
     정답개정필요  type == 이벤트반응 (정답이 50개 분석 산출물 기준으로 쓰였다 — 사람이 다시 확정)
     에이전트기능  정답 키의 절반 이상이 data_parsed 값에 있다 → 데이터는 있고 찾는 기능이 없다
     본문필요     공시가 out_of_scope·evidence_only뿐이거나 키 대부분이 값에 없다 → 본문(텍스트)이 필요
     공시없음     data_parsed에서 해당 기업·날짜 공시를 못 찾았다
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "agent"))
sys.path.insert(0, str(ROOT / "src" / "analysis"))

import pandas as pd  # noqa: E402

import agent200 as A  # noqa: E402
import datasets_200 as D2  # noqa: E402

OUT = ROOT / "eval" / "results" / "agent200_골든셋_원인.csv"
UNIT = {"조": 1e12, "억": 1e8, "만": 1e4}


def to_num(s: str) -> float | None:
    s = str(s).replace(",", "").strip()
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*(조|억|만)?\s*(원|주|%|원/주|KRW|KRW/share|shares|pct)?", s)
    if not m:
        return None
    v = float(m.group(1))
    return v * UNIT.get(m.group(2) or "", 1)


def norm(s) -> str:
    return re.sub(r"[,\s원주]", "", str(s))


def key_hit(key: str, texts: list[str], nums: list[float]) -> bool:
    """숫자 키는 값으로(단위 차이 흡수, 0.5% 이내), 아니면 글자로. 둘 중 하나라도 맞으면 적중."""
    k = to_num(key)
    if k is not None and any(n is not None and abs(n - k) <= max(abs(k) * 0.005, 1e-9) for n in nums):
        return True
    nk = norm(key).rstrip("%")
    return bool(nk) and any(nk in norm(t) for t in texts)


def main() -> int:
    f = D2.load_parsed_filings(end=None)
    names = A.name_table()
    o = pd.read_csv(D2._parsed_path("observations.csv"), dtype=str,
                    usecols=["rcept_no", "field_id", "value", "raw_value", "value_status"])
    ch = pd.read_csv(D2._parsed_path("changes.csv"), dtype=str,
                     usecols=["rcept_no", "before_value", "after_value"])
    golden = [json.loads(x) for x in (ROOT / "eval" / "golden_set.jsonl").read_text(encoding="utf-8").splitlines()
              if x.strip()]
    pred = {}
    det = ROOT / "eval" / "results" / "agent200_detail.jsonl"
    if det.exists():
        pred = {json.loads(x)["id"]: json.loads(x)["route"] for x in det.read_text(encoding="utf-8").splitlines()}

    rows = []
    for g in golden:
        rc = []
        for e in g.get("evidence", []):
            comp = (e.get("company") or "").split("/")[0]
            cc = names.get(comp) or names.get(A.AL.ALIASES.get(comp, comp))
            if cc:
                rc += f.loc[(f["corp_code"] == cc) & (f["published_date"] == e.get("published_date")), "rcept_no"].tolist()
        rc = sorted(set(rc))
        sub = f[f["rcept_no"].isin(rc)]
        obs, chg = o[o["rcept_no"].isin(rc)], ch[ch["rcept_no"].isin(rc)]
        texts = [*obs["value"], *obs["raw_value"], *chg["before_value"], *chg["after_value"]]
        texts = [t for t in texts if isinstance(t, str)]
        nums = [n for n in (to_num(t) for t in texts) if n is not None]
        keys = [str(k) for k in g.get("answer_key", [])]
        hits = [k for k in keys if key_hit(k, texts, nums)]
        parsed = set(sub["parse_status"]) - {"out_of_scope", "evidence_only"}
        if g["type"] == "거절":
            cause = "거절규칙"
        elif g["type"] == "이벤트반응":
            cause = "정답개정필요"
        elif not rc:
            cause = "공시없음"
        elif keys and len(hits) * 2 >= len(keys) and parsed:
            cause = "에이전트기능"
        else:
            cause = "본문필요"
        rows.append({"id": g["id"], "type": g["type"], "verified": g.get("verified", False),
                     "원인": cause, "agent200_route": pred.get(g["id"], ""),
                     "dart_rcept_nos": " ".join(rc), "parse_status": " ".join(sorted(set(sub["parse_status"]))),
                     "정답키": " | ".join(keys), "data_parsed에서_찾은_키": " | ".join(hits),
                     "키_적중": f"{len(hits)}/{len(keys)}", "질문": g["question"]})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    df = pd.DataFrame(rows)
    print(df.groupby(["원인"]).size().to_string())
    print(pd.crosstab(df["type"], df["원인"]).to_string())
    # CSV는 .gitignore(*.csv)에 걸린다 — 리포에 남길 표는 마크다운으로도 쓴다
    md = OUT.with_suffix(".md")
    cols = ["id", "type", "원인", "agent200_route", "키_적중", "data_parsed에서_찾은_키", "dart_rcept_nos", "parse_status"]
    lines = ["# 골든셋 × 200개 데이터 — 문항별 원인",
             "",
             "이 문서가 답하는 질문: 골든셋 각 문항을 agent200이 왜 못 맞히는가? "
             "(생성: `python eval/check_golden_vs_200.py`, 판정 규칙은 스크립트 머리말)",
             "",
             "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        lines.append("| " + " | ".join(str(r[c]).replace("|", "/") for c in cols) + " |")
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"→ {OUT.relative_to(ROOT)} · {md.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
