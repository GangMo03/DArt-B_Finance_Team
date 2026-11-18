#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""유상증자 공시에서 **할인율**과 **희석률**을 뽑는다.

이 스크립트가 답하는 질문: 유상증자가 주주에게 얼마나 불리한 조건이었나?
같은 "유상증자 공시"라도 **기준주가보다 30% 싸게 20% 희석**하는 건과
**시가로 2% 희석**하는 건은 다른 사건이다. 지금 `events_base.csv`에는 그 구분이
없고 하위유형 "유상증자" 하나로 묶여 있다.

  할인율 = 1 − 신주 발행가액 / 기준주가        (공시에 직접 적힌 값도 함께 뽑는다)
  희석률 = 신주 수 / 증자 전 발행주식총수

**원본을 고치지 않는다**(철칙 5). `meta/events_base.csv`는 그대로 두고
`meta/rights_offer_terms.csv`를 새로 쓴다. 조인 키는 `rcept_no`다.

    python src/pipeline/extract_rights_terms.py              # 전체
    python src/pipeline/extract_rights_terms.py --limit 20   # 앞 20건만 (시험)

읽는 것: `meta/events_base.csv`(대상 선정) · `parsed/tables.jsonl`(2.1GB, 한 번 훑는다)
쓰는 것: `meta/rights_offer_terms.csv` + 추출 실패율 요약(표준출력)
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "analysis"))

RCEPT_IN_LINE = re.compile(r'"rcept_no":\s*"(\d{14})"')
NUM = re.compile(r"-?[\d,]+(?:\.\d+)?")

# 행 제목 패턴 — 실제 공시 189건의 표에서 확인한 배치다.
#
#   | 1. 신주의 종류와 수      | 보통주식 (주) | 1,045,430  |
#   | 3. 증자전 발행주식총수 (주) | 보통주식 (주) | 19,863,158 |
#   | 6. 신주 발행가액         | 보통주식 (원) | 504,333    |
#   | 7. 기준주가             | 보통주식 (원) | 504,333    |
#   | 7-2. 기준주가에 대한 할인율 또는 할증율 (%) | (제목 반복) | - |
#
# 즉 **첫 칸이 제목, 둘째 칸이 주식 종류, 그 뒤가 값**이다. 종류주식·기타주식 행은
# 건너뛰고 보통주 행만 쓴다. (label, 둘째 칸 조건, 제목에 있으면 건너뛸 말)
FIELDS = {
    "new_shares":     (r"신주의\s*종류와\s*수",      r"보통주", None),
    "shares_before":  (r"증자전\s*발행주식총수",       r"보통주", None),
    "offer_price":    (r"신주\s*발행가액",           r"보통주", r"산정|근거|방법"),
    "base_price":     (r"기준주가",                 r"보통주", r"산정|근거|방법|할인|할증"),
    "discount_disclosed": (r"기준주가에\s*대한\s*할인율|할인율\s*또는\s*할증", None, r"산정\s*근거"),
}

# 타당 범위 — 벗어나면 **버리지 않고 notes에 표시**한다
DILUTION_MAX = 2.0


def form_of(report_nm: str) -> str:
    """양식 구분. **이 구분이 값의 의미를 바꾼다.**

    `주요사항보고서(유상증자결정)`은 그 기업 자신의 증자다 — 할인율·희석률이
    모회사 주주의 희석을 그대로 뜻한다.
    `유상증자결정(종속회사의주요경영사항)`은 **해외·종속회사의 증자**를 모회사가
    알리는 공시다. 표의 신주 수·증자전 주식총수가 **종속회사 것**이라
    (증자전 100주짜리도 있다) 모회사 주주의 희석률로 쓸 수 없다.
    """
    nm = str(report_nm)
    if "종속회사" in nm or "자회사" in nm:
        return "종속회사"
    if "주요사항보고서" in nm:
        return "주요사항보고서"
    return "기타"


