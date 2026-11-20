#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""F2. 공시 세부조건·텍스트 피처 추출 — 대분류 안을 연다.

이 스크립트가 답하는 질문: **"자본조달"·"주주환원" 안에 섞인 정반대 성격의 공시를
숫자 한 개로 구분할 수 있는가?**

    증자감자·사채발행 → 자금조달목적 · 증자방식 · 할인율 · 리픽싱  → **DP 지수(−1~+1)**
    자기주식·배당     → 소각 여부 · 취득/처분 · 규모               → **소각포함(이진)**
    타겟 문단         → 기타 투자판단 / 선정경위 / 정정사유         → **TONE 점수**

공식과 가점표는 **ADR-021에 결과를 보기 전에 고정**했다. 이 파일은 그 표를 그대로 옮긴 것이고,
점수를 결과에 맞춰 손보지 않는다.

PR #48(`build_contract_terms.py`)의 규칙을 따른다
  - **원본을 바꾸지 않는다**(철칙 5). 새 파일 `meta/filing_terms.csv`로 쓴다.
  - 조인 키는 `rcept_no` 하나. 사건 단위 집계는 F3이 한다.
  - **못 뽑은 건 빈칸으로 두고 추출 성공률을 같이 보고한다.**

## 상투 문구(boilerplate)를 거르는 것이 이 추출의 핵심이다

`소각`을 단순 키워드로 세면 자기주식 공시 553건 중 **398건(72%)이 양성**으로 나온다.
그런데 그중 295건은 자기주식 보유현황 표의 **고정 머리글 `변동 수량 / 소각(-)`** 이다.
실제로 소각을 결정한 공시가 아니다. 그래서 두 가지만 양성으로 센다.
  1. 보고서명이 `주식소각결정`
  2. **취득목적 / 계약목적 / 처분목적 행의 값**에 `소각`이 있는 경우
표 머리글·보유현황 표는 제외한다.

쓰는 법
    python src/analysis/advanced/f2_extract.py              # 전체 추출
    python src/analysis/advanced/f2_extract.py --limit 100  # 맛보기

근거: ADR-021(사전계획) · 철칙 5(원본 불변) · PR #48 스키마
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import common as C  # noqa: E402

TARGET_CATS = ("증자감자", "사채발행", "자기주식", "배당")
ANALYSIS_END = "20260831"

# ---------------------------------------------------------------- ADR-021 2-3. DP 가점표
DP_PURPOSE = {"채무상환": +0.4, "운영": +0.3, "시설": -0.2, "타법인": 0.0,
              "영업양수": 0.0, "기타": 0.0}
DP_METHOD = {"주주배정": +0.3, "일반공모": +0.3, "제3자배정": -0.2}
DP_DISCOUNT_POS, DP_DISCOUNT_NEG, DP_REFIX = +0.2, -0.2, +0.3

# ---------------------------------------------------------------- ADR-021 2-5. 어조 어휘
UNCERTAIN = ("가능성", "예상", "전망", "추정", "불확실", "변동", "변경될", "미확정",
             "검토", "협의", "조정될", "달라질", "유동적", "잠정")
NEGATIVE = ("손실", "적자", "소송", "피소", "제재", "과징금", "위반", "지연", "중단",
            "해지", "취소", "철회", "부실", "악화", "감액", "손상", "연체", "부도",
            "회생", "미달")

# 타겟 문단 (ADR-021 2-2) — 공시 전문이 아니라 이 문단만 본다
PARA_PAT = re.compile(r"기타\s*투자판단(과|에)?\s*(관련한|참고할)?\s*(중요사항|사항)"
                      r"|선정\s*경위|정정\s*사유|정정\s*전후")
# 자금조달 목적 행 — `4. 자금조달의 목적 | 채무상환자금 (원) | 123,456`
PURPOSE_ROW = re.compile(r"자금조달의?\s*목적")
PURPOSE_KIND = [("채무상환", "채무상환"), ("운영", "운영자금"), ("시설", "시설자금"),
                ("타법인", "타법인"), ("영업양수", "영업양수"), ("기타", "기타자금")]
