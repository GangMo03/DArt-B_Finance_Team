# 사건별 중요성·공개 시점·시장 관측 검수

> 현재 누적 검수는 [current_review.json](current_review.json)이 가리키는 [updates_20261112](updates_20261112/README.md)를 사용한다. 중요성 승인 사건 7건과 활성 사건 20건의 매핑을 담는다. 아래의 기존 3건 표는 과거 기준본으로 보존한다.

2026-11-12 사용자와 검수한 **EV01·EV02·EV05만** 기록한다. 기존 상위 폴더의 CSV 7개, 골든셋 50문항, 채점 규칙, 유형 검수 및 CAR 산출물과 별도인 누적 연구자료다. 사건의 경제적 중요성과 실제 수익률 방향은 서로 다른 판단이다.

## 파일과 한 행의 단위

| 파일 | 행 기준 / 키 | 내용 |
|---|---|---|
| event_market_review.csv | 사건 검수 버전 / review_id | 중요성, 공개 시점 주장, 대표 관측 창, 근거 상태, 미확인 사항 |
| publication_timeline.csv | 단계 / stage_id | 배경 보도·조건부 통지·기사·미확정 해명·확정 공시·후속 정정·다른 계약의 동시 사건 |
| market_observations.csv | 사건별 수익률 관측 창 / observation_id | 사용자 제공 수익률과 로컬 가격·지수로 재계산한 값, 서로 다른 가격 기준 |
| evidence_registry.csv | 사건별 근거 항목 / evidence_id | 문서 namespace, URL, 로컬 원문 위치, 재검증 상태와 입증 범위 |
| user_review_input.json | 사용자 검수 입력 스냅샷 | 입력값을 가공값과 구분해서 보존 |
| saved_original_check.json | 저장 공식 본문 재열람 | EV05 공시 원문 해시·본문; EV01/02의 새 원문 검증을 주장하지 않음 |
| document_candidates.json | 공시 목록의 후보 | EV05 신규 388과 같은 날 정정 393. **393이 스위스 고객 계약이라는 대응은 미확인** |
| linkage_and_provenance_issues.json | 미해결 연결·출처 이슈 | EV01 선행 보도, EV05 중복 URL·서로 다른 가격값 |
| protected_inputs_sha256.json | 작업 전 기존 파일 해시 | 기존 데이터·채점기·규칙·팀원 코드 보존 검사 |
| validation_results.json / review_report.md | 실제 실행 기록 / 검수 보고 | 수치·키·연결·원본 보존·기존 테스트 결과 |
| build_review.py / validate_review.py | 생성기 / 읽기 전용 검사기 | 생성기는 기존 출력이 있으면 거부. 검사기는 기본적으로 파일을 쓰지 않음 |
| git_status_before.txt | 작업 전 Git 상태 | 앞선 채점 작업의 미커밋 변경과 구별 |

CSV는 UTF-8 BOM, ID·코드는 문자열이다. 빈 값은 미확보/해당 없음이며 0이나 FALSE를 뜻하지 않는다. 상태·설명 열에서 이유를 확인한다. 이 패키지는 세 사건만 사용자 검수 기록으로 저장한 것이며 다른 사건이나 전체 골든셋 검수 완료를 의미하지 않는다.

## 사건 검수 표의 해석

