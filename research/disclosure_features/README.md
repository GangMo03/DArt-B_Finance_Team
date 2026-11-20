# 공시 피처 연구자료: CSV 구조와 JOIN 안내

확인일: **2026-11-12**. 아래 행·열·키·매칭 수는 이 폴더의 CSV 7개를 직접 읽어 검사한 결과다. CSV는 수정하지 않았다. 행 수는 헤더를 제외한 데이터 레코드 수이며, 따옴표 안 줄바꿈 때문에 텍스트 줄 수와 다를 수 있다.

> **`README.txt`와의 관계**: 같은 폴더의 `README.txt`(18줄)는 CSV 패키지를 만들 때 쓴 초기 설명이다. **거기 적힌 내용은 이 문서에 모두 들어 있다**(인코딩 utf-8-sig, 행 수 47·20·72, 조인 키, "72개 공개이력이 72개 독립 사건은 아니다", "미공개·추정값을 0으로 대체하지 않는다", "장후 발표는 다음 거래일"). 그런데 `README.txt`는 **해시 고정 대상**이라(`eval/revisions/20261111_fact_001_005_rules/protected_sha256.json`·`eval/scoring_audit_cases.json`) 고치거나 옮기면 `eval/test_scoring.py`가 깨진다. **그대로 둔다.** 새로 읽는 사람은 이 문서를 본다.

## 1. 폴더와 데이터셋의 전체 목적

공시·뉴스 분석 AI의 피처 정의와 정답 후보를 검토하기 위한 **연구용 사건 20개** 패키지다. 공시 외에 기사, 검토·추진 단계, 회사 발표, 정정, 실행 결과도 함께 기록한다. 전 기업·전 공시를 망라한 거래 데이터나 최종 검증 완료된 수치 테이블이 아니다.

한 연구용 사건 그룹에 여러 공개이력이 연결되고, 공개이력 하나에서 여러 피처 후보가 분리된다. 핵심 흐름은 **사건 20개 → 공개이력 72개 → 피처 후보 92개**다. 20+72+92를 독립 공시 수로 합산하지 않는다.

근거로 확인한 자료:

- [기존 README.txt](README.txt): XLSX에서 나온 패키지라는 배경과 피처 후보 추출 방식.
- [원본 XLSX](공시유형별_피처정의서_정답샘플20건.xlsx): 기존 안내에 기재된 원본. 이번 수치 검사는 CSV 자체를 기준으로 했다.
- [골든셋 생성 코드](../../eval/build_golden.py): `EVENTS`는 `사건 ID`, `HISTORY`는 `information_id`로 읽고 피처 후보를 공개이력 ID로 연결한다. 기업별 수치에 붙일 종목코드도 사건 마스터를 통해 가져온다.
- [후속 골든셋 보완 코드](../../eval/complete_general_golden.py): 별도 검증·질문 대체가 있으므로 `eval/golden_set.jsonl`의 최신 검증 상태와 이 CSV의 상태를 동일시하지 않는다. 최신 근거를 CSV에 자동 역반영하는 관계가 아니다.

**기존 README.txt에는 `event_master.event_id`, `information_history.event_id`라는 개념적 표기가 있으나 실제 컬럼명은 두 파일 모두 `사건 ID`다.** 이 문서의 코드 예시는 실제 컬럼명으로 읽은 뒤 메모리에서만 이름을 맞춘다.

## 2. 전체 CSV 파일 목록과 역할 요약

| 파일 | 행 × 열 | 한 행의 기준 단위(grain) | 목적·권장 키 |
|---|---:|---|---|
| [event_master.csv](event_master.csv) | 20 × 16 | 연구용 사건 그룹 | 종목코드·대표 시점·이력 수를 가진 마스터, `사건 ID` |
| [golden_events_20.csv](golden_events_20.csv) | 20 × 12 | 같은 연구용 사건 그룹 | 대표값을 영문 컬럼으로 옮긴 리뷰 표, `event_id` |
| [information_history.csv](information_history.csv) | 72 × 12 | 사건에 연결된 정보 공개이력 한 행 | 공개 시점별 정보·출처, `information_id` |
| [golden_samples.csv](golden_samples.csv) | 92 × 13 | 공개이력에서 분리한 피처 후보 한 행 | 긴 형식(long format)의 원문자열 정답 후보, `sample_id` |
| [feature_dictionary.csv](feature_dictionary.csv) | 47 × 8 | 피처 정의 하나 | 정의서. 행 식별 후보는 `(유형, 피처명)`, 사건 JOIN 대상 아님 |
| [validation_issues.csv](validation_issues.csv) | 15 × 6 | 특정 사건의 검증 이슈 요약 | 현재는 사건별 최대 한 행, `사건 ID` |
| [validation_rules.csv](validation_rules.csv) | 15 × 4 | 검증·취급 원칙 하나 | 전역 정책 문서. 현재 `분야`는 유일하지만 사건 키가 아님 |

