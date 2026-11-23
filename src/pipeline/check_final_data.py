#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""공시 EZ 최종 자료 점검 — 원본(전체 목록·선별 CAR 엑셀)과 11개 유형 파싱 결과가 믿을 만한가.

이 스크립트가 답하는 질문
  - 키·날짜·중복·결측이 깨진 곳은 없는가?
  - 엑셀의 CAR가 다른 주가 자료로 다시 계산한 값과 맞는가? 아주 큰 값은 실제 주가와 맞는가?
  - 같은 날 공시가 같은 숫자를 나눠 갖는 경우, 원본 오류(다음 거래일 사건일)는 몇 건인가?
  - 파싱 결과의 채움률·검토 대기·값의 앞뒤(공급계약 매출 대비 비율) 일관성은?

쓰는 법
    python src/pipeline/check_final_data.py                 # 결과를 화면에
    python src/pipeline/check_final_data.py --md docs/analysis/최종자료-점검-20261123.md

준비물: `python src/pipeline/fetch_final_data.py`(최종 자료) · 리포의 research/datasets_200(재계산용 주가) ·
        opendart_11groups/results(파싱 결과)
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
for d in ("src/agent", "src/pipeline", "src/analysis"):
    sys.path.insert(0, str(REPO / d))

from final_data import WINDOWS, load  # noqa: E402

PARSED = REPO / "opendart_11groups" / "results"
SAMPLE, SEED = 3000, 20261123


def check_catalog(d) -> list[str]:
    c = d.catalog
    return [f"공시 {len(c):,}건 · 기업 {c.stock.nunique()}곳 · {c.date.min():%Y-%m-%d} ~ {c.date.max():%Y-%m-%d}",
            f"접수번호 중복 {int(c.receipt.duplicated().sum())} · 제목 빈칸 {int(c.title.fillna('').str.strip().eq('').sum())}"
            f" · 업종 빈칸 {int(c.sector.fillna('').eq('').sum())}",
            "연도별 " + " · ".join(f"{y} {n:,}" for y, n in c.date.dt.year.value_counts().sort_index().items())]


def check_car(d) -> list[str]:
    car = d.car
    out = [f"선별 {len(car):,}건 · 유형 그룹 {car.group.nunique()}개 · 당일 기준 상태 "
           + " · ".join(f"{k} {v:,}" for k, v in car.same_status.value_counts().items())]
    for w in WINDOWS:
        s = car[f"same_{w}"]
        out.append(f"{w}: 값 {s.notna().sum():,} · |CAR|>30%p {int((s.abs() > .30).sum())} · >50%p {int((s.abs() > .50).sum())}")
    b = car.dropna(subset=["same_[0,+1]"]).groupby(["stock", "date"]).size()
    out.append(f"같은 기업·같은 날 선별 공시 2건 이상: {int((b > 1).sum()):,}일, 공시 {int(b[b > 1].sum()):,}건 "
               "(그날 주가 하나를 같이 쓴다 — 순위에서는 한 줄로 묶는다)")
    wrong = int(car.next_status.eq("원본 오류: 다음 거래일 사건일이 당일과 같음").sum())
    out.append(f"원본 오류(다음 거래일 사건일 = 당일 사건일): {wrong}건 — 로더가 다음 거래일 값을 쓰지 않게 표시")
    return out


