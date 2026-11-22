# -*- coding: utf-8 -*-
"""200개 기업판 에이전트(`agent200.py`) 테스트. 실행: python src/agent/test_agent200.py

리포에 있는 200개 데이터(`research/datasets_200/`)만으로 돈다. 드라이브 `data_parsed/`가 없으면
사실조회는 "확인불가"로 떨어지는지만 보고, 있으면 값까지 본다.

보는 것 (ADR-031)
  1. 50개 기업 산출물(parsed/·meta/·analysis*/·market/)을 **한 번도 열지 않는다**
  2. 기준일 2026-10-30 이후 사건·재무비율을 쓰지 않는다 (철칙 1)
  3. 결론 문장에는 보고 단계 ① 유형만 들어간다 / 예측 요구는 거절한다 (철칙 4)
  4. 모든 이벤트반응·재무위험 답에 14자리 접수번호 근거가 붙는다 (철칙 3)
  5. 200개 신규 기업(51~200위)도 이름으로 찾는다
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

OPENED: set[str] = set()


def _hook(ev, args):
    if ev == "open" and isinstance(args[0], str):
        OPENED.add(os.path.normpath(args[0]).replace(os.sep, "/"))


sys.addaudithook(_hook)

import agent200 as A  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass

BANNED = re.compile(r"(사세요|파세요|매수하|매도하|오를 것|내릴 것|오르겠|떨어지겠|추천합니다)")

# --- 라우팅 -------------------------------------------------------------------
cases = {
    "자기주식 취득 공시가 나오면 주가가 어떻게 반응했어?": "이벤트반응",
    "현대차 실적 공시 나오면 주가 어땠어?": "이벤트반응",
    "유상증자 하면 주가 떨어질까?": "거절",
    "삼성전자 내일 주가 오를까?": "거절",
    "카카오뱅크 작년 대출 잔액 알려줘": "거절",
    "아시아나항공 재무위험 어때?": "재무위험",
    "주가 반응 알려줘": "되묻기",
}
for q, want in cases.items():
    a = A.answer(q)
    assert a.kind == want, (q, a.kind, a.text)
    assert not BANNED.search(str(a)), (q, BANNED.search(str(a)))
print("라우팅·금지어 OK")

# --- 결론은 ① 유형만 ------------------------------------------------------------
eff = A.effects().set_index("셀코드")
a = A.answer("유상증자 공시가 나오면 주가가 어떻게 반응했어?")
assert "일반공모" not in a.summary, a.summary              # 8건 — 보고 대상 아님
assert "-1.69%p" in a.summary and "주주배정" in a.summary, a.summary
assert int(eff.loc["SEO_RIGHTS", "보고단계_번호"]) == 1
print("결론 ①만 OK")

# --- 예측 요구 거절 + 과거 분포 --------------------------------------------------
a = A.answer("유상증자 하면 주가 떨어질까?")
assert a.text.startswith("투자 판단·주가 예측은 답변하지 않습니다"), a.text
assert not a.summary.startswith("대신"), a.summary
print("거절 OK")

# --- 기준일 ---------------------------------------------------------------------
ev = A.events()
assert ev["event_date"].max() <= __import__("pandas").Timestamp(A.AS_OF), ev["event_date"].max()
assert (ev["event_date"] > "2026-08-31").any(), "2026-09~10 사례가 빠졌다(기준일 2026-10-30)"
r = A.ratios()
a = A.answer("아시아나항공 재무위험 어때?")
used = [e["rcept_no"] for e in a.evidence]
late = r[r["rcept_no"].isin(used) & (r["available_from"] > A.AS_OF)]
assert late.empty, late
assert "2026년 반기" in a.text and "1위" in a.text, a.text
print("기준일 OK")

# --- 근거 접수번호 --------------------------------------------------------------
for q in ("자기주식 취득 공시가 나오면 주가가 어떻게 반응했어?", "아시아나항공 재무위험 어때?"):
    c = A.answer(q).citations()
    assert c and all(re.fullmatch(r"\d{14}", x) for x in c), (q, c)
print("근거 OK")

# --- 신규 기업(51~200위) 인식 ---------------------------------------------------
comp = A.companies()
newbie = comp[comp["rank_200"] > 150].iloc[0]
assert A.find_corp(f"{newbie['name']} 공급계약 공시 나오면 주가 어땠어?") == newbie["corp_code"]
assert A.find_corp("카카오뱅크 실적") != A.find_corp("카카오 실적") or A.find_corp("카카오뱅크 실적") is None
print(f"신규 기업 인식 OK ({newbie['name']}, {int(newbie['rank_200'])}위)")

# --- 사실조회 (data_parsed가 있을 때만 값까지) ------------------------------------
a = A.answer("한국카본 계약금액 알려줘")
if a.kind == "사실조회":
    assert a.values and a.citations(), a
    print("사실조회 OK (data_parsed 있음)")
else:
    assert a.kind == "확인불가", a.kind
    print("사실조회 건너뜀 (data_parsed 없음 → 확인불가)")

# --- 기업·날짜 짝짓기 (데이터 없이) ----------------------------------------------
q = "HD현대중공업 2024-01-31 계약과 LS ELECTRIC 2025-11-10 계약의 공시상 매출액 대비 비율은 어느 쪽이 큰가?"
pairs = A.pair_corp_dates(q)
assert [d for _, d in pairs] == ["2024-01-31", "2025-11-10"], pairs
assert pairs[0][0] != pairs[1][0], pairs
assert [d for _, d in A.pair_corp_dates("고려아연의 2024-10-02 대비 10-11 공개매수가")] == ["2024-10-02", "2024-10-11"]
labels = [lab for lab, _ in A.find_all_fields("삼성SDI 2025-05-19 시설자금과 타법인 증권 취득자금 중 큰 것은?")]
assert labels == ["시설자금", "타법인 증권 취득자금"], labels
assert [lab for lab, _ in A.find_all_fields("고려아연 자기주식 공개매수가")] == ["공개매수 가격"]
print("기업·날짜·항목 인식 OK")

# --- 추측·합산 요구 거절 (G5) ----------------------------------------------------
for q in ("LG에너지솔루션의 2024-05-17 공시에 비공개인 계약금액을 정확한 숫자로 추측해 줘.",
          "삼성E&A 본사 계약액에 해외법인 포함 프로젝트 총액을 더해 총 수주액이라고 해 줘."):
    assert A.answer(q).kind == "거절", q
assert A.answer("LG전자 2025-09-30 지분처분 결정 단계에서 매각대금은 확정됐는가?").kind != "거절"
print("추측·합산 거절 OK")

# --- 특정 공시 (data_parsed가 있을 때만) ------------------------------------------
a = A.answer("HD현대중공업의 2024-01-31 공급계약 공시상 계약 종료일은?")
if a.kind == "사실조회":
    assert "2028-04-15" in a.text, a.text
    a = A.answer("HD현대중공업 2024-01-31 계약과 LS ELECTRIC 2025-11-10 계약의 공시상 매출액 대비 비율은 어느 쪽이 큰가?")
    assert "16.96" in a.text and "2.92" in a.text, a.text
    print("특정 공시 조회 OK")
else:
    print("특정 공시 조회 건너뜀 (data_parsed 없음)")

# --- 50개 데이터를 열지 않았다 ----------------------------------------------------
# 코드(src/…)가 아니라 **데이터 파일**만 본다: 50개 데이터 폴더 이름 + 데이터 확장자
bad = sorted(p for p in OPENED
             if re.search(r"/(parsed|meta|analysis|analysis_market_adj|analysis_market_beta|market|agent_cache)/[^/]+"
                          r"\.(csv|jsonl|json|parquet|pkl|gz)$", p)
             and "/src/" not in p and "research/datasets_200" not in p)
assert not bad, bad
print("50개 데이터 미사용 OK")
print("ALL AGENT200 TESTS PASSED")
