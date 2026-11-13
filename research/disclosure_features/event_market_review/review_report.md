# EV01·EV02·EV05 중요성·공개 시점·시장 관측 검수

최종 검증: 새 테스트 5/5 통과. 전체 unittest 49개 중 47개 통과, 기존 해시 실패 2건만 유지(신규 실패 없음). 골든셋 스키마와 기존 CSV README/JOIN 검증 모두 종료코드 0. 골든셋 50문항/verified 33 및 기존 채점 규칙·원본 파일 해시는 유지됐다.

기록일: 2026-11-12 (Asia/Seoul). 사용자 검수 3건만 누적 기록했다. 전체 사건 또는 골든셋 50문항의 검수 완료 선언이 아니다.

## 반영 내용

| 사건 | 중요성 판단 | 대표 관측 창 | 주식 수익률(%) | 코스피(%) | 단순 차이(%p) |
|---|---|---|---:|---:|---:|
| EV01 HD현대중공업 | YES(사용자 판단) | 2024-01-30→2024-02-01 종가 | -2.08 | 1.75 | -3.83 |
| EV02 한화오션 | YES(사용자 판단) | 2023-08-21→2023-08-22 종가 | -5.03 | 0.28 | -5.31 |
| EV05 삼성바이오로직스 | YES(사용자 판단) | 2026-09-10→2026-09-11 종가 | -0.56 | -1.76 | 1.20 |

## 대조 결과와 제한

- EV01 계약금액 1,533,700,000,000원·16.96%와 EV02 신주 89,485,500주·예정가 22,350원은 기존 검증 기록 및 원본 CSV와 일치한다. 해당 원문 사본은 이번에 직접 읽지 못했다.
- EV05는 저장 DART 원문 20260910800388을 직접 열람하고 SHA-256을 대조했다. 350,773,297,800원·7.70%·2025 연결 매출 기준·유럽 고객을 확인했다. 중요성 YES는 사용자 판단이며, 장기 계약이라는 이유로 낮추지 않았다.
- 모든 지정 수익률은 로컬 종가/코스피 시계열의 같은 창 수익률과 소수 두 자리 반올림 기준 일치한다. EV01 누적은 양 끝 종가로 계산했으며 일별 수익률을 단순 합산하지 않았다. 공식 거래소 원자료의 독립 재검증을 뜻하지 않는다.
- EV01: 기존 EV01-I01(2023-04-21)·I02(2023-11-01)의 선행 프로젝트 보도를 별도 타임라인에 보존했다. 같은 회사별 계약인지 추가 확인 전까지 2024-01-31을 사건 전체 절대 최초 공개로 확정하지 않는다. 2023-10-31 조건부 통지 체결은 공개일 미확인이다.
- EV02: 08-21 17:36 약 2조원 추진 보도 → 08-22 미확정 해명 → 08-23 신주 수·예정가 공개 → 이후 발행가 정정을 분리했다. 08-22 관측에 후속 확정 조건을 소급하지 않는다. 거래량 2.65배는 원자료 미확보로 사용자 제공값이다.
- EV05: 16:11:25 신규 공시 → 16:12:12 다른 스위스 고객 계약 정정(사용자 검수) → 16:16 보도자료 순서다. 목록의 정정 후보 20260910800393은 본문 연결 미확인으로 후보에만 보관했다. 신규 공시 번호를 다른 계약 정정에 재사용하지 않았다.
- EV05: 사용자 종가 1,423,000→1,415,000원과 로컬 CSV 1,412,046→1,404,107원은 다르다. 가격 조정 기준은 미확인이다. 둘 다 수익률은 반올림 -0.56%지만 가격 자체가 검증된 것은 아니다. 사용자 시가 1,406,000원과 NXT 공시 직후 가격은 별도 미확인 상태다.
- 기사 URL·초 단위 공식/증권사 시각 기록은 이번에 독립 재열람하지 않았다. EV01 헤럴드 기사 URL도 미확보다. 출처 레지스트리에서 사용자 제공·과거 검증·저장 원문 직접 확인을 구분했다.
- 세 사건 모두 단순 관측/시장 대비 차이이며 CAR·유의성·공시의 인과적 영향은 판정하지 않았다. 선행 공개 및 동시 사건의 영향을 미해결로 남겼다.