<!-- csv:event_master.csv rows=20 cols=16 -->
<!-- csv:golden_events_20.csv rows=20 cols=12 -->
<!-- csv:information_history.csv rows=72 cols=12 -->
<!-- csv:golden_samples.csv rows=92 cols=13 -->
<!-- csv:feature_dictionary.csv rows=47 cols=8 -->
<!-- csv:validation_issues.csv rows=15 cols=6 -->
<!-- csv:validation_rules.csv rows=15 cols=4 -->

인코딩은 UTF-8 BOM이므로 `encoding="utf-8-sig"`를 권장한다. ID와 종목코드는 문자열로 읽는다. 예를 들어 한화오션 `042660`, 삼성전자 `005930`의 앞자리 0을 보존해야 한다.

### 결측·중복 실측 요약

여기서 빈 값은 공백을 제거한 뒤 길이가 0인 셀이다. `UNKNOWN`, `NOT_DISCLOSED`, `미공개` 같은 **의미가 있는 문자열은 빈 셀이 아니다.** pandas 기본 NA 변환을 끄고 조사했다.

| 파일·컬럼 | 빈 셀 | 비고 |
|---|---:|---|
| information_history.`해당 공개의 직접 출처 URL` | 55/72 | 링크가 채워진 행 17개, 서로 다른 URL 16개 |
| information_history.`검증 메모` | 72/72 | 전 행 비어 있음 |
| golden_samples.`source_url` | 65/92 | 링크가 채워진 행 27개, 서로 다른 URL 16개 |
| 위 외 모든 컬럼 | 0 | 빈 셀 없음. 확인 완료를 뜻하지는 않음 |

7개 CSV 모두 완전히 동일한 중복 레코드는 **0개**다. 아래 기본 키의 결측·중복도 0개지만, 외래 키의 반복은 정상적인 1:N 구조다.

## 3. CSV별 컬럼 설명과 행 기준 단위

### 3.1 event_master.csv — 사건 마스터

20행, 16열. `사건 ID`가 기본 키 후보다. 실제 ID 집합은 EV01~EV20이며 비어 있거나 중복된 ID는 없다. 같은 기업이 지금은 한 사건씩 있어 기업명·종목코드도 20개 모두 유일하지만, 이것은 이 표본의 특성이다. 향후 동일 기업의 사건이 추가되면 유일하지 않다.

| 컬럼명 | 의미·주의 |
|---|---|
| `사건 ID` | 수기로 배정한 연구용 사건 그룹 ID. 공시 접수번호·계약번호가 아님 |
| `기업` | 연구 대상 상장사 이름. 직접 계약 당사자나 문서 제출 법인과 같다고 단정하지 않음 |
| `종목코드` | 대상 상장사의 6자리 코드. 이 폴더에서 기업 식별 코드를 제공하는 컬럼 |
| `사건 유형` | 연구용 사건 분류. 파이프라인 자동분류 라벨과 별도 체계 |
| `사건명` | 사람이 작성한 사건 설명·이름 |
| `가장 이른 확인일(배경 포함)` | 배경 기사 등을 포함해 조사에서 가장 이르게 확인한 날짜. 절대 최초 공시일 아님 |
| `대표 확정/기준일` | 대표값 해석에 사용한 기준일. 모든 공개이력의 공시일을 대신하지 않음 |
| `공개 이력 행 수` | 해당 사건에 속한 이력 수. 실제 72행의 사건별 집계와 전부 일치 |
| `대표 추출 정답(핵심 수치)` | 대표 수치·경과 설명 문자열. 여러 시점 값이 함께 있을 수 있음 |
| `기준일에 새로 확인된 정보` | 대표 기준일에 추가된 정보 설명 |
| `기준일 피처값` | 기준일 시점의 피처 요약 문자열. 정규화 수치 테이블이 아님 |
| `개별 근거 상태` | 기존 조사 당시 근거 상태 문자열. 최신 골든셋의 verified와 다름 |
| `대표 공시/출처 URL` | 사건 대표 링크. 최초 기사·각 공개행 전체의 근거를 대신하지 않음 |
| `샘플 판정` | 확정·조건부 등 자료의 사용 판단 |
| `타임라인 검증 원칙` | 선행·후속 정보를 같은 시점으로 섞지 않는 등의 주의 |
| `활용 범위` | 검증 샘플 등 사용 범위. 주가 기여도 정답이 아니라는 제한 포함 |

### 3.2 golden_events_20.csv — 사건 대표값 리뷰 표