def cells_of(md: str) -> list[list[str]]:
    """마크다운 표 -> 행별 칸 목록. 구분선(---)은 버린다."""
    out = []
    for line in str(md or "").splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cols = [c.strip() for c in line.strip("|").split("|")]
        if cols and not all(set(c) <= set("-: ") for c in cols):
            out.append(cols)
    return out


def num(text: str):
    """칸에서 첫 숫자. 콤마를 떼고 float로. 숫자가 없으면 None."""
    m = NUM.search(str(text).replace(" ", ""))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def pick(rows: list[list[str]], label: str, kind: str | None, skip: str | None):
    """**첫 칸이 제목, 둘째 칸이 주식 종류, 그 뒤가 값**인 행에서 값을 뽑는다.

    `kind`를 주면 둘째 칸이 그것(보통주)이어야 한다 — 종류주식 행의 값을 집지
    않으려는 것이다. `skip`에 걸리는 제목(산정방법·할인율 산정근거 등)은 건너뛴다.
    """
    lab = re.compile(label)
    want = re.compile(kind) if kind else None
    bad = re.compile(skip) if skip else None
    for cols in rows:
        if not cols:
            continue
        head = cols[0]
        if not lab.search(head) or (bad and bad.search(head)):
            continue
        rest = cols[1:]
        if want:
            if not rest or not want.search(rest[0]):
                continue              # 종류주식·기타주식 행
            rest = rest[1:]
        else:
            # 제목이 두 칸에 반복되는 형식(`| 7-2. … | 7-2. … | 값 |`)
            if rest and lab.search(rest[0]):
                rest = rest[1:]
        for c in rest:
            v = num(c)
            if v is not None:
                return v
    return None


def extract(tables: list[str]) -> dict:
    """한 공시의 표에서 값을 뽑는다.

    **정정표를 뒤로 미룬다.** `정정전/정정후` 두 열이 있는 표에서 값을 집으면
    어느 시점 값인지 알 수 없다. 정정이 아닌 표를 먼저 보고, 없을 때만 정정표를 쓴다.
    """
    clean = [md for md in tables if "정정전" not in str(md)]
    dirty = [md for md in tables if "정정전" in str(md)]
    got = {}
    for key, (label, kind, skip) in FIELDS.items():
        got[key] = None
        for group in (clean, dirty):
            rows = [r for md in group for r in cells_of(md)]
            v = pick(rows, label, kind, skip)
            if v is not None:
                got[key] = v
                break
    return got


