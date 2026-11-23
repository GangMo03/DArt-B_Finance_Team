# src/apps/ — 사람이 띄워서 쓰는 앱

이 문서가 답하는 질문: **이 폴더의 앱은 누가 만들었고, 지금 쓸 수 있는 상태인가, 우리 데이터에 붙이려면 무엇을 해야 하는가.**

- `car_dashboard/`·`dart_eda/`를 만든 사람: **강병익**. 2026-11-13에 공유 드라이브 `학술제/`에서 리포로 옮겼습니다 (옮긴 사람 김경모).
- `disclosure_report/`(공시그널 화면, 200개 기업 에이전트)는 경모가 2026-11-19에 추가했습니다 — **앱 영역은 병익 담당**이라 인수인계 전제입니다.
- `src/analysis/`는 **계산 모듈**이고 `src/apps/`는 **띄워서 보는 앱**입니다. 계산 결과를 읽어 보여 주는 쪽이 여기입니다.

## 먼저 알아야 할 것 — 두 앱 다 "엔진은 됐고 재료가 안 붙었다"

**지금 띄우면 돌아갑니다. 하지만 그 화면의 숫자를 연구 결과로 쓰면 안 됩니다.** 만든 분이 검증 기록에 직접 그렇게 적어 두셨습니다.

| 앱 | 자체 검증 | 만든 분이 밝힌 한계 |
|---|---|---|
| `car_dashboard/` | 단위검사 **20개 통과** — 합성자료로 α·β 대조, SciPy로 OLS 교차검증, HC3 표준오차, 기준일 이후 값이 과거 점수를 바꾸지 않는지 확인 | "원자료의 가격 보정 여부, 사건일의 적절성, 공시의 인과효과를 확인한 것은 아니다. **기본 2025-06-10은 연습일**이며 실제 공시 사례가 아니다" |
| `dart_eda/` | 검사 **10개 통과** — 공시 병합 키, 동일명 기업 구분, 중복·충돌 처리, CAR 키 중복 차단, SQLite 무결성 | "**실제 팀 파싱 파일·실제 CAR 파일·외부 주가 데이터와의 통합은 아직 검증하지 않았다**" |

`car_lab.py`의 첫 줄도 `No actual events supplied`입니다. 즉 **계산 엔진은 검증됐고, 우리 이벤트·주가를 아직 안 넣었습니다.**

---

## car_dashboard/ — CAR 계산 엔진 + 웹 대시보드

종목·시장지수·기준일·추정 구간·반응 구간을 화면에서 바꾸면 시장모형을 다시 추정해 CAR과 진단 그림을 보여 줍니다.

```bash
cd src/apps/car_dashboard
python -m pip install -r requirements.txt
python server.py --open          # http://127.0.0.1:8765
```

| 파일 | 역할 |
|---|---|
| `car_lab.py` | 계산 — OLS 시장모형, CAR, 과거만 쓰는 창 비교 |
| `server.py` | 로컬 HTTP 서버 (표준 라이브러리) |
| `static/` | 화면 — `index.html`·`app.js`·`styles.css` |
| `test_car_lab.py` · `test_dashboard.py` | 단위검사 20개 |
| `검증기록.md` | 무엇을 검증했고 무엇을 안 했는지 |

### 우리 `event_study.py`에 없는 것 — 가져올 가치가 있다

| 기능 | 왜 쓸모 있나 |
|---|---|
| **HC3 이분산 보정 표준오차** | 검정 신뢰도. 심사에서 물어볼 수 있다 |
| **자동 추정구간 선택 + 후보 검증** | 추정기간을 눈으로 고르는 임의성을 줄인다 |
| **Durbin–Watson, 롤링 β, 산점도·잔차** | 시장모형 가정 점검 — **발표 그림으로 바로 쓸 수 있다** |
| **웹 대시보드** | **시연 자산.** 교수님 앞에서 종목·날짜를 바꿔 보여 줄 수 있다 |

### 붙이려면 — 입력 형식이 다르다

`car_lab.prepare_returns(price_path, index_path, stock="삼성전자", market="코스피지수")`가 **종목명이 열 이름인 wide 형식** CSV를 받습니다. 우리 표준 패널(ADR-011)은 **long 형식**이고 키가 `stock_code`입니다.

| | 이 앱이 기대하는 형식 | 우리 표준 (`market/prices.csv`) |
|---|---|---|
| 모양 | 날짜 × 종목명 (wide) | `date, stock_code, close, volume, …` (long) |
| 종목 식별 | 종목명 (`삼성전자`) | **`stock_code`** (6자리 문자열) |

**해야 할 일 (병익)**

