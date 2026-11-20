# ADR-026 — 계층 모형과 정보 충격

- 사전계획: [ADR-026](../../docs/decisions/ADR-026-계층모형과-정보충격-사전계획.md)
- 결과 문서: [계층모형-정보충격-분석.md](../../docs/analysis/계층모형-정보충격-분석.md)

| | 경로 |
|---|---|
| 실행 스크립트 | `src/analysis/advanced/i1_hierarchical.py` |
| 산출물 | `.../advanced/i1_reliability.csv` · `i1_decrease_tests.csv` · `i1_wild_diagnostics.csv` · `i1_mixedlm_coef.csv` · `i1_shrinkage.csv` · `i1_info_surprise.csv` · `i1_hierarchical.json` |
| 테스트 | `src/analysis/advanced/test_advanced.py` (삼층구조·등가성과진단) |

핵심 수치: **ICC 0.0036** · TOST 등가 **기각 실패** · 랜덤기울기 **수렴 실패** · Partial Pooling 수축 **86%**.
