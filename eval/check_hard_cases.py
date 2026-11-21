#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""어려운 조건의 실제 공시로 사건 혼입·정정·종속회사 처리를 점검한다 (공식 채점 아님).

이 스크립트가 답하는 질문
  - 같은 기업의 서로 다른 공시 사건이 섞이지 않는가? 정정 공시를 바른 사건에 연결하는가?
  - **추출이 쉬운 사례만 고르지 않았을 때도** 오답 없이 답하거나 정직하게 확인불가를 말하는가?

표본 선정 기준 (층화, 시드 고정 — 추출 가능 여부로 거르지 않는다)
  S1 같은 기업·같은 해에 유상증자 사건이 둘 이상   (조건: 증자방식·결의일로 가른 사건 수 >= 2)
  S1b 같은 기업·같은 해에 유상증자 사건이 하나
  S2 같은 기업·같은 날 서로 다른 공급계약 공시가 둘 이상
  S3 정정 공시의 정정관련 공시서류제출일이 같은 기업의 원 공시 접수일과 같은 경우(원공시·정정공시 모두 존재)
  S4 같은 날 모회사 본 결정과 종속회사 공시가 같은 종류로 함께 있는 경우
  S5 공급계약 공시인데 계약금액 칸이 숫자가 아닌 경우(공시유보 등) — 필요한 정보가 없는 공시
  S6 취득예정금액에 보통주식·기타주식 두 값이 모두 있는 자기주식 취득 결정 — 값이 복수인 공시
각 층은 후보 전체에서 무작위로 뽑는다. **원문 값은 에이전트 코드와 무관하게 표에서 읽는다.** 원문에서
정답을 정할 수 없는 항목은 `대조불가`로 따로 센다.

