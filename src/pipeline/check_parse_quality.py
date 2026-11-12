#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""파싱 품질 점검 — 재파싱이 제대로 됐는지 누구나 확인할 수 있게.

이 스크립트가 답하는 질문
  - 재파싱 결과가 수정 전보다 나아졌나? 계정별로 얼마나?
  - 2026-11-12에 고친 버그 6종이 되살아나지 않았나?

필요한 파일 (둘 다 `fetch_data.py --set small`에 들어 있다)
  parsed/validation.csv      파싱 수치 대조 결과
  meta/financials_api.csv    재무제표 API 값 (연결/별도 구분용)

쓰는 법
  python src/pipeline/check_parse_quality.py
  python src/pipeline/check_parse_quality.py --data "G:/내 드라이브/DArtB_공시데이터"
  python src/pipeline/check_parse_quality.py --save-baseline   # 현재 수치를 기준선으로 저장

종료코드
  0  기준선과 같거나 나아졌다
  1  어느 계정이든 일치율이 기준선보다 1%p 이상 떨어졌다 (또는 버그 재발 징후)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import pandas as pd

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = Path(__file__).resolve().parent
BASELINE = HERE / "parse_quality_baseline.json"
ENC = "utf-8-sig"
ACCOUNTS = ["매출액", "영업이익", "당기순이익", "자산총계", "부채총계", "자본총계"]
NI_NAMES = ["당기순이익", "당기순이익(손실)", "분기순이익", "반기순이익",
            "분기순이익(손실)", "반기순이익(손실)"]


def find_data(given: str | None) -> Path:
    for cand in [given, os.environ.get("DARTB_DATA"),
                 "data/DArtB_공시데이터", "/opt/dartb/DArtB_공시데이터"]:
        if cand and (Path(cand) / "parsed" / "validation.csv").exists():
            return Path(cand)
    raise SystemExit(
        "validation.csv를 못 찾았어요. --data 로 데이터 폴더를 지정하거나\n"
        "  python src/pipeline/fetch_data.py --set small\n"
        "로 먼저 받아 주세요.")


def num(x) -> float | None:
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return None


def match_rates(v: pd.DataFrame) -> dict:
    """계정별 일치율. 분모는 대조가 가능했던 건(일치+불일치)이다."""
    out = {}
    for acc in ACCOUNTS:
        m = v[v["account"] == acc]
        cmp_ = m[m["status"].isin(["일치", "불일치"])]
        if cmp_.empty:
            continue
        ok = int((cmp_["status"] == "일치").sum())
        out[acc] = {"일치": ok, "대조": len(cmp_),
                    "일치율": round(100 * ok / len(cmp_), 1),
                    "파싱_없음": int((m["status"] == "파싱_없음").sum())}
    return out


def separate_basis_hits(v: pd.DataFrame, fin: pd.DataFrame) -> dict:
    """불일치 중 '별도(OFS) 값을 집은' 건수. 버그 1·2·6이 되살아났는지 본다."""
    f = fin.copy()
    f["_nm"] = f["account_nm"].astype(str).str.replace(r"\s", "", regex=True)
    f = f[f["_nm"].isin(NI_NAMES)]
    for c in ("thstrm_amount", "frmtrm_amount", "bfefrmtrm_amount"):
        if c in f:
            f["_" + c] = f[c].map(num)
    cols = [c for c in ("_thstrm_amount", "_frmtrm_amount", "_bfefrmtrm_amount") if c in f]
    by_doc = {k: g for k, g in f.groupby("rcept_no")}
    res = {"별도값": 0, "무관한값": 0, "전기값": 0, "검사한_불일치": 0}
    mis = v[(v["account"] == "당기순이익") & (v["status"] == "불일치")]
    for _, r in mis.iterrows():
        p = num(r["parsed_value"])
        g = by_doc.get(r["rcept_no"])
        if p is None or g is None or g.empty:
            continue
        res["검사한_불일치"] += 1
        tol = max(abs(p) * 0.001, 1.0)
        tagged = None
        for c in cols:
            h = g[(g[c].notna()) & ((g[c] - p).abs() <= tol)]
            if len(h):
                divs = set(h["fs_div"].dropna())
                if divs == {"OFS"}:
                    tagged = "별도값"
                elif c != "_thstrm_amount":
                    tagged = "전기값"
                break
        res[tagged or "무관한값"] += 1
    return res


