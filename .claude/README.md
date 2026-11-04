# 팀 하네스 사용 안내

이 문서가 답하는 질문: Claude Code로 이 리포를 열면 무엇을 쓸 수 있고, 어떻게 시작하나?

## 시작하기

1. 리포를 클론하고 그 폴더에서 Claude Code를 연다
2. `/dartb` 를 입력한다 — 현재 단계를 점검하고 오늘 할 일을 나눠준다
3. 특정 작업만 하고 싶으면 그냥 말로 요청한다. 관련 스킬이 자동으로 쓰인다
   - "공급계약 공시 CAR 계산해줘" → event-study-analysis
   - "이자보상배율 정의 정리해줘" → financial-risk-metrics
   - "공시 후 변동성 관련 선행연구 찾아줘" → literature-review

## 구성

| 폴더 | 내용 |
|---|---|
| `agents/` | 역할별 에이전트 정의 (누가 하는가) |
| `skills/` | 작업 방법론 (어떻게 하는가) |
| `settings.json` | 팀 공용 권한 설정 (개인 설정은 `settings.local.json`, 커밋하지 않음) |

| 스킬 | 언제 쓰나 | 주 담당 |
|---|---|---|
| dartb | 전체 조율, 오늘 뭐 하지 | 전원 |
| dart-disclosure-pipeline | 공시 수집·파싱·색인 | 경모 |
| event-study-analysis | 주가 반응·지속기간·변동성 | 병익, 승문 |
| financial-risk-metrics | 재무위험 지표 | 기열 |
| disclosure-feature-design | 공시 유형·피처·정답 샘플 | 혁진 |
| literature-review | 선행연구 | 민주 |
| disclosure-agent-dev | 에이전트 개발 | 경모 |
| agent-eval | 평가·검증·누수 점검 | 전원 (교차 검증) |
| team-docs | ADR·회의록·용어 사전 | 전원 |
| academic-presentation | 발표 준비 | 전원 |

## 평가 스크립트 (`eval/`)

채점 코드를 매번 새로 쓰면 "직전 대비 변화"를 만들 수 없어서 고정해 뒀다.

```bash
python eval/validate_golden.py                                  # 골든셋 스키마·유형 배분 점검 (채점 전 필수)
python eval/score.py --pred <예측.jsonl> --label "무엇을 바꿨는지"   # 정확도·근거·숫자·거절 채점
python eval/leakage_check.py --events <이벤트테이블> --cars <car결과>  # 미래 정보 누수 점검
```

골든셋 형식은 `eval/golden_set.example.jsonl`을 복사해서 시작한다. `leakage_check.py`가 **실패(종료코드 1)를 내면 그 분석 결과는 쓰지 않는다.**

## 스킬을 고칠 때

- 스킬은 팀 공용 규칙이다. 고치면 PR 설명에 "무엇을 왜 바꿨는지" 적는다
- 계산 코드(`src/analysis/`)를 고치면 테스트(`test_*.py`)를 돌려 통과를 확인한다