20행, 12열. `event_id`가 유일하고 모든 ID가 마스터와 일치한다. 아래 대응 10개 컬럼은 ID별로 비교했을 때 **20행 모두 값이 일치**한다. 별도 20개 사건이나 추가 공시가 아니다.

| 컬럼명 | 의미·마스터 대응 |
|---|---|
| `event_id` | 마스터 `사건 ID` |
| `company` | `기업` |
| `event_type` | `사건 유형` |
| `event_name` | `사건명` |
| `earliest_confirmed_or_background_date` | `가장 이른 확인일(배경 포함)` |
| `reference_date` | `대표 확정/기준일` |
| `representative_gold_value_raw` | `대표 추출 정답(핵심 수치)` 원문자열 |
| `reference_point_value_raw` | `기준일 피처값` 원문자열 |
| `verification_status` | `개별 근거 상태` 문자열. boolean verified 아님 |
| `sample_judgement` | `샘플 판정` |
| `source_url` | `대표 공시/출처 URL` |
| `notes` | 대표값과 공개시점별 후보값의 구별 안내. 마스터의 특정 컬럼을 그대로 옮긴 값은 아님 |

종목코드는 이 파일에 없으므로 필요한 경우 마스터에서 `event_id`로 붙인다. 두 표를 UNION하면 같은 사건이 두 번 들어간다.

### 3.3 information_history.csv — 공개이력

72행, 12열. `information_id`는 유일·비결측이다. `사건 ID`는 20종이며 여러 행에 반복된다. **한 행이 독립된 공시 문서 하나라는 뜻은 아니다.** 공시·기사·검토·관련 별도 계약 등이 섞여 있다.

| 컬럼명 | 의미·주의 |
|---|---|
| `information_id` | 공개이력 행 ID. 예: EV01-I03. 연결은 전체 문자열로 수행 |
| `사건 ID` | 사건 마스터의 외래 키. golden_events의 `event_id`와 명칭이 다름 |
| `기업` | 연구 대상 상장사. 공개행 ID로 연결 후 마스터와 기업명 일치 확인 가능 |
| `공개일` | 해당 정보가 공개된 것으로 기록된 날짜. 계약일·거래일·최초 제출일과 구별 |
| `정보 단계` | 입찰·보도·확정·정정 등 당시 단계 |
| `변화 유형 코드` | NEW_EVENT, RELATED_EVENT, VALUE_REVISED 등의 변화 설명. `|`로 복수 코드가 있을 수 있음 |
| `이번 공개에서 새로 알게 된 내용` | 이전 정보 대비 새로 공개된 내용 |
| `당시 공개 피처/값` | 당시 값의 원문자열. 여러 키=값·자유서술·단위를 포함 |
| `근거 검증 상태` | 공식 원문·기존 조사·재확인 필요 등의 상태 문자열 |
| `해당 공개의 직접 출처 URL` | 해당 공개행의 출처. 55개 빈 값, 일부는 언론·회사·재전재 링크 |
| `공개 시각/거래일 주의` | 시각 미검증·장후 등. 표준 timestamp나 확정 이벤트 거래일 필드는 아님 |
| `검증 메모` | 별도 검증 주석란. 현재 72개 전부 빈 값 |

`(사건 ID, 공개일)`은 **유일하지 않다**. EV05의 2026-09-10에 EV05-I01·EV05-I02 두 행이 있다. 같은 날·같은 기업이라는 이유로 합치지 않는다.

### 3.4 golden_samples.csv — 공개이력에서 분리한 피처 후보

92행, 13열. `sample_id`는 유일·비결측이다. 72개 `information_id`를 모두 포함하고, 공개이력당 1~3행이다. 현재 `(information_id, feature_name_raw)`도 92조합이 유일하지만, 권장 식별자는 명시적인 `sample_id`다. 미래에도 같은 이름이 반복되지 않는다는 보장은 없다.

| 컬럼명 | 의미·주의 |
|---|---|
| `sample_id` | 후보 행 ID. 예: EV01-I03-F01. 접수번호 아님 |
| `event_id` | 연구용 사건 그룹의 외래 키 |
| `information_id` | 원본 공개이력의 외래 키. 이력 JOIN의 권장 키 |
| `company` | 공개이력의 `기업` 복사값 |
| `published_date` | 공개이력의 `공개일` 복사값 |
| `stage` | 공개이력의 `정보 단계` 복사값 |
| `feature_name_raw` | 원문자열에서 분리한 피처명. 주로 한글이고 표준 metric 코드가 아님 |
| `feature_value_raw` | 후보값 문자열. 금액·단위·미공개·근사치 등이 혼재 |
| `value_status` | 이 후보 파일의 값 상태. 아래 실제 분포 참조 |
| `evidence_status` | 공개이력의 `근거 검증 상태` 복사값 |
| `source_url` | 공개이력의 직접 URL 복사값. 동일 URL이 여러 피처에 반복됨 |
| `raw_disclosed_features` | 분리 전 공개이력의 `당시 공개 피처/값` 전체 |
| `extraction_note` | 기계적 문자열 분리이며 원문 독립 검증 완료를 뜻하지 않는다는 설명 |

