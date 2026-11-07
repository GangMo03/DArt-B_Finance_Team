#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
미래 정보 누수·분석 설계 점검기

이 스크립트가 답하는 질문
  - 분석에 그 시점 이후에 공개된 정보가 섞이지 않았나? (철칙 1)
  - 학습/검증 기간이 실제로 분리됐나? 겹치는 이벤트가 표시됐나?
  - 사후 관측이 덜 끝난 이벤트의 장기 창 수치가 섞이지 않았나?

왜 스크립트로 고정하나
  누수는 결과를 좋아 보이게 만들고, 발표 질의응답에서 연구 전체를 무너뜨린다.
  사람 눈으로 체크리스트를 훑는 방식은 바쁠 때 가장 먼저 생략된다. 통과/실패가
  종료코드로 나와야 분석 결과를 쓰기 전에 막을 수 있다.

사용 예
  python eval/leakage_check.py --events data/processed/events_with_metrics.parquet \
                               --cars data/processed/cars.parquet \
                               --train-end 2025-12-31 --test-start 2026-01-01
  python eval/leakage_check.py --src src/analysis            # 코드 패턴만 점검

점검 결과
  PASS 통과 / FAIL 문제 발견(종료코드 1) / SKIP 입력이 없어 확인 못 함
  SKIP도 '확인했다'가 아니다. 분석 결과를 보고하기 전에 SKIP이 없어야 한다.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import pandas as pd

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

RESULTS: list[tuple[str, str, str]] = []     # (상태, 점검명, 설명)


def record(status: str, name: str, detail: str) -> None:
    RESULTS.append((status, name, detail))


def read_table(path: str | None) -> pd.DataFrame | None:
    """키는 문자열로 읽는다 — 앞자리 0이 사라지면 조인이 조용히 깨진다."""
    if not path:
        return None
    p = Path(path)
    if not p.exists():
        return None
    keys = {"corp_code": str, "stock_code": str, "rcept_no": str, "chain_root": str}
    if p.suffix == ".parquet":
        df = pd.read_parquet(p)
        for k in keys:
            if k in df.columns:
                df[k] = df[k].astype(str)
        return df
    return pd.read_csv(p, dtype=keys, encoding="utf-8-sig")


# ---------------------------------------------------------------------------
# 1. 재무 변수 시점 — 이 프로젝트에서 가장 흔하고 치명적인 누수
# ---------------------------------------------------------------------------
def check_as_of(ev: pd.DataFrame | None) -> None:
    name = "재무 변수 시점 (available_from < event_date)"
    if ev is None:
        return record("SKIP", name, "--events 미지정")
    need = {"event_date", "available_from"}
    if not need <= set(ev.columns):
        return record("SKIP", name, f"컬럼 없음: {sorted(need - set(ev.columns))} — as_of()로 붙였는지 확인 필요")
    d = ev.dropna(subset=["available_from"]).copy()
    if d.empty:
        return record("SKIP", name, "available_from이 모두 비어 있음")
    d["event_date"] = pd.to_datetime(d["event_date"])
    d["available_from"] = pd.to_datetime(d["available_from"])
    bad = d[d["available_from"] >= d["event_date"]]
    if len(bad):
        ex = bad.head(3)[["rcept_no", "event_date", "available_from"]].to_dict("records") \
            if "rcept_no" in bad.columns else bad.head(3).to_dict("records")
        return record("FAIL", name,
                      f"{len(bad)}건이 이벤트일 당일·이후 공개 재무를 쓰고 있다. 예: {ex}")
    record("PASS", name, f"{len(d):,}건 모두 이벤트일 이전 공개분")


def check_fin_period_join(ev: pd.DataFrame | None) -> None:
    """실적 기간 말일로 조인한 흔적 — 12/31 기준으로 붙이면 3개월 앞선 정보를 쓰게 된다."""
    name = "실적 기간 말일 조인 흔적"
    if ev is None or "available_from" not in (ev.columns if ev is not None else []):
        return record("SKIP", name, "--events 미지정 또는 available_from 없음")
    af = pd.to_datetime(ev["available_from"].dropna())
    if af.empty:
        return record("SKIP", name, "available_from이 비어 있음")
    ratio = ((af.dt.month == 12) & (af.dt.day == 31)).mean()
    if ratio > 0.3:
        return record("FAIL", name,
                      f"available_from의 {ratio:.0%}가 12월 31일 — 공시일이 아니라 결산일로 붙인 것으로 보인다")
    record("PASS", name, f"12/31 비중 {ratio:.1%} (공시일 기준으로 보임)")


