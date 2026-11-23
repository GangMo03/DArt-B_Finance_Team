# disclosure_report/ — 공시그널 화면 (200개 기업 공시 에이전트)

이 문서가 답하는 질문: **이 화면은 무엇을 보여 주고, 숫자는 어디서 오며, 띄우려면 무엇이 있어야 하는가.**

- `app.py` **한 장**입니다. 말로 물으면 `src/agent/agent200.py`(200개 기업판, ADR-031)가 돌려준 값을 배치만 합니다(철칙 2)
- **2026-11-22: 50개 기업 공시 리포트 화면(옛 `app.py`·`plain.py`)을 지웠습니다.** 에이전트는 200개, 첫 화면은 50개라
  같은 앱 안에서 숫자가 갈렸습니다. 근거와 남은 일: [`docs/에이전트-보완점검-20261122.md`](../../../docs/에이전트-보완점검-20261122.md)
  - 옛 리포트 화면이 필요하면 git 기록(`114f942` 이전)에서 꺼내 볼 수 있습니다
- 디자인 원칙·토큰: [`docs/design/gongsignal-ui/`](../../../docs/design/gongsignal-ui/README.md) (민주)
- 앱 영역 담당은 병익입니다

## 띄우기

리포지터리 루트에서 Python 3.13으로 실행합니다. PowerShell:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r src/apps/disclosure_report/requirements.txt
$env:DARTB_DATA = Join-Path $PWD 'data/DArtB_공시데이터'
.\.venv\Scripts\python.exe src/pipeline/fetch_data.py --set core
.\.venv\Scripts\python.exe -m streamlit run src/apps/disclosure_report/app.py
```

접속 주소는 <http://localhost:8501>입니다. 팀 드라이브를 이미 동기화했다면 `DARTB_DATA`에 `data_parsed` 폴더를 포함한 **내 PC의 폴더 경로**를 지정하고 다운로드 명령을 생략할 수 있습니다. 화면 테마는 리포 맨 위 `.streamlit/config.toml`에서 읽으므로 **리포 루트에서 실행**합니다.

| 기능 | 필요한 자료 |
|---|---|
| 과거 주가 반응, 재무비율, 용어 | 리포에 포함된 200개 기업 자료(`research/datasets_200/`)와 용어집 |
| 최근 공시, 공시 표에 적힌 수치 | `data_parsed/filings.csv`, `data_parsed/observations.csv` |
| 공시 원문에서 기업 정보 찾기 | 정리된 본문 `parsed_200/chunks.jsonl`과 `parsed_200/offsets.json` |

한화시스템 공급계약 예시의 본문 검색 자료를 직접 준비하려면(`--index`는 처음에 시간이 걸립니다):

```powershell
.\.venv\Scripts\python.exe src/pipeline/drive_zips.py --index
.\.venv\Scripts\python.exe src/pipeline/drive_zips.py --get 20260420800684
.\.venv\Scripts\python.exe src/pipeline/build_chunks_200.py --receipt 20260420800684
```

본문 검색 자료가 없거나 원문을 확보하지 못한 공시는 조회 범위와 DART 링크를 보여 줍니다. 날짜를 모르는 경우에는 기업 이름과 궁금한 항목을, 날짜를 아는 경우에는 접수일 또는 접수번호를 넣으면 조회 범위를 좁힐 수 있습니다. 키가 없어도 모든 기능이 작동합니다.

### 발급받은 API 키로 쉬운 해설 켜기

리포지터리 루트의 `.env`에 공급자 하나를 설정합니다. 예를 들어 OpenAI 키를 발급받았다면 `MODEL_EXPLAIN=openai`와 `OPENAI_API_KEY=` 뒤에 키를 입력합니다. Anthropic은 `anthropic`과 `ANTHROPIC_API_KEY`, Gemini는 `google`과 `GEMINI_API_KEY`를 사용합니다. 계정에서 모델을 지정해야 하면 `MODEL_EXPLAIN=공급자:모델ID` 형식으로 설정할 수 있습니다. `.env`의 기존 데이터 경로와 다른 설정은 유지하세요.

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m pip install -r requirements-llm.txt
.\.venv\Scripts\python.exe src/agent/llm.py --probe
.\.venv\Scripts\python.exe src/agent/plain_answer.py "유상증자와 무상증자는 뭐가 달라?"
```