## 무결성 검사

사건 3건, 단계 13건, 관측 5건. ID 유일성·외래키·날짜/시각 정밀도·금액·수익률·원문 해시·기존 파일 보존 검사 PASS.
golden_set.jsonl·scoring_rules.json·score.py 및 기존 eval 기록, 원본 CSV 7개, 팀원 src, 분류 검수·CAR 관련 기존 파일은 작업 전 해시와 일치한다. 새 CSV는 하위 폴더에 두어 기존 7개 CSV 구조를 바꾸지 않았다.

## 실제 테스트 출력

`-m unittest discover -s eval -p test*.py -v` — 종료코드 1

```text
test_duplicate_id_is_rejected (test_event_market_review.EventMarketReviewRegression.test_duplicate_id_is_rejected) ... ok
test_materiality_and_price_conflict_cannot_be_silently_changed (test_event_market_review.EventMarketReviewRegression.test_materiality_and_price_conflict_cannot_be_silently_changed) ... ok
test_three_events_consistent_and_inputs_preserved (test_event_market_review.EventMarketReviewRegression.test_three_events_consistent_and_inputs_preserved) ... ok
test_unconfirmed_notice_and_other_contract_cannot_be_promoted (test_event_market_review.EventMarketReviewRegression.test_unconfirmed_notice_and_other_contract_cannot_be_promoted) ... ok
test_wrong_return_or_wrong_primary_window_is_rejected (test_event_market_review.EventMarketReviewRegression.test_wrong_return_or_wrong_primary_window_is_rejected) ... ok
test_available_source_snapshots (test_fact_006_010_rules.Fact006010Regression.test_available_source_snapshots) ... ok
test_before_after_cases (test_fact_006_010_rules.Fact006010Regression.test_before_after_cases) ... ok
test_no_appended_claims_auto_approved (test_fact_006_010_rules.Fact006010Regression.test_no_appended_claims_auto_approved) ... ok
test_other_rules_and_protected_data_preserved (test_fact_006_010_rules.Fact006010Regression.test_other_rules_and_protected_data_preserved) ... FAIL
test_structured_volume_and_citation_still_required (test_fact_006_010_rules.Fact006010Regression.test_structured_volume_and_citation_still_required) ... ok
test_appended_claims_require_review (test_fact_rules.FactRuleRegression.test_appended_claims_require_review) ... ok
test_five_items_before_after (test_fact_rules.FactRuleRegression.test_five_items_before_after) ... ok
test_only_authorized_rules_changed_and_data_preserved (test_fact_rules.FactRuleRegression.test_only_authorized_rules_changed_and_data_preserved) ... ok
test_before_after_cases (test_num_003_010_rules.Num003010Regression.test_before_after_cases) ... ok
test_local_originals_and_arithmetic (test_num_003_010_rules.Num003010Regression.test_local_originals_and_arithmetic) ... ok
test_numeric_exception_is_exact_and_scoped (test_num_003_010_rules.Num003010Regression.test_numeric_exception_is_exact_and_scoped) ... ok
test_only_eight_rules_and_no_original_data_changed (test_num_003_010_rules.Num003010Regression.test_only_eight_rules_and_no_original_data_changed) ... ok
test_scorer_delta_is_only_the_authorized_numeric_hook (test_num_003_010_rules.Num003010Regression.test_scorer_delta_is_only_the_authorized_numeric_hook) ... ok
test_before_after_cases (test_num_011_013_rules.Num011013Regression.test_before_after_cases) ... ok
test_exactly_three_rule_changes_and_protected_inputs (test_num_011_013_rules.Num011013Regression.test_exactly_three_rule_changes_and_protected_inputs) ... ok
test_omission_exception_only_explicit_complete_answers (test_num_011_013_rules.Num011013Regression.test_omission_exception_only_explicit_complete_answers) ... ok
test_previous_twenty_identical_and_score_unchanged (test_num_011_013_rules.Num011013Regression.test_previous_twenty_identical_and_score_unchanged) ... ok
test_sources_and_exact_conversions (test_num_011_013_rules.Num011013Regression.test_sources_and_exact_conversions) ... ok
test_appended_claims_never_approved (test_num_rules.NumericalRuleRegression.test_appended_claims_never_approved) ... ok
test_before_after_cases (test_num_rules.NumericalRuleRegression.test_before_after_cases) ... ok
test_exact_conversion_pairs_in_actual_grammar (test_num_rules.NumericalRuleRegression.test_exact_conversion_pairs_in_actual_grammar) ... ok
test_other_rules_and_original_data_unchanged (test_num_rules.NumericalRuleRegression.test_other_rules_and_original_data_unchanged) ... ok
test_source_and_arithmetic (test_num_rules.NumericalRuleRegression.test_source_and_arithmetic) ... ok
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
test_original_data_hashes_preserved (test_scoring.ScoringRegression.test_original_data_hashes_preserved) ... 
  test_original_data_hashes_preserved (test_scoring.ScoringRegression.test_original_data_hashes_preserved) (path='공시피처20개/README.txt') ... FAIL
test_percentage_absolute_precision (test_scoring.ScoringRegression.test_percentage_absolute_precision) ... ok
test_policy_flag_and_output_protection (test_scoring.ScoringRegression.test_policy_flag_and_output_protection) ... ok
test_refusal_requires_true_for_all_approved_answers (test_scoring.ScoringRegression.test_refusal_requires_true_for_all_approved_answers) ... ok
test_relocated_feature_paths (test_scoring.ScoringRegression.test_relocated_feature_paths) ... ok
test_rule_drift_and_dispute_require_review (test_scoring.ScoringRegression.test_rule_drift_and_dispute_require_review) ... ok
test_unconfirmed_citations_stay_review_without_alias_inference (test_scoring.ScoringRegression.test_unconfirmed_citations_stay_review_without_alias_inference) ... ok
test_verified_canonical_and_rule_variants (test_scoring.ScoringRegression.test_verified_canonical_and_rule_variants) ... ok

======================================================================
FAIL: test_other_rules_and_protected_data_preserved (test_fact_006_010_rules.Fact006010Regression.test_other_rules_and_protected_data_preserved)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "C:\pythonstudy\다트비_2026_2_학술제\DArt-B_Finance_Team\eval\test_fact_006_010_rules.py", line 114, in test_other_rules_and_protected_data_preserved
    self.assertEqual(h.hexdigest(), protected['sha256'])
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: 'db6056fe56ff30298986c28502e1b6b546fb388221b8c760a88097198994e027' != '14787f00e4251811e47d776ec397b38d1efc8b4ada052163f38f24cddb559015'
- db6056fe56ff30298986c28502e1b6b546fb388221b8c760a88097198994e027
+ 14787f00e4251811e47d776ec397b38d1efc8b4ada052163f38f24cddb559015


======================================================================
FAIL: test_original_data_hashes_preserved (test_scoring.ScoringRegression.test_original_data_hashes_preserved) (path='공시피처20개/README.txt')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "C:\pythonstudy\다트비_2026_2_학술제\DArt-B_Finance_Team\eval\test_scoring.py", line 225, in test_original_data_hashes_preserved
    self.assertEqual(hashlib.sha256(resolve_recorded_path(HERE.parent, name).read_bytes()).hexdigest(),expected)
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: '85e79850485df2a7d2401c43e2013bc8611ceba643a668971b34964e28849389' != '5b7ae86892340faf7ecd7e1047bf08cd0b232964476b9d1e0830edd2096bf6d1'
- 85e79850485df2a7d2401c43e2013bc8611ceba643a668971b34964e28849389
+ 5b7ae86892340faf7ecd7e1047bf08cd0b232964476b9d1e0830edd2096bf6d1


----------------------------------------------------------------------
Ran 49 tests in 3.801s

FAILED (failures=2)

```

