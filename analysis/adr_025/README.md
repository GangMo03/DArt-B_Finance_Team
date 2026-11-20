# ADR-025 — 표본 독립성과 에이전트 역할 확정

- 사전계획: [ADR-025](../../docs/decisions/ADR-025-표본독립성-기준과-에이전트-역할-확정.md)
- 결과 문서: [표본독립성-실적심화.md](../../docs/analysis/표본독립성-실적심화.md)

| | 경로 |
|---|---|
| 실행 스크립트 | `src/analysis/advanced/h2_independence.py` |
| 산출물 | `data/DArtB_공시데이터/analysis_market_adj/advanced/h2_independence.csv` · `h3_earnings_tests.csv` · `h3_pre_announcement.csv` · `h2_h3.json` |
| 테스트 | `src/analysis/advanced/test_advanced.py` (에이전트문장·소표본보정) |

> ⚠ **이 ADR의 "소수 기업 집중(일반화 불가)" 표현은 [ADR-026](../../docs/decisions/ADR-026-계층모형과-정보충격-사전계획.md) 1절에서 철회됐다.**
> `N_eff`는 집중도의 기술 지표이지 효과 부재의 증명이 아니다. 3축 주의 수준으로 대체됐다.