def add_basis(v: pd.DataFrame, fin: pd.DataFrame) -> tuple[pd.DataFrame, bool]:
    """각 행이 '같은 공시'와 비교됐는지 '정정 재작성본'과 비교됐는지 표시한다.

    DART API는 한 사업연도·보고서에 대해 **마지막 정정 수치 하나만** 준다. 그래서
    원문 표(공시 시점)와 재작성본(정정 시점)을 비교하는 일이 생기고, 값이 달라도
    파서 잘못이 아니다. 예: 고려아연 20230309000731(2023-03 공시)의 API 상대는
    20260813001663(2026-08 정정)이며, 양쪽 모두 자산=부채+자본이 성립했다.

    `validation.csv`에 `대조기준` 열이 있으면 그대로 쓰고(2026-11-12 이후 validate),
    없으면 `financials_api.csv`에 그 접수번호가 있는지로 되살린다. 두 번째 반환값은
    "열이 이미 있었나"다 — 없으면 추정했다고 알려 줘야 한다.
    """
    if "대조기준" in v.columns:
        return v, True
    if fin.empty or "rcept_no" not in fin.columns:
        return v, False
    have = set(fin["rcept_no"].dropna())
    v = v.copy()
    v["대조기준"] = v["rcept_no"].map(
        lambda r: "같은공시" if r in have else "정정비교")
    return v, False


def basis_report(v: pd.DataFrame, had_col: bool) -> None:
    """같은 공시 비교와 정정 재작성 비교를 나눠 출력한다."""
    both = v[v["status"].isin(["일치", "불일치"])]
    if "대조기준" not in both.columns or both.empty:
        return
    print()
    print("대조 상대가 같은 공시인가  — 정정 재작성 효과를 파서 오류와 분리한다")
    if not had_col:
        print("  (validation.csv에 열이 없어 financials_api.csv로 되살린 값입니다)")
    LAB = {"같은공시": "같은 공시끼리 비교 (= 파서 정확도)",
           "정정비교": "정정 재작성본과 비교 (값이 달라도 파서 잘못 아님)"}
    for b in ("같은공시", "정정비교"):
        g = both[both["대조기준"] == b]
        if g.empty:
            continue
        ok = int((g["status"] == "일치").sum())
        print(f"  {LAB[b]}")
        print(f"    {len(g):,}건 중 {ok:,}건 일치 → {100 * ok / len(g):.1f}%"
              f"   (불일치 {len(g) - ok:,}건)")
    print("  ※ 한쪽만 분모에서 빼면 안 된다 — 정정비교 중에도 값이 맞는 건이 훨씬 많다.")
    print("     발표에서는 '전체 N건 기준 X%'와 '같은 공시 기준 Y%'를 함께 말한다.")