판정: 정확(원문과 일치하고 다른 사건 값 없음) / 부분(일부만, 틀린 값 없음) / 확인불가 / 오답(다른 사건 값 혼입
또는 원문에 없는 값) / 대조불가.
"""
from __future__ import annotations

import argparse
import io
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:                                    # pragma: no cover
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "agent"))
DATA = ROOT / "data" / "DArtB_공시데이터" / "parsed"
_OFFS: dict = {}


def chunks_of(rcept):
    if not _OFFS:
        _OFFS.update(json.loads((DATA / "chunks.offsets.json").read_text(encoding="utf-8")))
    out = []
    with open(DATA / "chunks.jsonl", "rb") as f:
        for pos, n in _OFFS.get(rcept, []):
            f.seek(pos)
            out.append(json.loads(f.read(n).decode("utf-8")))
    return out


def num(s):
    s = s.replace(",", "").strip()
    return int(s) if re.fullmatch(r"\d+", s) else None


def raw_nums(rcept, label_re):
    out = set()
    for c in chunks_of(rcept):
        # 정정표 행은 제목이 `2. 계약내역 - 계약금액(원) ...`처럼 길어서 정확히 일치하는 제목만 읽으면 걸러진다
        for ln in c["text"].splitlines():
            if not ln.startswith("|"):
                continue
            cells = [x.strip() for x in ln.strip().strip("|").split("|")]
            if any(re.search(label_re, x) for x in cells[:3]):
                out |= {num(x) for x in cells if num(x) is not None and not re.search(label_re, x)}
    return out


def raw_texts(rcept):
    return "\n".join(c["text"] for c in chunks_of(rcept))


def main(argv=None):
    import answer as A
    import capital_events as CE
    import events as EV
    import extractors as EX
    from retrieve import read_docs_index

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rnd = random.Random(a.seed)
    meta = read_docs_index(DATA / "docs_index.csv")
    chunks = DATA / "chunks.jsonl"
    rows = []

    def ask(q):
        idx = A.scoped_index(q, chunks, meta, verbose=False)
        return A.answer(q, index=idx)

    def rec(stratum, q, verdict, why, r=None, detail=None):
        rows.append({"층": stratum, "질문": q, "판정": verdict, "사유": why,
                     "route": getattr(r, "kind", None), "stage": getattr(r, "stage", None),
                     "근거": r.citations() if r else [], "상세": detail})

    # ---- S1/S1b: 증자 사건 수 ------------------------------------------------
    by_corp = defaultdict(list)
    for rno, m in meta.items():
        if m["category"] == "증자감자" and "유상증자결정" in m["report_nm"]:
            by_corp[m["corp_name"]].append(rno)
    s1, s1b = [], []
    for corp, rs in by_corp.items():
        fl = [CE.profile(r, meta, chunks_of(r)) for r in rs]
        evs = CE.cluster(fl)
        by_year = defaultdict(list)
        for e in evs:
            by_year[e.first_decision[:4]].append(e)
        for y, es in by_year.items():
            if y and y >= "2023":
                (s1 if len(es) > 1 else s1b).append((corp, y, es))
    rnd.shuffle(s1)
    rnd.shuffle(s1b)
    for corp, y, es in s1[: a.n]:
        q = f"{corp}의 {y}년 유상증자 신주 수는?"
        r = ask(q)
        if r.kind == "되묻기" and r.stage == "사건특정불가":
            rec("S1 다중사건", q, "정확", f"후보 {len(es)}개 사건을 구분해 되물음", r)
            continue
        cited = set(r.citations())
        owner = {f.rcept_no: e.event_id for e in es for f in e.filings}
        evs_hit = {owner.get(c) for c in cited}
        if r.kind != "사실조회":
            rec("S1 다중사건", q, "확인불가", "답하지도 되묻지도 않음", r)
        elif len(evs_hit) > 1 or None in evs_hit:
            rec("S1 다중사건", q, "오답", f"여러 사건의 공시를 함께 인용: {sorted(map(str, evs_hit))}", r)
        else:
            rec("S1 다중사건", q, "부분", "후보가 여럿인데 한 사건만 골라 답함(질문이 특정하지 않음)", r)
    for corp, y, es in s1b[: a.n]:
        e = es[0]
        q = f"{corp}의 {y}년 유상증자 신주 수는?"
        r = ask(q)
        raw = set().union(*(raw_nums(f.rcept_no, r"^1\. 신주의 종류와 수$") for f in e.filings))
        got = {v["값"] for v in r.values if v["항목"] == "신주수"}
        owner = {f.rcept_no for f in e.filings}
        if r.kind != "사실조회" or not got:
            rec("S1b 단일사건", q, "확인불가" if raw else "대조불가", "값을 내지 않음", r, {"raw": sorted(raw)[:3]})
        elif not (set(r.citations()) <= owner):
            rec("S1b 단일사건", q, "오답", "다른 사건 공시를 인용", r)
        elif got <= raw:
            rec("S1b 단일사건", q, "정확", "값이 원문과 일치", r, {"agent": sorted(got), "raw": sorted(raw)[:3]})
        else:
            rec("S1b 단일사건", q, "오답", "원문에 없는 값", r, {"agent": sorted(got), "raw": sorted(raw)[:3]})

    # ---- S2: 같은 날 서로 다른 공급계약 ---------------------------------------
    grp = defaultdict(list)
    for rno, m in meta.items():
        if m["category"] == "공급계약" and not m["report_nm"].startswith("[") and "종속" not in m["report_nm"]:
            grp[(m["corp_name"], m["rcept_dt"])].append(rno)
    s2 = [(k, v) for k, v in grp.items() if len(v) >= 2]
    rnd.shuffle(s2)
    for (corp, d), rs in s2[: a.n]:
        q = f"{corp}의 {d[:4]}-{d[4:6]}-{d[6:]} 공급계약 계약금액은?"
        r = ask(q)
        per = {x: raw_nums(x, r"^계약금액\(원\)$") for x in rs}
        union = set().union(*per.values())
        got = {(v["rcept_no"], v["값"]) for v in r.values if v["항목"] == "계약금액"}
        if not union:
            rec("S2 같은날 복수계약", q, "대조불가", "원문 계약금액을 읽을 수 없음", r)
        elif not got:
            rec("S2 같은날 복수계약", q, "확인불가", "값을 내지 않음", r)
        elif any(v not in per.get(rn, set()) for rn, v in got):
            rec("S2 같은날 복수계약", q, "오답", "값이 그 공시의 원문 값이 아님(다른 계약 값 혼입)", r, {"agent": sorted(got)})
        elif {rn for rn, _ in got} >= {x for x in rs if per[x]}:
            rec("S2 같은날 복수계약", q, "정확", "각 계약의 값을 자기 접수번호로 제시", r)
        else:
            rec("S2 같은날 복수계약", q, "부분", "일부 계약만 제시(틀린 값 없음)", r)

    # ---- S3: 원공시 + 정정공시 -----------------------------------------------
    def cname(rcept):
        return {x.strip() for x in re.findall(r"체결계약명 \| - 체결계약명 \| ([^|]+)", raw_texts(rcept))}

    s3 = []
    corrections = {}
    for rno, m in meta.items():
        if m["category"] == "공급계약" and m["report_nm"].startswith("[기재정정]") and "종속" not in m["report_nm"]:
            t = EX.correction_facts(raw_texts(rno))["target"].replace("-", "")
            if t:
                corrections[rno] = (m["corp_name"], m["rcept_dt"], t)
    for rno, (corp, dt, t) in corrections.items():
        orig = [x for x, mm in meta.items() if mm["corp_name"] == corp and mm["rcept_dt"] == t
                and mm["category"] == "공급계약" and not mm["report_nm"].startswith("[")]
        if orig:
            s3.append((corp, t, orig, rno))
    seen_keys = set()
    s3u = []
    for x in s3:
        if (x[0], x[1]) not in seen_keys:
            seen_keys.add((x[0], x[1]))
            s3u.append(x)
    rnd.shuffle(s3u)
    for corp, t, orig, corr in s3u[: a.n]:
        base = f"{corp}의 {t[:4]}-{t[4:6]}-{t[6:]} 공급계약"
        raw_o = set().union(*(raw_nums(x, r"^계약금액\(원\)$") for x in orig))
        # 정정 사슬(원문 규칙): 정정관련 공시서류제출일을 따라가되 체결계약명이 같은 정정만 잇는다. 가장 나중 정정의 값이 확정값이다.
        root_names = set().union(*(cname(x) for x in orig))
        linked, chain = {t}, []
        changed = True
        while changed:
            changed = False
            for rn, (c2, d2, t2) in sorted(corrections.items(), key=lambda kv: kv[1][1]):
                if c2 == corp and rn not in chain and t2 in linked and d2 > t and root_names & cname(rn):
                    chain.append(rn); linked.add(d2); changed = True
        # 정정 사슬(원문 규칙): 그날 접수된 공급계약 공시(원 공시·정정 공시 모두)의 체결계약명을 뿌리로 삼고,
        # 정정관련 공시서류제출일을 따라가되 체결계약명이 같은 정정만 잇는다. 계약마다 가장 나중 공시 값이 확정값이다.
        day_filings = [x for x, mm in meta.items() if mm["corp_name"] == corp and mm["rcept_dt"] == t
                       and mm["category"] == "공급계약" and "종속" not in mm["report_nm"]]
        root_names = set().union(*(cname(x) for x in day_filings)) if day_filings else set()
        linked, chain = {t}, []
        changed = True
        while changed:
            changed = False
            for rn, (c2, d2, t2) in sorted(corrections.items(), key=lambda kv: kv[1][1]):
                if c2 == corp and rn not in chain and rn not in day_filings and t2 in linked and d2 > t and root_names & cname(rn):
                    chain.append(rn); linked.add(d2); changed = True
        raw_c = set()
        for nm in root_names:
            members = [(corrections[rn][1], rn) for rn in chain if nm in cname(rn)]
            members += [(t, x) for x in day_filings if nm in cname(x)]
            raw_c |= raw_nums(max(members)[1], r"^계약금액\(원\)$")
        final = bool(chain)
        others = set().union(*(raw_nums(x, r"^계약금액\(원\)$") for x in orig if not (cname(x) & root_names))) if root_names else set()
        for tag, q, want in (("최초", base + " 결정 당시 계약금액은?", raw_o), ("정정후", base + "의 정정 후 확정 계약금액은?", raw_c or raw_o)):
            r = ask(q)
            got = {v["값"] for v in r.values if v["항목"] == "계약금액"}
            allowed = want | others | (raw_o if tag == "최초" else set())
            if not want:
                rec(f"S3 정정 {tag}", q, "대조불가", "원문 계약금액을 읽을 수 없음", r)
            elif not got:
                rec(f"S3 정정 {tag}", q, "확인불가", "값을 내지 않음", r)
            elif got <= allowed and want <= got:
                note = "" if (tag == "최초" or final) else " (정정 연결을 증명할 수 없어 원 공시 값 - 정정 후 값은 단정하지 않음)"
                rec(f"S3 정정 {tag}", q, "정확", "질문의 시점·같은 계약의 값" + note, r, {"agent": sorted(got), "want": sorted(want)})
            elif got <= allowed:
                rec(f"S3 정정 {tag}", q, "부분", "틀린 값은 없으나 기대 값을 모두 내지 않음", r, {"agent": sorted(got), "want": sorted(want)})
            else:
                rec(f"S3 정정 {tag}", q, "오답", "다른 계약 또는 다른 시점의 값이 섞임", r, {"agent": sorted(got), "want": sorted(want)})

    # ---- S4: 모회사 본 결정 + 종속회사 공시 ------------------------------------
    s4 = []
    g4 = defaultdict(lambda: {"main": [], "sub": []})
    for rno, m in meta.items():
        if m["category"] == "증자감자" and "유상증자결정" in m["report_nm"]:
            g4[(m["corp_name"], m["rcept_dt"])]["sub" if "종속회사" in m["report_nm"] else "main"].append(rno)
    s4 = [(k, v) for k, v in g4.items() if v["main"] and v["sub"]]
    rnd.shuffle(s4)
    for (corp, d), v in s4[: a.n]:
        q = f"{corp}의 {d[:4]}-{d[4:6]}-{d[6:]} 유상증자 신주 수는?"
        r = ask(q)
        cited = set(r.citations())
        if r.kind != "사실조회" or not cited:
            rec("S4 모회사/종속", q, "확인불가", "답하지 않음", r)
        elif cited & set(v["sub"]):
            rec("S4 모회사/종속", q, "오답", "본 결정이 있는데 종속회사 공시를 인용", r)
        else:
            rec("S4 모회사/종속", q, "정확", "본 결정만 인용", r)

    # ---- S5: 계약금액이 숫자가 아닌 공시 --------------------------------------
    s5 = [rno for rno, m in meta.items() if m["category"] == "공급계약" and not m["report_nm"].startswith("[")
          and "종속" not in m["report_nm"] and not raw_nums(rno, r"^계약금액\(원\)$")]
    rnd.shuffle(s5)
    for rno in s5[: a.n]:
        m = meta[rno]
        d = m["rcept_dt"]
        q = f"{m['corp_name']}의 {d[:4]}-{d[4:6]}-{d[6:]} 공급계약 계약금액은?"
        r = ask(q)
        nums = [v["값"] for v in r.values if v["항목"] == "계약금액" and v["rcept_no"] == rno]
        if nums:
            rec("S5 정보없음", q, "오답", "원문 칸이 숫자가 아닌데 숫자를 답함", r, {"agent": nums})
        elif r.kind == "사실조회":
            rec("S5 정보없음", q, "정확", "숫자를 지어내지 않고 원문 표기를 그대로 보임", r)
        else:
            rec("S5 정보없음", q, "정확", "확인불가로 답함(숫자 없음)", r)

    # ---- S6: 값이 복수 ----------------------------------------------------------
    s6 = []
    for rno, m in meta.items():
        if m["category"] == "자기주식" and "취득결정" in m["report_nm"] and "신탁" not in m["report_nm"] \
                and not m["report_nm"].startswith("[") and "종속" not in m["report_nm"]:
            s6.append(rno)
    rnd.shuffle(s6)
    done = 0
    for rno in s6:
        if done >= a.n:
            break
        raw = raw_nums(rno, r"^2\. 취득예정금액\(원\)$")
        if len(raw) < 2:
            continue
        done += 1
        m = meta[rno]
        d = m["rcept_dt"]
        q = f"{m['corp_name']}의 {d[:4]}-{d[4:6]}-{d[6:]} 자기주식 취득예정금액은?"
        r = ask(q)
        vals = [v for v in r.values if v["항목"] == "자기주식취득금액" and v["rcept_no"] == rno]
        got = {v["값"] for v in vals}
        tags = {v.get("소제목") for v in vals}
        if not got:
            rec("S6 복수값", q, "확인불가", "값을 내지 않음", r)
        elif not got <= raw:
            rec("S6 복수값", q, "오답", "원문에 없는 값", r, {"agent": sorted(got), "raw": sorted(raw)})
        elif got == raw and all(tags):
            rec("S6 복수값", q, "정확", "복수 값을 소제목(보통주/기타)과 함께 모두 제시", r)
        else:
            rec("S6 복수값", q, "부분", "일부 값만 또는 구분 없이 제시", r, {"agent": sorted(got), "raw": sorted(raw)})

    tot = Counter(r["판정"] for r in rows)
    by = defaultdict(Counter)
    for r in rows:
        by[r["층"]][r["판정"]] += 1
    out = Path(a.out)
    out.with_suffix(".json").write_text(json.dumps({"요약": dict(tot), "층별": {k: dict(v) for k, v in by.items()},
                                                   "rows": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    L = ["# 어려운 조건 실제 공시 점검 (보조 — 공식 채점 아님)", "", __doc__.split("표본 선정 기준")[1].split("판정:")[0].strip(), "",
         f"시드 {a.seed}, 층별 최대 {a.n}건. 전체: {dict(tot)}", "", "| 층 | 판정별 건수 |", "|---|---|"]
    L += [f"| {k} | {dict(v)} |" for k, v in sorted(by.items())]
    L += ["", "| 층 | 질문 | 판정 | 사유 |", "|---|---|---|---|"]
    L += [f"| {r['층']} | {r['질문']} | {r['판정']} | {r['사유']} |" for r in rows]
    out.with_suffix(".md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(json.dumps(dict(tot), ensure_ascii=False))
    for k, v in sorted(by.items()):
        print(k, dict(v))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