`--probe`는 키의 존재와 SDK 설치 여부를 확인하고, 마지막 명령은 실제 공급자에 요청 한 건을 보냅니다. 도구가 고른 사실·수치·DART 링크는 기본 답변에 표시하고, 검증을 통과한 해설은 따로 표시합니다. 키가 없거나 해설 요청이 지연되면 기본 답변을 제공합니다. 기본 답변만 쓰려면 `.env`에 `DARTB_NO_LLM=1`을 설정합니다.

- 팀이 확정한 [소비자 용어집](../../../docs/dictionary/공시용어_설명.md)으로 용어 정의와 비교, 예시를 제공합니다. 해설 요청에는 관련 용어 정의와 질문 종류만 보내며, 골든셋 정답은 채점에서만 읽습니다.
- API가 모호한 질문에서 조회 종류를 선택하면 근거가 확인된 경우에만 화면에 해석한 질문을 함께 표시합니다. 단일 계약 공시를 보고 “그럼 언제 끝나요?”라고 물으면 같은 접수번호를 이어서 씁니다.
- 날짜나 접수번호를 넣은 주가 질문은 해당 공시의 이틀간 코스피 대비 움직임과 동반 공시 보정 추정치를 구분해 표시합니다. 공시 여러 건이 매칭되면 선택할 수 있게 합니다.

## 화면 구성

| 영역 | 내용 | 가져오는 곳 |
|---|---|---|
| 첫 화면 | 서비스 한 줄 소개 · **실제 질문 문장**으로 된 예시 버튼 6개 | — |
| 맨 위 요약 | 결론 1~3문장. **카드·그래프와 같은 숫자(가운데 값·더 오른 비율)만** 쓴다 | `agent200` `summary` |
| 용어 풀이 | 공시 유형 답이면 그 유형의 용어집 설명 한 줄 (예: 유상증자) | `consumer_terms.term_for` |
| 질문한 기업 | 기업 사례 카드 + 점 그림 + 사례표(DART 원문). **30건 미만이면 색·화살표 없이 회색, "참고용"** | `firm_summary` · `firm_cases` |
| 200개 기업 전체 | 사례 수 · 더 오른 비율 · 가운데 값 카드 + 분포 막대 (기업 질문이어도 큰 카드로) | `n_calc` · `cars` |
| 재무비율 | 6개 카드 + **같은 기간 보고서가 공개된 비교 기업 중 위치 막대**(위험 신호 작음 ↔ 큼) | `ratio_pct` |
| 접힌 칸 | 세부 유형별 비교 · 이 숫자 읽는 법 · **이 공시를 볼 때 확인할 점** · 이어서 물어보기 | `cell_rows` · `checklists` |
| 자세히 모드만 | **연구용 상세**(표준오차·깨끗한 CAR·보고 단계·근거 블록) | `stats_block` · `basis_block` |
| 왼쪽 | 답변 보기(간단히/자세히) · 데이터 범위 · 새 대화 | — |
| 맨 아래 고정 | "과거 사례 · 미래 수익 보장 아님 · 투자 권유 아님" (철칙 4) | — |

## 말과 숫자 규칙 — **사전 고정** (2026-11-22, `agent200.py`)

결과를 보고 바꾸지 않습니다. 바꾸려면 기준을 먼저 고치고 이 표와 발표 자료를 같이 고칩니다.