METHOD_ROW = re.compile(r"증자방식")
PURPOSE_TEXT_ROW = re.compile(r"^자금용도|사채.*자금용도")
REFIX_PAT = re.compile(r"전환가액.{0,15}조정|행사가액.{0,15}조정|시가하락.{0,12}전환가|리픽싱")
# 할인율: "할인율 10%" / "할인율을 적용하지 않" / "할인율: 0%"
DISCOUNT_PCT = re.compile(r"할\s*인\s*율[^0-9%\-]{0,12}(\d{1,2}(?:\.\d+)?)\s*%")
DISCOUNT_NONE = re.compile(r"할\s*인\s*율[^。.]{0,20}적용하지\s*않|할증")
PREMIUM = re.compile(r"할\s*증\s*율[^0-9%]{0,10}(\d{1,2}(?:\.\d+)?)\s*%")
# 자기주식 목적 행 (상투 머리글과 구분)
PURPOSE_BUYBACK = re.compile(r"(취득|계약|처분)\s*목적")
HOLDING_HEADER = re.compile(r"변동\s*수량|기초수량|기말수량|취득방법\s*\|\s*취득방법")
# 규모
AMOUNT_ROWS = {"처분예정금액": re.compile(r"처분예정금액"),
               "취득예정금액": re.compile(r"취득예정금액|취득금액"),
               "배당금총액": re.compile(r"배당금\s*총액"),
               "사채발행총액": re.compile(r"권면.*총액|사채.*총액")}
NUM = re.compile(r"-?[\d,]+(?:\.\d+)?")


def cells_of(md: str) -> list[list[str]]:
    """markdown 표를 행 리스트로. 구분선·빈 행은 버린다."""
    out = []
    for line in (md or "").split("\n"):
        s = line.strip()
        if not s.startswith("|") or set(s) <= set("|- "):
            continue
        parts = [x.strip() for x in s.strip("|").split("|")]
        if parts and not all(p.startswith("열") for p in parts):
            out.append(parts)
    return out


# 타겟 문단이 끝나는 지점 — 다음 항목 머리글
PARA_STOP = re.compile(r"^\s*(※|\d+\s*\.|[가-힣]\s*\.|-\s*사외이사|-\s*감사)")


def extract_paragraphs(md: str) -> list[str]:
    """표에서 타겟 문단 본문을 뽑는다.

    DART 양식 표에서 `11. 기타 투자판단과 관련한 중요사항`은 **머리글 행**이고
    (모든 칸이 라벨을 반복한다) **본문은 바로 다음 행**에 통째로 들어 있다.
    머리글 행의 마지막 칸만 보면 라벨이 그대로 나와서 본문을 놓친다 — 실측으로
    배당 352건 전부가 이 꼴이라 처음에는 추출률이 0%였다.
    """
    out, rows = [], cells_of(md)
    i = 0
    while i < len(rows):
        parts = rows[i]
        if PARA_PAT.search(parts[0]):
            # (a) 한 행에 라벨 + 본문이 같이 있는 꼴. 본문이 **가운데 칸**에 오고 뒤에
            #     빈 칸이 붙는 양식이 있어 마지막 칸이 아니라 가장 긴 칸을 본다.
            body = max(parts[1:], key=len) if len(parts) > 1 else ""
            if len(body) > 30 and not PARA_PAT.search(body):
                out.append(body)
            # (b) 머리글 행 + 다음 행이 본문인 꼴
            j = i + 1
            while j < len(rows):
                nxt = rows[j]
                body = max(nxt, key=len)
                if PARA_STOP.search(nxt[0]) or PARA_PAT.search(nxt[0]):
                    break
                if len(body) > 30:
                    out.append(body)
                j += 1
            i = j
            continue
        i += 1
    return out