92행을 `information_id`로 원본과 대조한 결과 사건·기업·공개일·단계·근거 상태·URL·분리 전 문자열은 **모두 일치**했다.

실제 `value_status`는 AS_RECORDED 77, UNCONFIRMED 8, NOT_DISCLOSED 3, ESTIMATED_OR_APPROX 3, NOT_APPLICABLE_OR_NONE 1이다. 정의서의 CONFIRMED 등을 이 후보 파일에 이미 적용했다고 해석하지 않는다. `AS_RECORDED`는 독립 검증 완료가 아니다. 15행의 `feature_name_raw=raw_disclosure_summary`는 요약 문자열을 보존한 것으로, 수치 피처 한 개라고 단정할 수 없다.

### 3.5 feature_dictionary.csv — 피처 정의서

47행, 8열. 한 행은 데이터 관측값이 아닌 **피처 명세**다. 현재 `피처명` 단독과 `(유형, 피처명)` 모두 47개 유일·비결측이다. 정의서의 유일성은 관측 테이블과 직접 연결 가능하다는 뜻이 아니다.

| 컬럼명 | 의미 |
|---|---|
| `유형` | 공통 또는 공급계약·주주환원 등 피처 적용 영역 |
| `피처명` | event_id, contract_amount 등 정의하는 필드의 명칭 |
| `구분` | 필수·필수 시도·조건부·선택·산출 등 취급 |
| `형식/단위` | string, KRW/share, number+unit 등 기대 형식 |
| `정의·추출 규칙` | 값의 의미 및 추출 방법 |
| `예시` | 명세 이해용 예시. 분석 표본값이 아님 |
| `누락/예외` | UNKNOWN·NOT_DISCLOSED 등 미확인·예외 처리 |
| `근거·계산` | 원문 필드·수기 배정·계산식 등 근거 |

`golden_samples.feature_name_raw` 61종과 정의서 `피처명`을 정확히 비교하면 **92행 중 일치 0행**이다. 예를 들어 후보의 `계약액`을 `contract_amount`, `매출비`를 `revenue_ratio_pct`로 해석하려면 별도의 검토된 매핑이 필요하다. 정의서에는 개별 기업·사건·공시의 관측값이 없으므로 사건 ID나 기업명으로 일반 JOIN하지 않는다.

### 3.6 validation_issues.csv — 사건별 이슈

15행, 6열. 현재는 `사건 ID`가 유일·비결측이고 전부 마스터에 존재한다. 사건 20개 중 15개에 대한 이슈 목록이므로 관계는 사건→이슈 **1:0..1**이다. 향후 한 사건에 여러 이슈가 추가되면 관계가 바뀔 수 있다.

| 컬럼명 | 의미 |
|---|---|
| `사건 ID` | 이슈가 속한 연구용 사건 키 |
| `기업` | 연구 대상 상장사. 마스터와 15행 모두 일치 |
| `등급` | 상·중 등 검증 이슈 수준. 공시 중요도 점수와 동일시하지 않음 |
| `검증 이슈` | 잘못 해석하기 쉬운 시점·범위·동일성 문제 |
| `현재 처리` | 분리·보류·시점 유지 등 처리 방침 |
| `자료 제작 판정` | 사용·조건부 사용 등 자료 사용 판단 |

EV03·EV06·EV09·EV11·EV18에는 이슈 행이 없다. 이것이 검증 완료·오류 없음이라는 판정은 아니다. 문서·피처별 이슈 FK가 없으므로 사건 이슈를 모든 자식 행에 붙여도 각 행에 독립적으로 확인된 이슈라고 해석하지 않는다.

### 3.7 validation_rules.csv — 전역 검증 원칙

15행, 4열. 한 행은 검증 정책이다. 현재 `분야` 15개는 유일·비결측이지만 사건·문서 FK는 없다.

| 컬럼명 | 의미 |
|---|---|
| `분야` | 행 정의·날짜·과거 정보 등 정책 주제 |
| `원칙` | 해당 정책 설명 |
| `예시` | 이해를 위한 사례. 특정 사건에 대한 외래 키가 아님 |
| `검증 시 처리` | 정책 적용 방법 |

자동으로 실행되는 코드나 문항별 채점 규칙이 아니다. 정책 적용 결과를 JOIN하려면 별도의 rule_id와 적용 대상 ID·검토 결과를 기록한 표가 필요하다.