# ---------------------------------------------------------------------------
# 2. 학습/검증 분리와 이벤트 겹침
# ---------------------------------------------------------------------------
def check_train_test(ev: pd.DataFrame | None, train_end: str | None, test_start: str | None) -> None:
    name = "학습/검증 기간 분리"
    if ev is None or not train_end or not test_start:
        return record("SKIP", name, "--events / --train-end / --test-start 필요")
    if "event_date" not in ev.columns:
        return record("SKIP", name, "event_date 컬럼 없음")
    if pd.Timestamp(train_end) >= pd.Timestamp(test_start):
        return record("FAIL", name, f"학습 종료({train_end})가 검증 시작({test_start}) 이후다")
    d = pd.to_datetime(ev["event_date"])
    mid = d[(d > pd.Timestamp(train_end)) & (d < pd.Timestamp(test_start))]
    record("PASS", name,
           f"학습 ≤{train_end} / 검증 ≥{test_start} (사이 구간 {len(mid)}건은 어느 쪽에도 안 들어감)")


def check_event_group_split(ev: pd.DataFrame | None, train_end: str | None, test_start: str | None) -> None:
    """같은 경제적 사건이 학습과 검증에 쪼개져 들어갔는지.

    하나의 사건은 여러 번 공개된다(결의 → 정정 → 확정). 그 행들이 날짜만으로 갈리면
    학습에서 본 사건의 뒷부분을 검증에서 다시 맞히는 꼴이 되어 커버리지가 부풀려진다.
    기간 분리만으로는 안 잡히는 누수라서 따로 본다 (팀 피처 정의서 '검증 그룹' 규칙).

    그룹 키는 event_id(사건 단위, 피처 정의서)를 쓰고, 없으면 chain_root(정정 체인)로 대신한다."""
    name = "사건 단위 학습/검증 분리"
    if ev is None or not train_end or not test_start:
        return record("SKIP", name, "--events / --train-end / --test-start 필요")
    key = next((c for c in ("event_id", "chain_root") if c in ev.columns), None)
    if key is None or "event_date" not in ev.columns:
        return record("SKIP", name, "event_id·chain_root 컬럼이 없어 사건 단위를 알 수 없다 "
                                    "(정정 체인을 붙이면 이 검사가 켜진다)")
    d = ev[[key, "event_date"]].dropna().copy()
    d = d[d[key].astype(str).str.strip().ne("")]
    if d.empty:
        return record("SKIP", name, f"{key}가 모두 비어 있음")
    d["event_date"] = pd.to_datetime(d["event_date"])
    g = d.groupby(d[key].astype(str))["event_date"].agg(["min", "max"])
    straddle = g[(g["min"] <= pd.Timestamp(train_end)) & (g["max"] >= pd.Timestamp(test_start))]
    if len(straddle):
        ex = list(straddle.index[:5])
        return record("FAIL", name,
                      f"{len(straddle)}개 사건이 학습·검증에 걸쳐 있다({key} 기준). 예: {ex}. "
                      f"사건 전체를 한쪽에만 넣거나 그 사건을 제외할 것")
    record("PASS", name, f"{key} 기준 {len(g):,}개 사건 모두 한쪽에만 속함")


def check_overlap(ev: pd.DataFrame | None) -> None:
    name = "이벤트 겹침 표시"
    if ev is None:
        return record("SKIP", name, "--events 미지정")
    if "overlap" not in ev.columns:
        return record("FAIL", name, "overlap 컬럼이 없다 — overlap_flags()로 만들고 포함/제외 두 버전을 보고해야 한다")
    n = int(pd.Series(ev["overlap"]).fillna(False).astype(bool).sum())
    record("PASS", name, f"겹침 {n}건 / 전체 {len(ev)}건 ({n / max(len(ev), 1):.1%}) — 포함·제외 두 버전 보고 필요")


# ---------------------------------------------------------------------------
# 3. 관측 창 — 사후 거래일이 덜 쌓인 이벤트
# ---------------------------------------------------------------------------
def check_windows(cars: pd.DataFrame | None) -> None:
    name = "장기 창 관측 완료 여부"
    if cars is None:
        return record("SKIP", name, "--cars 미지정")
    if "obs_max_rel_day" not in cars.columns:
        return record("FAIL", name, "obs_max_rel_day 컬럼이 없다 — 구버전 car_table 결과로 보인다. 다시 계산할 것")
    long_cols = [c for c in cars.columns if re.match(r"^(CAR|BHAR)_\d+_(\d+)$", c)
                 and int(c.rsplit("_", 1)[1]) >= 60]
    if not long_cols:
        return record("SKIP", name, "60일 이상 창 컬럼이 없음")
    bad = []
    for c in long_cols:
        end = int(c.rsplit("_", 1)[1])
        n = int((cars[c].notna() & (cars["obs_max_rel_day"] < end)).sum())
        if n:
            bad.append(f"{c} {n}건")
    if bad:
        return record("FAIL", name, "관측이 덜 끝났는데 값이 들어 있다: " + ", ".join(bad))
    short = int((cars["obs_max_rel_day"] < 60).sum())
    record("PASS", name, f"관측 60일 미만 {short}건은 장기 창이 비어 있음 (장기 분석 표본에서 제외할 것)")