def find_root(arg: str | None) -> Path:
    from paths import data_dir
    root = Path(arg) if arg else Path(data_dir())
    if not (root / "meta").exists() and (root / "DArtB_공시데이터" / "meta").exists():
        root = root / "DArtB_공시데이터"
    return root


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="유상증자 할인율·희석률 추출")
    ap.add_argument("--data", help="데이터 폴더 (기본: DARTB_DATA 또는 data/DArtB_공시데이터)")
    ap.add_argument("--out", help="출력 CSV (기본: <데이터>/meta/rights_offer_terms.csv)")
    ap.add_argument("--limit", type=int, help="대상 공시 수 제한 (시험용)")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    root = find_root(a.data)
    eb, tb = root / "meta" / "events_base.csv", root / "parsed" / "tables.jsonl"
    for p in (eb, tb):
        if not p.exists():
            raise SystemExit(f"없습니다: {p}\n  python src/pipeline/fetch_data.py --set full")

    with open(eb, encoding="utf-8-sig") as f:
        events = [r for r in csv.DictReader(f) if r.get("subtype") == "유상증자"]
    if a.limit:
        events = events[: a.limit]
    want = {r["rcept_no"]: r for r in events}
    print(f"대상 유상증자 공시 {len(want)}건 (events_base.csv 하위유형 유상증자)")

    # tables.jsonl을 한 번 훑으며 대상 공시의 표만 모은다.
    # 2.1GB·줄마다 json.loads를 하면 몇 분이 걸려서, 접수번호를 정규식으로 먼저 본다.
    by_id: dict[str, list[str]] = {k: [] for k in want}
    seen = 0
    with open(tb, encoding="utf-8") as f:
        for line in f:
            m = RCEPT_IN_LINE.search(line, 0, 200)
            if not m or m.group(1) not in by_id:
                continue
            seen += 1
            by_id[m.group(1)].append(json.loads(line).get("markdown") or "")
    print(f"표 {seen:,}개 수집 / 표가 있는 공시 {sum(1 for v in by_id.values() if v)}건")

    out_rows = []
    fail = {k: 0 for k in ("표없음", "신주수", "증자전주식수", "발행가", "기준주가")}
    for rno, ev in want.items():
        g = extract(by_id[rno])
        price = g["offer_price"]
        dilution = (g["new_shares"] / g["shares_before"]
                    if g["new_shares"] and g["shares_before"] else None)
        disc_calc = (1 - price / g["base_price"]) if price and g["base_price"] else None
        disc_disc = (g["discount_disclosed"] / 100
                     if g["discount_disclosed"] is not None else None)

        notes = []
        if not by_id[rno]:
            fail["표없음"] += 1
            notes.append("표없음")
        if g["new_shares"] is None:
            fail["신주수"] += 1
        if g["shares_before"] is None:
            fail["증자전주식수"] += 1
        if price is None:
            fail["발행가"] += 1
        if g["base_price"] is None:
            fail["기준주가"] += 1
        if dilution is not None and not (0 < dilution <= DILUTION_MAX):
            notes.append(f"희석률 범위밖({dilution:.2f})")
        if disc_calc is not None and not (-1 < disc_calc < 1):
            notes.append(f"계산할인율 범위밖({disc_calc:.2f})")
        if (disc_calc is not None and disc_disc is not None
                and abs(disc_calc - disc_disc) > 0.05):
            # 공시 칸 이름이 "기준주가에 대한 **할인율 또는 할증율**"이다. 할증인데
            # 부호 없이 적은 공시가 있어서, 우리가 할인으로 읽으면 부호가 뒤집힌다.
            # 두 값의 크기가 같고 부호만 반대면 그 경우로 본다 — 계산값 쪽이 맞다.
            # 실제 사례: SK하이닉스 20260710000008(발행가 2,249,751 > 기준주가
            # 2,190,229 -> 2.7% 할증인데 공시 칸에는 2.7로 적혀 있다).
            if disc_calc < 0 < disc_disc and abs(disc_calc + disc_disc) < 0.01:
                notes.append(f"할증으로 보임 — 공시 칸이 부호 없이 {disc_disc:.1%}로 적혔고 "
                             f"발행가가 기준주가보다 높다. 계산값 {disc_calc:.1%}가 맞는 방향")
            else:
                notes.append(f"할인율 공시-계산 차이({disc_disc:.1%} vs {disc_calc:.1%})")

        out_rows.append({
            "rcept_no": rno,
            "form": form_of(ev.get("report_nm", "")),
            "corp_code": ev["corp_code"],
            "corp_name": ev["corp_name"],
            "rcept_dt": ev["rcept_dt"],
            "offer_type": ev.get("offer_type", ""),
            "is_correction": ev.get("is_correction", ""),
            "subsidiary_report": ev.get("subsidiary_report", ""),
            "new_shares": g["new_shares"],
            "shares_before": g["shares_before"],
            "offer_price": price,
            "offer_price_kind": "보통주" if price is not None else "",
            "base_price": g["base_price"],
            "discount_rate_disclosed": round(disc_disc, 6) if disc_disc is not None else "",
            "discount_rate_computed": round(disc_calc, 6) if disc_calc is not None else "",
            "dilution_rate": round(dilution, 6) if dilution is not None else "",
            "notes": "; ".join(notes),
        })

    out = Path(a.out) if a.out else root / "meta" / "rights_offer_terms.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        w.writeheader()
        w.writerows(out_rows)

    n = len(out_rows)
    print(f"\n-> {out}")
    print(f"\n추출 결과 ({n}건)")
    print(f"{'열':26}{'성공':>6}{'실패':>6}{'실패율':>8}")
    for col in ("dilution_rate", "discount_rate_disclosed", "discount_rate_computed"):
        ok = sum(1 for r in out_rows if r[col] != "")
        print(f"{col:26}{ok:6}{n - ok:6}{(n - ok) / n * 100:7.1f}%")
    any_disc = sum(1 for r in out_rows
                   if r["discount_rate_disclosed"] != "" or r["discount_rate_computed"] != "")
    print(f"{'할인율(둘 중 하나라도)':26}{any_disc:6}{n - any_disc:6}{(n - any_disc) / n * 100:7.1f}%")
    print("\n개별 입력값 실패 건수:", {k: v for k, v in fail.items() if v})

    # **양식별로 나눠 본다.** 종속회사 양식의 주식 수는 종속회사 것이라
    # 모회사 주주의 희석률이 아니다 — 성공률을 합쳐 보면 해석을 틀린다.
    print("\n양식별 (분석에 쓸 수 있는 것은 주요사항보고서다)")
    print(f"{'양식':16}{'건수':>5}{'희석률':>8}{'할인율':>8}{'검토표시':>9}")
    for fm in sorted({r["form"] for r in out_rows}):
        sub = [r for r in out_rows if r["form"] == fm]
        dil = sum(1 for r in sub if r["dilution_rate"] != "")
        dsc = sum(1 for r in sub if r["discount_rate_disclosed"] != ""
                  or r["discount_rate_computed"] != "")
        flg = sum(1 for r in sub if r["notes"])
        print(f"{fm:16}{len(sub):5}{dil:8}{dsc:8}{flg:9}")

    import statistics
    main_form = [r for r in out_rows if r["form"] == "주요사항보고서"]
    usable = [r for r in main_form
              if r["dilution_rate"] != "" and 0 < float(r["dilution_rate"]) <= DILUTION_MAX]
    if usable:
        dl = sorted(float(r["dilution_rate"]) for r in usable)
        print(f"\n분석 후보 (주요사항보고서 + 희석률 정상범위) {len(usable)}건")
        print(f"  희석률 중앙값 {statistics.median(dl):.1%} / "
              f"10~90분위 {dl[len(dl) // 10]:.1%}~{dl[len(dl) * 9 // 10]:.1%}")
        dd = sorted(float(r["discount_rate_disclosed"] or r["discount_rate_computed"])
                    for r in main_form
                    if r["discount_rate_disclosed"] != "" or r["discount_rate_computed"] != "")
        if dd:
            print(f"  할인율 {len(dd)}건: 중앙값 {statistics.median(dd):.1%} / "
                  f"범위 {min(dd):.1%}~{max(dd):.1%}")
        print("  -> ADR-018 조건별 회귀의 후보 변수. 표본이 30건을 넘는지 먼저 본다")

    flagged = [r for r in out_rows if r["notes"]]
    print(f"검토 표시(notes) {len(flagged)}건")
    for r in flagged[:6]:
        print(f"  {r['rcept_no']} {r['corp_name'][:12]:12} {r['notes'][:70]}")

    both = [r for r in out_rows
            if r["discount_rate_disclosed"] != "" and r["discount_rate_computed"] != ""]
    if both:
        agree = sum(1 for r in both
                    if abs(r["discount_rate_disclosed"] - r["discount_rate_computed"]) <= 0.05)
        print(f"\n공시 할인율 - 계산 할인율 대조: {len(both)}건 중 {agree}건 일치(+-5%p)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