## 4. CSV 간 관계도 및 식별자 설명

```mermaid
erDiagram
    EVENT_MASTER ||--|| GOLDEN_EVENTS_20 : "사건 ID = event_id"
    EVENT_MASTER ||--|{ INFORMATION_HISTORY : "사건 ID"
    INFORMATION_HISTORY ||--|{ GOLDEN_SAMPLES : "information_id"
    EVENT_MASTER ||--|{ GOLDEN_SAMPLES : "사건 ID = event_id"
    EVENT_MASTER ||--o| VALIDATION_ISSUES : "사건 ID; 현재 최대 1행"
```

feature_dictionary와 validation_rules는 정의·정책 문서여서 위 관측 데이터 관계도에 FK로 넣지 않았다. 현재 확인한 사실은 다음과 같다.

| 검사 대상 | 유일값/행 | 결측 키 | 중복 키 그룹·주의 |
|---|---:|---:|---|
| master.`사건 ID` / events.`event_id` | 각각 20/20 | 0 | 0, 양쪽 ID 집합 동일 |
| history.`information_id` | 72/72 | 0 | 0 |
| history.`사건 ID` | 20/72 | 0 | 18그룹이 여러 행, 중복 초과행 52 |
| history.`(사건 ID, 공개일)` | 71/72 | 0 | EV05 한 그룹에 2행 |
| samples.`sample_id` | 92/92 | 0 | 0 |
| samples.`information_id` | 72/92 | 0 | 17그룹이 여러 행, 중복 초과행 20 |
| samples.`(information_id, feature_name_raw)` | 92/92 | 0 | 현재 0, 향후 유일성 보장 아님 |
| issues.`사건 ID` | 15/15 | 0 | 0 |
| dictionary.`피처명` / `(유형, 피처명)` | 각각 47/47 | 0 | 0, 정의 행의 식별 후보 |
| rules.`분야` | 15/15 | 0 | 0, 정책 행의 식별 후보 |

모든 history·samples·issues 사건 키가 마스터에 매칭됐고, samples의 72개 공개이력 키도 원본 72개와 일치했다. 기업명도 사건 키 기준으로 비교해 불일치 0개다. ID 표기에서 사건·순번을 추정 분해하지 않고 명시 컬럼을 사용한다.

**연구용 event_id 하나는 반드시 계약 하나가 아니다.** 실제 데이터에 다음 사례가 남아 있다.

- EV05-I01·I02: 같은 날 신규 유럽 CMO 계약과 기존 다른 계약 정정. 출처 URL도 같은 재전재 링크를 사용하므로 문서 대응을 별도 재확인해야 한다.
- EV08-I03: 11-26 북미 신재생 계약은 데이터센터 계약과 별도지만 같은 EV08 그룹에 포함돼 있다. 이슈 표에는 별도 event_id 필요가 기록돼 있으나 CSV를 분리 수정한 상태는 아니다.
- EV13-I01: 선박투자와 Vale 운송계약 동일성은 미확정이며 직접 병합 금지가 기록돼 있다.

같은 그룹은 관련 연구자료라는 뜻으로 사용하고, 금액 합산·계약 중복 제거·정정 연결에는 별도 계약 식별과 원문 검토가 필요하다.

## 5. 사건별·공시별·기업별 JOIN 방법

아래는 컬럼명을 메모리에서 `event_id`, `information_id`로 맞춘 뒤 실제 left JOIN한 결과다. `unmatched`는 기준 쪽의 미매칭 행 수다. `validate`를 함께 사용해 예상 관계가 깨지면 오류를 내도록 권장한다.

| 기준 → 연결 | 키 | validate | 기준 → 결과 | 미매칭 | 권장 용도·위험 |
|---|---|---|---:|---:|---|
| events → master | event_id | one_to_one | 20 → 20 | 0 | 대표표에 종목코드 추가. 같은 사건을 새 표본으로 세지 않음 |
| history → events | event_id | many_to_one | 72 → 72 | 0 | 공개이력에 사건 유형 등 추가 |
| history → master | event_id | many_to_one | 72 → 72 | 0 | 공개이력에 종목코드·연구 대상 기업 추가 |
| events → history | event_id | one_to_many | 20 → 72 | 0 | 사건별 전체 공개이력 펼치기. 사건 대표값이 반복됨 |
| samples → history | information_id | many_to_one | 92 → 92 | 0 | 피처 후보의 정확한 공개행 문맥 연결 |
| history → samples | information_id | one_to_many | 72 → 92 | 0 | 공개이력별 후보값 펼치기. 원래 공개행은 반복됨 |
| samples → events | event_id | many_to_one | 92 → 92 | 0 | 사건 유형·대표일 추가 |
| samples → master | event_id | many_to_one | 92 → 92 | 0 | 종목코드 추가 |
| issues → master | event_id | many_to_one | 15 → 15 | 0 | 이슈별 기업 코드 확인 |
| events → issues | event_id | one_to_one | 20 → 20 | 5 | 이슈 없는 사건 보존. inner이면 15행만 남음 |
| history → issues | event_id | many_to_one | 72 → 72 | 10 | 사건 이슈 참고용. inner이면 62행 |
| samples → issues | event_id | many_to_one | 92 → 92 | 15 | 사건 이슈 참고용. inner이면 77행 |

