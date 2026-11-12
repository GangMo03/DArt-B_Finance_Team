---
name: event-study-analysis
description: "공시 이벤트 스터디 분석 방법론과 공통 계산 코드(src/analysis/event_study.py). 주가·지수 수집과 수익률 계산, 공시일→이벤트일(공시일=0일) 변환, 시장모형 비정상수익률(AR), CAR·BHAR, AAR/CAAR 유의성 검정, 영향 지속기간(settle_day), 공시 후 변동성 정상화, 이벤트 겹침 처리, 조건별 회귀, 학습/검증 기간 분리와 예상 범위 커버리지 검증 작업에 반드시 사용. 주가 반응, 수익률, CAR, 이벤트 스터디, 변동성, 지속기간, t-검정, 회귀분석 관련이면 이 스킬."
---

# Event Study Analysis — 공시 이벤트 스터디

"이 공시가 나오면 주가가 보통 어떻게, 얼마나 오래 반응했나"를 통계적으로 답하는 표준 절차. **모든 계산은 `src/analysis/event_study.py`의 함수로 한다** — 팀원마다 계산 방식이 다르면 결과를 합칠 수 없다. 함수를 고치면 `src/analysis/test_event_study.py`를 돌려 통과를 확인하고 팀에 알린다.

## 1. 데이터 준비

- 주가: 50개 기업 **수정주가** 일별 종가·거래량, **2021-12 ~ 2026-10**. 공시는 2023-01부터지만 추정 기간이 [−250,−30]거래일이라 이벤트 앞에 250거래일(약 13개월)이 필요하다. 2022-07부터 받으면 2023년 상반기 공시가 추정 기간 부족으로 전량 탈락한다
- 시장 지수: 코스피(KS11)·코스닥(KQ11). 기업별로 상장 시장의 지수를 쓴다 (`market_of`)
- **수집은 `src/pipeline/market_collect.py`로 한다** (각자 받으면 수정주가 여부·결측 처리·거래일 달력이 달라져 CAR이 안 맞는다). pykrx는 최근 KRX 로그인이 필요해졌으므로 FinanceDataReader를 쓴다.
  ```bash
  python src/pipeline/market_collect.py all --out <공시데이터폴더> --limit-corps 3   # 먼저 시험
  python src/pipeline/market_collect.py all --out <공시데이터폴더>                   # 본 수집
  ```
  결과: `market/prices.csv`[date, stock_code, close, volume], `indices.csv`[date, index_code, close], `market_of.csv`(종목→지수), `calendar.csv`(거래일, 지수 기준)
- 수정주가 확인: 분할일 수익률이 −50% 같은 값이면 수정주가가 아니다. `quality` 단계가 분할비(1/2, 1/3 …) 근사 급락을 `market/price_issues.csv`에 모아 주므로, **`market/quality_report.md`의 확인란을 채우기 전에는 분석하지 않는다.**
- 종목별 추정 기간 확보도 같은 리포트에서 본다 (신규 상장 종목은 이른 공시가 표본에서 빠진다 — 보고서에 명시).

## 2. 표준 설정 (사전에 고정 — 결과 보고 나서 바꾸지 않는다)

| 항목 | 기본값 | 이유 |
|---|---|---|
| 이벤트일 | **공시일 = 0일** (거래일이 아니면 다음 거래일, `assign_event_dates(lag=0)` 기본값) | 공시 시각은 모르지만 주 사건창 CAR(0,+1)이 장중 공시의 당일 반응과 장 마감 후 공시의 다음날 반응을 둘 다 담는다. 선행연구의 '공시일'과 0일이 일치해 변환 없이 비교 가능 (ADR-004) |
| 추정 기간 | [−250, −30] 거래일, 최소 120일 | 이벤트 직전 정보 유출 구간을 추정에서 빼기 위해 −30에서 끊음. 데이터 시작에 걸리면 시작점까지 축소해 추정하고 `est_truncated=True`로 표시(최소 120일은 지킨다) |
| 모형 | 시장모형 (민감도: 시장조정모형) | 종목별 베타 차이 반영 |
| 사건 창 | **CAR(0,+1) 주 결과** / CAR(−1,+1) 선행연구 비교 / CAR(0,+5)·(0,+20) 지속 / **CAR(−5,−1) 사전 유출은 별도 결과** | 선행연구에서 공시 전일 반응이 공시일보다 큰 사례가 있다(윤평식 2020: 전일 +2.87%, 공시일 +1.22%). 사전 구간을 각주로 묻지 않고 독립 결과로 보고한다 |
| 장기 구간 | BHAR(0,20), (0,60) | 누적 수익률은 복리라 장기에서 CAR이 왜곡 |
| 유의수준 | 5%, 날짜별 검정은 Bonferroni | 60일을 각각 검정하면 우연히 유의한 날이 나온다 |

