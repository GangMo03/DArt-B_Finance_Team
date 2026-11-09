#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
공통 키 정합성 점검기

이 스크립트가 답하는 질문
  - `corp_code`(8)·`stock_code`(6)·`rcept_no`(14)의 앞자리 0이 어느 파일에서 사라졌나?
  - 각 테이블의 기업 목록이 `universe.csv` 50사와 같은가? (ADR-008 코스피 한정 반영 여부)
  - BOM 때문에 첫 컬럼명이 깨져 조인이 조용히 실패할 파일이 있나?
  - 주가 패널이 추정기간 [-250,-30]과 장기창 (0,+60)을 어디까지 받쳐주나?

왜 스크립트로 고정하나
  키 손상은 예외를 내지 않는다. `000150`이 `150`으로 저장돼 있으면 41개 기업이 조용히
  빠진 채 CAR이 계산되고 숫자는 그럴듯하게 나온다(ADR-007). 눈으로 보는 점검은
  재수집·재파싱 뒤에 가장 먼저 생략되므로 통과/실패를 종료코드로 받아야 한다.

용어
  BOM        파일 맨 앞에 붙는 눈에 안 보이는 3바이트 표식. 그냥 읽으면 첫 컬럼명이
             `corp_code`가 아니라 `﻿corp_code`가 되어 `df["corp_code"]`가 KeyError를
             내거나, 조인 키를 못 찾아 조용히 어긋난다. `encoding="utf-8-sig"`로 읽으면 사라진다.
  zfill(6)   `150` -> `000150`. 앞자리 0을 되돌리는 것. 원본은 고치지 않고(철칙 5)
             읽는 쪽에서만 복구한다.

사용 예
  python eval/key_check.py                      # 기본 경로(data/) 전체 점검
  python eval/key_check.py --data <경로>         # 데이터 루트 지정
  python eval/key_check.py --no-panel           # 주가 패널 점검 생략(pandas 불필요)

점검 결과
  PASS 통과 / FAIL 문제 발견(종료코드 1) / WARN 주의 / SKIP 파일이 없어 확인 못 함
  SKIP은 '문제 없음'이 아니다. 분석 입력으로 쓰기 전에 SKIP이 없어야 한다.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# 키 이름 -> 기대 자릿수. 한글 열 이름은 팀원이 올린 수집 파일에서 쓰인다
SPEC = {"corp_code": 8, "stock_code": 6, "rcept_no": 14, "chain_root": 14,
        "티커": 6, "다트고유번호": 8}

# (상대경로, 유니버스 대조에 쓸 열, 없으면 SKIP으로 볼 필수 파일인가)
TARGETS = [
    ("DArtB_공시데이터/meta/universe.csv", "stock_code", True),
    ("DArtB_공시데이터/meta/filings_selected.csv", "stock_code", True),
    ("DArtB_공시데이터/meta/filings_all.csv", None, False),
    ("DArtB_공시데이터/meta/financials_api.csv", None, True),
    ("DArtB_공시데이터/meta/majorstock.csv", None, False),
    ("DArtB_공시데이터/meta/events_base.csv", "stock_code", False),
    ("DArtB_공시데이터/parsed/docs_index.csv", "corp_code", True),
    ("DArtB_공시데이터/parsed/validation.csv", None, False),
    # 주가 분석 입력의 정본 (ADR-011). market_convert.py / market_collect.py build 산출물
    ("market/prices.csv", "stock_code", False),
    ("market/market_of.csv", "stock_code", False),
    # 원본 보관물. ADR-011 이후 manual_raw/ 로 옮긴다 — 두 위치를 모두 본다
    ("market/manual_raw/주가.csv", "티커", False),
    ("market/manual_raw/기업.csv", "티커", False),
    ("market/주가.csv", "티커", False),
    ("market/기업.csv", "티커", False),
]

RESULTS: list[tuple[str, str, str]] = []


def add(status: str, name: str, detail: str) -> None:
    RESULTS.append((status, name, detail))


def scan(path: Path):
    """파일 1개를 훑어 (행수, BOM여부, 키별 통계, 키별 복구된 값집합)을 돌려준다."""
    with path.open("rb") as fh:
        has_bom = fh.read(3) == b"\xef\xbb\xbf"
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rdr = csv.DictReader(fh)
        keys = [c for c in (rdr.fieldnames or []) if c in SPEC]
        stats = {k: {"n": 0, "bad_len": 0, "blank": 0, "ex": None} for k in keys}
        vals: dict[str, set[str]] = {k: set() for k in keys}
        n = 0
        for row in rdr:
            n += 1
            for k in keys:
                v = (row.get(k) or "").strip()
                s = stats[k]
                if v == "" or v.lower() in ("nan", "none"):
                    s["blank"] += 1
                    continue
                s["n"] += 1
                vals[k].add(v.zfill(SPEC[k]))
                # 한화3우B(`00088K`)처럼 영문이 섞인 종목코드도 자릿수만 맞으면 정상이다
                if len(v) != SPEC[k]:
                    s["bad_len"] += 1
                    s["ex"] = s["ex"] or v
    return n, has_bom, stats, vals


