# src/ — 무엇이 어디에 있고, 어떤 순서로 돌리나

이 문서가 답하는 질문: **처음 보는 사람이 `src/`의 어느 폴더에서 무엇을 찾고, 분석과 에이전트를 어떤 순서로 실행하나?**

- 갱신 2026-11-20. 데이터 위치는 [docs/데이터-구조.md](../docs/데이터-구조.md), 현재 상태는 [docs/현황.md](../docs/현황.md)
- 고도화 분석 모듈(`analysis/advanced/`)과 그 결과 문서는 **ADR-020~028**에 묶여 있다. ADR별 지도는 [docs/analysis/adr/](../docs/analysis/adr/)

## 폴더

| 폴더 | 역할 |
|---|---|
| `pipeline/` | 공시를 받고 푼다 — OpenDART 수집(`dart_collect.py`), 원문 XML 파싱·표 추출·청킹(`dart_parse.py`), 드라이브에서 데이터 받기(`fetch_data.py`), 파싱 품질 점검(`check_parse_quality.py`·`inspect_figures.py`) |
| `analysis/` | **계산의 정본.** 이벤트 스터디(`event_study.py`), 재무위험 지표(`risk_metrics.py`), 패널 로더·키 복구·경로 해석(`panel.py`·`keys.py`·`paths.py`), 실행 스크립트 3개 |
| `analysis/advanced/` | 통계 고도화 21개 모듈 — 깔때기·결정요인·비선형·예측력(e*), 세부조건·재검정(f*), 하위유형·경제정보(g*), 표본독립성(h*), 계층모형(i*), 진단·식별력·보고(j*), 거래량·꼬리위험(k*). 사전계획은 ADR-020·021·023~028 |
| `agent/` | 공시 질의응답 에이전트 — 검색(`retrieve.py`), 도구(`tools.py`), 답변 조립(`answer.py`), 항목 사전(`items.py`), 수치 추출(`values.py`), 근거 적합성 판정(`verify.py`) |
| `apps/` | 띄워서 쓰는 앱 — `car_dashboard`(CAR 진단·시연, 병익), `dart_eda`(공시 EDA, 병익), `disclosure_report`(공시그널 — 200개 기업 공시 에이전트 화면). **계산은 `analysis/`가 정본이고 앱은 그 산출물을 읽어 보여 준다** |

**계산을 LLM에 맡기지 않는다**(철칙 2). 비정상수익률·재무비율·검정은 전부 `analysis/`의 파이썬 함수가 하고, 에이전트는 그 값을 읽어 문장으로 조립한다.

## 분석 실행 순서

세 스크립트를 **이 순서로** 돌린다. 뒤 단계가 앞 단계의 출력을 입력으로 받는다.

```bash
python src/pipeline/fetch_data.py --set small     # 먼저 데이터를 받는다 (83MB)

python src/analysis/run_event_study.py            # ① 시장 반응
python src/analysis/build_event_panel.py          # ② 조건 붙이기
python src/analysis/run_conditional.py            # ③ 조건별 반응·검증
```

| 단계 | 입력 | 출력 (`<데이터폴더>/analysis_market_adj/`) |
|---|---|---|
| ① `run_event_study.py` | `market/prices.csv`·`indices.csv`·`market_of.csv`·`calendar.csv`, `meta/filings_selected.csv` | `car_table.csv`(사건 4,643) · `ar_panel.csv.gz` · `aar_caar.csv` · `by_category.csv` · `duration.json`·`duration_by_category.csv`·`variance_by_day.csv` · `overlap_summary.csv` · `calendar_time.csv` · `placebo.csv` · `run_meta.json` |
| ② `build_event_panel.py` | ①의 `car_table.csv` + `meta/financials_api.csv` | `event_panel.csv` · `cell_counts.csv` · `event_panel_meta.json` |
| ③ `run_conditional.py` | ②의 `event_panel.csv` | `regression_*.csv`(5종) · `coverage_*.csv`(12종) · `by_group_q3.csv` · `ar_vol_multiple.csv` · `conditional.json` |