- `event_id`는 기존 연구용 그룹과 연결하며 공시 접수번호·계약번호가 아니다. `review_id`는 검수 버전 ID다. 같은 사건을 재검토하면 새 review_id로 기록하고 이전 버전을 덮어쓰지 않는다.
- `materiality_label=YES`, `materiality_reason`, `materiality_basis`는 **사용자 중요성 판단**이다. 음(-)의 수익률이라고 NO로 바꾸지 않는다. 사용자 판단은 법정 중요공시 해당 여부나 통계적 유의성 판정이 아니다.
- `amount_krw`, `amount_kind`, `revenue_ratio_percent`, `revenue_basis`는 계약금액과 증자 추진 계획을 구분한다. EV02 약 2조원은 **최초 보도의 근사 조달 계획**이며 최종 조달액이나 계약금액이 아니다.
- `earliest_confirmed_publication_datetime`, `earliest_publication_source`는 사용자 검수의 최초 확인값이다. `earliest_publication_scope`와 `earliest_publication_verification_status`를 함께 읽는다. 철저한 선행 검색을 완료한 절대 최초 공개로 해석하지 않는다.
- EV01에는 기존 2023-04-21/11-01 선행 프로젝트 보도가 존재한다. 이번 2024-01-31 시각은 **회사별 확정 계약조건 공개**라는 범위로 기록하며, 앞선 보도와 동일 계약인지 별도 확인한다. 2023-10-31 조건부 통지 체결일을 공개일로 복사하지 않는다.
- `earlier_disclosure_status=UNCONFIRMED...`는 선행 공개가 없다는 뜻이 아니다. EV01 기존 선행 보도, EV05 동일 계약 선행 보도 여부를 모두 미해결로 남긴다.
- `formal_disclosure_datetime`은 정확한 시각이 주어진 경우만 채운다. EV02는 08-23 날짜만 확보해 `formal_disclosure_date`에 쓰고 datetime은 비운다. EV05의 초 단위 시각은 **증권사 기록 기반 사용자 제공값**으로, DART 원문이 게시 시각까지 입증한 것은 아니다.
- `first_reaction_trading_date`는 이번 사용자의 **KRX 정규장 관측 시작일**이다. EV01은 장중 공시일, EV02는 첫 보도 다음 거래일, EV05는 장후 공시 다음 거래일이다. EV01 당일 종가 반응에는 공시 이전 당일 움직임도 포함된다. NXT 최초 반응을 뜻하지 않는다.
- `stock_return`, `market_return` 단위는 **%**이고 `market_adjusted_return`은 **%p**다. 모두 `observation_start_date/end_date`의 같은 창을 비교한다. EV01 대표값은 01-30 종가→02-01 종가로, `first_reaction_trading_date` 하루 수익률과 다르다.
- `simultaneous_events`, `attribution_status`는 인과적 기여도의 한계를 기록한다. EV05 근접 정정은 **다른 고객의 다른 계약**이다. 신규 계약의 정정 이력으로 자동 연결하지 않는다.
- `evidence_urls`/`evidence_ids`는 JSON 배열을 CSV 셀에 담는다. URL을 달았다고 이번에 본문을 열람한 것은 아니다. `fact_verification_status`, `market_verification_status`, `review_status`, `unresolved_issues`와 근거 레지스트리를 확인한다.
- `kind_document_id`와 `dart_rcept_no`는 분리한다. 14자리라는 이유로 대응시키지 않는다. EV01/02의 DART 대응은 공란이고 `dart_kind_mapping_status=NOT_ASSERTED`다.

## 타임라인·원문 출처

타임라인의 `occurrence_date`는 내부 체결 등 발생일, `publication_date/datetime`은 외부 공개일/시각이다. 시간대는 Asia/Seoul(+09:00)이다. `datetime_precision=DATE/MINUTE/SECOND`를 보존하며 초를 모르는 분 단위 값에 임의로 초를 붙이지 않는다.

`legacy_information_id`는 원본 `information_history.csv`와의 참고 연결이다. 기존 EV05-I01/I02는 같은 비공식 URL을 공유하므로 이 URL만으로 동일 계약으로 JOIN하면 안 된다. I02를 신규 계약 DART `20260910800388`로 승격하지 않았다. 공시 목록의 정정 후보 `20260910800393`은 본문·고객·시각 매핑이 확인되지 않아 정정 단계의 확정 document_id로 넣지 않았다.

근거 레지스트리의 원문 경로는 **프로젝트 eval 폴더 기준**이다. `SAVED_ORIGINAL_READ`는 저장 본문을 읽고 해시를 대조한 상태, `PRIOR_VERIFICATION_RECORD_ONLY`는 이전 검증 기록만 재확인한 상태다. 기사 URL은 이번에 다시 열지 않았으므로 `USER_REFERENCE_NOT_REOPENED`다. 최초 공개 초 단위 시각·거래량·NXT·시가를 원문이 검증했다고 주장하지 않는다.