def check_keys(root: Path):
    """1절: 키 자릿수. (universe 값집합, 파일별 정보, BOM 목록)을 돌려준다."""
    print("=" * 74)
    print("1. 키 자릿수 — 앞자리 0이 사라진 파일 찾기")
    print("=" * 74)
    uni_codes: dict[str, set[str]] = {}
    found: dict[str, dict] = {}
    boms: list[str] = []

    for rel, uni_col, required in TARGETS:
        path = root / rel
        if not path.exists():
            add("SKIP" if required else "WARN", f"키 자릿수: {rel}", "파일이 없습니다")
            continue
        n, has_bom, stats, vals = scan(path)
        found[rel] = {"n": n, "vals": vals, "uni_col": uni_col}
        if has_bom:
            boms.append(rel)
        if not stats:
            add("WARN", f"키 자릿수: {rel}", "점검할 키 열이 없습니다")
            continue

        print(f"\n{rel}  ({n:,}행, BOM={'있음' if has_bom else '없음'})")
        for k, s in stats.items():
            mark = "손상" if s["bad_len"] else "OK"
            print(f"   {k:<14} 기대 {SPEC[k]:>2}자리 | 값 {s['n']:>7,} | 자릿수불일치 {s['bad_len']:>6,}"
                  f" | 공백 {s['blank']:>5,} | 예 {s['ex'] or '-':<8} -> {mark}")
            nm = f"키 자릿수: {rel} / {k}"
            if s["bad_len"]:
                add("FAIL", nm, f"{s['bad_len']:,}/{s['n']:,}행 손상 (예 {s['ex']}). "
                                f"읽는 쪽에서 dtype=str + zfill({SPEC[k]}) 복구가 필수입니다")
            else:
                add("PASS", nm, f"{s['n']:,}행 전부 {SPEC[k]}자리")

        if rel.endswith("universe.csv"):
            uni_codes = {k: set(v) for k, v in vals.items()}

    return uni_codes, found, boms


def check_bom(boms: list[str]) -> None:
    print()
    print("=" * 74)
    print("2. BOM — utf-8-sig 없이 읽으면 첫 컬럼명이 깨진다")
    print("=" * 74)
    if not boms:
        add("PASS", "BOM", "BOM 없음")
        print("BOM 있는 파일 없음")
        return
    print(f"BOM 있는 파일 {len(boms)}개:")
    for r in boms:
        print(f"   · {r}")
    add("WARN", "BOM", f"{len(boms)}개 파일에 BOM이 있습니다. "
                       "pd.read_csv(..., encoding='utf-8-sig')로 읽어야 첫 컬럼명이 온전합니다")


def check_universe(uni_codes: dict, found: dict) -> None:
    print()
    print("=" * 74)
    print("3. 유니버스 일치 — universe.csv 50사와 같은가 (ADR-008)")
    print("=" * 74)
    if not uni_codes:
        add("SKIP", "유니버스 일치", "universe.csv가 없어 대조하지 못했습니다")
        return
    # 종목코드(6자리)와 기업 고유번호(8자리)는 서로 다른 키다. 열 종류에 맞는 기준을 쓴다
    BASE_OF = {"stock_code": "stock_code", "티커": "stock_code",
               "corp_code": "corp_code", "다트고유번호": "corp_code"}
    print(f"기준 universe.csv — stock_code {len(uni_codes.get('stock_code', ()))}개 / "
          f"corp_code {len(uni_codes.get('corp_code', ()))}개")
    for rel, info in found.items():
        col = info["uni_col"]
        if not col or rel.endswith("universe.csv"):
            continue
        got = info["vals"].get(col, set())
        base = uni_codes.get(BASE_OF.get(col, "stock_code"), set())
        if not got or not base:
            continue
        hit, only_l, only_r = len(got & base), sorted(got - base), sorted(base - got)
        print(f"\n{rel} / {col}: 고유 {len(got)}개 | 교집합 {hit}/{len(base)}")
        nm = f"유니버스 일치: {rel}"
        if only_l or only_r:
            print(f"   universe에 없음:   {only_l[:12]}")
            print(f"   universe에만 있음: {only_r[:12]}")
            add("FAIL", nm, f"교집합 {hit}/{len(base)}. 이 파일에만 있는 종목 {only_l[:6]}, "
                            f"universe에만 있는 종목 {only_r[:6]}. "
                            "ADR-008(코스피 한정) 이전 산출물일 수 있으니 재생성하세요")
        else:
            add("PASS", nm, f"{hit}/{len(base)} 전부 일치")


