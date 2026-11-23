# OpenDART 11개 유형 파싱

유가증권시장 200개사의 선별 공시 17,528건 중 최종 H코드 11개에 속한 10,392개 접수번호를 대상으로 만든 에이전트 입력 데이터입니다. ZIP을 풀고 `opendart_11groups` 폴더를 그대로 팀 GitHub에 추가하면 됩니다.

## 바로 쓰는 파일

| 파일 | 용도 |
|---|---|
| [results/summary.csv](results/summary.csv) | 11개 유형별 대상 건수와 구조화·부분 추출·미확인 건수 |
| [results/filings.csv](results/filings.csv) | 접수번호당 한 행. 공시일, 기업·종목코드, 유형, 공시 단계와 추출 상태 |
| [results/fields.csv.gz](results/fields.csv.gz) | 필드별 값, 단위, 원문 표·행·열, 원본 표기, 추출 상태 |
| [results/agent_input.jsonl.gz](results/agent_input.jsonl.gz) | 접수번호당 JSON 객체 한 줄. 검증 규칙을 통과한 필드와 원문 근거 포함 |
| [results/review.csv](results/review.csv) | 핵심 필드 미확인, 단위·값 충돌, 분류 재검토 대상 |
| [results/field_coverage.csv](results/field_coverage.csv) | 유형별 필드 관측 건수. 분모는 해당 유형 전체 접수번호 |
| [results/h04_contract_features.csv](results/h04_contract_features.csv) | 공급계약 금액·매출액 비율·기간을 한 행으로 만든 분석 예시 |
| [docs/PPT_11group_selection.md](docs/PPT_11group_selection.md) | 11개 라벨 선정 방식과 유형별 파싱 항목. PPT에 옮겨 쓸 수 있는 원고 |
| [docs/agent_data_contract.md](docs/agent_data_contract.md) | 에이전트 조회 방법, 필드 사용 기준, CAR 연결 기준 |

실행 결과는 폴더에 포함되어 있습니다. 팀원은 결과를 읽거나 에이전트에 연결하는 용도라면 다시 실행할 필요가 없습니다.

2022-01-03~2026-10-30 공시를 처리했습니다. 핵심 항목이 하나 이상 확인된 공시는 **9,544건**, 기타 항목이 확인된 공시는 **842건**, 사용할 항목을 찾지 못한 공시는 **6건**입니다. 공시 근거가 부족했던 대상과 잠정실적의 변형 서식 601건을 ZIP에서 다시 읽었고, **595건**의 최종 근거에 반영했습니다. 이 자료의 공시 시각은 모두 공란이므로 일중 반응일 조정에는 공시 시각을 추가 연결해야 합니다.

## VSCode에서 재실행

Python 3.11 이상을 사용합니다. 이 폴더를 VSCode에서 열고 [run_parsing.ipynb](run_parsing.ipynb)의 **Run All**을 누르면 동봉된 파싱 근거를 기준으로 `results_local/`에 다시 생성합니다. 공시 숫자와 날짜의 표 추출은 CPU에서 실행합니다.

원문을 다시 읽으려면 노트북 설정 셀의 `RAW_ZIP_DIRS`에 실제 ZIP 폴더를 지정합니다. 이전 추출 근거 ZIP이 있다면 `EVIDENCE_PATHS`에 넣습니다. 예를 들어 기존 팀 환경에서는 아래처럼 지정할 수 있습니다.

```python
RAW_ZIP_DIRS = [Path(r"C:\DART\dart_dataset_final")]
EVIDENCE_PATHS = [Path(r"C:\path\to\DART_Final_Parsed_Evidence.zip")]
RETRY_PARTIAL = True
```

PowerShell에서도 아래처럼 실행할 수 있습니다.

```powershell
python -m pip install -r requirements.txt
python .\parse_filings.py --evidence .\results\fields.csv.gz --filing-index .\data\filing_index.csv --out .\results_local
```

원문 처리 옵션은 `--raw-zip-dir`이고 여러 번 지정할 수 있습니다. 파일명에 14자리 접수번호가 있는 ZIP을 재귀 탐색합니다. 기본은 근거 파일에 접수번호가 없는 경우 ZIP을 읽습니다. `--retry-partial`은 핵심 필드가 없었던 건도 ZIP에서 다시 찾습니다. `--evidence`를 지정하지 않고 ZIP 폴더만 사용하는 실행도 지원합니다. 기존 추출기는 더 많은 서식에 맞춰 작성됐으므로 가능한 경우 기존 근거 파일을 같이 쓰면 범위가 넓습니다. 정정 비교만 있고 현재값을 안전하게 식별할 수 없는 원문은 검토 대상으로 남깁니다.

## 재현 입력과 데이터 범위

- `data/labels.csv`는 최종 H코드 11개의 접수번호와 라벨 결정 방법을 담은 동결본입니다.
- `data/filing_index.csv`는 기존 파싱 색인에서 공시 단계·이벤트 ID·공시 시각 열을 추려낸 파일입니다.
- 첫 실행은 기존 `DART_Final_Parsed_Evidence.zip`과 보완용 원문 ZIP을 사용했습니다. 원문 ZIP과 개인 PC 경로는 패키지에 포함하지 않았습니다. 결과의 `source_url`로 접수번호별 공개 공시를 확인할 수 있습니다.
- `results/run_summary.json`에 실제 실행의 출처별 건수와 집계가 있습니다. 동봉 근거를 읽는 재실행에서는 출처별 실행 로그가 달라질 수 있습니다.
- 원문 표의 빈 값, 단위 미확인, 중복 맥락의 상충 값은 숫자 0으로 채우지 않습니다. Excel로 CSV를 열 경우 접수번호·기업코드·종목코드는 텍스트 형식으로 가져옵니다.