def to_num(s: str):
    m = NUM.search((s or "").replace(" ", ""))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def tone_score(text: str) -> dict:
    """불확실·부정 어휘 밀도. ADR-021 2-5의 목록이 전부다 — 결과를 보고 단어를 더하지 않는다."""
    t = text or ""
    words = len(t.split())
    if words < 20:                     # 문단이 너무 짧으면 비율이 튄다
        return {"TONE": np.nan, "TONE_어절수": words, "TONE_불확실": np.nan, "TONE_부정": np.nan}
    u = sum(t.count(w) for w in UNCERTAIN)
    n = sum(t.count(w) for w in NEGATIVE)
    return {"TONE": (u + n) / words * 100, "TONE_어절수": words,
            "TONE_불확실": u / words * 100, "TONE_부정": n / words * 100}


def parse_tables(rows_by_doc: dict, cat: dict, nm: dict) -> dict:
    """공시 1건의 표들에서 정형 필드를 뽑는다."""
    out = {}
    for rno, tables in rows_by_doc.items():
        c, name = cat.get(rno), nm.get(rno, "")
        r: dict = {"rcept_no": rno, "category": c, "report_nm": name}
        purpose_amt: dict[str, float] = {}
        method = refix = None
        discount = None
        buyback_purpose: list[str] = []
        amounts: dict[str, float] = {}
        for md in tables:
            is_holding = bool(HOLDING_HEADER.search(md))
            for parts in cells_of(md):
                lab = parts[0]
                joined = " | ".join(parts)
                # 자금조달 목적 — 금액이 있는 항목만
                if PURPOSE_ROW.search(lab) and len(parts) >= 3:
                    for key, token in PURPOSE_KIND:
                        if token in parts[1]:
                            v = to_num(parts[-1])
                            if v:
                                purpose_amt[key] = purpose_amt.get(key, 0.0) + v
                # 증자방식
                if METHOD_ROW.search(lab):
                    val = parts[-1]
                    for k in DP_METHOD:
                        if k.replace("제3자배정", "제3자") in val.replace(" ", ""):
                            method = k
                # 사채 자금용도(텍스트형)
                if PURPOSE_TEXT_ROW.search(lab) and len(parts) >= 2:
                    val = parts[-1]
                    for key, token in PURPOSE_KIND:
                        if token[:2] in val:
                            purpose_amt.setdefault(key, 0.0)
                            purpose_amt[key] += 1.0     # 금액이 없으면 존재만 표시
                # 리픽싱
                if REFIX_PAT.search(joined):
                    refix = True
                # 할인율
                m = DISCOUNT_PCT.search(joined)
                if m:
                    discount = float(m.group(1))
                elif PREMIUM.search(joined):
                    discount = -1.0
                elif DISCOUNT_NONE.search(joined) and discount is None:
                    discount = 0.0
                # 자기주식 목적 — **보유현황 표(상투 머리글)는 제외**
                if PURPOSE_BUYBACK.search(lab) and not is_holding and len(parts) >= 2:
                    buyback_purpose.append(parts[-1])
                # 금액
                for key, pat in AMOUNT_ROWS.items():
                    if pat.search(lab):
                        v = to_num(parts[-1])
                        if v and v > 0:
                            amounts[key] = max(amounts.get(key, 0.0), v)
        r["자금조달목적_금액"] = json.dumps(purpose_amt, ensure_ascii=False) if purpose_amt else ""
        r["자금조달목적_최대"] = (max(purpose_amt, key=purpose_amt.get) if purpose_amt else "")
        r["증자방식"] = method or ""
        r["리픽싱"] = bool(refix)
        r["할인율"] = discount if discount is not None else np.nan
        r["취득처분목적"] = " / ".join(dict.fromkeys(buyback_purpose))[:200]
        # 소각포함 — 보고서명이 소각결정이거나, 목적 행 값에 소각
        r["소각포함"] = bool(re.search(r"주식소각결정", name)) or any(
            "소각" in p for p in buyback_purpose)
        r["취득처분구분"] = ("처분" if "처분" in name else
                        "취득" if "취득" in name else
                        "소각" if "소각" in name else
                        "배당" if c == "배당" else "")
        for k, v in amounts.items():
            r[k] = v
        out[rno] = r
    return out