def check_panel(repo: Path, root: Path) -> None:
    print()
    print("=" * 74)
    print("4. 주가 패널 — 추정기간·장기창 가용성")
    print("=" * 74)
    try:
        sys.path.insert(0, str(repo / "src" / "analysis"))
        import pandas as pd
        from panel import ANALYSIS_END, load_price_panel, normalize_code
    except ImportError as e:
        add("SKIP", "주가 패널", f"pandas 또는 panel.py를 불러오지 못했습니다: {e}")
        return

    upath = root / "DArtB_공시데이터/meta/universe.csv"
    ppath = root / "market/주가.csv"
    fpath = root / "DArtB_공시데이터/meta/filings_selected.csv"
    if not (upath.exists() and ppath.exists()):
        add("SKIP", "주가 패널", "universe.csv 또는 주가.csv가 없습니다")
        return

    try:
        uni = pd.read_csv(upath, dtype=str, encoding="utf-8-sig")
        codes = normalize_code(uni["stock_code"]).tolist()
        p = load_price_panel(str(ppath), expect_n=len(codes), expect_codes=codes,
                             end=ANALYSIS_END, market_of={c: "KOSPI" for c in codes})
        cal = pd.DatetimeIndex(p.calendar)
        print(f"\n패널: {p.sret.shape[1]}종목 x {p.sret.shape[0]}거래일 | "
              f"{cal.min().date()} ~ {cal.max().date()} | 지수 {list(p.mret.columns)}")
        add("PASS", "주가 패널 적재",
            f"{p.sret.shape[1]}종목 x {p.sret.shape[0]}거래일, 상한 {ANALYSIS_END} (ADR-003)")
    except Exception as e:
        add("FAIL", "주가 패널 적재", f"{type(e).__name__}: {e}")
        return

    if not fpath.exists():
        add("SKIP", "추정기간 [-250,-30]", "filings_selected.csv가 없어 공시일을 못 봤습니다")
        return

    fs = pd.read_csv(fpath, dtype=str, encoding="utf-8-sig")
    first = fs["rcept_dt"].min()
    pre = int(cal.searchsorted(pd.Timestamp(first)))
    print(f"최초 공시일 {first} | 그 이전 거래일 {pre}일 (필요 250)")
    add("PASS" if pre >= 250 else "FAIL", "추정기간 [-250,-30]",
        f"최초 공시일 {first} 이전 거래일 {pre}일 / 필요 250일")

    if len(cal) > 61:
        cut = cal[-61].date().strftime("%Y%m%d")
        late = int((fs["rcept_dt"] > cut).sum())
        print(f"(0,+60) 확보 가능한 마지막 공시일 {cut} | 이후 공시 {late:,}건")
        add("WARN", "장기창 (0,+60)",
            f"{cut} 이후 공시 {late:,}건은 사후 60거래일이 없습니다. "
            "car_table을 NaN으로 두고 obs_max_rel_day로 관측 지평을 표시하세요 (CLAUDE.md 분석 기간)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=None, help="데이터 루트 (기본: <리포>/data)")
    ap.add_argument("--no-panel", action="store_true", help="주가 패널 점검 생략")
    a = ap.parse_args()

    repo = Path(__file__).resolve().parent.parent
    root = Path(a.data) if a.data else repo / "data"
    print(f"데이터 루트: {root}\n")

    uni_codes, found, boms = check_keys(root)
    check_bom(boms)
    check_universe(uni_codes, found)
    if not a.no_panel:
        check_panel(repo, root)

    print()
    print("=" * 74)
    print("점검 결과")
    print("=" * 74)
    mark = {"PASS": "O", "FAIL": "X", "WARN": "!", "SKIP": "?"}
    for st, nm, detail in RESULTS:
        if st == "PASS":
            continue
        print(f"  {mark[st]} [{st}] {nm}\n      {detail}")
    c = {k: sum(1 for s, _, _ in RESULTS if s == k) for k in mark}
    print(f"\n통과 {c['PASS']} / 실패 {c['FAIL']} / 주의 {c['WARN']} / 확인못함 {c['SKIP']}")
    if c["SKIP"]:
        print("확인못함(SKIP)은 '문제 없음'이 아닙니다. 입력을 채워 다시 돌리세요.")
    if c["FAIL"]:
        print("\n[X] 키가 어긋난 테이블을 분석 입력으로 쓰지 마세요. "
              "복구(zfill) 또는 재생성 후 다시 돌려야 합니다.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
