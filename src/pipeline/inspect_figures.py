#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""한 공시에서 재무 수치를 어떻게 뽑았는지 단계별로 보여 준다.

이 스크립트가 답하는 질문: "이 공시의 자본총계가 왜 그 값으로 나왔나?
어느 표에서 가져왔고, 다른 표들은 왜 탈락했나?"

`dart_parse.py inspect`는 원문 ZIP(`raw/docs`)이 필요한데 그건 드라이브에만
있고 팀원 대부분이 받지 않는다. 이 도구는 `parsed/tables.jsonl`만 쓴다
(`fetch_data.py --set full`에 포함).

    python src/pipeline/inspect_figures.py 20250814004301
    python src/pipeline/inspect_figures.py 20250814004301 --account 자본총계
    python src/pipeline/inspect_figures.py --mismatch        # 불일치 전체를 한 번에

출력 읽는 법 — 표마다 통과/탈락 이유가 붙는다.

    [채택]   값을 가져온 표
    [후보]   관문을 다 통과했지만 채택되지 않은 표
    [탈락]   관문에서 걸린 표 (이유 표시)

관문은 `extract_key_figures()`와 같은 순서다.
    1. 주석 표인가                  → 제외
    2. 재무제표 아닌 섹션인가        → 제외
    3. 재무제표 표라는 신호가 있나   → 없으면 제외
    4. 연결/별도 판정이 '별도'인가   → 제외
    5. 같은 섹션에 연결 표가 있는 '불명' 표인가 → 제외 (짝이 되는 별도 표로 본다)
    6. 단위를 읽었나                → 못 읽으면 값 사용 안 함
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from dart_parse import (  # noqa: E402
    ACCOUNTS, API_NAMES, NON_FINANCIAL_SECTION, STATEMENT_HINT,
    extract_key_figures, match_account, statement_basis, to_number,
)

ENC = "utf-8-sig"


def find_data(given: str | None) -> Path:
    for cand in [given, os.environ.get("DARTB_DATA"),
                 "data/DArtB_공시데이터", "/opt/dartb/DArtB_공시데이터"]:
        if cand and (Path(cand) / "parsed" / "tables.jsonl").exists():
            return Path(cand)
    raise SystemExit(
        "parsed/tables.jsonl을 못 찾았어요. --data 로 지정하거나\n"
        "  python src/pipeline/fetch_data.py --only parsed/tables.jsonl\n"
        "로 먼저 받아 주세요 (2.1GB).")


def load_tables(data: Path, want: set[str]) -> dict[str, list[dict]]:
    """필요한 접수번호의 표만 한 줄씩 읽는다 (2.1GB를 통째로 올리지 않는다)."""
    by_doc: dict[str, list[dict]] = {}
    with open(data / "parsed" / "tables.jsonl", encoding="utf-8") as f:
        for line in f:
            if not any(w in line[:120] for w in want):   # 빠른 사전 걸러내기
                continue
            t = json.loads(line)
            if t["rcept_no"] in want:
                by_doc.setdefault(t["rcept_no"], []).append(t)
    return by_doc


def gate(t: dict, sections_with_con: set[str]) -> tuple[str, str]:
    """표가 어느 관문에서 걸렸는지 (판정, 이유)를 돌려준다."""
    sp, cap = t.get("section_path", ""), t.get("caption", "")
    if "주석" in f"{sp} {cap}":
        return "탈락", "주석 표"
    if NON_FINANCIAL_SECTION.search(sp):
        return "탈락", "재무제표 아닌 섹션"
    hint_sp = bool(STATEMENT_HINT.search(sp))
    hint_cap = bool(STATEMENT_HINT.search(cap)) and "재무에관한사항" in sp.replace(" ", "")
    if not (hint_sp or hint_cap):
        return "탈락", "재무제표 표라는 신호 없음"
    basis = statement_basis(sp, cap)
    if basis == "별도":
        return "탈락", "별도(OFS) 기준"
    if basis == "불명" and sp in sections_with_con:
        return "탈락", "같은 섹션에 연결 표가 있는 '불명' 표 (짝이 되는 별도 표로 봄)"
    if not t.get("unit_mult"):
        return "후보", f"단위를 못 읽음 (unit={t.get('unit')!r}) → 값 사용 안 함"
    return "후보", f"기준 {basis}, 단위 {t.get('unit')} ×{t['unit_mult']:.0f}"


