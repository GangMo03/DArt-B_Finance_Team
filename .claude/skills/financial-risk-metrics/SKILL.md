---
name: financial-risk-metrics
description: "재무위험 지표 정의·계산 방법론과 공통 코드(src/analysis/risk_metrics.py). DART 재무제표 API(financials_api.csv)에서 계정 추출(연결 우선), 부채비율·부채/자산·차입금의존도·유동비율·이자보상배율·영업이익률·ROA·영업현금흐름 비율 계산, 자본잠식·이자비용 결측 등 예외 처리, 한계기업 플래그, 공시일 기준 available_from 부여와 이벤트 시점 조인(as_of) 작업에 반드시 사용. 재무제표, 재무비율, 재무위험, 한계기업, 이자보상배율, 계정 매핑, 누수 없는 재무 변수 조인이면 이 스킬."
---

# Financial Risk Metrics — 재무위험 지표

공시 반응이 기업의 재무 상태에 따라 어떻게 다른지 보려면, **이벤트 시점에 시장이 알 수 있었던** 재무위험이 필요하다. 계산은 `src/analysis/risk_metrics.py`로 한다.

```python
import sys; sys.path.insert(0, "src/analysis")
from risk_metrics import build_metrics, as_of
m = build_metrics(fin, filings)          # fin = meta/financials_api.csv, filings = meta/filings_selected.csv (dtype=str)
ev = as_of(events, m, date_col="event_date")
```

함수를 고치면 `src/analysis/test_risk_metrics.py`로 확인한다.

## 1. 계정 추출 규칙

- **연결(CFS) 우선**, 없으면 별도(OFS). 어떤 것을 썼는지 `fs_div`에 남는다.
- 계정은 `account_id`(표준 계정)로 먼저 찾고, 없으면 계정명 규칙으로 찾는다. 둘 다 없으면 결측으로 둔다 — 비슷한 계정으로 임의 대체하지 않는다.
- **손익·현금흐름은 연초부터 누적(YTD)**으로 통일한다. 분기보고서는 3개월 값과 누적 값이 함께 있어서 섞이면 같은 기업의 분기 비율이 들쭉날쭉해진다.
- 재무상태표(BS)는 보고서 기준일 잔액.

## 2. 지표와 예외 처리

| 지표 | 정의 | 예외 처리 |
|---|---|---|
| debt_ratio | 부채총계 / 자본총계 | 자본 ≤ 0이면 NaN + `capital_impaired=True` |
| liab_to_assets | 부채총계 / 자산총계 | 자본잠식 기업도 비교 가능해서 회귀에는 이쪽을 기본으로 |
| borrowing_dependence | (차입금 + 사채) / 자산총계 | 차입금 계정명 합산이라 근사치. 리스부채 포함 여부는 팀 결정 |
| current_ratio | 유동자산 / 유동부채 | |
| op_margin, net_margin | 영업이익·순이익 / 매출 (YTD) | 매출 0이면 NaN |
| roa_ytd, ocf_to_assets_ytd | 순이익·영업현금흐름 / 자산총계 | 분기 값은 연환산하지 않은 YTD — 비교할 때 같은 분기끼리 |
| icr (이자보상배율) | 영업이익 / 이자비용 | 이자비용: 현금흐름표 "이자의 지급" 우선, 없으면 "금융원가"(근사, 외환손실 등 포함돼 과대). `interest_source`로 구분. 이자비용 0·결측이면 NaN (무한대로 두지 않음) |
| marginal (한계기업) | 사업보고서 기준 icr < 1이 3년 연속 | 그해 사업보고서 공시일부터 알 수 있는 정보 |
| log_assets | log(자산총계) | 기업 규모 통제용 |

정의를 바꾸면 `docs/dictionary/financial_metrics.md`(지표 정의서)와 코드를 같은 커밋에서 바꾼다. 상세 근거와 대안은 `references/metric-definitions.md`.

## 3. 시점 처리 (가장 중요)

- `available_from` = 그 보고서의 **최초 공시일**. 정정공시일이 아니다(정정 전 수치도 그날부터 시장에 공개됨). API의 접수번호로 못 찾으면 같은 기간 정기보고서 중 가장 이른 공시일을 쓴다.
- `as_of()`는 이벤트일 **이전**에 공개된 가장 최신 지표만 붙인다. 공시 당일 공개분은 제외(시각을 모르므로).
- 예: 2026-03-16 사업보고서 공시 → 3/16 이벤트에는 2024년 지표, 3/17 이벤트부터 2025년 지표.
- 실적 기간 말일(12/31)로 조인하면 3개월 앞선 정보를 쓰게 된다. 이것이 이 프로젝트에서 가장 흔하고 치명적인 누수다.

## 4. 산출물

- `data/processed/risk_metrics.parquet` (기업 × 보고서 × 지표 + available_from)
- `docs/dictionary/financial_metrics.md` — 팀원이 읽는 지표 정의서 (위 표 + 예시 기업 1곳의 실제 계산)
- 결측 리포트: 지표별 결측률, 금융원가 근사 비율, 자본잠식 기업 목록

## 원칙

- 회계 판단(리스부채를 차입금에 넣나 등)이 결과를 바꾸면 선택지와 영향을 적어 팀 결정으로 회부하고 ADR로 남긴다.
- 지표 수가 많다고 연구가 좋아지지 않는다. 회귀에는 선행연구 근거가 있는 핵심 5~8개만 넣고 나머지는 부록으로.