| 판정 | 기준 | 문장 |
|---|---|---|
| 표본 | 사례 **30건 미만**(`MIN_CASES`) | "사례가 30건보다 적어 '보통 어땠다'고 말하기는 어려워요" · 카드 회색 |
| 방향 | 결론 가능(보고 단계 ①) 세부 유형 중 '유의'가 있고 부호가 모두 같음 | "과거에는 대체로 코스피보다 더 오른(덜 오르거나 더 내린) 쪽이었어요" |
| 방향 | 그 밖 | "오른 때와 내린 때가 섞여 있어 한쪽으로 말하기 어려워요" |
| 재무 위치 | 위험백분위 **75 이상**(`RISK_TOP`) = "위험 신호가 큰 쪽(상위 25%)" | 6개 중 몇 개인지 + 가장 큰 2개 |

- **코스피와 비교한 수익률 차이는 %p**로 표시합니다. 주가가 1% 내려도 코스피가 2% 내렸으면 비교값은 +1%p입니다
- **평균(승문 ③효과)은 화면 요약에 쓰지 않습니다.** 채점용 `text`와 연구용 상세에 남습니다 — 한 화면에 평균과 가운데 값가 같이 뜨면 초보자가 멈춥니다
- 유형·세부 유형 이름은 `PLAIN_LABEL`·`CELL_PLAIN`으로 쉬운 말로 바꿉니다(예: '자기주식 취득(직접) · 자기주식 취득 신탁 체결' → '자사주 매입')
- 재무 위치는 정본 `_위험백분위`를 쓰지 않고 **기준일(2026-10-30)까지 같은 기간 보고서가 공개된 기업들 안에서** 다시 셉니다. 정본은 기준일 뒤 공개분까지 넣은 순위라 2025 연간·2026 반기에는 쓸 수 없습니다(철칙 1). 비교 기업이 모두 공개된 2024 연간에서는 정본과 ±0.3 안에서 같습니다(테스트가 고정). 업종 차이는 조정하지 않았고, 표현 기준은 기열·혁진 검토 대상입니다

## 아직 못 하는 것

| 질문 | 지금 답 | 필요한 것 |
|---|---|---|
| "효과가 며칠 가?" (지속기간) | "확인할 수 없어요" | 200개판 CAR(0,+5)·(0,+20)·복귀일 산출 — 병익 |
| "빚 많은 회사가 유상증자하면?" (재무위험 × 반응) | "재무 상태별 반응은 준비 중" + 유형 전체 | 재무 3분위별 반응 분석 — 병익·기열 |
| 화면 단어(코스피 대비·가운데 값 등)의 용어집 항목 | 화면 캡션으로만 설명 | 용어집 추가·기열 검토 |

## 테스트

```bash
python src/agent/test_agent200.py                       # 에이전트 (데이터 없어도 됨, 있으면 원문 조회까지)
python src/apps/disclosure_report/tests/test_app.py     # 화면 15개
```

화면 테스트는 50개 데이터를 없는 경로(`DARTB_DATA`)로 가리고 돕니다 — 드라이브 데이터 없이 CI에서도 같은 결과가 나와야 합니다.
보는 것: 요약 숫자 = 카드 숫자 = 에이전트 숫자, 용어 풀이·고정 고지·위치 막대가 있는지, 30건 미만 기업 카드에 색·화살표가 없는지,
예측·범위 밖 거절, 금지 표현, 같은 질문 두 번(자동 ID 충돌), "자사주가 뭐예요?" 버튼이 멈추지 않는지.

200개 에이전트의 골든셋 채점은 `python eval/run_agent200_predictions.py --out data/agent200_predictions.jsonl` 후 `python eval/score.py --pred data/agent200_predictions.jsonl --scope all --include-unverified`로 실행합니다. `data/`는 먼저 만들어 둡니다. `--with-llm --detail data/agent200_detail.jsonl`을 함께 쓰면 해설은 별도로 확인할 수 있습니다.
