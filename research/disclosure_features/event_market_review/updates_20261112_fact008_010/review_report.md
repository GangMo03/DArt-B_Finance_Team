# fact-008~010 누적 검수 결과 (2026-11-12)

기존 7건 조회본 `updates_20261112/`는 그대로 보존했다. 이 폴더는 기존 7건과 EV17·EV18·EV19의 총 10건 조회본이며, 현재 경로는 상위 `current_review.json`에 기록했다. 기존 원본 CSV 7개·골든셋 50/검증33·채점기·규칙·팀원 코드의 작업 시작 시점 해시를 보존했다.

## 승인과 검증의 구분

세 사건 모두 `human_materiality_approved=YES`, `human_approval_scope=MATERIALITY_ONLY`이다. 중요성은 사용자 판단이며 원문·시각·가격의 검증 완료를 뜻하지 않는다. `human_final_answer_review_status=PENDING`을 유지했다. CAR는 계산하지 않았고 인과효과는 미확정이다.

|사건|공식 저장 원문 재대조|시장 자료 대조|남은 사항|
|---|---|---|---|
|EV17 LG전자 066570|10-01 정정의 09-30 정정전 금액·예정일 공란, 101,815,859주, 85%, 가격범위 1,738,485,000,000~1,835,068,000,000원 확인|09-30·10-01 종가와 코스피는 로컬 원자료에서 계산, 공식 가격 원천 재열람 아님|09:50·10:37 시각/75,500원/-1.56% 출처 미확보. 장중 값은 별도 행이며 종가 수익률 칸은 비움. 05-28 보도·10-14 상장 완료는 기존 기록/사용자 진술 수준|
|EV18 SK 034730|기취득 보통주14,692,601주+우선주1,787주. 4,834,290,141,500원은 03-09 종가 평가, 장부가1,591,988,632,778원. 소각 예정일2027-01-04|03-11 종가359,500원, +2.42%, 코스피+1.40%, 단순차이+1.02%p 로컬 표시값 일치|16:56 미검증, 약20.1% 분모 확정 안 함. 상법 개정·타사 발표 영향을 분리하지 못함|
|EV19 LG에너지솔루션 373220|05-17 본문의 확정4.8GWh·금액유보, 관련02-05/03-04 미확정 공시 참조 확인. 2026-10-01 금액1,281,310,030,251원은 외화 매출누계의 정정일1,355.7원/USD 환산|4개 날짜 종가·수익률은 로컬 대조. 02-05 시장조정은 반올림 전 수익률끼리 차감하면 +1.30%p, 사용자 +1.31%p는 별도 보존|최초보도 02-04(기존)/02-05(사용자) 이력 충돌. 공식05-17 본문은02-05 관련 조회공시를 확인하나 02-04 선행 기사를 부정하지 않음. 15:50·09:28:55·거래량 미검증|

LG전자 증빙 사본은 LG의 자회사 주요경영사항 신고이다. 경제적 주체 LG전자와 신고인 LG를 구별했다. KIND ID와 DART 접수번호를 임의 매핑하지 않았다. 공급 추진 예상4GWh/1.4조원과 확정4.8GWh/금액 비공개, 2026 사후금액을 다른 단계로 유지했다.

## 파일과 재현

- `event_market_review.csv`: 10개 사건의 누적 검수, 승인/검증 분리
- `publication_timeline.csv`: 기존25행과 신규10행, 시각 검증 별도
- `market_observations.csv`: 기존13행과 신규 일별7행·장중1행
- `evidence_registry.csv`, `source_checks.json`: 기존 증빙과 재열람4개, 파일 SHA-256·본문·URL
- `market_claim_comparison.json`: 사용자 수치와 로컬 재계산값 모두 보존
- `market_input_provenance.json`: 외부 로컬 가격/지수 파일 해시. 역사 거래량은 없으며 현재 기업목록 거래량으로 대체하지 않음
- `active_events.csv`, `active_event_mapping.csv`: 기존 EV14 비활성/EV21 활성 유지, 3건 중요성 승인만 갱신
- `protected_before_sha256.json`: 이번 작업 전 보호 파일 해시

생성은 `eval/append_market_review_008_010.py` 일회성 실행. 기록은 `eval/record_market_review_008_010.py` 일회성 실행. 읽기 전용 재검증은 `python -B eval/validate_market_review_008_010.py`. 과거 3건/7건 검증기는 각 역사 버전을 검사한다.

