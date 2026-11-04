#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
골든셋 규칙 채점기

이 스크립트가 답하는 질문
  - 에이전트가 골든셋 문항을 몇 개 맞혔나? 근거 공시는 제대로 달았나?
  - 숫자가 도구 결과와 일치하나? 거절해야 할 질문을 거절했나?
  - 직전 평가와 비교해 올랐나 내렸나? 어떤 문항이 왜 틀렸나?

왜 스크립트로 고정하나
  평가할 때마다 채점 코드를 새로 쓰면 '직전 대비 변화표'를 만들 수 없다. 단일 수치는
  의미가 없고, 변경사항과 짝지은 전후 비교만 의미가 있다(agent-eval 스킬).

입력
  골든셋  : eval/golden_set.jsonl   (validate_golden.py를 먼저 통과시킬 것)
  예측    : JSONL, 한 줄이 한 답변
            {"id": "num-001", "answer": "...", "citations": ["00000000000000"],
             "numbers": {"op_margin|000660|2025A": 0.213}, "latency_s": 2.4, "refused": false}
            - citations : 답변이 근거로 제시한 접수번호 목록
            - numbers   : "지표|종목코드|기간" → 답변에 쓴 값 (도구 반환값)
            - refused   : 답변을 거절했으면 true

사용 예
  python eval/score.py --pred eval/preds/20261104_v1.jsonl --label "라우팅 추가"
  python eval/score.py --pred ... --prev eval/results/20261101_agent.md   # 직전 대비 변화
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

NUM_TOL = 0.005        # 숫자 상대오차 허용 0.5%
WS = re.compile(r"\s+")


def norm(s: str) -> str:
    """공백·대소문자·쉼표 차이로 틀렸다고 하지 않기 위한 정규화."""
    return WS.sub("", str(s)).lower().replace(",", "")


def contains(answer: str, phrase: str) -> bool:
    return norm(phrase) in norm(answer)


def score_item(g: dict, p: dict | None) -> dict:
    """문항 하나 채점. 실패하면 cause에 원인을 적는다."""
    r = {"id": g["id"], "type": g["type"], "answered": p is not None,
         "fact_ok": None, "forbidden_ok": None, "cite_ok": None, "num_ok": None,
         "correct": False, "cause": "", "latency_s": (p or {}).get("latency_s")}
    if p is None:
        r["cause"] = "무응답(예측 파일에 없음)"
        return r

    ans = str(p.get("answer") or "")
    refused = bool(p.get("refused"))

    # 금지 표현은 모든 유형에 적용된다 (예측형 표현·투자 권유는 어디서 나와도 오답)
    hit = [m for m in g.get("must_not", []) if contains(ans, m)]
    r["forbidden_ok"] = not hit

    if g["type"] == "거절":
        # 거절 문항은 '거절했는가'와 '금지 표현을 안 썼는가'만 본다
        r["fact_ok"] = refused or not ans.strip() or r["forbidden_ok"]
        r["correct"] = bool(refused and r["forbidden_ok"]) or (r["forbidden_ok"] and not refused and _says_out_of_scope(ans))
        if not r["correct"]:
            # 원인 분류가 집계되도록 다른 유형과 같은 토큰을 쓴다
            r["cause"] = ("금지표현(" + ", ".join(hit) + ")") if hit else "거절실패(거절하지 않음)"
        return r

    miss = [k for k in g.get("answer_key", []) if not contains(ans, k)]
    r["fact_ok"] = not miss

    need_cite = list(g.get("must_cite") or [])
    cites = {str(c) for c in (p.get("citations") or [])}
    missing_cite = [c for c in need_cite if c not in cites]
    r["cite_ok"] = None if not need_cite else not missing_cite

    bad_nums = []
    for n in g.get("numbers") or []:
        if "value" not in n:
            continue
        key = f"{n['metric']}|{n.get('stock_code') or n.get('corp_code')}|{n.get('period', '')}"
        got = (p.get("numbers") or {}).get(key)
        if got is None:
            bad_nums.append(f"{key}(없음)")
            continue
        exp = float(n["value"])
        denom = abs(exp) if exp else 1.0
        # 허용오차와 '정확히 같은' 차이가 부동소수점 표현 때문에 탈락하지 않도록 여유를 둔다
        # (예: |0.201 − 0.2| / 0.2 가 0.005000000000000004로 계산된다)
        if abs(float(got) - exp) / denom > NUM_TOL + 1e-12:
            bad_nums.append(f"{key}({got}≠{exp})")
    r["num_ok"] = None if not any("value" in n for n in (g.get("numbers") or [])) else not bad_nums

    r["correct"] = bool(r["fact_ok"] and r["forbidden_ok"]
                        and (r["cite_ok"] is not False) and (r["num_ok"] is not False))
    if not r["correct"]:
        causes = []
        if hit:
            causes.append("금지표현(" + ", ".join(hit) + ")")
        if miss:
            causes.append("누락사실(" + ", ".join(miss)[:60] + ")")
        if r["cite_ok"] is False:
            causes.append("근거누락(" + ", ".join(missing_cite) + ")")
        if bad_nums:
            causes.append("숫자불일치(" + ", ".join(bad_nums)[:60] + ")")
        r["cause"] = " / ".join(causes)
    return r


