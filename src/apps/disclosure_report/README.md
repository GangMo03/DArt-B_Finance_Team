# 공시그널

공시그널에서 어떤 공시와 주가 반응을 볼 수 있는지, 다른 PC에서 어떻게 실행하는지 설명합니다.

## 실행

리포 루트에서 실행합니다. PowerShell에서 가상환경을 활성화한 경우에도 명령은 같습니다.

```powershell
python -m pip install -r src/apps/disclosure_report/requirements.txt
python src/pipeline/fetch_final_data.py
python -m streamlit run src/apps/disclosure_report/app.py
```

<http://localhost:8501>을 열면 공시그널 채팅이 바로 나옵니다. 실행 중인 Streamlit이 있으면 Ctrl+C로 종료한 뒤 다시 실행합니다.

## 데이터

공시그널은 [최종자료들](https://drive.google.com/drive/folders/1sBXbkYODZ0zD1np26gt05UqnjHd4atQy) 폴더의 자료를 리포의 `data/gongsignal_final/`에서 읽습니다. PC별 Drive 경로와 `DARTB_DATA` 설정 없이 실행할 수 있습니다.

| 출처 | 화면에 사용하는 내용 |
|---|---|
| `OpenDART_CAR_EDA_FULL_FINAL.html` | 기업과 공시 목록. 접수일 2026-10-30까지 적용 |
| `공시유형_최종정리_Final.xlsx`의 ④ CAR 공시별 | 선별 공시 17,528건의 그룹, 접수번호, 시장모형 CAR. 전체 목록과 접수번호·접수일·종목코드를 대조 |
| `OpenDART_CAR_EDA_Real_Final.html` | 엑셀 CAR의 출처 보고서. 보고서도 보려면 다운로드에 `--with-report` 추가 |

HTML에서 공시 목록 JSON만 읽습니다. 다운로드 여부는 `python src/pipeline/fetch_final_data.py --check`로 확인합니다.

## 주가 반응 읽기

- 기본 구간은 **사건일 전 거래일 ~ 다음 거래일 `[-1,+1]`** 입니다. 시장모형 CAR는 공시 전 주가와 코스피의 관계에서 기대한 움직임을 실제에서 빼고, 해당 구간의 차이를 합한 값입니다.
- 사건일은 접수 당일 또는 그 이후 첫 거래일입니다. 접수일을 건너뛰고 다음 거래일부터 계산한 값도 원래 기준과 비교할 수 있습니다. 유형 비교에는 두 기준에 모두 값이 있는 동일 공시만 씁니다.
- 유형별 분포는 CAR가 계산된 접수번호가 30건 이상일 때 표시합니다. 같은 종목의 사건일이 겹칠 수 있으므로 공시별 인과 효과로 해석할 수 없습니다.
- 전체 목록에서 찾은 공시가 엑셀의 17,528건에 없으면 DART 원문 링크와 선별 표본 밖이라는 상태를 표시합니다. 공시 원문 본문, 계약 금액, 재무비율, 일별 가격 시계열은 이 세 자료에 없어서 원문 확인이 필요한 경우 안내합니다.

## 선택 사항

저장소의 `.env.example`을 참고해 `.env`에 API 키를 설정하면 모델이 질문 해석을 돕습니다. 키가 없으면 규칙으로 의도를 해석하고, 공시와 수치는 같은 최종 자료에서 조회합니다.

```bash
python src/apps/disclosure_report/tests/test_app.py
```