`eval/validate_golden.py --file eval/golden_set.jsonl --min-verified 33` — 종료코드 0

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

`research/disclosure_features/validate_readme.py --check-readme --summary` — 종료코드 0

```text
{
  "date": "2026-11-12",
  "joins": {
    "events_to_master": {
      "left_rows": 20,
      "right_rows": 20,
      "left_join_rows": 20,
      "unmatched_left": 0,
      "matched_output_rows": 20,
      "right_orphan_keys": 0
    },
    "history_to_events": {
      "left_rows": 72,
      "right_rows": 20,
      "left_join_rows": 72,
      "unmatched_left": 0,
      "matched_output_rows": 72,
      "right_orphan_keys": 0
    },
    "history_to_master": {
      "left_rows": 72,
      "right_rows": 20,
      "left_join_rows": 72,
      "unmatched_left": 0,
      "matched_output_rows": 72,
      "right_orphan_keys": 0
    },
    "events_to_history": {
      "left_rows": 20,
      "right_rows": 72,
      "left_join_rows": 72,
      "unmatched_left": 0,
      "matched_output_rows": 72,
      "right_orphan_keys": 0
    },
    "samples_to_history": {
      "left_rows": 92,
      "right_rows": 72,
      "left_join_rows": 92,
      "unmatched_left": 0,
      "matched_output_rows": 92,
      "right_orphan_keys": 0
    },
    "history_to_samples": {
      "left_rows": 72,
      "right_rows": 92,
      "left_join_rows": 92,
      "unmatched_left": 0,
      "matched_output_rows": 92,
      "right_orphan_keys": 0
    },
    "samples_to_events": {
      "left_rows": 92,
      "right_rows": 20,
      "left_join_rows": 92,
      "unmatched_left": 0,
      "matched_output_rows": 92,
      "right_orphan_keys": 0
    },
    "samples_to_master": {
      "left_rows": 92,
      "right_rows": 20,
      "left_join_rows": 92,
      "unmatched_left": 0,
      "matched_output_rows": 92,
      "right_orphan_keys": 0
    },
    "issues_to_master": {
      "left_rows": 15,
      "right_rows": 20,
      "left_join_rows": 15,
      "unmatched_left": 0,
      "matched_output_rows": 15,
      "right_orphan_keys": 5
    },
    "events_to_issues": {
      "left_rows": 20,
      "right_rows": 15,
      "left_join_rows": 20,
      "unmatched_left": 5,
      "matched_output_rows": 15,
      "right_orphan_keys": 0
    },
    "history_to_issues": {
      "left_rows": 72,
      "right_rows": 15,
      "left_join_rows": 72,
      "unmatched_left": 10,
      "matched_output_rows": 62,
      "right_orphan_keys": 0
    },
    "samples_to_issues": {
      "left_rows": 92,
      "right_rows": 15,
      "left_join_rows": 92,
      "unmatched_left": 15,
      "matched_output_rows": 77,
      "right_orphan_keys": 0
    },
    "unsafe_history_samples_event_only": {
      "left_rows": 72,
      "right_rows": 92,
      "left_join_rows": 382,
      "unmatched_left": 0,
      "matched_output_rows": 382,
      "right_orphan_keys": 0
    },
    "unsafe_company_history_samples": {
      "left_rows": 72,
      "right_rows": 92,
      "left_join_rows": 382,
      "unmatched_left": 0,
      "matched_output_rows": 382,
      "right_orphan_keys": 0
    }
  },
  "event_projection_mismatches": {
    "company": 0,
    "event_type": 0,
    "event_name": 0,
    "earliest_confirmed_or_background_date": 0,
    "reference_date": 0,
    "representative_gold_value_raw": 0,
    "reference_point_value_raw": 0,
    "verification_status": 0,
    "sample_judgement": 0,
    "source_url": 0
  },
  "sample_history_mismatches": {
    "event_id_s=event_id_h": 0,
    "company_s=company_h": 0,
    "published_date_s=published_date_h": 0,
    "stage=���� �ܰ�": 0,
    "evidence_status=�ٰ� ���� ����": 0,
    "source_url=�ش� ������ ���� ��ó URL": 0,
    "raw_disclosed_features=��� ���� ��ó/��": 0
  },
  "company_event_mismatches": {
    "history": 0,
    "issues": 0
  },
  "declared_history_count_mismatches": [],
  "unsafe_url_join": {
    "left_rows": 17,
    "right_rows": 27,
    "left_join_rows": 30,
    "unmatched_left": 0,
    "matched_output_rows": 30,
    "right_orphan_keys": 0
  },
  "url_join_with_blanks": {
    "left_rows": 72,
    "right_rows": 92,
    "left_join_rows": 3605,
    "unmatched_left": 0,
    "matched_output_rows": 3605,
    "right_orphan_keys": 0
  },
  "reference_date_join": {
    "rows": 21,
    "unmatched": 0,
    "multiplied_event_ids": [
      "EV05"
    ]
  },
  "csv_unchanged": true,
  "executed_python_example_blocks": 1,
  "readme_check": "passed: all CSVs/columns/row counts/JOIN counts represented; key consistency checked",
  "csv_count": 7,
  "documented_column_count": 71
}

```

