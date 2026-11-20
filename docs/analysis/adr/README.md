# docs/analysis/adr/ — ADR별 분석 지도

이 폴더가 답하는 질문: **어떤 ADR의 분석이 어디에 있고, 결과는 어디서 읽는가?**

## 왜 코드가 여기 있지 않은가

**파이썬 모듈은 `src/analysis/advanced/`에 그대로 둔다.** 옮기면 `src/apps/disclosure_report/app.py`의
`sys.path` 설정과 CI 테스트의 import가 깨진다(ADR-027 STEP 0이 "호환성 유지"를 명시한다).
이 폴더는 **지도와 명세**를 담고, 실행 파일과 산출물의 위치를 가리킨다.

## 왜 결과 CSV가 여기 없는가

**산출물은 `data/DArtB_공시데이터/analysis_market_adj/advanced/`에 쓴다.** `data/`는 .gitignore다
(CLAUDE.md 작업 철칙 7 — 데이터 파일은 커밋하지 않는다). 여기에 복사하면 리포에 데이터가 들어간다.

| 폴더 | ADR | 내용 |
|---|---|---|
| `adr_025/` | [ADR-025](../../decisions/ADR-025-표본독립성-기준과-에이전트-역할-확정.md) | 표본 독립성(N_eff·LOFO), 잠정실적 표적 검정, 에이전트 초기 가드레일 |
| `adr_026/` | [ADR-026](../../decisions/ADR-026-계층모형과-정보충격-사전계획.md) | 다차원 신뢰성, TOST, Wild 진단, 계층 모형(MixedLM), 정보충격 5종, 시간 안정성 |
| `adr_027/` | [ADR-027](../../decisions/ADR-027-식별력-검증과-의사결정-효용.md) | 식별력 검증과 의사결정 효용 — 분위·꼬리, 겹침, 강건성, 재무위험 프로파일, 거래활동, 효용 |
| — | [ADR-028](../../decisions/ADR-028-분석-동결과-꼬리위험-에이전트.md) | 분석 동결·꼬리위험 에이전트. 전용 폴더 없이 [adr028-최종정리.md](../adr028-최종정리.md)가 결과를 담는다 |

이전 단계(E·F·G)는 [통계고도화-결과.md](../통계고도화-결과.md)가 한 곳에 모은다.

## 함께 보는 것

- **가설 사전등록부** [docs/decisions/hypotheses/](../../decisions/hypotheses/) — 무엇을 언제 어떤 기준으로 검정하기로 했고 결과가 무엇이었나
- **잠금 홀드아웃** [eval/locked_holdout/](../../../eval/locked_holdout/) — 2026-07 이후 262건. 최종 1회 평가용
- **재현성 점검** `python src/pipeline/check_pipeline.py` — 데이터 버전·파싱 품질·잠금 준수 확인