## 수익률 계산과 가격 기준

`market_observations.csv`의 사용자 수익률은 원래 표시 정밀도 그대로 둔다. `local_*return*`은 로컬 CSV 값으로 계산한 비반올림 Decimal 값이다.

```text
stock_return_percent = 100 × (end_close / start_close − 1)
market_return_percent = 100 × (end_KOSPI / start_KOSPI − 1)
market_adjusted_return_pp = stock_return_percent − market_return_percent
```

누적 구간도 일별 수익률을 단순 합산하지 않고 양 끝 종가를 쓴다. 이는 **단순 시장 대비 수익률 차이**이며 시장모형 AR·CAR·통계적 유의성·인과효과가 아니다. CAR 값은 어떤 열에도 채우지 않았고 `car_status=NOT_CALCULATED`다. 추정 모형이나 표본 N을 생성하지 않는다.

로컬 시장 경로 `../주가.csv`, `../코스피_코스닥_지수.csv`는 **프로젝트 루트 기준**이다. 공식 거래소 원시 자료의 출처/수정주가 기준을 새로 검증한 것은 아니다. 로컬 종가 시계열과 사용자 수익률이 두 자리 반올림 기준 일치한다는 대조다.

EV05는 사용자 제공 09-10 종가 1,423,000원→09-11 종가 1,415,000원과 로컬 CSV 1,412,046원→1,404,107원이 다르다. 각각 보존하며 수정주가·분할 등의 원인을 추정하지 않는다. 두 수익률 모두 반올림 -0.56%지만 가격 자체가 검증된 것은 아니다. 09-11 시가 1,406,000원은 사용자 제공값이며 로컬 종가 표로 검증할 수 없다. EV02 거래량 2.65배도 과거 거래량 자료가 없어 사용자 검수값으로만 저장한다.

## 안전한 JOIN과 후속 검수

```python
from pathlib import Path
import pandas as pd

base = Path('research/disclosure_features/event_market_review')
reviews = pd.read_csv(base/'event_market_review.csv', dtype=str, keep_default_na=False)
observations = pd.read_csv(base/'market_observations.csv', dtype=str, keep_default_na=False)
timeline = pd.read_csv(base/'publication_timeline.csv', dtype=str, keep_default_na=False)
events = pd.read_csv(base.parent/'golden_events_20.csv', dtype=str, keep_default_na=False)
# 3→3. 사건 마스터를 붙여도 원본 상태를 바꾸지 않는다.
joined = reviews.merge(events[['event_id','company']], on='event_id',
                       validate='many_to_one', suffixes=('', '_legacy'))
assert len(joined) == len(reviews)
# 대표 관측은 3→3. 타임라인은 1:N이므로 상세 분석에서만 별도로 붙인다.
primary = reviews.merge(observations, left_on='primary_observation_id', right_on='observation_id',
                        validate='one_to_one', suffixes=('', '_observation'))
assert len(primary) == len(reviews)
```

타임라인과 관측을 event_id만으로 동시에 JOIN하면 사건별 M×N 중복이 생긴다. `review_id`, `primary_observation_id`, `stage_id`를 목적에 맞게 쓴다. 회사명만으로 시장 자료와 자동 JOIN하는 일반 규칙을 만들지 않았다. 이번 로컬 종가 대조는 세 사건에 대해 기존 event_id·6자리 stock_code·명칭이 일치함을 확인한 한정 검사다. 기업 목록 전체로 확대하려면 corp_code/stock_code의 검증된 매핑이 필요하다.

추가 사건은 사용자 검수 입력, 새 review_id와 고유 단계/관측 ID, 근거 상태, 같은 창의 시장 대조 및 미확인 사항을 함께 추가한다. 기존 기록을 수정하려면 변경 사유와 이전 버전을 보존한다. `build_review.py`는 최초 세 사건의 재현용이며 기존 출력이 있으면 거부한다.

검사: 프로젝트 루트에서 `python -B research/disclosure_features/event_market_review/validate_review.py`. 출력 파일 기록은 명시적으로 `--record`를 줄 때만 가능하며 기존 결과를 덮어쓰지 않는다.
