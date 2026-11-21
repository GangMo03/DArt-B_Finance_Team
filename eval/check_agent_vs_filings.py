#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""보조 점검: 에이전트 답변을 **실제 공시 원문**과 대조한다 (공식 채점이 아니다).

이 스크립트가 답하는 질문
  1. 골든셋이 가리키는 사건(기업·날짜)의 공시가 우리 데이터(chunks.jsonl)에 있는가?
  2. 골든셋 정답 열쇠(answer_key)의 값이 그 공시 원문에 실제로 적혀 있는가?  (정답·원문 대조)
  3. 에이전트가 낸 답변이 (a) 같은 사건의 공시를 근거로 썼는가, (b) 그 열쇠 값을 담았는가?

왜 `score.py`와 따로 두나
  `score.py`는 **완전 진술 허용 목록**과 KIND 문서번호 일치만 자동 정답으로 인정한다. 자유
  서술형 답변은 구조상 거기에 맞출 수 없고, 에이전트가 쓰는 DART 접수번호는 KIND 문서번호와
  대응이 검증되지 않았다. 그래서 공식 점수는 0에 머문다. 이 스크립트는 그 점수를 바꾸지
  않고, **에이전트가 실제로 맞는 값을 맞는 공시에서 읽었는가**를 따로 본다.
  채점 기준을 느슨하게 만든 것이 아니라 다른 질문에 답하는 보조 지표다 — 보고할 때 섞지 않는다.

정답(answer_key)은 **대조에만** 쓴다. 에이전트 입력으로 들어가지 않는다.

    python eval/check_agent_vs_filings.py --detail eval/results/20261121/predictions_after_detail.jsonl \
        --pred eval/results/20261121/predictions_after.jsonl --out eval/results/20261121/filing_check_after