민감도 분석(이벤트일 lag=0, 시장조정모형, 겹침 제외)은 본 결과와 나란히 보고한다.

## 3. 분석 순서

```python
import sys; sys.path.insert(0, "src/analysis")
from event_study import *
sret = stock_returns(prices); mret = stock_returns(market, key="index_code")
ev = assign_event_dates(events, sret.index)
ev["overlap"] = overlap_flags(ev, window=20)
ar = abnormal_returns(ev, sret, mret, market_of=market_of)      # ar.attrs["dropped"]에 제외 사유
cars = car_table(ar).merge(bhar_table(ar), on="rcept_no")
for cat, g in ar.groupby("category"):
    stats = aar_caar(g, 0, 60); settle = settle_day(g, end=60); vr = variance_ratio(g)
reg = cross_section_regression(panel, "CAR_0_5", ["size_ratio", "liab_to_assets", "log_assets"])
# panel = cars + 공시 규모 피처 + as_of 재무지표 (이벤트 1건이 1행). 기본 fe=("year",), 군집=corp_code
# reg.attrs["warnings"]를 반드시 읽는다 (결측 제외 행 수, 군집 수 부족, 다중공선성)
reg2 = cross_section_regression(panel, "CAR_0_5", [...], cluster=["corp_code", "event_date"])  # 이중 군집
print(reg.attrs["fit"].summary())        # 발표 부록용 회귀표
```

1. **유형별 기초 결과**: 유형마다 N, CAR 평균·중앙값·t, 공시 전 CAR(유출 확인), CAAR 곡선
2. **지속기간**: `settle_day` — "d일 이후로는 의미 있는 추가 반응 없음". `effect_detected=False`면 지속기간을 말하지 않는다
3. **변동성**: `variance_ratio` — 공시 후 변동성 최고 배율과 평소 수준 복귀일
4. **조건별 차이**: `cross_section_regression(panel, "CAR_0_5", [...])` — CAR ~ 공시 규모 + 재무위험(`risk_metrics.as_of`로 이벤트 시점 기준 값) + log(자산) + 시장 상황 + 연도 고정효과. 계산은 statsmodels OLS가 하고 함수는 더미 생성·군집 키 변환·결과표·경고를 맡는다
   - 표준오차는 **기업 단위 군집**이 기본값이다 (같은 기업 공시는 잔차가 함께 움직여서, 군집 없이 보면 유의하지 않은 계수가 유의해 보인다). 검정 자유도는 관측치 수가 아니라 **군집 수 − 1**을 쓴다
   - 같은 날 몰림이 걱정되면 `cluster=["corp_code", "event_date"]`로 **이중 군집**. 군집 방식을 바꾼 비교는 민감도 분석으로 함께 보고한다 (`cov_type="HC1"` 등)
   - `attrs["joint_x"]`는 설명변수 공동 유의성(Wald), `attrs["fit"].summary()`는 발표 부록용 회귀표
   - 군집 수가 30 미만이면 경고가 뜬다. 그때는 유의성을 주장하지 않는다
5. **검증(커버리지)**: 학습 = 2023-01 ~ 2025-12 공시, 검증 = **2026-01 ~ 08 공시(반기보고서 포함)**. `coverage(train, test, "CAR_0_5", by="category")` — 80% 범위에 실제로 몇 %가 들어왔나
   - **검증 기간은 체제가 다르다.** 2026 상반기 시장 변동성이 학습 기간의 2.5배(KOSPI vol 56.6% vs 21%, 출처: FinanceDataReader 2026-11-04 조회)라 커버리지가 명목 80%보다 낮게 나오는 것이 정상이다. 숨기지 말고 **학습/검증 기간 시장 변동성 비교표를 커버리지 결과와 같은 장에 싣는다**
   - 보조 분석으로 변동성 체제를 보정한 범위(사건 창 시장 변동성 / 학습 기간 변동성으로 스케일)를 함께 제시한다. "체제를 보정하면 커버리지가 회복되는가"가 연구의 설명력을 보여주는 지점이다
   - 커버리지는 `CAR_0_5`처럼 **짧은 창으로** 한다. 2026-07 이후 공시는 장기 창이 NaN이다