def unit_scale_hits(v: pd.DataFrame) -> int:
    """파싱값이 API값의 10·100·1000·1e6배인 불일치 건수. 버그 4(단위 배수)를 본다."""
    n = 0
    for _, r in v[v["status"] == "불일치"].iterrows():
        p = num(r["parsed_value"])
        if not p:
            continue
        for s in str(r.get("api_values", "")).split("|"):
            a = num(s)
            if not a:
                continue
            for k in (10, 100, 1000, 1e4, 1e6):
                if abs(abs(p / a) - k) < k * 0.01 or abs(abs(a / p) - k) < k * 0.01:
                    n += 1
                    break
            else:
                continue
            break
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="파싱 품질 점검")
    ap.add_argument("--data", help="데이터 폴더 (기본: DARTB_DATA 또는 data/DArtB_공시데이터)")
    ap.add_argument("--save-baseline", action="store_true", help="현재 수치를 기준선으로 저장")
    ap.add_argument("--note", default="", help="기준선에 남길 설명 (어느 파싱 결과인지)")
    a = ap.parse_args(argv)

    data = find_data(a.data)
    v = pd.read_csv(data / "parsed" / "validation.csv", dtype=str, encoding=ENC)
    fin_p = data / "meta" / "financials_api.csv"
    fin = pd.read_csv(fin_p, dtype=str, encoding=ENC).fillna("") if fin_p.exists() else pd.DataFrame()

    print(f"데이터: {data}")
    print(f"validation.csv {len(v):,}행\n")

    v, had_basis = add_basis(v, fin)
    cur = match_rates(v)
    base = json.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.exists() else {}
    base_rates = base.get("계정별", {})

    print("계정별 일치율 (분모 = 일치+불일치)")
    print(f"  {'계정':<8}{'일치율':>8}{'기준선':>9}{'변화':>9}   {'대조':>6} {'파싱없음':>8}")
    worse = []
    for acc in ACCOUNTS:
        c = cur.get(acc)
        if not c:
            continue
        b = base_rates.get(acc, {}).get("일치율")
        if b is None:
            delta = "   (없음)"
        else:
            d = c["일치율"] - b
            delta = f"{d:+8.1f}p"
            if d <= -1.0:
                worse.append((acc, b, c["일치율"]))
        bs = f"{b:8.1f}" if b is not None else "       -"
        print(f"  {acc:<8}{c['일치율']:7.1f}%{bs}{delta}   {c['대조']:6,} {c['파싱_없음']:8,}")

    tot = v[v["status"].isin(["일치", "불일치"])]
    if len(tot):
        rate = 100 * (tot["status"] == "일치").mean()
        bt = base.get("전체_일치율")
        print(f"\n  전체 {rate:.1f}%  (대조 {len(tot):,}건)"
              + (f"  기준선 {bt:.1f}%  {rate - bt:+.1f}p" if bt is not None else ""))

    basis_report(v, had_basis)

    flags, goals = [], []
    if not fin.empty:
        sep = separate_basis_hits(v, fin)
        bs = base.get("당기순이익_불일치_정체", {})
        print("\n당기순이익 불일치의 정체  — 버그 1·2·6(연결/별도 혼동) 재발 검사")
        for k in ("별도값", "전기값", "무관한값"):
            b = bs.get(k)
            print(f"  {k:<8}{sep[k]:5,}건" + (f"   기준선 {b:,}건  {sep[k] - b:+,}" if b is not None else ""))
        b_sep = bs.get("별도값")
        if b_sep is not None:
            if sep["별도값"] > b_sep:
                flags.append(f"별도(OFS) 값을 집은 건이 {sep['별도값']}건 — 기준선 {b_sep}건보다 늘었다")
            elif sep["별도값"] > max(b_sep * 0.2, 5):
                goals.append(f"별도(OFS) 값을 집은 건 {sep['별도값']}건 — 목표는 기준선 {b_sep}건의 20%({max(int(b_sep * 0.2), 5)}건) 이하")
    else:
        print(f"\n(meta/financials_api.csv가 없어 연결/별도 검사를 건너뜁니다: {fin_p})")

    u = unit_scale_hits(v)
    bu = base.get("단위배수_의심")
    print("\n단위 자릿수 의심  — 버그 4(단위 배수) 재발 검사")
    print(f"  파싱값이 API값의 10·100·1000·1e4·1e6배인 불일치: {u:,}건"
          + (f"   기준선 {bu:,}건" if bu is not None else ""))
    if bu is not None and u > bu:
        flags.append(f"단위 자릿수 의심이 {u}건 — 기준선 {bu}건보다 많다")

    if a.save_baseline:
        snap = {"기준일": pd.Timestamp.now().strftime("%Y-%m-%d"),
                "설명": a.note or "(설명 없음 — --note 로 어느 파싱 결과인지 남기세요)",
                "validation_행수": int(len(v)), "계정별": cur,
                "전체_일치율": round(rate, 1) if len(tot) else None,
                "단위배수_의심": u}
        # 같은 공시끼리 비교한 것만 모은 일치율 = 파서 정확도. 정정 재작성 효과가 섞이지 않는다.
        if "대조기준" in tot.columns:
            same = tot[tot["대조기준"] == "같은공시"]
            if len(same):
                snap["같은공시_일치율"] = round(100 * (same["status"] == "일치").mean(), 1)
                snap["같은공시_대조"] = int(len(same))
        if not fin.empty:
            snap["당기순이익_불일치_정체"] = sep
        BASELINE.write_text(json.dumps(snap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"\n기준선을 저장했습니다: {BASELINE}")
        return 0

    print()
    # 기준선과 건수가 똑같으면 기준선을 만든 그 산출물을 보고 있다는 뜻이다
    same = bool(base_rates) and all(
        cur.get(k, {}).get("일치") == b.get("일치") and cur.get(k, {}).get("대조") == b.get("대조")
        for k, b in base_rates.items())
    if worse:
        for acc, b, c in worse:
            print(f"[회귀] {acc} 일치율이 {b:.1f}% → {c:.1f}% 로 떨어졌습니다.")
    for f_ in flags:
        print(f"[회귀] {f_}")
    if worse or flags:
        print()
        print("기준선보다 나빠졌습니다. research/parsing/ 분석 문서를 참고하세요.")
        return 1
    if same:
        print("기준선과 건수가 완전히 같습니다 — 기준선을 만든 그 산출물을 보고 있습니다.")
        print(f"  기준선: {base.get('설명', base.get('기준일', '설명 없음'))}")
        if goals:
            print("  재파싱했는데 이 메시지가 나오면 새 parsed/를 받았는지 확인하세요"
                  " (python src/pipeline/fetch_data.py --set small).")
            for g in goals:
                print(f"  남은 목표: {g}")
        return 0
    for g in goals:
        print(f"[목표 미달] {g}")
    if goals:
        print()
        print("회귀는 없지만 고친 버그의 효과가 기대만큼 나오지 않았습니다.")
        return 0
    print("회귀 없음. 고친 버그의 재발 징후도 없습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