<!-- join:events_to_master rows=20 unmatched=0 -->
<!-- join:history_to_events rows=72 unmatched=0 -->
<!-- join:history_to_master rows=72 unmatched=0 -->
<!-- join:events_to_history rows=72 unmatched=0 -->
<!-- join:samples_to_history rows=92 unmatched=0 -->
<!-- join:history_to_samples rows=92 unmatched=0 -->
<!-- join:samples_to_events rows=92 unmatched=0 -->
<!-- join:samples_to_master rows=92 unmatched=0 -->
<!-- join:issues_to_master rows=15 unmatched=0 -->
<!-- join:events_to_issues rows=20 unmatched=5 -->
<!-- join:history_to_issues rows=72 unmatched=10 -->
<!-- join:samples_to_issues rows=92 unmatched=15 -->

master와 events는 같은 사건 집합을 나타내므로 필요한 컬럼을 가진 쪽을 부모 표로 선택한다. 중복 컬럼에는 명확한 suffix를 붙인다. `on`을 생략해 이름이 같은 모든 컬럼으로 암묵적으로 결합하지 않는다.

### N:M JOIN으로 행이 늘어나는 실제 사례

- **history와 samples를 event_id만으로 결합:** 사건 안에서 공개이력과 후보가 서로 교차해 **382행**이 된다. EV01은 3공개행×5후보=15행이며, 올바른 information_id 결합의 5행과 다르다.
- **history와 samples를 기업명만으로 결합:** 이번에도 **382행**이다. 현재 1기업 1그룹이기 때문에 같은 수가 나오지만, 향후에는 별도 사건까지 교차할 수 있다.
- **대표일을 공개행 ID 대신 사용:** events의 `(event_id, reference_date)`와 history의 `(event_id, published_date)`를 결합하면 **20→21행**이다. EV05가 2행으로 늘어난다.
- **URL로 결합:** 빈 URL을 제외해도 history 17행과 samples 27행을 결합하면 **30행**이다. 동일 URL을 쓰는 별도 공개행끼리 교차한다. 빈 문자열도 매칭하면 55×65 조합이 더해져 **3,605행**이 된다.

<!-- join:unsafe_history_samples_event_only rows=382 unmatched=0 -->
<!-- join:unsafe_company_history_samples rows=382 unmatched=0 -->

위 방식은 올바른 공개행 대응을 얻는 JOIN으로 사용하지 않는다. `drop_duplicates()`로 뒤늦게 중복을 지워도 잘못 연결된 사실관계는 복구되지 않는다.

### 공시 문서별 연결

이 패키지에는 구조화된 `rcept_no`·`document_id`·`citation_namespace` 컬럼이 없다. 공개행 URL은 17/72행에 있고, 이 중 KIND 공식 호스트는 9행이며 나머지는 기사·회사·재전재 등이다. 공개이력 CSV에 DART 공식 호스트 URL은 없다.

KIND URL의 14자리 문서 식별자는 DART 접수번호와 동일하다고 확인된 값이 아니다. 제삼자 URL에 14자리 숫자가 있어도 검증된 DART 번호로 채택하지 않는다. URL 자체도 결측·중복·홈페이지 링크가 있어 문서 기본 키로 사용할 수 없다.

필요한 추가 표(**제안이며 현재 7개 CSV에는 없음**):

| 추가 표 | 최소 필요 내용 |
|---|---|
| 공개행–문서 대응표 | information_id, source_type, namespace, document_id, 공식 URL, 실제 공개일·시각, 대조 상태 |
| KIND–DART 대응표 | 두 namespace의 번호 및 같은 문서·버전이라고 확인한 근거. 미확인 대응은 빈 값·보류 |
| 계약 대응표 | 연구용 event_id, information_id, 독립 contract_id, 계약 당사자·대상물·경제적 범위, 원공시/정정 관계와 근거 |

한 공개행에 복수 문서가 연결되거나 한 문서에 복수 공개 내용이 있을 수 있으므로, 대응표의 관계는 실제 자료 확보 후 검사한다. 현재 URL만으로 1:1 관계를 확정하지 않는다.

### 기업별 연결