6. 결과는 `research/{날짜}_event_study_{유형}.md`, 에이전트용 요약은 `event_stats` 테이블(유형·조건별 N, 평균, 10/50/90 분위, settle_day, 변동성 복귀일)

## 4. 함정 (발표 질의응답에서 반드시 나온다)

- **거래정지**: 정지일은 종가가 고정돼 수익률이 0으로 계산된다. 0으로 두면 시장이 움직인 만큼 −β·Rm의 가짜 비정상수익률이 매일 쌓이고, 정지 해제일 수익률은 기간 누적이라 일별 AR 이상치가 된다. **`stock_returns()`에 `volume`이 있는 패널을 넘겨야** 자동으로 결측 처리된다(ADR-012). 표준 패널 `market/prices.csv`에는 있다. 종가만 뽑아서 넘기지 말 것. 우리 표본에서 37개 이벤트가 이에 해당한다

- **미래 정보 누수**: 재무 변수는 `as_of()`로 이벤트 시점에 공개된 값만. 검증 기간 공시로 범위를 만들면 커버리지가 부풀려진다
- **겹치는 이벤트**: 같은 날 실적·배당 공시가 같이 나오면 효과를 나눌 수 없다. 겹침 포함/제외 두 버전 보고
- **사후 관측 미완료**: 최근 공시(2026-07 이후)는 공시 후 60거래일이 아직 없다. `car_table`이 그 창을 NaN으로 두고 `obs_max_rel_day`로 관측 지평을 알려주므로, **장기 창 분석은 `cars[cars.obs_max_rel_day >= 60]`으로 먼저 거르고 단기 창과 표본 수가 다르다는 것을 표에 적는다.** `aar_caar`·`settle_day`·`variance_ratio`에 장기 구간을 쓸 때도 같은 필터를 먼저 적용한다 (이 함수들은 부분 관측 이벤트를 자동으로 빼지 않는다)
- **변동성 체제 변화**: 추정 기간과 사건 창의 시장 변동성이 다르면 `variance_ratio`의 기준 σ가 어긋난다. 2026년 공시는 추정창(2025년, vol 21%)과 사건 창(2026년, vol 56%)의 체제가 달라 변동성 배율이 공시 효과가 아닌 체제 때문에 커지고 "정상화일"이 과대하게 나온다 — 연도별로 나눠 보고하고 해석에 명시한다
- **표본 수**: 유형별 N이 30 미만이면 유형을 묶거나("자금조달", "주주환원", "계약·투자") "참고용" 표시. 대형주 50개로 표본이 부족하면 분석용 표본만 시총 상위 100~200으로 넓히는 안을 팀에 회부
- **같은 날 몰림**: 시장 전체 이벤트일(예: 실적 시즌)에 몰리면 횡단면 독립 가정이 약해진다 — 이벤트일 분포를 보고, 몰림이 있으면 `cluster=["corp_code", "event_date"]` 이중 군집 결과를 함께 보고한다
- **p-hacking**: 결과가 안 나왔다고 창·표본·기간을 바꿔가며 유의성을 찾지 않는다. 사전에 정한 설정으로 보고하고 민감도는 별도로
- **인과 해석**: "공시가 주가를 올렸다"가 아니라 "공시 후 비정상수익률이 관측됐다"

방법 선택 근거와 수식, 선행연구 연결은 `references/methodology.md`를 읽는다.

## 원칙

- 계산은 공통 함수로, 설정은 사전 고정, 결과는 항상 N·검정과 함께.
- 유의하지 않은 결과도 결과다. 숨기지 않는다.
- 결과 수치를 바꾸는 코드 변경은 qa-evaluator 점검을 받는다.