def check_sample_size(ev: pd.DataFrame | None, min_n: int) -> None:
    name = f"유형별 표본 수 (N<{min_n} 표시 필요)"
    if ev is None or "category" not in (ev.columns if ev is not None else []):
        return record("SKIP", name, "--events 미지정 또는 category 없음")
    cnt = ev["category"].value_counts()
    small = cnt[cnt < min_n]
    if len(small):
        return record("WARN", name,
                      "표본 부족: " + ", ".join(f"{k} {v}건" for k, v in small.items())
                      + " — 유형을 묶거나 '참고용' 표시")
    record("PASS", name, f"모든 유형 N≥{min_n} (최소 {int(cnt.min())}건)")


# ---------------------------------------------------------------------------
# 4. 코드 패턴 — 아직 데이터가 없어도 돌릴 수 있는 점검
# ---------------------------------------------------------------------------
SUSPECT = [
    (r"merge\([^)]*on=['\"](?:corp_code|stock_code)['\"]\s*\)",
     "as_of() 없이 재무지표를 키로만 조인한 것으로 보임 (시점 조건 누락)"),
    (r"(?:bsns_year|period_end|결산일)[^\n]*merge", "실적 기간 기준으로 조인한 흔적"),
    (r"est\s*=\s*\(\s*-?\d+\s*,\s*([0-9]+)\s*\)", "추정 기간 끝이 0 이상 — 이벤트 이후가 추정에 들어간다"),
]


def check_source(src: str | None) -> None:
    name = "코드 패턴 점검"
    if not src:
        return record("SKIP", name, "--src 미지정")
    root = Path(src)
    if not root.exists():
        return record("SKIP", name, f"경로 없음: {src}")
    hits = []
    for f in sorted(root.rglob("*.py")):
        if f.name.startswith("test_") or "leakage_check" in f.name:
            continue
        for i, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if "as_of" in line or line.lstrip().startswith("#"):
                continue
            for pat, why in SUSPECT:
                m = re.search(pat, line)
                if not m:
                    continue
                if "est" in pat and m.groups() and int(m.group(1)) < 0:
                    continue
                hits.append(f"{f}:{i} — {why}")
    if hits:
        return record("WARN", name, f"{len(hits)}곳 확인 필요\n      " + "\n      ".join(hits[:10]))
    record("PASS", name, f"{src} 아래에서 의심 패턴 없음")


def main(argv=None):
    ap = argparse.ArgumentParser(description="미래 정보 누수·분석 설계 점검")
    ap.add_argument("--events", help="이벤트 테이블 (event_date, available_from, overlap, category)")
    ap.add_argument("--cars", help="car_table 결과 (obs_max_rel_day 포함)")
    ap.add_argument("--train-end", help="학습 기간 종료일 YYYY-MM-DD")
    ap.add_argument("--test-start", help="검증 기간 시작일 YYYY-MM-DD")
    ap.add_argument("--src", default="src/analysis", help="코드 패턴을 점검할 경로")
    ap.add_argument("--min-n", type=int, default=30)
    ap.add_argument("--strict", action="store_true", help="WARN도 실패로 본다")
    a = ap.parse_args(argv)

    ev, cars = read_table(a.events), read_table(a.cars)
    if a.events and ev is None:
        print(f"⚠ 파일을 못 찾았어요: {a.events}")
    check_as_of(ev)
    check_fin_period_join(ev)
    check_train_test(ev, a.train_end, a.test_start)
    check_event_group_split(ev, a.train_end, a.test_start)
    check_overlap(ev)
    check_windows(cars)
    check_sample_size(ev, a.min_n)
    check_source(a.src)

    mark = {"PASS": "✅", "FAIL": "❌", "WARN": "⚠", "SKIP": "·"}
    print("누수·설계 점검\n")
    for st, nm, detail in RESULTS:
        print(f"  {mark[st]} [{st}] {nm}\n      {detail}")
    n_fail = sum(1 for s, _, _ in RESULTS if s == "FAIL")
    n_warn = sum(1 for s, _, _ in RESULTS if s == "WARN")
    n_skip = sum(1 for s, _, _ in RESULTS if s == "SKIP")
    print(f"\n통과 {sum(1 for s, _, _ in RESULTS if s == 'PASS')} / 실패 {n_fail} / 주의 {n_warn} / 확인못함 {n_skip}")
    if n_skip:
        print("확인못함(SKIP)은 '문제 없음'이 아닙니다. 분석 결과를 보고하기 전에 입력을 채워 다시 돌리세요.")
    if n_fail or (a.strict and n_warn):
        print("\n❌ 이 상태의 분석 결과는 사용하지 마세요. 원인을 고치고 다시 계산해야 합니다.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