먼저 event_id로 master의 `종목코드`를 붙이고 **연구 대상 상장사** 단위로 집계한다. 현재 20기업·20코드가 1:1이지만, 기업별 금액 합계는 시점 변경·후보 분리에 따른 중복을 제거하는 별도 설계가 필요하다.

외부 파이프라인의 `stock_code`/`corp_code`, 재무·주가 데이터에 연결하려면 코드 체계·기준 시점·상장사/제출 법인 구분을 확인한 기업 매핑이 필요하다. `종목코드`와 `stock_code`는 연결 후보지만 외부 데이터와의 매칭률은 이번에 검사하지 않았다. 이 폴더에는 DART `corp_code`가 없다.

기업명에는 약칭·표기 변경이 있으므로 `현대차`, `한국전력` 등을 외부 정식 명칭과 자동으로 동일시하지 않는다. 상장 모회사와 계약 주체인 자회사를 이름·코드만으로 같은 법인으로 취급하지 않는다.

## 6. 실제 JOIN 예시

다음 Python 블록은 **프로젝트 루트에서 순서대로** 실행하는 예시다. CSV를 읽고 메모리에서만 연결하며 파일을 저장하지 않는다. 문서 검증 스크립트도 이 블록을 실제 실행해 행 수를 확인한다.

```python
from pathlib import Path
import pandas as pd

base = Path("research/disclosure_features")
def read_csv(name):
    return pd.read_csv(base / name, encoding="utf-8-sig",
                       dtype=str, keep_default_na=False)

master = read_csv("event_master.csv").rename(columns={
    "사건 ID": "event_id", "기업": "master_company", "종목코드": "stock_code"
})
events = read_csv("golden_events_20.csv")
history = read_csv("information_history.csv").rename(columns={
    "사건 ID": "event_id", "기업": "history_company", "공개일": "published_date"
})
samples = read_csv("golden_samples.csv")
issues = read_csv("validation_issues.csv").rename(columns={
    "사건 ID": "event_id", "기업": "issue_company"
})

assert master["event_id"].is_unique
assert events["event_id"].is_unique
assert history["information_id"].is_unique
assert samples["sample_id"].is_unique
assert issues["event_id"].is_unique  # 현재 CSV에서만 확인한 관계이므로 향후 재검사한다.
for frame, key in [(master, "event_id"), (events, "event_id"),
                   (history, "information_id"), (samples, "sample_id")]:
    assert frame[key].str.strip().ne("").all()

# 사건 대표표에 종목코드만 추가: 20 → 20
events_with_stock = events.merge(
    master[["event_id", "stock_code"]], on="event_id", how="left",
    validate="one_to_one", indicator="master_match"
)
assert len(events_with_stock) == 20
assert events_with_stock["master_match"].eq("both").all()

# 공개이력에 사건 정보 추가: 72 → 72
history_with_event = history.merge(
    events[["event_id", "event_type", "event_name"]], on="event_id", how="left",
    validate="many_to_one", indicator="event_match"
)
assert len(history_with_event) == 72
assert history_with_event["event_match"].eq("both").all()

# 공개이력 한 행과 그 피처 후보들: 72 → 92
history_long = history.merge(
    samples[["information_id", "sample_id", "feature_name_raw", "feature_value_raw"]],
    on="information_id", how="left", validate="one_to_many", indicator="sample_match"
)
assert len(history_long) == 92
assert history_long["sample_match"].eq("both").all()

# 후보 기준으로 원래 공개행·기업코드 연결: 92 → 92
sample_context = samples.merge(
    history[["information_id", "event_id", "history_company", "published_date", "정보 단계"]],
    on="information_id", how="left", validate="many_to_one",
    suffixes=("", "_history"), indicator="history_match"
)
assert len(sample_context) == 92
assert sample_context["history_match"].eq("both").all()
assert sample_context["event_id"].eq(sample_context["event_id_history"]).all()
assert sample_context["published_date"].eq(sample_context["published_date_history"]).all()
assert sample_context["company"].eq(sample_context["history_company"]).all()
sample_context = sample_context.merge(
    master[["event_id", "stock_code"]], on="event_id", how="left",
    validate="many_to_one", indicator="company_match"
)
assert len(sample_context) == 92
assert sample_context["company_match"].eq("both").all()

# 이슈 없는 사건도 보존: 20 → 20, 미매칭 5개
event_review = events.merge(
    issues[["event_id", "등급", "검증 이슈", "현재 처리", "자료 제작 판정"]],
    on="event_id", how="left", validate="one_to_one", indicator="issue_match"
)
assert len(event_review) == 20
assert event_review["issue_match"].eq("left_only").sum() == 5
assert set(event_review.loc[event_review["issue_match"].eq("left_only"), "event_id"]) == {
    "EV03", "EV06", "EV09", "EV11", "EV18"
}

# 기업별 '개수' 집계. 계약금액을 합산하는 코드가 아니다.
company_counts = (
    history[["information_id", "event_id"]]
    .merge(master[["event_id", "stock_code", "master_company"]],
           on="event_id", how="left", validate="many_to_one")
    .groupby(["stock_code", "master_company"], as_index=False)
    .agg(event_groups=("event_id", "nunique"),
         information_rows=("information_id", "nunique"))
)
assert len(company_counts) == 20
assert company_counts["information_rows"].sum() == 72

# 실제 예: EV01 → 3공개행 → 5후보. 본계약 행에는 피처 후보 3개.
assert set(history.loc[history["event_id"].eq("EV01"), "information_id"]) == {
    "EV01-I01", "EV01-I02", "EV01-I03"
}
ev01_contract = sample_context.loc[
    sample_context["information_id"].eq("EV01-I03"),
    ["sample_id", "feature_name_raw", "feature_value_raw", "stock_code"]
]
assert len(ev01_contract) == 3
assert ev01_contract["stock_code"].eq("329180").all()
```

