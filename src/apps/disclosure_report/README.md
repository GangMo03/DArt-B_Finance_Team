# 공시그널

공시그널에서 어떤 공시와 주가 반응을 볼 수 있는지, 다른 PC에서 어떻게 실행하는지 설명합니다.

데이터 수집부터 분석·답변·평가까지의 흐름은 [공시그널 기술제안서](../../../docs/공시그널-기술제안서.md)를 참고하세요.

## 실행

리포 루트에서 실행합니다. PowerShell에서 가상환경을 활성화한 경우에도 명령은 같습니다.

```powershell
python -m pip install -r src/apps/disclosure_report/requirements.txt
python src/pipeline/fetch_final_data.py
python src/pipeline/check_gongsignal_data.py
python -m streamlit run src/apps/disclosure_report/app.py
```

<http://localhost:8501>을 열면 공시그널 채팅이 바로 나옵니다. 실행 중인 Streamlit이 있으면 Ctrl+C로 종료한 뒤 다시 실행합니다.

같은 에이전트에 터미널에서 직접 질문할 수 있습니다. `--json`을 붙이면 구조화된 값과 근거·CAR가 함께 나옵니다.

```powershell
python src/agent/final_agent.py "한화시스템 2026-04-20 공급계약 금액과 종료일 알려줘"
```

## 데이터

공시그널은 [최종자료들](https://drive.google.com/drive/folders/1sBXbkYODZ0zD1np26gt05UqnjHd4atQy) 폴더의 자료를 리포의 `data/gongsignal_final/`에서 읽습니다. PC별 Drive 경로와 `DARTB_DATA` 설정 없이 실행할 수 있습니다.

| 출처 | 화면에 사용하는 내용 |
|---|---|
| `OpenDART_CAR_EDA_FULL_FINAL.html` | 기업과 공시 목록. 접수일 2026-10-30까지 적용 |
| `공시유형_최종정리_Final.xlsx`의 ④ CAR 공시별 | 선별 공시 17,528건의 그룹, 접수번호, 시장모형 CAR. 전체 목록과 접수번호·접수일·종목코드를 대조 |
| `OpenDART_CAR_EDA_Real_Final.html` | 엑셀 CAR의 출처 보고서. 보고서도 보려면 다운로드에 `--with-report` 추가 |
| [GitHub 11개 유형 파싱 자료](../../../opendart_11groups/results/) | 공시 10,392건의 검증된 항목과 원문 근거. 공시 목록과 접수번호·기업코드·종목코드·공시일을 확인해 연결 |

HTML에서 공시 목록 JSON을 읽습니다. 다운로드 여부는 `python src/pipeline/fetch_final_data.py --check`로 확인합니다. `check_gongsignal_data.py`는 최종 공시·CAR와 GitHub 파싱 자료의 연결 및 근거 표를 대조하고 파일의 SHA-256을 출력합니다. 파싱 자료는 GitHub 체크아웃에 포함되어 있습니다.

## 공시 내용 조회

- “한화시스템 2026-04-20 공급계약 금액과 종료일 알려줘”라고 물으면 금액과 날짜, 원문 표 위치, 같은 공시의 CAR를 볼 수 있습니다.
- “현대차 2025년 3분기 영업이익”처럼 실적 기간을 지정할 수 있습니다. 당기·전년 동기, 해당 기간·누계의 값은 각각 표시합니다. 정정 비교가 가능한 경우에는 정정 전후 항목을 구분합니다.
- “파싱 현황 알려줘”에서 11개 유형별 핵심 항목 확인 건수를 볼 수 있습니다. 연결 규칙과 원문 근거 확인 방법은 [파싱 데이터 계약](../../../opendart_11groups/docs/agent_data_contract.md)에 있습니다.

## 주가 반응 읽기

- 기본 구간은 **사건일 전 거래일 ~ 다음 거래일 `[-1,+1]`** 입니다. 시장모형 CAR는 공시 전 주가와 코스피의 관계에서 기대한 움직임을 실제에서 빼고, 해당 구간의 차이를 합한 값입니다.
- 사건일은 접수 당일 또는 그 이후 첫 거래일입니다. 접수일을 건너뛰고 다음 거래일부터 계산한 값도 원래 기준과 비교할 수 있습니다. 유형 비교에는 두 기준에 모두 값이 있는 동일 공시만 씁니다.
- 유형별 분포는 CAR가 계산된 접수번호가 30건 이상일 때 표시합니다. 같은 종목의 사건일이 겹칠 수 있으므로 공시별 인과 효과로 해석할 수 없습니다.
- 공급계약 규모 비교는 공시된 매출 대비 비율과 CAR가 있는 파싱 공시를 사용합니다. 해지 공시를 제외하고 조회 범위의 중앙값을 기준으로 두 구간의 사례를 비교합니다. 계약의 공시 비율과 금액으로 계산한 비율은 별도로 표시합니다.
- 파싱에서 확인되지 않은 항목과 11개 유형 밖 공시의 전체 본문은 DART 링크로 확인할 수 있습니다. 기업별 재무비율과 일별 가격 시계열은 이 자료에서 제공하지 않습니다.

## 선택 사항

저장소의 `.env.example`을 참고해 `.env`에 API 키를 설정하면 모델이 질문 해석을 돕습니다. 키가 없으면 규칙으로 의도를 해석하고, 공시와 수치는 같은 최종 자료에서 조회합니다.

```bash
python src/apps/disclosure_report/tests/test_app.py
```
