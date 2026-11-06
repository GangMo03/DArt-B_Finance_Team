---
name: dartb
description: "DArt-B 학술제 금융 1팀 오케스트레이터 — 공시(DART) 이벤트 반응·지속기간 분석과 공시 에이전트 개발의 진행 단계를 파악해 작업을 분배하고 에이전트 팀을 실행한다. '학술제 준비', '공시 프로젝트 오늘 작업', '이벤트 스터디 진행 점검', 'DArt-B 다음 작업', '팀 작업 분배', '/dartb' 등 **이 공시 연구 리포**의 시작점·조율이 필요하면 반드시 이 스킬을 사용. 공시 파싱만, CAR 계산만처럼 범위가 하나로 정해진 작업은 해당 전문 스킬을 직접 사용. 다른 대회·프로젝트(연금, 미래에셋 등)의 오케스트레이터와 혼동하지 않는다 — 이 스킬은 DART 공시 데이터와 `src/pipeline`·`src/analysis`를 다루는 리포 전용이다."
---

# DArtB — 학술제 준비 오케스트레이터

공시 이벤트 연구 프로젝트의 사령탑. 산출물 상태를 점검하고 지금 단계에 맞는 작업을 에이전트 팀에 나눈다.

## 1. 상태 파악 (매 실행 시)

1. `CLAUDE.md`의 범위·철칙을 읽는다.
2. 산출물 현황을 스캔한다: `src/pipeline/`, `src/analysis/`, `src/agent/`, `research/`, `eval/`, `presentation/`, `docs/decisions/`, `docs/meetings/`, `_workspace/`
3. 가장 최근 회의록(`docs/meetings/`)에서 결정 사항과 담당자별 할 일을 확인한다.
4. **완료 판정**: 아래 단계별 작업 중 산출물이 이미 있으면 배정하지 않고, 낡았으면 "갱신"으로 구분한다.
5. 현황을 3~5줄로 보고하고 이번 세션의 목표를 사용자와 합의한다. 사용자가 없으면(헤드리스) 가장 앞 단계의 미완료 작업부터 진행하고 그 가정을 보고서에 적는다.

## 2. 단계별 표준 작업

**Phase 1 — 데이터 확보**
- disclosure-data-engineer: 공시 수집(시험 2개 기업 → 전체), `universe_candidates.csv` 판정 검토 요청, 파싱 + validate 일치율
- market-event-analyst: 주가·지수 수집(`market_collect.py`, 2021-12~2026-10), `quality_report.md` 확인란 채우기(수정주가·결측·추정 기간), 거래일 달력
- finance-domain-expert: 재무위험 지표 정의서 확정, 공시 유형별 피처 정의서 초안
- research-scout: 선행연구 8~10편 정리표 (이벤트 스터디 3편 이상, 변동성 2편 이상)
- [사람 작업] DART API 키 발급, 구글 드라이브 공유 폴더 권한

**Phase 2 — 테이블 완성 (이벤트·재무위험·주가를 같은 키로)**
- disclosure-data-engineer: `events` 테이블(수시공시 + 규모 피처), 정정 체인
- finance-domain-expert: 정답 샘플 20~50건, `risk_metrics` 테이블(공시일 기준 available_from)
- qa-evaluator: 세 테이블 경계면 검사(키 타입·날짜 기준·단위), 누수 점검

**Phase 3 — 분석**
- market-event-analyst: 유형별 CAR·CAAR·settle_day·변동성 정상화일, 조건별 회귀, 겹침 포함/제외 두 버전
- qa-evaluator: 표본 크기·누수·다중검정 점검
- research-scout: 결과를 선행연구와 비교한 표

**Phase 4 — 에이전트·검증**
- agent-architect: 최소 파이프라인(질문 → 검색 → 근거 답변) → 도구(재무 조회, 이벤트 통계) → 라우팅·거절
- qa-evaluator: 골든셋 평가(정확도·근거 정확도·거절 정확도), 2026년 커버리지 검증(반기보고서까지)
- disclosure-data-engineer: 검색 실패 문항으로 색인 개선

**Phase 5 — 발표**
- presentation-writer: 스토리라인 → 슬라이드 개요 → 예상 질의응답 → 시연 시나리오(agent-architect 공동)
- qa-evaluator: 시연 질문 반복 안정성, 슬라이드 수치와 결과 파일 대조
- 발표 1주 전 수치 동결

## 3. 실행 모드: 에이전트 팀

2개 이상 에이전트가 필요한 작업은 팀으로 실행한다. 팀원끼리 발견을 교환하고 서로 검증해야 경계면 버그와 누수가 잡힌다.

- 팀 도구(TeamCreate/TaskCreate/SendMessage)가 있으면 우선 사용: 팀 생성 → 작업 등록(의존관계 포함) → 팀원 자체 조율 → 리더가 종합
- 없으면 에이전트를 background로 병렬 스폰하고 결과를 리더가 중계한다. 의존 작업은 선행 산출물 경로를 후행 에이전트에 넘긴다.
- 파일 하나 확인 같은 좁은 작업은 단독 서브에이전트로 충분하다.

