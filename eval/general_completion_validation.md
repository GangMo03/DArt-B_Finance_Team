# 일반 공시 보완 후 실행 검증

이 문서가 답하는 질문: 원문 보완 이후 스키마·실제 채점·기존 회귀 및 데이터 보존이 통과했는가?

일반33 검증(기존20 + 원질문 검증5 + 검증된 대체8). 기존20·반응7·거절10의 원문 행 바이트와 CSV7·score.py 해시 일치.
기존 승인30개 규칙 불변, 신규13개 규칙 추가. 과거 감사125사례는 교체 전 골든셋으로 재생하여125통과/0실패. 신규13개는 별도 원문·해시·정답/모순 회귀를 적용했다.
스키마와 unittest 모두 종료코드0. 아래 CLI는 합성 답변 호환성 확인이며 실제 에이전트 성능이 아니다.

| 범위 | 전체 | 정답 | 오답 | 수동검토 | 입력오류 |
|---|---:|---:|---:|---:|---:|
| verified | 33 | 33 | 0 | 0 | 0 |
| policy | 10 | 10 | 0 | 0 | 0 |
| all | 50 | 33 | 0 | 17 | 0 |

all의17보류는반응7 및 기존 공통 거절답변10이다. policy는 새 승인 문장과refused=true를 사용한 별도 정책 점검이다.
원질문의 미해결 세부사실 및 대체 범위는 golden_set_report.md 참조. 형식이 정상인 미확인 인용·새로운 답변 표현은 계속 수동 검토한다. KIND↔DART 번호를 임의 연결하지 않았다.

수정한 파일: golden_set.jsonl, scoring_rules.json(13규칙 추가), golden_set_report.md, golden_validation.txt, test_scoring.py, audit_scoring.py, build_golden.py.
추가한 파일: fetch_golden_sources.py, complete_general_golden.py, general_completion_patch.json, 이 검증 기록 및 revision 원문·백업.

```text
test_appended_wrong_or_unknown_clauses_never_pass (test_scoring.ScoringRegression.test_appended_wrong_or_unknown_clauses_never_pass) ... ok
test_approved_30_items_and_rules_preserved (test_scoring.ScoringRegression.test_approved_30_items_and_rules_preserved) ... ok
test_cli_mixed_status_and_errors (test_scoring.ScoringRegression.test_cli_mixed_status_and_errors) ... ok
test_cli_refusal_flag_and_false_vs_unknown_citation (test_scoring.ScoringRegression.test_cli_refusal_flag_and_false_vs_unknown_citation) ... ok
test_exact_numbers_and_units (test_scoring.ScoringRegression.test_exact_numbers_and_units) ... ok
test_explicit_relationship_grammar (test_scoring.ScoringRegression.test_explicit_relationship_grammar) ... ok
test_false_citations_are_incorrect_even_with_unknowns (test_scoring.ScoringRegression.test_false_citations_are_incorrect_even_with_unknowns) ... ok
test_general_completion_13_rules_evidence_and_contradictions (test_scoring.ScoringRegression.test_general_completion_13_rules_evidence_and_contradictions) ... ok
test_jsonl_duplicate_ids_keys_and_nonfinite (test_scoring.ScoringRegression.test_jsonl_duplicate_ids_keys_and_nonfinite) ... ok
test_malformed_inputs_are_local_errors (test_scoring.ScoringRegression.test_malformed_inputs_are_local_errors) ... ok
test_namespaces_and_unconfirmed_aliases (test_scoring.ScoringRegression.test_namespaces_and_unconfirmed_aliases) ... ok
test_no_unverified_or_pending_auto_pass (test_scoring.ScoringRegression.test_no_unverified_or_pending_auto_pass) ... ok
test_original_125_cases (test_scoring.ScoringRegression.test_original_125_cases) ... ok
test_original_data_hashes_preserved (test_scoring.ScoringRegression.test_original_data_hashes_preserved) ... ok
test_percentage_absolute_precision (test_scoring.ScoringRegression.test_percentage_absolute_precision) ... ok
test_policy_flag_and_output_protection (test_scoring.ScoringRegression.test_policy_flag_and_output_protection) ... ok
test_refusal_requires_true_for_all_approved_answers (test_scoring.ScoringRegression.test_refusal_requires_true_for_all_approved_answers) ... ok
test_rule_drift_and_dispute_require_review (test_scoring.ScoringRegression.test_rule_drift_and_dispute_require_review) ... ok
test_unconfirmed_citations_stay_review_without_alias_inference (test_scoring.ScoringRegression.test_unconfirmed_citations_stay_review_without_alias_inference) ... ok
test_verified_canonical_and_rule_variants (test_scoring.ScoringRegression.test_verified_canonical_and_rule_variants) ... ok

----------------------------------------------------------------------
Ran 20 tests in 1.417s

OK
```

```text
[골든셋] eval\golden_set.jsonl — 전체 50문항 / 검증됨 33문항

유형 배분 (검증된 문항 기준, 목표 대비)
  사실조회       10문항  30.3%  (목표 20%) 조정 필요
  수치비교       13문항  39.4%  (목표 25%) 조정 필요
  이벤트목록       5문항  15.2%  (목표 10%) ✔
  변경이력        5문항  15.2%  (목표 10%) ✔
  이벤트반응       0문항   0.0%  (목표 15%) 조정 필요
  거절          0문항   0.0%  (목표 20%) 조정 필요

⚠ 미검증 17문항은 집계에서 빠집니다 — 담당자가 원문 확인 후 verified=true로 바꾸세요

✅ 스키마 통과
```