def check_recompute(d) -> list[str]:
    """시장조정모형(AR = R − Rm)으로 다시 계산해 엑셀(시장모형)과 비교. 모형이 달라 완전히 같지는 않다."""
    import datasets_200 as D2
    car = d.car[d.car.same_status.eq("계산 완료")].sample(min(SAMPLE, len(d.car)), random_state=SEED)
    px = D2.load_prices(car.stock.unique().tolist()).sort_values(["stock_code", "date"])
    px["ret"] = px.groupby("stock_code")["close"].pct_change()
    px.loc[px.halted, "ret"] = np.nan
    ix = D2.load_index("KOSPI").sort_values("date")
    ix["m"] = ix.close.pct_change()
    px = px.merge(ix[["date", "m"]], on="date", how="left")
    px["ar"] = px.ret - px.m
    cal = pd.Series(sorted(px.date.unique()))
    pos = {t: i for i, t in enumerate(cal)}
    by = {k: g.set_index("date")["ar"] for k, g in px.groupby("stock_code")}
    out = []
    first = car.date.map(lambda t: cal[cal >= t].iloc[0] if (cal >= t).any() else pd.NaT)
    out.append(f"사건일 = 접수일 이후 첫 거래일: {(first == car.same_day).mean():.1%}")
    for w, (a, b) in (("[0,+1]", (0, 1)), ("[-1,+1]", (-1, 1))):
        def madj(r):
            i = pos.get(r.same_day)
            if i is None or r.stock not in by:
                return np.nan
            days = cal[max(0, i + a): i + b + 1]
            return by[r.stock].reindex(days).sum(min_count=len(days)) if len(days) == b - a + 1 else np.nan
        re_, fin = car.apply(madj, axis=1), car[f"same_{w}"]
        m = re_.notna() & fin.notna()
        diff = (fin[m] - re_[m]).abs()
        out.append(f"{w} 재계산 비교 n={m.sum():,}: 상관 {fin[m].corr(re_[m]):.3f} · 방향 일치 "
                   f"{(np.sign(fin[m]) == np.sign(re_[m])).mean():.1%} · 차이 중앙값 {diff.median() * 100:.2f}%p")
    return out


def check_parsed() -> list[str]:
    if not (PARSED / "summary.csv").exists():
        return ["파싱 결과(opendart_11groups/results)가 없어 건너뜀"]
    s = pd.read_csv(PARSED / "summary.csv")
    tot = s[s.group_code.eq("ALL")].iloc[0]
    out = [f"11개 유형 {int(tot.total):,}건 · 구조화 {int(tot.structured):,} ({tot.structured / tot.total:.1%}) · "
           f"일부만 {int(tot.partial):,} · 검토 대기 {int(tot.review_queue):,} · 근거 없음 {int(tot.no_evidence)}"]
    rv = pd.read_csv(PARSED / "review.csv", dtype=str)
    out.append("검토 대기 사유 " + " · ".join(f"{k} {v}" for k, v in rv.review_code.value_counts().head(4).items()))
    cov = pd.read_csv(PARSED / "field_coverage.csv")
    cov = cov[~cov.field_id.str.startswith("event_")]
    low = cov[cov.observed_receipts / cov.total_receipts < .5]
    out.append("채움률 50% 미만 항목 " + " · ".join(f"{r.group_code}.{r.field_id} {r.observed_receipts}/{r.total_receipts}"
                                            for r in low.itertuples()))
    t = pd.read_csv(PARSED / "h04_contract_features.csv", dtype=str, keep_default_na=False)
    r = pd.to_numeric(t.reported_sales_ratio_pct, errors="coerce")
    c = pd.to_numeric(t.calculated_sales_ratio_pct, errors="coerce")
    m = r.notna() & c.notna()
    rel = (r - c).abs() / r.abs().clip(lower=1e-9)
    out.append(f"공급계약 매출 대비 비율(공시값 vs 금액÷매출) {m.sum():,}건: 1% 이내 {(rel[m] <= .01).mean():.1%} · "
               f"10% 넘게 다름 {int((rel[m] > .10).sum())}건")
    bad = 0
    with gzip.open(PARSED / "agent_input.jsonl.gz", "rt", encoding="utf-8") as f:
        for line in f:
            fs = {x["field_id"]: x.get("value") for x in json.loads(line)["fields"]
                  if x.get("snapshot_role") in (None, "current", "after")}
            st, en = fs.get("contract_start") or "", fs.get("contract_end") or ""
            bad += len(st) == len(en) == 10 and en < st
    out.append(f"계약 종료일 < 시작일: {bad}건")
    return out


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--md", type=Path, help="결과를 이 마크다운 파일 '실측' 절에 쓴다")
    a = ap.parse_args(argv)
    d = load()
    sections = {"전체 공시 목록": check_catalog(d), "선별 CAR 엑셀": check_car(d),
                "다른 주가 자료로 재계산": check_recompute(d), "11개 유형 파싱": check_parsed()}
    text = "\n".join(f"\n### {k}\n" + "\n".join(f"- {x}" for x in v) for k, v in sections.items())
    print(text)
    if a.md:
        a.md.parent.mkdir(parents=True, exist_ok=True)
        a.md.write_text(a.md.read_text(encoding="utf-8").split("<!-- 실측 -->")[0] + "<!-- 실측 -->\n" + text + "\n"
                        if a.md.exists() else text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
