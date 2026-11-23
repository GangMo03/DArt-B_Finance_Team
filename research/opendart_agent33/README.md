# DArtB OpenDART 에이전트 데이터

최신 Real Final의 선별 공시 19,229건에 대해 파싱 유형 33개, 원문 근거가 있는 추출값을 제공합니다. 금액과 주식 수는 문자열로 기록해 정밀도를 유지하고, 단위와 맥락을 같이 제공합니다. 판정이 어려운 값과 누락 필드는 공란으로 두었습니다.

전체 실행 결과를 팀 공유 자료에서 받습니다. 파서 개발 당시 집계에서 15,133건은 유형에 맞는 필드가 있었고, 67건은 보조 근거가 있었습니다. 3,375건은 원문이나 추출 규칙 보완이 필요했고 654건은 유형 검토 대상이었습니다.

## 팀에서 바로 사용하는 파일

| 파일 | 용도 |
|---|---|
| `results/agent_input.jsonl.gz` | 접수번호당 한 JSON 객체. 유형, 세부 사건, 방향, 처리 상태, 근거가 있는 필드 배열 |
| `results/fields.csv.gz` | 실제 추출값을 한 행씩 저장. 전후 표시, 단위, 원문 표·행·열 또는 기존 근거 연결 |
| `results/filings.csv` | 공시별 파싱 상태, 검토 상태와 원공시 연결 단서 |
| `results/type_coverage.csv` | 33개 유형별 공시 수와 파싱 범위 |
| `results/agent_examples.csv` | GitHub에서 바로 볼 수 있는 유형별 추출 예시와 원문 링크 |
| `results/field_coverage.csv` | 유형별·필드별 수치 또는 텍스트가 확인된 공시 수 |
| `results/needs_source_or_review.csv` | 아직 기본 필드를 못 뽑았거나 유형 검토가 필요한 공시 |
| `results/summary.json` | 파싱 건수, 출처와 정정 전후 범위 |
| `data/parser_schema.json` | 유형별 목표 필드와 허용 세부 사건 |
| `data/filing_parser_labels.csv` | 19,229건의 파싱용 라벨 |

CSV를 Excel에서 열 때는 접수번호·기업고유번호·종목코드를 텍스트로 가져옵니다. 팀 저장소에는 코드와 파서 설정을 둡니다. 실행 전에 팀 공유 데이터의 `filing_parser_labels.csv`를 `data/`에 두세요. 실행 결과는 `results/`에 생성됩니다. 팀원들은 `results/type_coverage.csv`와 `results/agent_examples.csv`로 전체 범위와 예시를 확인할 수 있습니다.

## 에이전트에서 읽기

```python
import gzip
import json
from decimal import Decimal

receipt = "20220111800144"
with gzip.open("results/agent_input.jsonl.gz", "rt", encoding="utf-8") as handle:
    doc = next((r for r in map(json.loads, handle) if r["rcept_no"] == receipt), None)

if doc:
    print(doc["parser_family"], doc["event_subtype"], doc["parse_status"])
    for item in doc["fields"]:
        if item["field_id"] == "amount" and item["unit"] == "KRW":
            print(Decimal(item["value"]), item["snapshot_role"], item["evidence"])
```

- `parsed`는 유형에 맞는 값이 한 가지 이상 있다는 뜻입니다. `context_only`는 본문 요약·제목·일자 등 보조 근거만 관측된 상태입니다.
- `needs_source_or_parser`의 `raw_status`로 ZIP이 입력에 없었는지, 원문을 읽고도 규칙으로 값을 찾지 못했는지 확인합니다. `review_label`은 유형 검토 대기입니다.
- `snapshot_role=before/after`는 해당 정정 비교의 전후입니다. 파싱 입력의 `original_receipt`·`previous_receipt`는 기존 근거가 연결된 때만 사용합니다. 동일한 표에도 거래 상대·주식 종류·연결/별도·분기/누계가 다를 수 있으므로 `context`와 `report_period`를 같이 읽습니다. 시점별 예상가와 확정가는 `price_kind`로 구분합니다.
- 원문에 구분된 계약 확정·예정·해지 금액은 `amount_kind`를 보존합니다. 실적은 `context.metric`에서 매출·영업이익·영업 KPI 등을 읽습니다. 여러 근거가 함께 있어도 금액을 단순 합산하지 않습니다.
- `evidence.origin`은 `direct_zip`, `direct_zip_specialized`, `verified_prior_11`, `saved_body_evidence`, `saved_body_excerpt`, `saved_correction_evidence` 중 하나입니다. 원문 표 위치를 입력이 제공한 경우 `table`, `row`, `column`으로 따로 기록합니다.
- `parser_schema.json`은 유형별 목표 필드를 정의합니다. 실제 산출물은 `field_coverage.csv`와 대조합니다. 자금용도별 금액, 최근 매출, 자기자본 및 예산 등 기존 수치는 필요한 경우 별도 관측 필드로 남깁니다.

## VS Code에서 원문으로 보완하기

1. 이 폴더를 VS Code에서 열고 `run_agent33.ipynb`를 엽니다.
2. `ZIP_ROOTS`를 원문 ZIP이 있는 로컬 `dart_dataset_final`에 맞춥니다. 기존 추출값은 동봉한 `results/fields.csv.gz`에서 읽습니다.
3. 별도 검토 결과를 반영하려면 `REVIEW_RESULTS`에 `review_full.csv` 또는 `review_collect.csv`의 경로를 입력합니다.
4. 파싱 셀을 실행하면 `results_local`에 결과를 저장합니다. 검토 CSV의 `accepted` 행이 기존 검토 대기 접수번호에 연결됩니다.

```powershell
python -m pip install -r requirements.txt
python .\build_agent.py --zip-root "C:\프로젝트\dart_dataset_final" --seed .\results\fields.csv.gz
```

PowerShell에서 검토 결과를 반영할 때는 위 명령에 `--review`와 CSV 경로를 추가합니다.

## R9 검토 결과 반영

리포 루트에서 실행합니다. `--zip-root`는 접수번호가 파일명에 들어 있는 팀 원문 ZIP을 모은 폴더입니다. 여러 폴더가 있으면 옵션을 반복합니다.

```powershell
python src/pipeline/fetch_final_data.py
python -m pip install -r research/opendart_agent33/requirements.txt
python research/opendart_agent33/apply_review.py --review "review_final.csv" --zip-root "C:\프로젝트\dart_dataset_final"
```

검토 CSV의 접수번호·기업·공시 제목을 R9 전체 목록과 대조합니다. 채택 행은 선별 19,178건의 33개 유형과 일치해야 하며, 같은 ZIP의 원문 파일 및 인용문을 확인한 뒤 앱으로 전달됩니다. 603건의 인용문이 일치했고, 그중 193건에서 원문 표의 유형별 항목도 추출했습니다. 선별에서 빠진 검토 대기 51건은 전체 공시 목록에서 원문을 조회할 수 있습니다. 이 집계는 검토 CSV에 포함된 654건을 대상으로 합니다.

팀 공유 배포본의 전체 33개 유형 조회 도구와 산출물 명세는 [통합 파싱 자료 안내](../opendart_agent_data/README.md)에 있습니다.

`data/gongsignal_final/opendart_agent33_review/`에 실행 결과가 생깁니다. 다른 PC에서는 `review_agent_input.jsonl.gz`를 같은 위치에 두면 공시 EZ에서도 같은 데이터를 읽습니다. 접수번호별 대조 결과는 `review_verification.csv`에서 볼 수 있습니다.