def show(rno: str, tables: list[dict], api: pd.DataFrame, only: str | None,
         show_all: bool = False) -> None:
    print(f"\n{'=' * 100}")
    print(f"접수번호 {rno}   표 {len(tables)}개")
    print("=" * 100)

    # 채택 결과
    figs = extract_key_figures(tables)
    chosen_tids = {v[1] for v in figs.values()}

    # 5번 관문 재현에 필요한 집합
    pre = []
    for t in tables:
        sp, cap = t.get("section_path", ""), t.get("caption", "")
        if "주석" in f"{sp} {cap}" or NON_FINANCIAL_SECTION.search(sp):
            continue
        hint_sp = bool(STATEMENT_HINT.search(sp))
        hint_cap = bool(STATEMENT_HINT.search(cap)) and "재무에관한사항" in sp.replace(" ", "")
        if not (hint_sp or hint_cap):
            continue
        if statement_basis(sp, cap) == "별도":
            continue
        pre.append(t)
    sections_with_con = {t.get("section_path", "") for t in pre
                         if statement_basis(t.get("section_path", ""), t.get("caption", "")) == "연결"}

    print("\n── 뽑은 값 " + "─" * 88)
    for acc in ACCOUNTS if hasattr(ACCOUNTS, "__iter__") else []:
        if only and acc != only:
            continue
        got = figs.get(acc)
        names = API_NAMES.get(acc, [])
        cand = api[api["acc_nm"].isin(names)] if len(api) else api
        api_vals = []
        for col in ("thstrm_amount", "thstrm_add_amount"):
            if col in cand:
                api_vals += [to_number(x) for x in cand[col] if to_number(x) is not None]
        line = f"  {acc:<8}"
        line += f"파싱 {got[0]:>22,.0f}  ({got[1]})" if got else f"파싱 {'없음':>22}"
        print(line)
        if api_vals:
            uniq = sorted(set(api_vals), key=lambda x: -abs(x))[:6]
            print(f"  {'':<8}API  " + " · ".join(f"{x:,.0f}" for x in uniq))
            if got:
                best = min(api_vals, key=lambda a: abs(got[0] - a))
                if best:
                    print(f"  {'':<8}→ 가장 가까운 API값과 비율 {got[0] / best:.4f}")

    print("\n── 표별 판정 " + "─" * 86)
    for t in sorted(tables, key=lambda x: x["table_id"]):
        verdict, why = gate(t, sections_with_con)
        if t["table_id"] in chosen_tids:
            verdict = "채택"
        if verdict == "탈락" and not show_all and "신호 없음" in why:
            continue       # 신호 없는 표가 대부분이라 기본 출력에서는 생략 (--all 로 다 보기)
        tag = {"채택": "[채택]", "후보": "[후보]", "탈락": "[탈락]"}[verdict]
        print(f"  {tag} {t['table_id']}  {why}")
        print(f"         섹션: {t.get('section_path', '')[:84]}")
        print(f"         캡션: {t.get('caption', '')[:84]}")
        if verdict in ("채택", "후보"):
            for row in t["cells"][t.get("header_rows", 1):]:
                if not row:
                    continue
                hit = next((match_account(row[i]) for i in range(min(2, len(row)))
                            if match_account(row[i])), None)
                if hit and (only is None or hit == only):
                    vals = [to_number(x) for x in row[1:]]
                    vals = [f"{x:,.0f}" if x is not None else "-" for x in vals[:5]]
                    print(f"           · {hit:<8} 행={row[0][:26]!r:30} 셀={' | '.join(vals)}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="재무 수치 추출 과정을 단계별로 본다")
    ap.add_argument("rcept_no", nargs="*", help="접수번호 (여러 개 가능)")
    ap.add_argument("--data", help="데이터 폴더")
    ap.add_argument("--account", help=f"한 계정만 ({'·'.join(ACCOUNTS)})")
    ap.add_argument("--mismatch", action="store_true",
                    help="validation.csv의 '같은공시' 불일치 전체를 본다")
    ap.add_argument("--all", action="store_true",
                    help="'재무제표 표라는 신호 없음'으로 걸린 표까지 전부 출력")
    a = ap.parse_args(argv)

    data = find_data(a.data)
    fin = pd.read_csv(data / "meta" / "financials_api.csv", dtype=str, encoding=ENC).fillna("")
    fin = fin[fin["fs_div"] == "CFS"].copy()
    fin["acc_nm"] = fin["account_nm"].str.replace(r"\s", "", regex=True)

    want = list(a.rcept_no)
    if a.mismatch:
        v = pd.read_csv(data / "parsed" / "validation.csv", dtype=str, encoding=ENC)
        bad = v[v["status"] == "불일치"]
        have = set(fin["rcept_no"])
        bad = bad[bad["rcept_no"].isin(have)]      # 같은 공시끼리 비교한 건만
        want += list(dict.fromkeys(bad["rcept_no"]))
        print(f"같은 공시끼리 비교한 불일치: {len(bad)}건 / 공시 {len(set(bad['rcept_no']))}개")
        print(bad.groupby(["corp_name", "account"]).size().to_string())
    if not want:
        raise SystemExit("접수번호를 주거나 --mismatch 를 쓰세요.")

    by_doc = load_tables(data, set(want))
    for rno in want:
        tables = by_doc.get(rno, [])
        if not tables:
            print(f"\n{rno}: tables.jsonl에 표가 없습니다.")
            continue
        show(rno, tables, fin[fin["rcept_no"] == rno], a.account, a.all)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
