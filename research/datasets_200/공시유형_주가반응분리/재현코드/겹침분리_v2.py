"""
=====================================================================================================
 겹침분리_v2.py — 겹친 공시들의 주가 반응에서 공시 한 유형의 '깨끗한' 영향만 분리한다
 이승문 개인 작업공간 · 팀 사전등록 전 탐색 결과 · 최종 갱신 2026-11-21 (원문 100% 재실행 기준)
=====================================================================================================

-----------------------------------------------------------------------------------------------------
 0. 실행 이력 (먼저 읽을 것)
-----------------------------------------------------------------------------------------------------
    ① 50개 기업(병익 님 EDA기준판 공시) — 아래 1~4절의 숫자는 이 실행 결과다. 결과: 결과/, 결과보고서.md 8절
    ② 200개 기업(팀 최종 공시 데이터셋 result.csv, 2026-11-22) — 같은 방법에서 두 가지를 바꿨다
         · 유형 합치기 없이 전부 개별 추정(NO_MERGE=1) — 에이전트가 유형별 영향의 크기를 알려야 하므로
         · 무작위 가짜 공시 1,000개(PLACEBO_REPS=8 × PLACEBO_CELLS=125) — 유의성 판정 해상도 확보
         · 분석 기간 2022-01~2026-08(팀 표준 2023~와 다름 — '2022 제외' 민감도를 함께 냄)
         · 통계 대응 민감도: 2026 제외 · 변동성 가중(WLS) · 대형 1~50위/중소형 51~200위 분리 · 기업별 기준선(생존편향) · 이동창 베타 시장모형
         · 표본 부족 대응: 보고 단계 ①신뢰 높음(50건+·검증 통과) ②참고(30~49건) ③보류(검증 미통과) / 30건 미만은 축소추정만 참고
       자동 실행: scripts/run_all.py (원문 수집 → 방향 판정 → 분리·검증 → 추가 분석 → 보고서)
       결과: 바탕화면/공시겹침분리_200기업_최종/결과/ — 결과보고서_200기업.md(자동 생성), 분리된_주가반응_사건별.csv, 분리된_주가반응_유형별.csv
       규칙: 사전고정_규칙_200기업.md

-----------------------------------------------------------------------------------------------------
 1. 목표
-----------------------------------------------------------------------------------------------------
    같은 기업이 며칠 사이에 공시를 여러 개 내면 주가 반응이 섞인다.
      예) 결산 이사회 날: 잠정실적 + 배당 + 자사주 소각이 같은 날 → CAR(0,+1) 하나에 세 공시의 반응이 섞임
    지금 팀 방식(단독 사건만 쓰기, n_merged==1)은 섞인 사건을 버린다. 배당은 75%, 소각은 80%가 버려진다.

    목표: 섞인 사건을 버리지 않고, 회귀로 "다른 공시의 몫"을 걷어 내어
          공시 유형 하나만의 주가 반응(깨끗한 CAR)을 구한다.
          그리고 그 분리가 실제 데이터에서 믿을 만한지 검증한다.

-----------------------------------------------------------------------------------------------------
 2. 구체적으로 어떻게 했나 (5단계)
-----------------------------------------------------------------------------------------------------
    [단계 1] 공시 유형 분류 — "무엇이 일어났나 × 좋은 소식인가 나쁜 소식인가"
      - 원칙: 기능으로만 묶으면(주주환원 = 취득 + 처분) 호재와 악재가 상쇄돼 평균이 0이 된다.
        그래서 같은 종류 안에서도 방향으로 나눈다(셀). 예상 부호(+/−/0/±)는 결과를 보기 전에 정했다.
        반대 부호는 절대 합치지 않는다. 방향을 정할 수 없는 셀(±)은 크기(|CAR|)로만 해석한다.
      - 유형표(공시유형표_v2.csv): 분석 셀 83개 + 통제 셀 10개. 8개 대분류
          A 실적·전망  B 주주환원  C 자금조달  D 영업·투자  E 구조변경  F 지배구조  G 위험·법률  H 정보 확인
      - 통제 셀(CTL_*): 정정·결과보고서·정기보고서·지분보고·자회사 공시·재공시 등.
        결과로 보고하지 않지만, 겹침을 걷어낼 때는 변수로 넣는다.
      - 공시 한 건 → 셀:
          ① 병익 님 R1~R8 판정 → 통제 셀  ② 서식(82종) → 기본유형  ③ 공시명 조건(미지정·재개·폐지 등)
          ④ 순서 규칙(밸류업 첫 계획, 같은 분기 두 번째 잠정실적 = 반복)
          ⑤ 본문 값(direction.py): 잠정실적 = 당기 영업이익 vs 전년동기 / 배당 = 같은 구분 직전 1주당 배당금 대비 /
             자사주 처분 = 처분목적 / 유상증자 = 증자방식 / 계약 = 매출액 대비(학습기간 중앙값 기준 대·소) /
             보증·대여·출자 = 회사와의 관계(계열사 안·밖) / 소송 = 원고·피고와 판결 / 풍문 = 확정·미확정·부인·재공시
          읽지 못하면 판정불가 셀로 보낸다. 다른 셀로 추측하지 않는다.
      - 원문 3,468건 전부 확보: DART 웹 701 + 팀 파싱 데이터 1,680 + OpenDART API 1,087.
        본문으로 방향 판정 3,405건. 분석 기간 내 방향 미정 사건은 48건만 남았다.
      - 예상부호표.csv: 셀마다 부호, 그 경제적 경로, 근거(선행연구 L-코드), 확신도, 검토할 점

    [단계 2] 겹침 정의
      - 사건 = 종목 × 사건일 × 셀. 사건일 = 공시일(거래일이 아니면 다음 거래일, ADR-004)
      - 주 사건창 CAR(0,+1). 겹침 창 = [−1, +1] 거래일(사건창 + 앞 하루. 공시 시각을 몰라 전날 장후 공시가 0일에 반영되기 때문)
      - 분석 기간(2023-01~2026-08) 실질 사건 3,194건 중 겹침 없는 '깨끗한' 사건은 52.1%

    [단계 3] 반응 분리 — 일별 비정상수익률 패널 회귀
        AR(s,t) = R(s,t) − R_KOSPI(t)                         (시장조정모형, 거래정지일은 결측)
        AR(s,t) = c + Σ_v Σ_τ β(v,τ)·D(v, s, t−τ) + e,   τ ∈ {−1, 0, +1}
          D = 종목 s가 t−τ일에 변수 v(셀 또는 합친 묶음)의 공시를 냈으면 1
          → 같은 날·인접한 날 공시가 여러 개면 각자의 변수가 동시에 켜지고, 회귀가 반응을 몫으로 나눈다
          깨끗한 효과(v) = β(v,0) + β(v,+1),  β(v,−1) = 사전 반응(유출)
        표준오차: 종목·날짜·이중 군집 중 가장 큰 값(보수적). 유의성: 무작위 가짜 공시 120개의 t 분포로 만든 경험적 p, BH 보정
        분리 불가 감지: 항상 다른 셀과 같이만 나오는 셀은 효과를 비워 둔다
        공시마다 깨끗한 CAR = 관측 CAR − 겹친 다른 공시들의 계수 합 − 기준선  ("양변에서 겹침 몫을 빼기")

    [회귀식 변수 해설]
      AR(s,t)      종목 s의 t일 비정상수익률 = 그날 주가수익률 − 같은 날 KOSPI 수익률. 시장 전체 움직임을 뺀 '그 기업만의' 움직임
      c            기준선. 공시가 하나도 없는 날의 평균 AR(보통 0 근처)
      D(v,s,t−τ)   0/1 변수. "종목 s가 (t−τ)일에 유형 v 공시를 냈다"면 1. τ=0 그날 공시, τ=1 어제 공시, τ=−1 내일 공시
      β(v,0)       유형 v 공시 당일의 평균 반응 / β(v,+1) 다음 날 추가 반응 / β(v,−1) 공시 전날 반응(사전 유출)
      e(s,t)       나머지(공시로 설명되지 않는 움직임)
      → 공시가 겹친 날은 D 여러 개가 동시에 1이 되고, 회귀는 4만여 개 종목·일 관측으로 각 β를 동시에 정한다.
        한 유형이 단독으로 나온 날과 다른 유형과 같이 나온 날을 함께 써서 "누가 몇 %p를 만들었나"를 나눈다
      변수 수: 유형 75종 × 상대일 3개 + 기준선 1 = 226 (관측 44,369 → 변수당 약 196관측, 계산상 문제 없음)

    [단계 4] 변수 축소 — 의미가 같은 것만, 같다는 검정을 통과할 때만
      - 분류 이름표는 줄이지 않는다. 줄이는 것은 '따로 추정하는 계수 수'다.
      - 미리 정한 의미 묶음 8개 중, 묶음 안 셀들의 효과가 같다는 왈드 검정 p ≥ 0.10인 것만 합쳤다
          합침: 자사주 매입(직접+신탁) · 소각(+소각형 감자) · 그룹 내부 거래 · 회계·윤리 위험 · 절차서류(통제)
          안 합침: 지분 희석(χ² 221) · 외부 자금 부담 · 무상 주식 수 증가 — 의미는 비슷해도 효과가 달랐다
      - 변수 259개 → 226개. 관측 44,369(종목×일)
      - 경험적 베이즈 축소값(같은 대분류·같은 부호 안에서 작은 셀을 평균 쪽으로)을 참고로 병기

    [단계 5] 검증 (합격 기준은 결과 전에 사전고정_규칙.md에 고정)
      V1 주입 시험      실제 AR에 셀 하나의 사건마다 크기가 다른 효과를 더해 → 그만큼 회수되나? 다른 셀로 새지 않나?
      V2 가짜 동반 공시  실제 셀 사건일 절반에 효과 0인 가짜 공시를 붙여 → 회귀는 0으로, 단순평균은 오염되어야 정상
      V3 무작위 가짜     무작위 날짜 가짜 공시 → 거짓 양성률(효과 없는데 유의하다고 나오는 비율)
      V4 겹침/단독 분할  겹친 사건에서 분리한 값 = 단독 사건 평균인가?
      V5 더하기 가정     자주 겹치는 조합에 상호작용 항 → '효과의 합' 가정이 맞나?
      (V6 기간 밖 예측은 2026-11-21 삭제 — 이 모델의 목적은 과거 반응의 '분리'이지 '예측'이 아니다. 사전고정_규칙.md 5절)
      추가 A(사후)       가짜 공시 15·30·50·80건 → 몇 건부터 유의성을 믿을 수 있나
      추가 B(사후)       상대일 창 −2~+2 / 2026년 제외 / 시장모형(베타 2022 고정)으로 바꿔도 같은가
      별도               참값을 아는 합성 데이터 20회 — 치우침 최대 0.05%p, 95% 구간 포함률 95.7%

-----------------------------------------------------------------------------------------------------
 3. 검증 결과 — 나쁘지 않은가?
-----------------------------------------------------------------------------------------------------
    | 검증 | 결과 | 판정 |
    |---|---|---|
    | V1 회수율(0.9~1.1) | 중앙값 1.007, 29개 중 25개 통과 | 통과. 미달 4개 중 3개는 합친 묶음 — 한 셀에 넣은 효과가 묶음 전체로 나뉘는 구조적 결과 |
    | V1 교차오염 | 29개 중 27개에서 회귀 < 단순평균 | 통과. 예외 2개는 같은 묶음 안 셀끼리 |
    | V2 거짓 양성 ≤10% | 10.0% | 경계에서 통과 |
    | V2 평균 크기 | 회귀 1.05 vs 단순 0.86(%p) | 불합격. 겹침이 큰 셀은 확실히 걷어냄(자사주 +1.40→+0.26, 소각 +0.97→−0.09). 표본이 작은 셀은 흔들림 |
    | V3 거짓 양성 | 2.5% (t 표준편차 0.89) | 통과(약간 보수적) |
    | V4 겹침=단독 | 27개 중 25개 \|z\|<2 | 통과 |
    | V5 상호작용 | 6개 조합 모두 유의하지 않음 | 증거 없음(검정력 낮음) |
    | 추가 A | 거짓 양성 n=15 9%, 30 15%, 50 3%, 80 0% | 유의성은 50건 이상에서만 믿을 수 있다 |
    | 추가 B | 기본과 상관: 창 ±2 0.999 / 시장모형 0.98 / 2026 제외 0.86, 2SE 넘는 차이 0개 | 강건 |

    종합: **"사건이 충분한 유형에서는 분리가 잘 된다"까지는 말할 수 있다.**
      - 계산이 맞는지(V1·V3·합성 데이터)와 일관성(V4)은 확인됐다. 창 폭·모형을 바꿔도 결과가 거의 같다(B)
      - 표본이 작은 셀(대략 50건 미만)은 분리가 불안정하다(V2·A). 이 셀들의 숫자는 참고용이다
      - 이 모델은 과거 반응을 깨끗하게 '재는' 도구다. 다음 해 반응 예측은 목적이 아니라서 검증에서 뺐다

    주요 결과(CAR(0,+1), %p, 보고 셀 29개 중)
      | 셀 | 사건 | 단순평균 | 단독 사건 평균 | 회귀 분리 | 경험적 q |
      |---|---|---|---|---|---|
      | 풍문 해명(미확정, 재공시 제외) | 110 | +1.64 | +1.53 | +1.32 | <0.01 |
      | 공급계약 대형 | 248 | +0.83 | +1.02 | +0.73 | <0.01 (ADR-015 순환 주의) |
      | 실적 감소 | 204 | −0.89 | −1.08 | −0.92 | 0.06 |
      | 밸류업 첫 계획 | 39 | +2.21 | +1.54 | +1.97 | 0.06 |
      - 분리가 숫자를 크게 바꾼 예: 소각 +1.14 → +0.34, 자사주 매입 +1.11 → +0.78, 배당 증가 단독 +0.79 → 회귀 +0.46
      - 예상 부호 일치 13/14(반대: 손익구조 30% 증가 — 이미 공개된 정보의 반복이라 그럴 수 있음). 나머지 25개 셀은 유의하지 않음(그것도 결과)

-----------------------------------------------------------------------------------------------------
 4. 해결하지 못한 문제
-----------------------------------------------------------------------------------------------------
    [통계]
    - 경험적 p의 해상도: 가짜 공시 120개 기준이라 1/120 단위다. 위 4개 셀의 t가 모두 2.5~2.8로 비슷해서
      "2개 유의, 2개 경계" 구분이 흔들린다(실적 감소는 1차 실행에선 q<0.01이었다). → 가짜 1,000개 이상으로 다시 판정 필요
    - 검정력: SE 0.3~1.4%p. 1%p 안팎 효과는 대부분 탐지하지 못한다. CAR 표준편차가 약 5%(2026 고변동성)
    - 표본 부족: 30건 미만 셀 45개(사례 17, 목록만 28). 유상증자·합병·분할·CB 등 자금조달·구조변경은 결과로 말할 수 없다
      → 근본 해결은 기업 200개로 확대(ADR-005, 팀 결정 필요)
    - 합친 묶음(그룹 내부 거래 등)은 묶음 단위로만 읽어야 한다(V1 회수 0.44~0.47)
    - 효과의 합 가정은 6개 조합만, 낮은 검정력으로 확인했다

    [분류]
    - 입력이 병익 님 EDA기준판(정본 아님, 2022-01~)이다. 한진칼은 팀 유니버스에 없어 주가를 못 붙였다
    - 본문 방향 판정 100건 이중 검수 전(검수표: 방향판정_검수표_100건.xlsx). 소송·자사주 처분 목적이 특히 오류 가능
    - 실적 전망은 원문이 있어도 89건 중 88건이 '첫 전망' — 기업마다 전망 항목이 달라 상향·하향 비교가 안 된다
    - 실적 방향은 전년동기 대비다(시장 기대 대비 놀람이 아님)
    - 예상 부호·내부/외부 구분은 금융·회계 판단(기열·혁진) 검토 전. 정정 공시 105건 검토 미완

    [모형]
    - 공시가 아닌 뉴스·업종 이슈·다른 기업 공시는 걷어내지 못한다
    - +2일 이후 반응과 장기 창(0,+20)은 다루지 않았다(장기 창은 깨끗한 사건이 15.7%뿐이라 별도 모형 필요)
    - V2 평균 크기 기준은 작은 셀 잡음에 좌우되도록 잘못 설계한 기준이었다(결과를 본 뒤라 바꾸지 않고 불합격으로 둠)

    [다음 실행(기업 200개)에서 바꿀 것]
    - 유형 합치기를 하지 않고 전부 개별 추정 — 합친 묶음은 V1에서 유형별 크기를 되찾지 못했다(에이전트는 유형별 크기를 알려야 한다)
    - 가짜 공시를 1,000개 이상으로 늘려 경험적 p 해상도 확보
    - 시총 51~200위는 변동성이 커서 기업 수만큼 검정력이 늘지는 않을 수 있다

    [절차]
    - ADR-028 분석 동결 중의 개인 탐색. 규칙은 결과 전에 고정했지만 팀 사전등록(ADR)이 아니다
    - 사후 변경 5건(모두 CAR을 보기 전에 발견한 분류·파싱 오류 수정)은 사전고정_규칙.md 5절에 기록

-----------------------------------------------------------------------------------------------------
 5. 폴더 구성과 실행
-----------------------------------------------------------------------------------------------------
    공시유형표_v2.csv · 예상부호표.csv · 사전고정_규칙.md · 결과보고서.md(8절이 최신) · 방향판정_검수표_100건.xlsx
    scripts/fetch_text.py      DART 웹 뷰어 본문 수집(차단 위험 — 동시 실행 금지)
    scripts/from_team_parsed.py 팀 parsed/tables·sections.jsonl에서 본문 추출
    scripts/fetch_api.py       OpenDART API 본문 수집(키는 .env에서 읽고 출력하지 않음)
    scripts/direction.py       본문 → 방향(셀)
    scripts/겹침분리_v2.py      ← 이 파일. 분류 → 변수 → 회귀 → 축소 → 걷어내기 → V1~V5
    scripts/추가분석.py         추가 A(표본 크기)·B(민감도)
    결과/                      최신 결과. 결과_1차_원문69pct/ = 원문 69%로 돌린 1차 결과(비교용)

    python direction.py  본문필요_목록.csv ../원문캐시 ../결과/방향판정.csv
    python 겹침분리_v2.py ../공시유형표_v2.csv <전체_R1-R9_공시별판정.csv> ../결과/방향판정.csv <market 폴더> ../결과
    python 추가분석.py    (같은 인자) ../결과/추가분석

    결과 파일: 1_공시별_셀 · 2_변수축소_왈드검정 · 3_회귀계수 · 4_유형별_깨끗한효과 · 5_사건별_깨끗한CAR · V1~V5 · 실행로그
=====================================================================================================
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import sparse, stats

HERE = Path(__file__).resolve().parent
WIN = (0, 1)
import os as _os
START = _os.environ.get("ANALYSIS_START", "2023-01-01")   # 200기업 실행: 2022-01-01
END, TRAIN_END = "2026-08-31", "2025-12-31"
MIN_REPORT, MIN_CASE = 30, 10
MERGE_P = 0.10                  # 묶음 안 셀들의 효과가 같다는 왈드 검정 p가 이 값 이상일 때만 합친다
STRICT_CTL = {"CTL_PERIODIC", "CTL_SUB", "CTL_OMNI", "CTL_HALT"}
RNG = np.random.default_rng(20261121)
import os
NO_MERGE = os.environ.get("NO_MERGE", "0") == "1"           # 1이면 유형 합치기 없이 전부 개별 추정(200기업 실행)
PLACEBO_REPS = int(os.environ.get("PLACEBO_REPS", "3"))     # 무작위 가짜 공시 반복 횟수
PLACEBO_CELLS = int(os.environ.get("PLACEBO_CELLS", "40"))  # 반복마다 가짜 셀 수(각 100건) → 총 REPS×CELLS개
LOG: list[str] = []


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.append(s)


# ---------------------------------------------------------------------------
# 분류
# ---------------------------------------------------------------------------
def load_types(p):
    t = pd.read_csv(p, dtype=str).fillna("")
    f2b = {}
    for _, r in t.iterrows():
        for f in filter(None, (x.strip() for x in r["서식"].split(";"))):
            if f2b.get(f, r["기본유형"]) != r["기본유형"]:
                raise ValueError(f"서식 중복: {f}")
            f2b[f] = r["기본유형"]
    ctl = {r["통제규칙"]: r["셀코드"] for _, r in t.iterrows() if r["통제규칙"]}
    return {"t": t, "f2b": f2b, "ctl": ctl, "info": t.set_index("셀코드")}


def classify(f, T, given: dict):
    import re
    t, info = T["t"], T["info"]
    c = pd.DataFrame({"rcept_no": f["접수번호"].astype(str), "firm": f["기업"].astype(str),
                      "date": pd.to_datetime(f["접수일"]),
                      "form": f["서식"].astype(str).str.replace(r"\s*\(자율공시\)\s*$", "", regex=True).str.strip()})
    if "corp_code" in f.columns:          # 기업 조인은 corp_code로 한다(ADR-013). 기업명은 표시용
        c["corp_code"] = f["corp_code"].astype(str).str.zfill(8).values
    title = f["공시 제목"].astype(str)
    rule, sub = f["규칙"].astype(str), f["자회사 공시"].astype(str).eq("True")
    base = c["form"].map(T["f2b"]).where(rule.eq("R9"), rule.map(T["ctl"]))
    base = base.where(~(sub & rule.eq("R9")), T["ctl"]["SUB"])
    c["base"] = base.fillna("UNMAPPED")
    cells, why = [], []
    for rn, b, tt in zip(c["rcept_no"], c["base"], title):
        g = given.get(rn, "")
        if g and g in info.index and (info.loc[g, "기본유형"] == b or g.startswith("CTL_")):
            cells.append(g); why.append("본문 판정"); continue
        if b == "UNMAPPED":
            cells.append("UNMAPPED"); why.append("유형표에 없음"); continue
        rows = t[t["기본유형"].eq(b)]
        hit = [r["셀코드"] for _, r in rows.iterrows() if r["공시명조건"] and re.search(r["공시명조건"], tt)]
        if hit:
            cells.append(hit[0]); why.append("공시명 조건")
        elif len(rows) == 1:
            cells.append(rows.iloc[0]["셀코드"]); why.append("단일 셀")
        else:
            cells.append(f"{b}_?"); why.append("방향 미정")
    c["cell"], c["근거"] = cells, why
    for _, r in t[t["순서규칙"].ne("")].iterrows():
        m = c["base"].eq(r["기본유형"]) & ~c["근거"].eq("본문 판정")
        o = c[m].sort_values(["date", "rcept_no"])
        if o.empty:
            continue
        if r["순서규칙"] in ("first_per_firm", "after_first"):
            first = o.groupby("firm")["date"].transform("min")
            idx = o.index[o["date"].eq(first)] if r["순서규칙"] == "first_per_firm" else o.index[o["date"].gt(first)]
            c.loc[idx, ["cell", "근거"]] = [r["셀코드"], "순서 규칙"]
    # 같은 분기 두 번째 잠정실적 = 반복 (본문 판정보다 우선)
    m = c["base"].eq("EARN") & ~c["cell"].str.startswith("EARN_MSALES")
    o = c[m].sort_values(["date", "rcept_no"], kind="stable")
    q = o["date"].dt.to_period("Q")
    first = o.groupby([o["firm"], q])["date"].transform("min")
    idx = o.index[o["date"].gt(first)]
    c.loc[idx, ["cell", "근거"]] = ["EARN_REPEAT", "같은 분기 반복"]
    return c


# ---------------------------------------------------------------------------
# 데이터 준비
# ---------------------------------------------------------------------------
def prepare(c, T, px, ix, cal, mo):
    days = np.sort(pd.to_datetime(cal["date"]).to_numpy())
    p = px.copy()
    p["date"] = pd.to_datetime(p["date"])
    p = p.sort_values(["stock_code", "date"])
    p["r"] = p.groupby("stock_code")["close"].pct_change()
    p.loc[p["volume"].eq(0), "r"] = np.nan
    k = ix[ix["index_code"].eq("KOSPI")].assign(date=lambda x: pd.to_datetime(x["date"])).set_index("date")["close"].sort_index().pct_change()
    p["ar"] = p["r"] - p["date"].map(k)
    w = p.pivot(index="date", columns="stock_code", values="ar").reindex(pd.DatetimeIndex(days))
    AR, codes = w.to_numpy(), list(w.columns)
    um = c[c["cell"].eq("UNMAPPED")]
    if len(um):   # 유형표에 없는 서식·규칙 — 분석에서 빠지므로 조용히 넘기지 않고 남긴다
        log(f"[경고] 유형표에 없는 공시 {len(um):,}건은 분석에서 빠진다: {um['form'].value_counts().head(10).to_dict()}")
    e = c[c["cell"].ne("UNMAPPED")].copy()
    if "corp_code" in e.columns:
        e["stock_code"] = e["corp_code"].map(dict(zip(mo["corp_code"], mo["stock_code"])))
    else:          # 예전 입력(corp_code 열 없음) 호환
        e["stock_code"] = e["firm"].map(dict(zip(mo["name"], mo["stock_code"])))
    nomap = e["stock_code"].isna() | ~e["stock_code"].isin(codes)
    if nomap.any():
        log(f"[경고] 주가를 붙이지 못한 공시 {int(nomap.sum()):,}건(기업 {e.loc[nomap, 'firm'].nunique()}곳) — 분석에서 빠진다")
    pos = np.searchsorted(days, e["date"].to_numpy())
    e["t"] = np.where(pos < len(days), pos, -1)
    e = e[(e["t"] >= 0) & e["stock_code"].isin(codes)]
    e = e.sort_values(["date", "rcept_no"], kind="stable")   # 입력 순서와 무관하게 같은 결과(rcept_nos·base)
    ev = (e.groupby(["stock_code", "t", "cell"], as_index=False)
          .agg(base=("base", "first"), rcept_nos=("rcept_no", ";".join), firm=("firm", "first")))
    ev["event_date"] = days[ev["t"]]
    ev["j"] = ev["stock_code"].map({s: i for i, s in enumerate(codes)})
    info = T["info"]
    ev["실질"] = ev["cell"].map(lambda x: info.loc[x, "역할"] if x in info.index else "분석").eq("분석")
    ev["기간"] = (ev["event_date"] >= np.datetime64(START)) & (ev["event_date"] <= np.datetime64(END))
    a, b = WIN
    ev = ev.reset_index(drop=True)
    byf = {j: g for j, g in ev.groupby("j")}
    ov, ovs, near = [], [], []
    for i, r in ev.iterrows():
        g = byf[r["j"]]
        rel = g["t"].to_numpy() - r["t"]
        o = (rel >= a - 1) & (rel <= b) & (g.index.to_numpy() != i)
        ov.append(bool((o & g["실질"].to_numpy()).any()))
        ovs.append(bool((o & (g["실질"].to_numpy() | g["cell"].isin(STRICT_CTL).to_numpy())).any()))
        near.append(";".join(sorted(set(g.loc[o & g["실질"].to_numpy(), "cell"]))))
    ev["겹침"], ev["겹침_엄격"], ev["겹친셀"] = ov, ovs, near
    car = []
    for t0, j in zip(ev["t"], ev["j"]):
        v = AR[t0 + a:t0 + b + 1, j] if t0 + b < len(days) else np.array([np.nan])
        car.append(v.sum() if len(v) == b - a + 1 and not np.isnan(v).any() else np.nan)
    ev["CAR"] = car
    ev["var"] = ev["cell"]
    return {"ev": ev, "AR": AR, "days": days, "codes": codes, "byf": byf}


# ---------------------------------------------------------------------------
# 모형 1
# ---------------------------------------------------------------------------
def design(ctx, ev=None, row_end=None):
    ev = ctx["ev"] if ev is None else ev
    AR, days = ctx["AR"], ctx["days"]
    a, b = WIN
    lags = list(range(a - 1, b + 1))
    t_lo = int(np.searchsorted(days, np.datetime64(START)))
    t_hi = int(min(np.searchsorted(days, np.datetime64(END), side="right") - 1 + b, len(days) - 1))
    if row_end is not None:
        t_hi = min(t_hi, int(np.searchsorted(days, np.datetime64(row_end), side="right") - 1))
    sub = AR[t_lo:t_hi + 1]
    tt, jj = np.nonzero(~np.isnan(sub))
    rowid = -np.ones(sub.shape, dtype=np.int64)
    rowid[tt, jj] = np.arange(len(tt))
    vars_ = sorted(ev["var"].unique())
    cols = [(v, tau) for v in vars_ for tau in lags]
    ci_of = {kc: n for n, kc in enumerate(cols)}
    ri, ci = [], []
    for v, t0, j in zip(ev["var"], ev["t"], ev["j"]):
        for tau in lags:
            t = t0 + tau - t_lo
            if 0 <= t < sub.shape[0] and rowid[t, j] >= 0:
                ri.append(rowid[t, j]); ci.append(ci_of[(v, tau)])
    X = sparse.csr_matrix((np.ones(len(ri)), (ri, ci)), shape=(len(tt), len(cols)))
    keep = np.asarray(X.sum(axis=0)).ravel() > 0
    cols = [cc for cc, k in zip(cols, keep) if k]
    X = sparse.hstack([X[:, np.where(keep)[0]], sparse.csr_matrix(np.ones((len(tt), 1)))]).tocsr()
    return {"X": X, "y": sub[tt, jj], "cols": cols, "tt": tt + t_lo, "jj": jj, "t_lo": t_lo}


def fit(D):
    X, y = D["X"], D["y"]
    n, k = X.shape
    XtX = (X.T @ X).toarray()
    bread = np.linalg.pinv(XtX)
    beta = bread @ (X.T @ y)
    u = y - X @ beta
    Xu = sparse.csr_matrix(X.multiply(u[:, None]))

    def one(g):
        codes, uniq = pd.factorize(g)
        G = len(uniq)
        M = (Xu.T @ Xu) if G == n else (sparse.csr_matrix((np.ones(n), (codes, np.arange(n))), shape=(G, n)) @ Xu)
        if G != n:
            M = M.T @ M
        M = M.toarray()
        return G / max(G - 1, 1) * (n - 1) / max(n - k, 1) * bread @ M @ bread

    Vf, Vd, Vh = one(D["jj"]), one(D["tt"]), one(np.arange(n))
    w, vec = np.linalg.eigh(XtX)
    null = vec[:, w < max(w.max(), 1) * 1e-10]
    un = (np.abs(null).max(axis=1) > 1e-6) if null.size else np.zeros(k, bool)
    return {"beta": beta, "Vs": [Vf + Vd - Vh, Vf, Vd], "V2": Vf + Vd - Vh, "un": un, "bread": bread,
            "idx": {kc: i for i, kc in enumerate(D["cols"])}, "cols": D["cols"]}


def weight(F, v):
    a, b = WIN
    w = np.zeros(len(F["beta"]))
    for tau in range(a, b + 1):
        if (v, tau) in F["idx"]:
            w[F["idx"][(v, tau)]] = 1
    return w


def eff(F, v):
    w = weight(F, v)
    if not w.any() or F["un"][w > 0].any():
        return np.nan, np.nan
    return float(w @ F["beta"]), float(np.sqrt(max(max(w @ V @ w for V in F["Vs"]), 0)))


def fcm(x, firms):
    x = np.asarray(x, float); ok = ~np.isnan(x); x, firms = x[ok], np.asarray(firms)[ok]
    if len(x) < 2:
        return (float(x.mean()) if len(x) else np.nan), np.nan
    m = x.mean(); s = pd.Series(x - m).groupby(firms).sum().to_numpy(); G = len(s)
    return float(m), float(np.sqrt((s ** 2).sum() * G / max(G - 1, 1)) / len(x))


def bh(p):
    q = pd.Series(np.nan, index=p.index); v = p.dropna().sort_values()
    if len(v):
        r = v * len(v) / np.arange(1, len(v) + 1)
        q[v.index] = np.minimum.accumulate(r[::-1])[::-1].clip(upper=1)
    return q


def clean_car(ctx, F, ev):
    a, b = WIN
    beta, idx = F["beta"], F["idx"]
    c0 = beta[-1]
    byf = {j: g for j, g in ev.groupby("j")}
    out = np.full(len(ev), np.nan)
    for n, (i, r) in enumerate(ev.iterrows()):
        if np.isnan(r["CAR"]):
            continue
        g = byf[r["j"]]
        rel = g["t"].to_numpy() - r["t"]
        near = (rel >= a - 1 - b) & (rel <= b + 1)
        cont = 0.0
        for v, t1, k in zip(g["var"].to_numpy()[near], g["t"].to_numpy()[near], g.index.to_numpy()[near]):
            if k == i:
                continue
            for t in range(r["t"] + a, r["t"] + b + 1):
                p = idx.get((v, t - t1))
                if p is not None:
                    cont += beta[p]
        out[n] = r["CAR"] - cont - c0 * (b - a + 1)
    return out


# ---------------------------------------------------------------------------
# 축소: 의미 묶음 + 왈드 검정
# ---------------------------------------------------------------------------
def merge_plan(ctx, T, F):
    t = T["t"]
    ev = ctx["ev"]
    rows, mapping = [], {}
    for g, mem in t[t["추정묶음"].ne("")].groupby("추정묶음")["셀코드"]:
        present = [c for c in mem if c in set(ev["cell"])]
        ests = [(c, weight(F, c)) for c in present if weight(F, c).any()]
        if len(ests) < 2:
            rows.append({"묶음": g, "구성": ";".join(present), "검정": "구성 셀 1개 이하 — 합칠 것 없음", "p": np.nan, "합침": False})
            continue
        W = np.vstack([w for _, w in ests])
        R = W[1:] - W[0]                                # 효과(0..+1일 합) 같음 검정
        rb = R @ F["beta"]
        V = R @ F["V2"] @ R.T
        try:
            stat = float(rb @ np.linalg.pinv(V) @ rb)
            p = float(stats.chi2.sf(stat, R.shape[0]))
        except Exception:
            p = np.nan
        ok = (p >= MERGE_P) if not np.isnan(p) else False
        rows.append({"묶음": g, "구성": ";".join(c for c, _ in ests), "검정": f"왈드 χ²={stat:.2f}, df={R.shape[0]}",
                     "p": p, "합침": ok})
        if ok:
            for c, _ in ests:
                mapping[c] = g
    return pd.DataFrame(rows), mapping


def eb_shrink(s, T):
    """같은 대분류·같은 예상부호 안에서 경험적 베이즈 축소(표본 작은 셀을 부모 평균 쪽으로)."""
    out = pd.Series(np.nan, index=s.index)
    m = s["역할"].eq("분석") & ~s["셀코드"].str.endswith("_?") & s["③효과"].notna()
    for _, g in s[m].groupby(["대분류", "예상부호"]):
        e, se = g["③효과"].to_numpy(), g["③SE"].to_numpy()
        if len(g) < 2:
            out[g.index] = e
            continue
        tau2 = max(0.0, np.var(e, ddof=1) - np.mean(se ** 2))
        wts = 1 / (se ** 2 + tau2)
        mu = (wts * e).sum() / wts.sum()
        out[g.index] = mu + tau2 / (tau2 + se ** 2) * (e - mu)
    return out


# ---------------------------------------------------------------------------
def summary(ctx, T, F, ev, emp_t=None):
    info = T["info"]
    E = ev[ev["기간"]]
    rows = []
    for k, g in E.groupby("cell"):
        meta = info.loc[k] if k in info.index else None
        v = g["var"].iloc[0]
        e_, se = eff(F, v)
        cl = g[~g["겹침"]]
        nv, ncl = fcm(g["CAR"], g["stock_code"]), fcm(cl["CAR"], cl["stock_code"])
        role = meta["역할"] if meta is not None else "분석"
        n = len(g)
        tval = e_ / se if se and se > 0 else np.nan
        rows.append({"셀코드": k, "대분류": meta["대분류"] if meta is not None else "", "유형명": meta["유형명"] if meta is not None else k,
                     "셀설명": meta["셀설명"] if meta is not None else "방향 미정(본문 판정 실패·미수집)",
                     "예상부호": meta["예상부호"] if meta is not None else "?", "역할": role, "추정변수": v,
                     "사건수": n, "기업수": g["stock_code"].nunique(), "깨끗한사건수": len(cl),
                     "①단순평균": nv[0], "①SE": nv[1], "②깨끗한표본평균": ncl[0], "②SE": ncl[1],
                     "③효과": e_, "③SE": se, "③t": tval, "③p": 2 * stats.norm.sf(abs(tval)) if not np.isnan(tval) else np.nan,
                     "③경험적p": (float((np.abs(emp_t) >= abs(tval)).mean()) if emp_t is not None and not np.isnan(tval) else np.nan),
                     "사전일계수": F["beta"][F["idx"][(v, WIN[0] - 1)]] if (v, WIN[0] - 1) in F["idx"] else np.nan,
                     "사건별깨끗CAR평균": float(np.nanmean(g["깨끗한CAR"])) if g["깨끗한CAR"].notna().any() else np.nan,
                     "|CAR|깨끗한표본": float(np.nanmean(np.abs(cl["CAR"]))) if len(cl) else np.nan,
                     "보고방식": ("결과 아님(통제)" if role == "통제" else "결과 아님(방향 미정)" if k.endswith("_?")
                              else "보고" if n >= MIN_REPORT else "사례" if n >= MIN_CASE else "목록만")})
    s = pd.DataFrame(rows)
    s["축소추정"] = eb_shrink(s, T)
    rep = s["보고방식"].eq("보고")
    s["③q(BH)"] = bh(s["③p"].where(rep))
    s["③경험적q(BH)"] = bh(s["③경험적p"].where(rep))
    sign = s["예상부호"].map({"+": 1, "−": -1})
    s["부호 일치"] = np.where(sign.isna(), "", np.where(np.sign(s["③효과"]) == sign, "일치", "반대"))
    return s.sort_values(["역할", "대분류", "사건수"], ascending=[True, True, False])


# ---------------------------------------------------------------------------
# 검증
# ---------------------------------------------------------------------------
def v1_injection(ctx, D, F, ev, sources, delta=0.01):
    """주입량 회수와 교차오염. Δβ = (X'X)^-1 X'Δy (같은 데이터의 차이라 잡음이 없다)."""
    a, b = WIN
    AR = ctx["AR"]
    E = ev[ev["기간"]]
    rows = []
    for j in sources:
        dM = np.zeros_like(AR)
        inj = []
        for t0, jj in zip(ev.loc[ev["cell"].eq(j), "t"], ev.loc[ev["cell"].eq(j), "j"]):
            d = delta * max(0.0, 1 + 0.5 * RNG.standard_normal())          # 사건마다 다른 크기
            s0 = RNG.uniform(0.5, 0.9)                                      # 0일 비중
            if t0 + 2 < AR.shape[0]:
                dM[t0, jj] += d * s0; dM[t0 + 1, jj] += d * (1 - s0) * 0.8; dM[t0 + 2, jj] += d * (1 - s0) * 0.2  # +2일 누수
            inj.append(d * (s0 + (1 - s0) * 0.8))
        dy = dM[D["tt"], D["jj"]]
        db = F["bread"] @ (D["X"].T @ dy)
        target = float(np.mean(inj))
        dj = float(weight(F, ev.loc[ev["cell"].eq(j), "var"].iloc[0]) @ db)
        # 교차오염: 다른 셀 k
        cross_reg, cross_naive = [], []
        for k, g in E[E["cell"].ne(j) & E["실질"]].groupby("cell"):
            if len(g) < MIN_REPORT:
                continue
            w = weight(F, g["var"].iloc[0])
            if not w.any():
                continue
            dcar = np.array([dM[t0 + a:t0 + b + 1, jj].sum() for t0, jj in zip(g["t"], g["j"])])
            cross_reg.append(abs(float(w @ db))); cross_naive.append(abs(float(dcar.mean())))
        rows.append({"주입 셀": j, "주입 사건": len(inj), "창 안 주입량(평균)": target, "회귀가 늘어난 양": dj,
                     "회수율": dj / target if target else np.nan,
                     "다른 셀 회귀 변화 최대|Δ|": max(cross_reg) if cross_reg else np.nan,
                     "다른 셀 단순평균 변화 최대|Δ|": max(cross_naive) if cross_naive else np.nan})
    return pd.DataFrame(rows)


def add_fake(ev, fakes):
    f = pd.DataFrame(fakes)
    f["실질"], f["기간"], f["겹침"], f["겹침_엄격"], f["겹친셀"] = True, True, False, False, ""
    return pd.concat([ev, f], ignore_index=True)


def fake_rows(ctx, picks, name):
    AR = ctx["AR"]; a, b = WIN
    out = []
    for t0, j, sc in picks:
        v = AR[t0 + a:t0 + b + 1, j] if t0 + b < AR.shape[0] else np.array([np.nan])
        out.append({"stock_code": sc, "t": int(t0), "j": int(j), "cell": name, "var": name, "base": "FAKE",
                    "event_date": ctx["days"][t0], "CAR": v.sum() if not np.isnan(v).any() else np.nan})
    return out


def v2_v3_placebo(ctx, ev, heavy, reps=None):
    reps = PLACEBO_REPS if reps is None else reps
    """V2 가짜 동반(실제 셀 사건일의 절반에 붙임) + V3 무작위 가짜. 한 번 적합에 같이 넣는다."""
    days = ctx["days"]
    t_lo = int(np.searchsorted(days, np.datetime64(START))); t_hi = int(np.searchsorted(days, np.datetime64(END)))
    E = ev[ev["기간"]]
    js = E[["j", "stock_code"]].drop_duplicates().to_numpy()
    res2, res3 = [], []
    for r in range(reps):
        fakes = []
        for k in heavy:
            g = E[E["cell"].eq(k)][["t", "j", "stock_code"]].drop_duplicates()
            pick = g.sample(frac=0.5, random_state=int(RNG.integers(1_000_000_000)))
            fakes += fake_rows(ctx, pick.to_numpy(), f"FAKE_ON_{k}")
        for q in range(PLACEBO_CELLS):
            tt = RNG.integers(t_lo, t_hi, 100); jj = js[RNG.integers(0, len(js), 100)]
            fakes += fake_rows(ctx, [(t, j, s) for t, (j, s) in zip(tt, jj)], f"FAKE_RAND_{q:02d}")
        ev2 = add_fake(ev, fakes)
        F2 = fit(design(ctx, ev2))
        for name, g in pd.DataFrame(fakes).groupby("cell"):
            e_, se = eff(F2, name)
            naive = float(np.nanmean(g["CAR"]))
            row = {"반복": r, "가짜 셀": name, "사건": len(g), "회귀효과": e_, "SE": se, "t": e_ / se if se else np.nan, "단순평균": naive}
            (res2 if name.startswith("FAKE_ON") else res3).append(row)
        log(f"   V2·V3 반복 {r + 1}/{reps} 완료")
    return pd.DataFrame(res2), pd.DataFrame(res3)


def v4_split(ctx, ev, cells):
    ev2 = ev.copy()
    m = ev2["cell"].isin(cells) & ev2["기간"]
    ev2.loc[m, "var"] = ev2.loc[m, "var"] + np.where(ev2.loc[m, "겹침"], "|겹침", "|단독")
    F2 = fit(design(ctx, ev2))
    rows = []
    for k in cells:
        v = ev.loc[ev["cell"].eq(k), "var"].iloc[0]
        e1, s1 = eff(F2, v + "|겹침"); e0, s0 = eff(F2, v + "|단독")
        g = ev[ev["cell"].eq(k) & ev["기간"]]
        cl = g[~g["겹침"]]; ovl = g[g["겹침"]]
        nmo = fcm(ovl["CAR"], ovl["stock_code"])[0]
        cm = fcm(cl["CAR"], cl["stock_code"])
        z = (e1 - cm[0]) / np.sqrt(s1 ** 2 + cm[1] ** 2) if s1 and cm[1] else np.nan
        rows.append({"셀": k, "겹친 사건": len(ovl), "단독 사건": len(cl),
                     "겹친 사건 단순평균(오염)": nmo, "겹친 사건 회귀분리": e1, "SE": s1,
                     "단독 사건 평균(②)": cm[0], "②SE": cm[1], "z(분리−단독)": z,
                     "오염 차이 |단순−단독|": abs(nmo - cm[0]), "분리 후 차이 |회귀−단독|": abs(e1 - cm[0])})
    return pd.DataFrame(rows)


def v5_interaction(ctx, ev, F, top=6):
    E = ev[ev["기간"] & ev["실질"] & ~ev["cell"].str.endswith("_?")]
    same = E.groupby(["j", "t"])["cell"].apply(lambda s: sorted(set(s)))
    pairs = {}
    for cs in same:
        for i in range(len(cs)):
            for k in range(i + 1, len(cs)):
                pairs[(cs[i], cs[k])] = pairs.get((cs[i], cs[k]), 0) + 1
    pairs = sorted([p for p in pairs.items() if p[1] >= 20], key=lambda x: -x[1])[:top]
    fakes = []
    for (p, q), n in pairs:
        for (j, t), cs in same.items():
            if p in cs and q in cs:
                sc = ctx["codes"][j]
                fakes += fake_rows(ctx, [(t, j, sc)], f"INT:{p}×{q}")
    if not fakes:
        return pd.DataFrame()
    ev2 = add_fake(ev, fakes)
    ev2.loc[ev2["base"].eq("FAKE"), "실질"] = False
    F2 = fit(design(ctx, ev2))
    rows = []
    for (p, q), n in pairs:
        e_, se = eff(F2, f"INT:{p}×{q}")
        rows.append({"조합": f"{p} × {q}", "같은 날 건수": n, "상호작용(합에서 벗어난 양)": e_, "SE": se,
                     "t": e_ / se if se else np.nan, "p": 2 * stats.norm.sf(abs(e_ / se)) if se else np.nan})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
def main(types, filings, direction, mkt, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    T = load_types(types)
    f = pd.read_csv(filings, dtype=str)
    dr = pd.read_csv(direction, dtype=str).fillna("")
    given = dict(zip(dr["rcept_no"], dr["cell"]))
    c = classify(f, T, given)
    c.to_csv(out / "1_공시별_셀.csv", index=False, encoding="utf-8-sig")
    log(f"[분류] 공시 {len(c):,} · 근거 {c['근거'].value_counts().to_dict()}")
    px = pd.read_csv(Path(mkt) / "prices_krx.csv", dtype={"stock_code": str})
    ix = pd.read_csv(Path(mkt) / "indices.csv"); cal = pd.read_csv(Path(mkt) / "calendar.csv")
    mo = pd.read_csv(Path(mkt) / "market_of.csv", dtype=str)
    ctx = prepare(c, T, px, ix, cal, mo)
    ev = ctx["ev"]
    P = ev[ev["기간"] & ev["실질"]]
    log(f"[사건] 기간 내 실질 사건 {len(P):,} · 깨끗(±창) {(~P['겹침']).mean():.1%} · 방향 미정 {P['cell'].str.endswith('_?').sum()}")

    # 1차: 셀 그대로
    D0 = design(ctx); F0 = fit(D0)
    log(f"[1차 적합] 관측 {D0['X'].shape[0]:,} · 변수 {D0['X'].shape[1]} · 분리 불가 {int(F0['un'].sum())}")
    if NO_MERGE:
        plan, mapping = pd.DataFrame(columns=["묶음", "구성", "검정", "p", "합침"]), {}
    else:
        plan, mapping = merge_plan(ctx, T, F0)
    plan.to_csv(out / "2_변수축소_왈드검정.csv", index=False, encoding="utf-8-sig")
    log("[축소] 묶음 검정:\n" + plan.to_string(index=False))
    ev["var"] = ev["cell"].map(lambda x: mapping.get(x, x))
    D = design(ctx); F = fit(D)
    log(f"[최종 적합] 변수 {D['X'].shape[1]} (1차 {D0['X'].shape[1]}) · 분리 불가 {int(F['un'].sum())}")
    ev["깨끗한CAR"] = clean_car(ctx, F, ev)

    # 검증 V2·V3 (경험적 p 기준도 여기서)
    E = ev[ev["기간"] & ev["실질"]]
    rep_cells = [k for k, g in E.groupby("cell") if len(g) >= MIN_REPORT and not k.endswith("_?")]
    ovr = E.groupby("cell")["겹침"].mean()
    heavy = [k for k in rep_cells if ovr[k] >= 0.4][:10]
    log(f"[검증] 보고 셀 {len(rep_cells)} · 겹침 40%+ 셀(가짜 동반 대상) {heavy}")
    v2, v3 = v2_v3_placebo(ctx, ev, heavy)
    emp_t = v3["t"].dropna().to_numpy()
    s = summary(ctx, T, F, ev, emp_t)
    s.to_csv(out / "4_유형별_깨끗한효과.csv", index=False, encoding="utf-8-sig")
    ev.drop(columns=["j", "t"]).to_csv(out / "5_사건별_깨끗한CAR.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(F["cols"] + [("기준선", "")], columns=["변수", "상대일"]).assign(
        계수=F["beta"], SE=np.sqrt(np.clip(np.max([np.diag(V) for V in F["Vs"]], axis=0), 0, None))).to_csv(
        out / "3_회귀계수.csv", index=False, encoding="utf-8-sig")
    v2.to_csv(out / "V2_가짜동반공시.csv", index=False, encoding="utf-8-sig")
    v3.to_csv(out / "V3_무작위가짜.csv", index=False, encoding="utf-8-sig")
    v1 = v1_injection(ctx, D, F, ev, rep_cells)
    v1.to_csv(out / "V1_주입시험.csv", index=False, encoding="utf-8-sig")
    split_cells = [k for k in rep_cells if ((E["cell"] == k) & ~E["겹침"]).sum() >= 10 and ((E["cell"] == k) & E["겹침"]).sum() >= 10]
    v4 = v4_split(ctx, ev, split_cells)
    v4.to_csv(out / "V4_겹침단독분할.csv", index=False, encoding="utf-8-sig")
    v5 = v5_interaction(ctx, ev, F)
    v5.to_csv(out / "V5_더하기가정.csv", index=False, encoding="utf-8-sig")

    # 요약 로그
    log("\n[V1 주입] 회수율 중앙값 {:.3f} (범위 {:.3f}~{:.3f}) · 다른 셀 회귀 변화 최대 {:.5f} vs 단순평균 변화 최대 {:.5f}".format(
        v1["회수율"].median(), v1["회수율"].min(), v1["회수율"].max(),
        v1["다른 셀 회귀 변화 최대|Δ|"].max(), v1["다른 셀 단순평균 변화 최대|Δ|"].max()))
    log("[V2 가짜 동반] |t|>1.96 {:.1%} (기대 5%) · 평균|회귀| {:.4f} vs 평균|단순평균| {:.4f}".format(
        (v2["t"].abs() > 1.96).mean(), v2["회귀효과"].abs().mean(), v2["단순평균"].abs().mean()))
    log("[V3 무작위 가짜] {}개 · t 표준편차 {:.2f} · |t|>1.96 {:.1%} · 경험적 95% 임계 |t| {:.2f}".format(
        len(v3), v3["t"].std(), (v3["t"].abs() > 1.96).mean(), v3["t"].abs().quantile(0.95)))
    if len(v4):
        log("[V4 분할] 셀 {} · |z|<2 {} · 평균 오염 차이 {:.4f} → 분리 후 {:.4f}".format(
            len(v4), int((v4["z(분리−단독)"].abs() < 2).sum()), v4["오염 차이 |단순−단독|"].mean(), v4["분리 후 차이 |회귀−단독|"].mean()))
    if len(v5):
        log("[V5 더하기] 조합 {} · p<0.05 {}".format(len(v5), int((v5["p"] < 0.05).sum())))
    r = s[s["보고방식"].eq("보고")]
    log(f"\n[결과] 보고 셀 {len(r)} · 경험적 q<0.05 {int((r['③경험적q(BH)'] < 0.05).sum())} · 부호 일치 {int((r['부호 일치'] == '일치').sum())}/{int(r['부호 일치'].ne('').sum())}")
    (out / "실행로그.txt").write_text("\n".join(LOG), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:6])