## 실제 실행 결과

`eval/validate_market_review_008_010.py` 종료코드 0

```text
{
  "status": "PASS",
  "events": 10,
  "new_events": 3,
  "stages": 35,
  "observations": 21,
  "prior_7_preserved": true,
  "golden_50_verified_33_preserved": true,
  "official_price_reverification": false,
  "car_calculated": false
}

```

`eval/validate_review_update.py` 종료코드 0

```text
{
  "status": "PASS",
  "golden_count": 50,
  "verified_count": 33,
  "reviewed_materiality_events": 7,
  "active_events": 20,
  "observations": 13,
  "timeline_stages": 25,
  "old_49_rows_preserved": true,
  "old_42_rules_preserved": true,
  "original_csvs_and_team_code_preserved": true,
  "car_generated": false,
  "policy_receipt_number_invented": false,
  "unresolved": [
    "NAVER article timestamp/volume",
    "KT prior policy linkage and mixed announcements",
    "SK after-hours exact timestamp and SKon attribution",
    "KEPCO first-report 10:00 and revenue forecast assumptions",
    "EV05 source price discrepancy",
    "policy URL citations are unsupported/incorrect in the unchanged DART/KIND-only scorer; separate review needed"
  ]
}

```

`-c import sys,json;sys.path.insert(0,'research/disclosure_features/event_market_review');import validate_review;print(json.dumps(validate_review.check(),ensure_ascii=False))` 종료코드 0

```text
{"status": "PASS", "events": 3, "stages": 13, "observations": 5, "evidence_rows": 8, "keys_unique": true, "foreign_keys_valid": true, "original_inputs_unchanged": true, "car_calculated": false, "review_complete_claim": false, "calculations": [{"observation_id": "EV01-MR-20261112-O1", "stock_return": "-0.9548611111111111111111111100", "market_return": "-0.0688327643958524257546592200", "market_adjusted_return_pp": "-0.8860283467152586853564518900"}, {"observation_id": "EV01-MR-20261112-O2", "stock_return": "-1.139351446099912357581069240", "market_return": "1.816914888930715352670508500", "market_adjusted_return_pp": "-2.956266335030627710251577740"}, {"observation_id": "EV01-MR-20261112-O3", "stock_return": "-2.083333333333333333333333330", "market_return": "1.746831491790092083831904000", "market_adjusted_return_pp": "-3.830164825123425417165237330"}, {"observation_id": "EV02-MR-20261112-O1", "stock_return": "-5.033246861675164743417717740", "market_return": "0.276626275510204081632653100", "market_adjusted_return_pp": "-5.309873137185368825050370840"}, {"observation_id": "EV05-MR-20261112-O1", "stock_return": "-0.5622338082470401105912980200", "market_return": "-1.763028297165734043037168460", "market_adjusted_return_pp": "1.200794488918693932445870440"}], "unresolved": ["EV01 earliest-publication scope and earlier reports", "EV05 different-contract mapping and timestamp", "EV05 differing price values/basis", "EV02 volume and clarification original", "news bodies and exact publication times"]}

```

`-m unittest discover -s eval -p test*.py -v` 종료코드 1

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
test_integrity_and_prior_seven (test_market_review_008_010.AdditiveMarketReview.test_integrity_and_prior_seven) ... ok
test_intraday_not_daily (test_market_review_008_010.AdditiveMarketReview.test_intraday_not_daily) ... ok
test_lges_rounding_difference_retained (test_market_review_008_010.AdditiveMarketReview.test_lges_rounding_difference_retained) ... ok
test_no_backdating_or_new_cash_spend (test_market_review_008_010.AdditiveMarketReview.test_no_backdating_or_new_cash_spend) ... ok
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
test_current_consistency_and_original_preservation (test_review_update.ReviewUpdateRegression.test_current_consistency_and_original_preservation) ... ok
test_historical_business_segment_cases_are_only_historical (test_review_update.ReviewUpdateRegression.test_historical_business_segment_cases_are_only_historical) ... ok
test_new_fact007_both_required_facts (test_review_update.ReviewUpdateRegression.test_new_fact007_both_required_facts) ... ok
test_new_source_verification_not_inherited_and_citation_limit_explicit (test_review_update.ReviewUpdateRegression.test_new_source_verification_not_inherited_and_citation_limit_explicit) ... ok
test_old_answers_no_longer_approved (test_review_update.ReviewUpdateRegression.test_old_answers_no_longer_approved) ... ok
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
  File "C:\pythonstudy\다트비_2026_2_학술제\DArt-B_Finance_Team\eval\test_fact_006_010_rules.py", line 127, in test_other_rules_and_protected_data_preserved
    self.assertEqual(h.hexdigest(), protected['sha256'])
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: 'db6056fe56ff30298986c28502e1b6b546fb388221b8c760a88097198994e027' != '14787f00e4251811e47d776ec397b38d1efc8b4ada052163f38f24cddb559015'
- db6056fe56ff30298986c28502e1b6b546fb388221b8c760a88097198994e027
+ 14787f00e4251811e47d776ec397b38d1efc8b4ada052163f38f24cddb559015


