# DArt-B_Finance_Team
다트비 학술제 금융 1팀 깃허브

> **공시 이벤트가 나오면 주가가 과거에 어떻게 반응했고, 그 영향이 얼마나 지속됐는가** — 공시·재무위험 데이터로 이벤트 반응과 지속기간을 분석하고, 그 결과를 근거와 함께 답하는 공시 에이전트를 만든다.

## 팀

| 이름 | 담당 |
|---|---|
| 김경모 | 공시 수집·파싱·색인, 에이전트 개발 |
| 강병익 | 시장 반응·변동성·지속기간 분석 |
| 김기열 | 재무위험 지표 |
| 서혁진 | 공시 유형 분류·피처 정의 |
| 김민주 | 선행연구 |
| 이승문 | 주가·지수 데이터 수집·EDA |

## 처음 시작하기

1. 리포 클론 → `pip install -r requirements.txt`
2. `.env.example`을 복사해 `.env`를 만들고 키를 채운다 (`.env`는 커밋하지 않음)
3. 데이터는 구글 드라이브 공유 폴더 `DArtB_공시데이터`를 받아서 쓴다 — 설명서: `src/pipeline/데이터_설명.md`
4. Claude Code로 이 폴더를 열고 `/dartb` 입력 → 현재 단계와 오늘 할 일 안내 (사용법: `.claude/README.md`)

## 폴더 구조

```
src/pipeline/    공시 수집(dart_collect.py)·파싱(dart_parse.py)
src/analysis/    이벤트 스터디(event_study.py)·재무위험(risk_metrics.py) 공통 계산 모듈 + 테스트
src/agent/       공시 에이전트
eval/            골든셋·평가 결과
research/        선행연구·EDA·분석 보고서
docs/            의사결정(ADR)·용어사전·회의록
presentation/    발표 자료
.claude/         팀 하네스 (에이전트·스킬)
CLAUDE.md        연구 범위·규칙 (모든 작업의 기준 문서)
```

## 협업 규칙

- 개인 브랜치에서 작업 → PR → main 합치기
- 커밋 메시지는 한국어, 산출물 단위로
- API 키·데이터 파일은 커밋하지 않는다 (`.gitignore`에 설정됨)
- 공통 계산 코드(`src/analysis/`)를 고치면 테스트를 돌리고 PR에 결과를 적는다
  ```bash
  python src/analysis/test_event_study.py
  python src/analysis/test_risk_metrics.py
  ```