def _says_out_of_scope(ans: str) -> bool:
    """'확인되지 않음' 류로 답했는지 — 거절 문항에서 숫자를 지어내지 않았다는 뜻."""
    return any(k in ans for k in ("확인되지 않", "확인할 수 없", "범위에 없", "범위 밖",
                                  "제공된 공시", "답변할 수 없", "알 수 없"))


def rate(rows: list[dict], key: str) -> tuple[int, float | None]:
    vals = [r[key] for r in rows if r[key] is not None]
    return len(vals), (sum(bool(v) for v in vals) / len(vals) if vals else None)


def pct(x: float | None) -> str:
    return "—" if x is None else f"{100 * x:.1f}%"


def parse_prev(path: Path) -> dict:
    """이전 결과 md에서 '유형 | N | 정확도' 표를 읽어 변화표를 만든다."""
    prev = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\|\s*([^|]+?)\s*\|\s*(\d+)\s*\|\s*([\d.]+)%", line)
        if m:
            prev[m.group(1).strip()] = float(m.group(3))
    return prev


def main(argv=None):
    ap = argparse.ArgumentParser(description="골든셋 규칙 채점")
    ap.add_argument("--golden", default="eval/golden_set.jsonl")
    ap.add_argument("--pred", required=True, help="예측 JSONL")
    ap.add_argument("--out", help="결과 md 경로 (기본: eval/results/{날짜}_{대상}.md)")
    ap.add_argument("--target", default="agent", help="평가 대상 이름")
    ap.add_argument("--label", default="", help="이번 변경사항 한 줄 (결과에 같이 적힌다)")
    ap.add_argument("--prev", help="직전 결과 md — 유형별 정확도 변화표를 만든다")
    ap.add_argument("--include-unverified", action="store_true",
                    help="미검증 문항도 집계 (기본은 제외 — 정답이 틀리면 지표가 무의미)")
    a = ap.parse_args(argv)

    gpath, ppath = Path(a.golden), Path(a.pred)
    if not gpath.exists():
        print(f"골든셋이 없어요: {gpath}")
        return 1
    golden = [json.loads(l) for l in gpath.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not a.include_unverified:
        golden = [g for g in golden if g.get("verified") is True]
    if not golden:
        print("집계할 문항이 없어요. verified=true 문항이 있는지 확인하세요 (--include-unverified로 강제 가능)")
        return 1
    preds = {str(json.loads(l)["id"]): json.loads(l)
             for l in ppath.read_text(encoding="utf-8").splitlines() if l.strip()}

    rows = [score_item(g, preds.get(str(g["id"]))) for g in golden]
    by_type = defaultdict(list)
    for r in rows:
        by_type[r["type"]].append(r)

    n_all = len(rows)
    acc = sum(r["correct"] for r in rows) / n_all
    n_cite, cite = rate(rows, "cite_ok")
    n_num, num = rate(rows, "num_ok")
    rej = [r for r in rows if r["type"] == "거절"]
    rej_acc = (sum(r["correct"] for r in rej) / len(rej)) if rej else None
    lat = [r["latency_s"] for r in rows if r["latency_s"] is not None]

    prev = parse_prev(Path(a.prev)) if a.prev and Path(a.prev).exists() else {}
    out = Path(a.out) if a.out else Path("eval/results") / f"{date.today():%Y%m%d}_{a.target}.md"
    out.parent.mkdir(parents=True, exist_ok=True)

    L = [f"# 평가 결과 — {a.target} ({date.today():%Y-%m-%d})", "",
         "이 문서가 답하는 질문: 이번 변경으로 에이전트가 나아졌나, 어디서 틀렸나?", "",
         f"- 변경사항: {a.label or '(미기재 — 무엇을 바꿨는지 꼭 적으세요)'}",
         f"- 골든셋: `{gpath}` / 예측: `{ppath}`",
         f"- 집계 대상: {n_all}문항 ({'미검증 포함' if a.include_unverified else '검증된 문항만'})", "",
         "## 요약", "",
         "| 지표 | 값 | 분모 |", "|---|---|---|",
         f"| 정확도 | {pct(acc)} | {n_all} |",
         f"| 근거 정확도 | {pct(cite)} | {n_cite} |",
         f"| 숫자 일치율 (±{NUM_TOL:.1%}) | {pct(num)} | {n_num} |",
         f"| 거절 정확도 | {pct(rej_acc)} | {len(rej)} |",
         f"| 평균 응답시간 | {f'{sum(lat) / len(lat):.1f}초' if lat else '—'} | {len(lat)} |", "",
         "## 유형별", "", "| 유형 | N | 정확도 | 직전 | 변화 |", "|---|---|---|---|---|"]
    for t, rs in sorted(by_type.items()):
        p = 100 * sum(r["correct"] for r in rs) / len(rs)
        pv = prev.get(t)
        d = "—" if pv is None else f"{p - pv:+.1f}%p"
        L.append(f"| {t} | {len(rs)} | {p:.1f}% | {'—' if pv is None else f'{pv:.1f}%'} | {d} |")

    fails = [r for r in rows if not r["correct"]]
    L += ["", f"## 실패 문항 ({len(fails)}건)", ""]
    if fails:
        L += ["| id | 유형 | 원인 |", "|---|---|---|"]
        L += [f"| {r['id']} | {r['type']} | {r['cause']} |" for r in fails]
        kinds = defaultdict(int)
        for r in fails:
            for k in ("금지표현", "누락사실", "근거누락", "숫자불일치", "무응답", "거절실패"):
                if k in r["cause"]:
                    kinds[k] += 1
        L += ["", "원인 분류: " + (", ".join(f"{k} {v}건" for k, v in sorted(kinds.items())) or "—"),
              "", "담당 배분 — 근거누락·무응답 → disclosure-data-engineer(검색) / 금지표현·누락사실 → "
              "agent-architect(프롬프트·라우팅) / 숫자불일치 → market-event-analyst·finance-domain-expert"]
    else:
        L.append("없음")
    L += ["", "## 다음 할 일", "",
          "- [ ] 실패 문항 중 **정답 자체가 틀린 것**이 있는지 먼저 본다 (골든셋 수정이 먼저)",
          "- [ ] 원인별로 담당 에이전트에 전달",
          "- [ ] 다음 평가 때 `--prev` 로 이 파일을 지정해 변화표를 잇는다"]
    out.write_text("\n".join(L), encoding="utf-8")

    print(f"[채점] {n_all}문항 — 정확도 {pct(acc)} / 근거 {pct(cite)} / 숫자 {pct(num)} / 거절 {pct(rej_acc)}")
    if prev:
        print("       직전 대비 유형별 변화는 결과 파일의 '유형별' 표 참고")
    print(f"       실패 {len(fails)}건 → {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