def dp_index(r: dict) -> tuple[float, int]:
    """ADR-021 2-3의 가점표 그대로. 반환 (DP, 결측항수)."""
    score, missing = 0.0, 0
    p = r.get("자금조달목적_최대") or ""
    if p:
        score += DP_PURPOSE.get(p, 0.0)
    else:
        missing += 1
    m = r.get("증자방식") or ""
    if m:
        score += DP_METHOD.get(m, 0.0)
    else:
        missing += 1
    d = r.get("할인율")
    if d is not None and d == d:
        score += DP_DISCOUNT_POS if d > 0 else (DP_DISCOUNT_NEG if d < 0 else 0.0)
    else:
        missing += 1
    if r.get("리픽싱"):
        score += DP_REFIX
    return float(np.clip(score, -1.0, 1.0)), missing


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="F2 공시 세부조건·텍스트 추출")
    ap.add_argument("--data")
    ap.add_argument("--limit", type=int)
    a = ap.parse_args(argv)

    root = C.find_root(a.data)
    print(f"데이터: {root}\n")

    fs = pd.read_csv(root / "meta" / "filings_selected.csv", dtype=str)
    fs = fs[(fs["is_correction"].str.lower() != "true") & (fs["rcept_dt"] <= ANALYSIS_END)]
    fs = fs[fs["category"].isin(TARGET_CATS)]
    if a.limit:
        fs = fs.head(a.limit)
    cat = dict(zip(fs["rcept_no"], fs["category"]))
    nm = dict(zip(fs["rcept_no"], fs["report_nm"]))
    tgt = set(cat)
    print(f"대상 공시 {len(tgt):,}건  " + ", ".join(
        f"{k} {v}" for k, v in fs["category"].value_counts().items()))

    # ---------------- 표 1회 스캔 ----------------
    print("\n[1/3] tables.jsonl 스캔 (2.1GB — 한 줄씩)")
    tbl = defaultdict(list)
    with open(root / "parsed" / "tables.jsonl", encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            r = d.get("rcept_no")
            if r in tgt:
                tbl[r].append(d.get("markdown") or "")
    print(f"  표가 있는 공시 {len(tbl):,} / {len(tgt):,}")
    rows = parse_tables(tbl, cat, nm)

    # ---------------- 섹션 1회 스캔 (타겟 문단만) ----------------
    print("[2/3] sections.jsonl 스캔 — 타겟 문단만")
    para = defaultdict(list)
    with open(root / "parsed" / "sections.jsonl", encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            r = d.get("rcept_no")
            if r not in tgt:
                continue
            title = (d.get("title") or "") + " " + (d.get("path") or "")
            txt = (d.get("text") or "").strip()
            if txt and PARA_PAT.search(title):
                para[r].append(txt)
    # 표 안의 "기타 투자판단과 관련한 중요사항"도 같은 문단이다 (머리글 + 다음 행 꼴)
    for r, mds in tbl.items():
        for md in mds:
            para[r].extend(extract_paragraphs(md))
    para = {r: v for r, v in para.items() if v}
    print(f"  타겟 문단이 있는 공시 {len(para):,} / {len(tgt):,}")

    # ---------------- 지수 계산 ----------------
    print("[3/3] DP · TONE 계산 (ADR-021 공식 그대로)")
    out = []
    for rno in tgt:
        r = rows.get(rno) or {"rcept_no": rno, "category": cat[rno], "report_nm": nm[rno]}
        text = "\n".join(dict.fromkeys(para.get(rno, [])))[:20000]
        r.update(tone_score(text))
        r["타겟문단_있음"] = bool(text)
        r["타겟문단_길이"] = len(text)
        if r.get("category") in ("증자감자", "사채발행"):
            dp, miss = dp_index(r)
            r["DP"], r["DP_결측항수"] = dp, miss
        else:
            r["DP"], r["DP_결측항수"] = np.nan, np.nan
        out.append(r)
    df = pd.DataFrame(out).sort_values(["category", "rcept_no"])

    dest = root / "meta" / "filing_terms.csv"
    df.to_csv(dest, index=False, encoding="utf-8-sig")

    # ---------------- 추출 성공률 ----------------
    print("\n" + "=" * 78)
    print("추출 성공률 — **못 뽑은 건 빈칸이고, 이 표를 결과와 함께 싣는다**")
    print("=" * 78)
    rate = {}
    for c, g in df.groupby("category"):
        r = {"n": len(g)}
        if c in ("증자감자", "사채발행"):
            r["자금조달목적"] = (g["자금조달목적_최대"].astype(str) != "").mean()
            r["증자방식"] = (g["증자방식"].astype(str) != "").mean()
            r["할인율"] = g["할인율"].notna().mean()
            r["리픽싱"] = g["리픽싱"].mean()
            r["DP_결측0항"] = (g["DP_결측항수"] == 0).mean()
        if c in ("자기주식", "배당"):
            r["소각포함"] = g["소각포함"].mean()
            r["취득처분목적"] = (g["취득처분목적"].astype(str) != "").mean()
        r["타겟문단"] = g["타겟문단_있음"].mean()
        r["TONE"] = g["TONE"].notna().mean()
        rate[c] = r
    rt = pd.DataFrame(rate).T
    print(rt.to_string(formatters={c: (lambda v: f"{v:.1%}" if pd.notna(v) else "-")
                                   for c in rt.columns if c != "n"}))

    print("\n분포 점검")
    cap = df[df["category"].isin(["증자감자", "사채발행"])]
    if len(cap):
        print(f"  DP: n={cap['DP'].notna().sum()}  평균 {cap['DP'].mean():+.3f}  "
              f"[{cap['DP'].min():+.2f}, {cap['DP'].max():+.2f}]")
        print("  자금조달목적 최대항: " + ", ".join(
            f"{k} {v}" for k, v in cap["자금조달목적_최대"].replace("", "(미추출)").value_counts().items()))
        print("  증자방식: " + ", ".join(
            f"{k} {v}" for k, v in cap["증자방식"].replace("", "(미추출)").value_counts().items()))
    pay = df[df["category"].isin(["자기주식", "배당"])]
    if len(pay):
        print(f"  소각포함: {int(pay['소각포함'].sum())} / {len(pay)} "
              f"({pay['소각포함'].mean():.1%})  "
              f"— 단순 키워드였다면 398/553(72%)이 양성이었다")
        print("  취득처분구분: " + ", ".join(
            f"{k} {v}" for k, v in pay["취득처분구분"].replace("", "(미분류)").value_counts().items()))
    print(f"  TONE: n={df['TONE'].notna().sum()}  평균 {df['TONE'].mean():.3f}  "
          f"(불확실 {df['TONE_불확실'].mean():.3f} / 부정 {df['TONE_부정'].mean():.3f})")

    json.dump({"실행일": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
               "대상": {k: int(v) for k, v in fs["category"].value_counts().items()},
               "추출성공률": {k: {kk: (float(vv) if vv == vv else None) for kk, vv in v.items()}
                         for k, v in rate.items()},
               "DP_가점표": {"목적": DP_PURPOSE, "증자방식": DP_METHOD,
                          "할인": [DP_DISCOUNT_POS, DP_DISCOUNT_NEG], "리픽싱": DP_REFIX},
               "어휘": {"불확실": list(UNCERTAIN), "부정": list(NEGATIVE)},
               "소각_판정규칙": "보고서명 주식소각결정 OR 취득/계약/처분목적 행 값에 소각 "
                           "(보유현황 표 머리글 '변동 수량/소각(-)'은 제외)",
               "근거": "ADR-021 · 철칙 5(원본 불변) · PR #48 스키마"},
              open(root / "meta" / "filing_terms_meta.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(f"\n저장: {dest}  ({dest.stat().st_size:,}B, {len(df):,}행)")
    return 0


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    raise SystemExit(main())