1. `server.py`의 기본 입력이 `data/주가.csv`·`data/코스피_코스닥_지수.csv`인데 **그 파일은 리포로 옮기지 않았습니다.** 드라이브 사본의 `주가.csv`는 **326KB짜리 초기 판본**이라 티커 앞자리 0 문제(ADR-007)와 기간 부족이 있습니다. 쓰면 안 됩니다.
2. 표준 패널을 쓰도록 바꿉니다 — `src/analysis/panel.py`의 `load_standard_panel()`이 ADR-011·012(거래정지 결측)를 다 처리해 돌려줍니다. 종목명이 필요하면 `meta/universe.csv`로 붙입니다.
3. 데이터는 `fetch_data.py --set small`로 받습니다. **CSV를 리포에 커밋하지 않습니다**(ADR-006).

### 계산 정본은 `event_study.py`다 — 합의 필요

CAR을 두 곳에서 계산하면 발표에서 숫자가 갈립니다(ADR-006이 막으려는 것). 경모 의견은 이렇습니다.

- **계산 정본은 `src/analysis/event_study.py`**로 둔다. ADR-004의 표준 사건창이 박혀 있고, 에이전트(`src/agent/tools.py`)가 그 산출물(`car_table.csv`)을 읽는다.
- **이 앱은 `car_table.csv`를 입력으로 받는 시각화·진단 층**으로 바꾼다. 계산을 다시 하지 않으면 숫자가 갈릴 일이 없고, 시연·진단 가치는 그대로 남는다.
- **HC3·자동 추정구간·Durbin–Watson은 계산이므로 `event_study.py`로 옮겨 온다.**

**이건 제안입니다. 병익님 의견을 듣고 정하면 ADR로 남깁니다.**

---

## dart_eda/ — 공시 EDA 대시보드

회사·섹터·날짜·공시 유형을 조합해 공시 빈도와 구성을 탐색합니다. Streamlit + pandas + Plotly + SQLite.

```bash
cd src/apps/dart_eda
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

| 파일 | 역할 |
|---|---|
| `app.py` | Streamlit 화면 |
| `core.py` | 적재·정규화·집계 |
| `schema.sql` · `queries.sql` | SQLite 스키마와 조회 |
| `tests/` | 검사 10개 |
| `VALIDATION.md` | 검증 범위 |

**실제 파싱 파일을 받기 전에도 가상 데이터로 돕니다.** 붙일 때는 `parsed/docs_index.csv`(공시별 요약, `--set small`에 포함)가 가장 잘 맞습니다 — 열 설명은 `docs/데이터-구조.md`.

**주의**: 만든 분이 README에 적어 두셨듯 **"공시 건수는 시장 반응을 대신하지 않습니다."** 공시가 많다고 주가가 더 움직인다는 뜻이 아닙니다. 발표에서 이 둘을 섞지 않도록 주의합니다.

---

## disclosure_report/ — 공시그널 화면 (200개 기업 공시 에이전트)

공시그널은 최종 Drive 자료에서 기업별 공시와 시장모형 CAR를 찾아 보여 줍니다. [공시그널 데이터·실행 안내](disclosure_report/README.md)를 참고하세요.

```bash
pip install -r src/apps/disclosure_report/requirements.txt
python src/pipeline/fetch_final_data.py
streamlit run src/apps/disclosure_report/app.py
```

---

## 옮기면서 하지 않은 것 — 리뷰할 때 보세요

솔직하게 적습니다. **옮긴 사람(경모)은 코드를 한 줄씩 감사하지 않았습니다.** 한 것과 안 한 것은 이렇습니다.

| 한 것 | 결과 |
|---|---|
| 비밀값·외부 전송 점검 | **깨끗합니다.** API 키·토큰 없음. 외부 URL은 `127.0.0.1`·`localhost`·SVG 네임스페이스뿐 |
| 데이터 파일 제외 | `data/*.csv`(낡은 판본), `.venv/`, `__pycache__/`를 옮기지 않았습니다 |
| `dart_eda` 검사 실행 | **9개 통과.** `test_app.py`는 로컬에 streamlit이 없어 에러 — 코드 문제가 아닙니다 |

| 안 한 것 | 이유 |
|---|---|
| `car_dashboard` 검사 실행 | 샌드박스가 **외부에서 받은 코드 실행을 차단**했습니다. 우회하지 않았습니다. **병익님 환경에서는 20개 통과했다고 기록돼 있습니다** |
| 코드 전체 리뷰 | 옮기는 것이 목적이었습니다. 로직 검토는 리뷰에서 |
| `CAR_interactive_dashboard.html` (597KB) 옮기기 | 데이터가 박힌 생성물이고, 그 데이터가 낡은 판본입니다. **입력을 고친 뒤 다시 생성**하는 게 맞습니다 |

## 규칙 — 앞으로

**코드와 문서는 리포에 올립니다. 드라이브에는 데이터만 둡니다.** 이번에 병익님 앱 2개(약 90KB 코드)가 드라이브에만 있어서 구조 점검이 "커밋 0건"만 보고 틀린 결론을 냈습니다(`docs/구조-점검-20261112.md` 10절). 드라이브에서 개발하는 건 괜찮고, 완성되면 PR로 들여옵니다.