"""
from __future__ import annotations

import argparse
import csv
import io
import json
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
ISO = re.compile(r"(?<!\d)((?:19|20)\d{2})-(\d{2})-(\d{2})(?!\d)")
KOR = re.compile(r"((?:19|20)\d{2})\s*[년.]\s*(\d{1,2})\s*[월.]\s*(\d{1,2})\s*일?")


def norm(text: str) -> str:
    """날짜를 ISO로 통일하고 공백·쉼표를 뗀다."""
    t = KOR.sub(lambda m: f"{m[1]}-{int(m[2]):02}-{int(m[3]):02}", str(text))
    return re.sub(r"[\s,]", "", t).lower()


def load_meta() -> list[dict]:
    with open(DATA / "docs_index.csv", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_chunks(rcepts: set[str]) -> dict[str, str]:
    """필요한 접수번호의 본문만 모은다 (chunks.jsonl은 크다 - 한 줄씩 읽는다)."""
    out: dict[str, list[str]] = {}
    with open(DATA / "chunks.jsonl", encoding="utf-8") as f:
        for line in f:
            head = line[:80]
            if not any(r in head for r in rcepts):
                continue
            c = json.loads(line)
            if c.get("rcept_no") in rcepts:
                out.setdefault(c["rcept_no"], []).append(c.get("text", ""))
    return {k: "\n".join(v) for k, v in out.items()}


def main(argv=None) -> int:
    import answer as A

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--golden", default=str(ROOT / "eval" / "golden_set.jsonl"))
    ap.add_argument("--pred", required=True)
    ap.add_argument("--detail", required=True)
    ap.add_argument("--out", required=True, help="출력 접두어 (.md/.json이 붙는다)")
    a = ap.parse_args(argv)

    gold = [json.loads(x) for x in Path(a.golden).read_text(encoding="utf-8").splitlines() if x.strip()]
    pred = {json.loads(x)["id"]: json.loads(x) for x in Path(a.pred).read_text(encoding="utf-8").splitlines() if x.strip()}
    detail = {json.loads(x)["id"]: json.loads(x) for x in Path(a.detail).read_text(encoding="utf-8").splitlines() if x.strip()}
    meta = load_meta()
    names = {m["corp_name"] for m in meta}

    # 1) 문항 -> 기업·날짜 -> 그 날 그 기업의 DART 공시
    plan = {}
    for g in gold:
        if g["type"] in ("거절", "이벤트반응"):
            continue
        corp = A.find_corp(g["question"], names)
        dates = sorted({d.replace("-", "") for d in ISO.findall("-".join([])) } |
                       {"".join(m) for m in ISO.findall(g["question"])})
        # 골든 근거의 공개일도 사건 날짜로 본다 (질문에 날짜가 없는 문항용)
        for e in g.get("evidence", []):
            if e.get("published_date"):
                dates.append(e["published_date"].replace("-", ""))
        dates = sorted(set(dates))
        filings = [m for m in meta if m["corp_name"] == corp and m["rcept_dt"] in dates]
        plan[g["id"]] = {"corp": corp, "dates": dates, "filings": filings}
    need = {m["rcept_no"] for p in plan.values() for m in p["filings"]}
    text = load_chunks(need)

    rows = []
    for g in gold:
        if g["id"] not in plan:
            continue
        p, d, pr = plan[g["id"]], detail.get(g["id"], {}), pred.get(g["id"], {})
        blob = norm("\n".join(text.get(m["rcept_no"], "") for m in p["filings"]))
        keys = [str(k) for k in g.get("answer_key", [])]
        in_filing = [k for k in keys if norm(k) and norm(k) in blob]
        # 에이전트가 **구조화해 읽은 값**(values·fields)만 본다. 화면용 전체 문자열에는 공시 원문
        # 발췌가 붙어 있어서, 거기서 열쇠가 보여도 에이전트가 읽어 낸 것은 아니다.
        agent_text = norm(json.dumps(d.get("values", []), ensure_ascii=False)
                          + json.dumps(d.get("fields", []), ensure_ascii=False))
        in_agent = [k for k in keys if norm(k) and norm(k) in agent_text]
        cited = set(pr.get("citations", []))
        same_event = sorted(cited & {m["rcept_no"] for m in p["filings"]})
        wrong_cited = sorted(cited - {m["rcept_no"] for m in p["filings"]})
        rows.append({
            "id": g["id"], "type": g["type"], "corp": p["corp"], "dates": p["dates"],
            "filings_in_data": [m["rcept_no"] for m in p["filings"]],
            "answer_key": keys, "key_in_filing": in_filing, "key_in_agent": in_agent,
            "route": d.get("route"), "citations": sorted(cited),
            "cited_same_event": same_event, "cited_other": wrong_cited,
        })

    n = len(rows)
    with_filing = [r for r in rows if r["filings_in_data"]]
    checked = [r for r in with_filing if r["answer_key"]]
    summary = {
        "문항(사실·수치·목록·변경)": n,
        "사건 공시가 데이터에 있음": len(with_filing),
        "정답 열쇠가 원문에 전부 있음(원문 대조 가능)": sum(1 for r in checked if len(r["key_in_filing"]) == len(r["answer_key"])),
        "정답 열쇠가 원문에 일부만 있음": sum(1 for r in checked if 0 < len(r["key_in_filing"]) < len(r["answer_key"])),
        "에이전트가 같은 사건 공시를 근거로 인용": sum(1 for r in rows if r["cited_same_event"]),
        "에이전트가 다른 공시를 인용": sum(1 for r in rows if r["cited_other"]),
        "에이전트가 읽은 값이 열쇠를 전부 담음": sum(1 for r in checked if r["answer_key"] and len(r["key_in_agent"]) == len(r["answer_key"])),
        "에이전트가 읽은 값이 열쇠를 일부 담음": sum(1 for r in checked if 0 < len(r["key_in_agent"]) < len(r["answer_key"])),
        "확인불가·되묻기로 답함": sum(1 for r in rows if r["route"] in ("확인불가", "되묻기")),
    }
    out = Path(a.out)
    out.with_suffix(".json").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    L = ["# 에이전트 답변 vs 실제 공시 원문 대조 (보조 점검 — 공식 채점 아님)", "",
         "정답 열쇠는 대조에만 썼다. `score.py` 점수를 대체하지 않는다.", "",
         "| 항목 | 건수 |", "|---|---:|"] + [f"| {k} | {v} |" for k, v in summary.items()] + [
         "", "| ID | 유형 | 기업 | route | 데이터 내 사건 공시 | 열쇠 중 원문에 있음 | 열쇠 중 읽은 값에 있음 | 같은 사건 인용 |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['id']} | {r['type']} | {r['corp']} | {r['route']} | {len(r['filings_in_data'])} | "
                 f"{len(r['key_in_filing'])}/{len(r['answer_key'])} | {len(r['key_in_agent'])}/{len(r['answer_key'])} | "
                 f"{', '.join(r['cited_same_event']) or '-'} |")
    out.with_suffix(".md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