기존 README.txt 줄바꿈 해시와 팀원 코드 통합 보존 해시 실패는 신규 오류와 구분한다. 기대 해시나 기존 테스트를 통과 목적으로 바꾸지 않았다.

## Git diff와 신규 파일

아래 diff는 앞선 채점 작업의 미커밋 변경도 포함한다. 이번에는 기존 파일을 수정하지 않고 새 패키지와 테스트만 추가했다.

```text
 eval/complete_general_golden.py |   5 +
 eval/score.py                   |  12 +-
 eval/scoring_rules.json         | 550 +++++++++++++++++++++++++++++++++++++---
 eval/test_fact_006_010_rules.py |  14 +-
 eval/test_fact_rules.py         |   8 +-
 eval/test_scoring.py            |   5 +-
 6 files changed, 550 insertions(+), 44 deletions(-)

 M eval/complete_general_golden.py
 M eval/score.py
 M eval/scoring_rules.json
 M eval/test_fact_006_010_rules.py
 M eval/test_fact_rules.py
 M eval/test_scoring.py
?? eval/num_001_005_validation_20261112.json
?? eval/num_001_005_validation_20261112.md
?? eval/num_003_010_validation_20261112.json
?? eval/num_003_010_validation_20261112.md
?? eval/num_011_013_validation_20261112.json
?? eval/num_011_013_validation_20261112.md
?? eval/revise_num_001_005_rules.py
?? eval/revise_num_003_010_rules.py
?? eval/revise_num_011_013_rules.py
?? eval/revisions/20261112_num_001_005_rules/
?? eval/revisions/20261112_num_003_010_rules/
?? eval/revisions/20261112_num_011_013_rules/
?? eval/test_event_market_review.py
?? eval/test_num_003_010_rules.py
?? eval/test_num_011_013_rules.py
?? eval/test_num_rules.py
?? eval/validate_num_003_010_rules.py
?? eval/validate_num_011_013_rules.py
?? research/disclosure_features/event_market_review/

```

- `eval/test_event_market_review.py`
- `research/disclosure_features/event_market_review/README.md`
- `research/disclosure_features/event_market_review/build_review.py`
- `research/disclosure_features/event_market_review/document_candidates.json`
- `research/disclosure_features/event_market_review/event_market_review.csv`
- `research/disclosure_features/event_market_review/evidence_registry.csv`
- `research/disclosure_features/event_market_review/git_status_before.txt`
- `research/disclosure_features/event_market_review/linkage_and_provenance_issues.json`
- `research/disclosure_features/event_market_review/market_observations.csv`
- `research/disclosure_features/event_market_review/protected_inputs_sha256.json`
- `research/disclosure_features/event_market_review/publication_timeline.csv`
- `research/disclosure_features/event_market_review/review_report.md`
- `research/disclosure_features/event_market_review/saved_original_check.json`
- `research/disclosure_features/event_market_review/user_review_input.json`
- `research/disclosure_features/event_market_review/validate_review.py`
- `research/disclosure_features/event_market_review/validation_results.json`