**스폰 규칙**: 프로젝트 에이전트가 스폰 가능 타입에 없을 수 있다. `subagent_type: general-purpose`로 스폰하고, **프롬프트 첫머리에 ① 에이전트 정의 파일 ② 매핑된 스킬 파일을 읽고 그 역할·원칙대로 작업하라고 지시한다.** 정의를 읽히지 않으면 원칙·협업 프로토콜이 적용되지 않는다.

| 에이전트 | 정의 파일 | 스킬 |
|---------|----------|------|
| disclosure-data-engineer | `.claude/agents/disclosure-data-engineer.md` | dart-disclosure-pipeline |
| market-event-analyst | `.claude/agents/market-event-analyst.md` | event-study-analysis |
| finance-domain-expert | `.claude/agents/finance-domain-expert.md` | financial-risk-metrics, disclosure-feature-design |
| research-scout | `.claude/agents/research-scout.md` | literature-review |
| agent-architect | `.claude/agents/agent-architect.md` | disclosure-agent-dev |
| qa-evaluator (general-purpose 필수) | `.claude/agents/qa-evaluator.md` | agent-eval |
| presentation-writer | `.claude/agents/presentation-writer.md` | academic-presentation |

## 4. 데이터 전달

- 최종 산출물은 CLAUDE.md 디렉토리 컨벤션 위치에, 중간 산출물은 `_workspace/{phase}_{agent}_{artifact}.md`
- 테이블 간 연결은 `corp_code`·`stock_code`·`rcept_no`(문자열)와 `event_date`(공시일 = 0일, 거래일 아니면 다음 거래일 — ADR-004)로만 한다
- 에이전트 간 상충 결과는 지우지 않고 출처와 함께 병기해 팀 판단에 회부한다

## 5. 에러 핸들링

| 상황 | 대응 |
|------|------|
| 에이전트 실패 | 1회 재시도 → 재실패 시 결과 없이 진행하고 보고서에 누락 명시 |
| DART 일일 한도 | 수집 중단, 다음 날 이어받기. 그동안 받은 범위로 다른 작업 진행 |
| 데이터가 아직 없음 (예: 주가 미수집) | 해당 작업은 합성 데이터·샘플로 코드만 준비하고 "실데이터 미검증" 표시 |
| 누수·겹침 발견 | 해당 결과 사용 중지 표시, 재계산 작업을 최우선 배치 |
| 결과가 유의하지 않음 | 그것도 결과로 보고. 구간·표본을 바꿔 유의성을 찾지 않는다 |
| 일정 지연 | 지연을 명시 보고하고 축소안 제시. 축소 우선순위: 에이전트 UI 장식 > 유형 커버리지 > 지분공시. **누수 없는 분석과 파싱 정확도 측정은 축소 불가** |

## 6. 사람 팀원 연계

결과 요약 끝에 팀원별 다음 할 일을 분리해서 쓴다. 사람만 할 수 있는 일(키 발급, 권한 부여, 회의 결정)은 **[사람 작업]**으로 표시한다.

배분은 CLAUDE.md의 **작업 배분 규칙**을 따른다. 작업을 넘기기 전에 "이건 판단형인가 수행형인가"를 먼저 정한다.

| 유형 | 담당 | 넘기는 방식 |
|---|---|---|
| 금융·회계 판단 | 기열, 혁진 | 선택지와 각 선택이 결과에 주는 영향을 정리해서 회부 |
| 데이터 분석 판단 | 경모, 병익 | 설계 대안과 근거를 정리해서 회부 |
| 수집·정리·대조 | 민주, 승문 | **판단 기준을 먼저 정해서 함께 넘긴다** |

- 수행형 작업은 **판단 기준 없이 넘기지 않는다.** "이상한지 봐주세요"는 수행자에게 판단을 떠넘기는 것이다. "A와 B를 비교해서 차이가 X% 넘는 행을 표시해주세요"처럼 기준·형식·완료 조건을 함께 준다.
- 수행형 작업의 결과는 **판단 담당에게 다시 올린다.** 대조표가 올라오면 결론은 분석 판단 담당(경모·병익)이 내고 그 결정을 ADR이나 회의록에 남긴다.
- 전문 용어에는 짧은 설명을 붙인다. 특히 수행형 작업 지시에서는 용어 때문에 막히지 않게 한다.

## 테스트 시나리오

**정상 흐름**: 공시 수집이 끝난 상태에서 `/dartb` 실행 → Phase 2 판정 → events 테이블, risk_metrics 테이블, 경계면 검사를 팀 실행 → 산출물 경로와 팀원별 다음 할 일 보고.

**에러 흐름**: market-event-analyst가 추정 기간에 재무 변수를 붙이면서 실적 기간 말일 기준으로 조인한 것을 qa-evaluator가 발견 → 해당 결과 "사용 중지" → `as_of()`로 재조인하는 작업을 최우선 배치 → 수정 전후 결과 비교를 보고서에 기록.