======================================================================
FAIL: test_original_data_hashes_preserved (test_scoring.ScoringRegression.test_original_data_hashes_preserved) (path='공시피처20개/README.txt')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "C:\pythonstudy\다트비_2026_2_학술제\DArt-B_Finance_Team\eval\test_scoring.py", line 226, in test_original_data_hashes_preserved
    self.assertEqual(hashlib.sha256(resolve_recorded_path(HERE.parent, name).read_bytes()).hexdigest(),expected)
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: '85e79850485df2a7d2401c43e2013bc8611ceba643a668971b34964e28849389' != '5b7ae86892340faf7ecd7e1047bf08cd0b232964476b9d1e0830edd2096bf6d1'
- 85e79850485df2a7d2401c43e2013bc8611ceba643a668971b34964e28849389
+ 5b7ae86892340faf7ecd7e1047bf08cd0b232964476b9d1e0830edd2096bf6d1


----------------------------------------------------------------------
Ran 58 tests in 5.573s

FAILED (failures=2)

```

`eval/validate_golden.py --file eval/golden_set.jsonl --min-verified 33` 종료코드 0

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

기존 README.txt 줄바꿈 해시 실패 및 팀원 코드 통합 보존 해시 실패는 아래 실제 unittest 출력으로 구분한다. 기대 해시나 기존 테스트는 수정하지 않았다.

## 전체 작업트리 상태 (이전 미커밋 포함)

```text
 eval/complete_general_golden.py |  10 +-
 eval/golden_set.jsonl           |   2 +-
 eval/golden_set_report.md       |   2 +
 eval/score.py                   |  12 +-
 eval/scoring_rules.json         | 619 ++++++++++++++++++++++++++++++++++++----
 eval/test_fact_006_010_rules.py |  27 +-
 eval/test_fact_rules.py         |  15 +-
 eval/test_scoring.py            |  11 +-
 8 files changed, 632 insertions(+), 66 deletions(-)
 M eval/complete_general_golden.py
 M eval/golden_set.jsonl
 M eval/golden_set_report.md
 M eval/score.py
 M eval/scoring_rules.json
 M eval/test_fact_006_010_rules.py
 M eval/test_fact_rules.py
 M eval/test_scoring.py
?? eval/append_market_review_008_010.py
?? eval/apply_review_update.py
?? eval/num_001_005_validation_20261112.json
?? eval/num_001_005_validation_20261112.md
?? eval/num_003_010_validation_20261112.json
?? eval/num_003_010_validation_20261112.md
?? eval/num_011_013_validation_20261112.json
?? eval/num_011_013_validation_20261112.md
?? eval/record_market_review_008_010.py
?? eval/record_review_update_validation.py
?? eval/review_revision.py
?? eval/revise_num_001_005_rules.py
?? eval/revise_num_003_010_rules.py
?? eval/revise_num_011_013_rules.py
?? eval/revisions/20261112_num_001_005_rules/
?? eval/revisions/20261112_num_003_010_rules/
?? eval/revisions/20261112_num_011_013_rules/
?? eval/revisions/20261112_review_update/
?? eval/test_event_market_review.py
?? eval/test_market_review_008_010.py
?? eval/test_num_003_010_rules.py
?? eval/test_num_011_013_rules.py
?? eval/test_num_rules.py
?? eval/test_review_update.py
?? eval/validate_market_review_008_010.py
?? eval/validate_num_003_010_rules.py
?? eval/validate_num_011_013_rules.py
?? eval/validate_review_update.py
?? research/disclosure_features/event_market_review/
```