위 마지막 결과는 다음과 같다. 아래 값은 **원본 CSV의 후보 문자열**이며 후속 골든셋 재검증 결과라고 바꿔 부르지 않는다.

| sample_id | feature_name_raw | feature_value_raw | stock_code |
|---|---|---|---|
| EV01-I03-F01 | 계약액 | 1,533,700,000,000 KRW | 329180 |
| EV01-I03-F02 | 매출비 | 16.96% | 329180 |
| EV01-I03-F03 | 종료 | 2028-04-15 | 329180 |

## 7. 현재 JOIN이 불가능하거나 주의해야 하는 부분

1. **공시별 분석:** information_id는 공개이력 키이고 rcept_no가 아니다. 구조화된 namespace·문서 매핑을 확보하기 전에는 72행을 72공시로 취급하지 않는다.
2. **계약별 분석:** event_id는 관련 연구자료 그룹이다. EV05·EV08·EV13의 별도/미확정 관계를 해결하기 전에는 단일 계약 금액으로 묶지 않는다.
3. **기업별 분석:** 종목코드는 master에서 전달하되 연구 대상 상장사 귀속만 의미한다. 연결회사·직접 계약당사자 귀속을 추가로 확인해야 한다.
4. **정의서와 후보값:** 한글 후보명과 영문 피처명 정확 매칭은 0/92. 검증된 이름·유형·단위·범위 매핑 없이 문자열 유사성이나 행 순서로 결합하지 않는다.
5. **검증 정책:** validation_rules는 전역 지침이다. `분야`나 사례 설명을 사건 키로 사용하지 않는다. validation_issues는 현재 사건 요약이며 특정 information_id/sample_id에 직접 귀속시키는 키가 없다.
6. **중복·누락:** many_to_one/one_to_many 검증을 넣고 `_merge`를 확인한다. URL 빈 값 또는 pandas NaN끼리의 결합도 행을 증식시킬 수 있다. 이슈 없는 5사건을 inner JOIN으로 제거하지 않는다.
7. **시점·수치:** 대표값에는 여러 시점 값이 있을 수 있다. reference_date 이후 확정치를 과거 공개행에 덮어쓰지 않는다. NOT_DISCLOSED/UNKNOWN/NOT_APPLICABLE을 0으로 바꾸지 않는다. raw 수치를 단순 numeric 변환하거나 같은 금액을 이력·피처 행마다 합산하지 않는다.
8. **기존 설명과 실제 파일의 차이:** 이전 참고 문서의 48개 피처 언급과 달리 현재 정의서는 47행이다. 현재 실제 컬럼·행 수를 우선한다. README.txt는 보존했으며 잘못된 영문 키 예시는 본 문서 1절에서 바로잡았다.

### 검증 재현

프로젝트 루트에서 실행한다. [validate_readme.py](validate_readme.py)는 CSV를 읽어 요약 JSON을 표준출력으로 내며, 파일·API·기존 산출물을 변경하지 않는다.

```powershell
.venv/Scripts/python.exe -B research/disclosure_features/validate_readme.py --check-readme
```

검사는 모든 CSV·컬럼 설명과 행/열 수, JOIN 결과, 키 연결·복사 필드 일치, 공개이력 수, README 예제의 실제 실행, CSV 읽기 전후 SHA-256 보존을 확인한다. HTML 주석의 검사 수치는 문서와 계산 결과가 어긋나면 검출하기 위한 표식이다. 근거 원문의 사실관계 재검증이나 외부 기업·문서 대응 확인까지 수행하는 검사는 아니다.