**순서를 바꾸면 안 된다.** ②는 ①의 `car_table.csv`를 읽어 재무위험을 사건일 기준(`as_of`)으로 붙이고, ③은 ②의 패널로 회귀와 커버리지를 돌린다.

자주 쓰는 옵션

```bash
python src/analysis/run_event_study.py --model market        # 강건성: 시장모형 -> analysis/
python src/analysis/run_event_study.py --model market_beta   # 강건성: 알파 0 -> analysis_market_beta/
python src/analysis/run_event_study.py --lag 1               # 민감도: 다음 거래일 기준 (ADR-004)
python src/analysis/run_event_study.py --no-merge-same-day   # 민감도: 같은 날 묶기 전 표본 (ADR-016)
python src/analysis/run_event_study.py --analysis-end 20260831   # 분석 마지막 공시일 (기본값, ADR-003)
```

**주 결과는 `--model market_adj`(기본, 시장조정모형)이고 산출 폴더가 모형마다 다르다.** 숫자를 인용할 때 어느 폴더인지 밝힌다(ADR-015).

## 에이전트 실행

```bash
python src/agent/retrieve.py --build-offsets      # 처음 한 번: chunks.jsonl 접수번호 색인 (1.27GB를 매번 훑지 않게)
python src/agent/answer.py "SK하이닉스 시설투자 공시 금액이 얼마야?"
python src/agent/answer.py --demo                 # 데이터 없이 합성 샘플로 (파이프라인 확인용)
python src/agent/answer.py --json "..."           # {text, values, route} 구조화 출력
```

질문은 다섯 갈래로 라우팅된다 — **거절**(투자 판단, 철칙 4) · **이벤트반응**(`car_table` 통계) · **사실조회**(근거 공시 + 구조화된 수치) · **확인불가**(근거를 못 붙임, 철칙 3) · **되묻기**(기업만 주고 무엇을 묻는지 없을 때).

**기업명도 공시 유형도 없는 질문은 색인을 만들지 않는다.** 54.7만 청크를 다 토큰화하면 10분이 넘어서, 그런 질문은 되묻기·확인불가로 돌린다.

## 테스트

```bash
python src/analysis/test_event_study.py    python src/analysis/test_keys.py
python src/analysis/advanced/test_advanced.py
python src/analysis/test_panel.py          python src/analysis/test_risk_metrics.py
python src/agent/test_agent.py             python src/pipeline/test_dart_parse.py
python eval/test_scoring.py                python eval/test_fact_rules.py
```

- **전부 드라이브 데이터 없이 돈다** — 합성 데이터로 계산을 검증한다. 데이터가 필요한 테스트는 스스로 skip한다
- `src/apps/`의 테스트는 앱 폴더를 경로에 넣어야 한다: `PYTHONPATH=src/apps/dart_eda python src/apps/dart_eda/tests/test_core.py`
- CI(`.github/workflows/tests.yml`)가 PR과 `main` 푸시 때 같은 목록을 돌린다
- `analysis/`를 고쳤으면 **테스트 결과를 PR 본문에 적는다**(PR 템플릿 필수 항목)

## 함께 읽을 것

- 키와 날짜 규칙(`corp_code`·`stock_code`·`rcept_no`를 문자열로, 공시일 = 0일): [CLAUDE.md](../CLAUDE.md), ADR-004·ADR-013
- 모형·검정·지속기간·재무위험 결정: ADR-015 · ADR-016 · ADR-017 · ADR-018 · ADR-019
- 통계 고도화와 분석 동결(방향 예측 폐기 → 꼬리위험 경고): ADR-020 · ADR-021 · ADR-023~ADR-028
- 파일별 열 설명과 자주 하는 실수: [docs/데이터-구조.md](../docs/데이터-구조.md)
