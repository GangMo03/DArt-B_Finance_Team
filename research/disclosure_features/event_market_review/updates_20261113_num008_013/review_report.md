# 18~23번 공시 검수 누적 및 문항 교체 (2026-11-13)

현재 조회본은 이 폴더이며 상위 current_review.json에 연결했다. 이전17건의 사건·공개이력·관측·증빙 행은 그대로 보존했다. 기존17건 중요성 승인 YES, 이번6건은 모두 PENDING이다. 원문검증과 중요성 승인을 구분한다.

|문항|사건|처리|원문 검증|
|---|---|---|
|num-008|EV16 삼성E&A|질문·정답·규칙 그대로|저장DART본문 재열람: 본사2,486,579,757,834원·27.54%,법인포함약4.7조.09-09체결/09-11공개 분리,본사금액은전체포함|
|num-009|EV20 대한항공|질문·정답·규칙 그대로|공식KIND새로확보:777-9 20+787-10 20확정/787-10옵션10;29,785,272,479,000원은Boeing2024년List가격 환산.실지급액아님|
|num-010|EV23 KB금융|독립사건 신규등록·질문교체|10-24공식KIND와당일IR설명 재대조.연말13%초과자본→다음해배당·상반기매입/소각,하반기13.5%초과자본→추가매입/소각|
|num-011|EV24 POSCO홀딩스|독립사건 신규등록·질문교체|07-12 DART기보유소각1,691,425주와KIND신규매입후소각255,428주 모두확보.예정·집행완료구별|
|num-012|EV25 셀트리온|독립사건 신규등록·질문교체|09-23회사공식발표:미국법인인수,약4600억은초기운영비등총7000억에포함.별도추가증설최소7000억은초기총액과별개|
|num-013|EV13 HMM|기존사건 유지·질문확장|07-08기사 원문전재확보.발레·25년협상·8척·성사시4조추정.07-09지면해명→09-08확정은동일기사제목·관련공시연결 확인.확정본문에8척/선박별25년미기재이므로전체정답미검증|

골든셋50문항 유지. 검증완료는33→32: 새HMM질문은추가조건전체를입증하지못해 verified=false. KB·POSCO·셀트리온은새공식근거로전체정답을재검증하여 verified=true이며이전상태를승계한것이아니다. 사용자 최종중요성승인은6건모두 PENDING이다.

활성사건21→24: 신규EV23/24/25추가. 기존HD현대중공업·LS ELECTRIC·삼성SDI·한화오션은삭제하지않았다. EV14체코비활성/EV21요금정책활성,EV22하이닉스도유지했다. 원본CSV7개는변경하지않고확장등록부에새event/information을기록했다. 새문항 sample_ids는빈목록이며기존샘플ID를가상으로재사용하지않았다.

## 변경된 질문·정답과 채점

### num-010

KB금융이 2024년 10월 24일 발표한 기업가치 제고 계획에서 연말 CET1 비율과 하반기 추가 주주환원에 적용하는 기준은 각각 무엇인가?

연말 CET1 비율 13%를 초과하는 자본을 다음 연도 주주환원 재원으로 활용한다. 하반기 추가 주주환원은 13.5% 기준을 적용한다.

verified=True; 사람 중요성 승인=PENDING. 완전문장 승인/제한된 전체문장 문법과 manual_review 유지. 이전답변은더이상자동정답아님.

### num-011

POSCO홀딩스가 2024년 7월 12일 결정한 기존 보유 자기주식 소각과 신규 자기주식 취득 후 소각 계획은 각각 몇 주이며, 두 방식의 차이는 무엇인가?

기존 보유 자기주식 1,691,425주를 소각하고, 신규로 255,428주를 취득해 소각할 계획이다. 기존 보유분 소각과 신규 매입 후 소각은 현금 지출 여부가 다르며, 신규 취득 예정분을 이미 취득한 주식으로 취급해서는 안 된다.

verified=True; 사람 중요성 승인=PENDING. 완전문장 승인/제한된 전체문장 문법과 manual_review 유지. 이전답변은더이상자동정답아님.

### num-012

셀트리온이 2025년 9월 발표한 미국 생산공장 인수에서 공장 인수가액과 초기 총투입 계획액은 각각 얼마이며, 두 금액을 합산하면 안 되는 이유는 무엇인가?

공장 인수가액은 약 4,600억 원이며, 인수가액과 초기 비용 등을 포함한 총투입 계획액은 약 7,000억 원이다. 7,000억 원에 인수가액이 포함되므로 두 금액을 더하면 중복 계산이다.

verified=True; 사람 중요성 승인=PENDING. 완전문장 승인/제한된 전체문장 문법과 manual_review 유지. 이전답변은더이상자동정답아님.

### num-013

2026년 7월 HMM의 Vale 장기운송계약 관련 보도에서 예상된 계약규모와 9월 8일 확정 공시금액은 각각 얼마인가? 또한 확정 공시에서 새롭게 확인된 계약 조건과 수익 발생 시점을 설명하시오.

7월 8일 보도상 약 4조원은 미확정 추정치이며, 9월 8일 확정 공시금액은 4,697,159,508,000원이다. 신규 벌크선 8척을 투입하고 선박별 운송계약기간은 25년이며, 2030년부터 선박별로 순차적인 운송 수행과 수익 발생이 예정되어 있다. 전체 계약금액은 장기 운송수익 총액이며 당해연도 매출이나 이익이 아니다.

verified=False; 사람 중요성 승인=PENDING. 완전문장 승인/제한된 전체문장 문법과 manual_review 유지. 이전답변은더이상자동정답아님.

KB는숫자13/13.5만나열하면보류. 연말/다음연도/하반기와초과자본조건을요구한다. CET1수치의구조화단위는정확기준임을명시하여기존%반올림오차를허용하지않는다. POSCO는주체별수량및신규현금매입계획·미완료상태를요구한다. 셀트리온은0.46조/0.7조정확환산을승인하되포함관계·중복합산금지가필수다. HMM은후보정답이있어도 verified=false가우선하여자동정답처리하지않는다. score.py는변경하지않았다.

현행인용기는DART/KIND만지원한다. 셀트리온공식발표URL을예측citations에넣으면오답이되는기존한계가있다. 셀트리온은허위접수번호없이must_cite빈목록과회사증빙을보관했다. KB보조IR·HMM언론URL도인용기미지원. KB금융추가와기존금융업수집제외거절정책의범위정합성은별도사람검토가필요하며이번에정책을임의변경하지않았다.

## 시장 관측·미해결

가격은기존로컬주가/코스피CSV만재계산했다. 공식거래소시세를새로확인한것이아니므로공식검증완료로표시하지않았다. 원자료에KB금융시계열이없어10-25조사값은미검증이다. 거래량을생성하지않았고대한항공시장관측·삼성E&A09-14는만들지않았다. 모든시장조정은단순종가수익률차이며CAR/독립인과효과가아니다.

|사건|날짜|로컬주가%|코스피%|시장조정%p|사용자주가%|사용자시장조정%p|검증상태|
|---|---|---:|---:|---:|---:|---:|---|
|EV16|2026-09-11|1.19|-1.76|2.95|1.19|2.95|LOCAL_DISPLAY_MATCH_OFFICIAL_SOURCE_PENDING|
|EV23|2024-10-25||||8.37|8.28|NO_LOCAL_SERIES_PENDING|
|EV24|2024-07-12|0.13|-1.19|1.32|.13|1.32|LOCAL_DISPLAY_MATCH_OFFICIAL_SOURCE_PENDING|
|EV25|2025-09-23|8.93|0.51|8.42|8.93|8.42|LOCAL_DISPLAY_MATCH_OFFICIAL_SOURCE_PENDING|
|EV13|2026-06-29|4.97|-0.20|5.17|4.97|5.17|LOCAL_DISPLAY_MATCH_OFFICIAL_SOURCE_PENDING|
|EV13|2026-06-30|-3.17|0.97|-4.15|-3.17|-4.14|USER_LOCAL_DISAGREEMENT_PENDING|
|EV13|2026-07-09|-3.64|0.62|-4.26|-3.64|-4.26|LOCAL_DISPLAY_MATCH_OFFICIAL_SOURCE_PENDING|
|EV13|2026-09-08|-1.40|-0.58|-0.81|-1.40|-.82|USER_LOCAL_DISAGREEMENT_PENDING|
|EV13|2026-09-09|-1.42|1.40|-2.81|-1.42|-2.82|USER_LOCAL_DISAGREEMENT_PENDING|

삼성E&A9月11日장전정확시각/최초보도선후는미확인.대한항공MOU와03-21~24선행발표본문은일부미확인. KB실적·POSCO경영전략·셀트리온CMO동시발표를별도기록. HMM6월선박투자와협상단계는후속본문참조/사용자기록으로구분하고,25년/척·8척·순차운송의공식추가근거확보전확정하지않았다.7월8일온라인과7월9일지면발생일도구분했다.

## 검증·원본 보존

기존1~17번과다른46문항·46규칙,원본CSV7개·score.py·src및기존검수CSV의시작해시를검사했다. 교체전4문항/규칙은revision에보존. 과거테스트는그질문의과거fixture로재생하고현재질문은신규회귀로검증한다. 이전기대해시는수정하지않는다.

`eval/validate_review_1823.py` 종료코드 0

```text
{
  "status": "PASS",
  "golden_count": 50,
  "verified_count": 32,
  "changed_questions": [
    "num-010",
    "num-011",
    "num-012",
    "num-013"
  ],
  "unchanged_question_and_rule_count": 46,
  "review_records": 23,
  "approved_materiality_events": 17,
  "pending_materiality_events": 6,
  "active_events": 24,
  "new_events": [
    "EV23",
    "EV24",
    "EV25"
  ],
  "prior_17_records_preserved": true,
  "scorer_original_csvs_and_team_code_preserved": true,
  "hmm_complete_answer_verified": false
}

```

`eval/validate_review_1117.py` 종료코드 0

```text
{
  "status": "PASS",
  "golden_count": 50,
  "verified_count": 33,
  "reviewed_events": 17,
  "active_events": 21,
  "prior_10_preserved": true,
  "zinc_independent_events": 1,
  "new_event": "EV22",
  "scorer_and_original_csvs_preserved": true,
  "stages": 54,
  "observations": 31,
  "official_market_reverification": false
}

```

`eval/validate_review_update.py` 종료코드 0

```text
{
  "status": "PASS",
  "golden_count": 50,
  "verified_count": 32,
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
test_new_approved_answers_and_conversion (test_review_1117.Review1117.test_new_approved_answers_and_conversion) ... ok
test_preservation_linkage_and_counts (test_review_1117.Review1117.test_preservation_linkage_and_counts) ... ok
test_retired_zinc_answers_are_not_current_answers (test_review_1117.Review1117.test_retired_zinc_answers_are_not_current_answers) ... ok
test_unknown_missing_and_contradictory_claims_not_approved (test_review_1117.Review1117.test_unknown_missing_and_contradictory_claims_not_approved) ... ok
test_verification_not_inherited_and_citation_limitation (test_review_1117.Review1117.test_verification_not_inherited_and_citation_limitation) ... ok
test_wrong_amount_direction_bound_sum_and_units (test_review_1117.Review1117.test_wrong_amount_direction_bound_sum_and_units) ... ok
test_zinc_counts_one_event_two_result_scopes (test_review_1117.Review1117.test_zinc_counts_one_event_two_result_scopes) ... ok
test_cash_state_inclusion_and_structured_units (test_review_1823.Review1823.test_cash_state_inclusion_and_structured_units) ... ok
test_cet1_binding_thresholds_and_extra_claims (test_review_1823.Review1823.test_cet1_binding_thresholds_and_extra_claims) ... ok
test_company_source_citation_limitation_not_faked (test_review_1823.Review1823.test_company_source_citation_limitation_not_faked) ... ok
test_integrity_46_questions_and_prior17_preserved (test_review_1823.Review1823.test_integrity_46_questions_and_prior17_preserved) ... ok
test_old_answers_not_reused (test_review_1823.Review1823.test_old_answers_not_reused) ... ok
test_prior_events_retained_and_cash_not_annual_revenue (test_review_1823.Review1823.test_prior_events_retained_and_cash_not_annual_revenue) ... ok
test_source_checked_answers_and_exact_conversion (test_review_1823.Review1823.test_source_checked_answers_and_exact_conversion) ... ok
test_unverified_hmm_and_materiality_never_promoted (test_review_1823.Review1823.test_unverified_hmm_and_materiality_never_promoted) ... ok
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
  File "C:\pythonstudy\다트비_2026_2_학술제\DArt-B_Finance_Team\eval\test_fact_006_010_rules.py", line 128, in test_other_rules_and_protected_data_preserved
    self.assertEqual(h.hexdigest(), protected['sha256'])
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: 'db6056fe56ff30298986c28502e1b6b546fb388221b8c760a88097198994e027' != '14787f00e4251811e47d776ec397b38d1efc8b4ada052163f38f24cddb559015'
- db6056fe56ff30298986c28502e1b6b546fb388221b8c760a88097198994e027
+ 14787f00e4251811e47d776ec397b38d1efc8b4ada052163f38f24cddb559015


======================================================================
FAIL: test_original_data_hashes_preserved (test_scoring.ScoringRegression.test_original_data_hashes_preserved) (path='공시피처20개/README.txt')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "C:\pythonstudy\다트비_2026_2_학술제\DArt-B_Finance_Team\eval\test_scoring.py", line 231, in test_original_data_hashes_preserved
    self.assertEqual(hashlib.sha256(resolve_recorded_path(HERE.parent, name).read_bytes()).hexdigest(),expected)
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: '85e79850485df2a7d2401c43e2013bc8611ceba643a668971b34964e28849389' != '5b7ae86892340faf7ecd7e1047bf08cd0b232964476b9d1e0830edd2096bf6d1'
- 85e79850485df2a7d2401c43e2013bc8611ceba643a668971b34964e28849389
+ 5b7ae86892340faf7ecd7e1047bf08cd0b232964476b9d1e0830edd2096bf6d1


----------------------------------------------------------------------
Ran 73 tests in 8.888s

FAILED (failures=2)

```

`eval/validate_golden.py --file eval/golden_set.jsonl --min-verified 32` 종료코드 0

```text
[골든셋] eval\golden_set.jsonl — 전체 50문항 / 검증됨 32문항

유형 배분 (검증된 문항 기준, 목표 대비)
  사실조회       10문항  31.2%  (목표 20%) 조정 필요
  수치비교       12문항  37.5%  (목표 25%) 조정 필요
  이벤트목록       5문항  15.6%  (목표 10%) ✔
  변경이력        5문항  15.6%  (목표 10%) ✔
  이벤트반응       0문항   0.0%  (목표 15%) 조정 필요
  거절          0문항   0.0%  (목표 20%) 조정 필요

⚠ 미검증 18문항은 집계에서 빠집니다 — 담당자가 원문 확인 후 verified=true로 바꾸세요

✅ 스키마 통과

```

## 변경한 기존 파일

- `eval/complete_general_golden.py`
- `eval/golden_set.jsonl`
- `eval/review_1823.py`
- `eval/review_revision.py`
- `eval/scoring_rules.json`
- `eval/test_num_003_010_rules.py`
- `eval/test_num_011_013_rules.py`
- `eval/test_num_rules.py`
- `eval/test_scoring.py`
- `eval/validate_market_review_008_010.py`
- `eval/validate_review_1117.py`
- `eval/validate_review_update.py`
- `research/disclosure_features/event_market_review/current_review.json`

신규: eval/review_1823.py,eval/validate_review_1823.py,eval/test_review_1823.py; 이조회본폴더와최소revision기록.

## 최종 Git 상태 (기존 미커밋 포함)

```text
 eval/complete_general_golden.py |  12 +-
 eval/golden_set.jsonl           |  12 +-
 eval/golden_set_report.md       |   2 +
 eval/score.py                   |  12 +-
 eval/scoring_rules.json         | 586 +++++++++++++++++++++++++++++++++++-----
 eval/test_fact_006_010_rules.py |  28 +-
 eval/test_fact_rules.py         |  16 +-
 eval/test_scoring.py            |  42 ++-
 8 files changed, 621 insertions(+), 89 deletions(-)

 M eval/complete_general_golden.py
 M eval/golden_set.jsonl
 M eval/golden_set_report.md
 M eval/score.py
 M eval/scoring_rules.json
 M eval/test_fact_006_010_rules.py
 M eval/test_fact_rules.py
 M eval/test_scoring.py
?? eval/append_market_review_008_010.py
?? eval/apply_review_1117.py
?? eval/apply_review_update.py
?? eval/num_001_005_validation_20261112.json
?? eval/num_001_005_validation_20261112.md
?? eval/num_003_010_validation_20261112.json
?? eval/num_003_010_validation_20261112.md
?? eval/num_011_013_validation_20261112.json
?? eval/num_011_013_validation_20261112.md
?? eval/record_market_review_008_010.py
?? eval/record_review_1117.py
?? eval/record_review_update_validation.py
?? eval/review_1823.py
?? eval/review_revision.py
?? eval/revise_num_001_005_rules.py
?? eval/revise_num_003_010_rules.py
?? eval/revise_num_011_013_rules.py
?? eval/revisions/20261112_num_001_005_rules/
?? eval/revisions/20261112_num_003_010_rules/
?? eval/revisions/20261112_num_011_013_rules/
?? eval/revisions/20261112_review_1117/
?? eval/revisions/20261112_review_update/
?? eval/revisions/20261113_review_1823/
?? eval/test_event_market_review.py
?? eval/test_market_review_008_010.py
?? eval/test_num_003_010_rules.py
?? eval/test_num_011_013_rules.py
?? eval/test_num_rules.py
?? eval/test_review_1117.py
?? eval/test_review_1823.py
?? eval/test_review_update.py
?? eval/validate_market_review_008_010.py
?? eval/validate_num_003_010_rules.py
?? eval/validate_num_011_013_rules.py
?? eval/validate_review_1117.py
?? eval/validate_review_1823.py
?? eval/validate_review_update.py
?? research/disclosure_features/event_market_review/

```

## ?? ?? ??

- ?? unittest: **73? ? 71? ??**. ?? 8? ??? ?? ??. ?? 2?? ?? README.txt ??? ?? ? ?? ?? ?? ?? ?? ????, ?? ??? ???? ???.
- ??? ???? ?? 3??7??10??17? ? ?? 23?? ??/?? ?? ?? ????. ??? 125? ?? ??? ?? ??? ??? ???? ??? ????.
- ???? 50???? ?? ??? 32??. ?? 46???46??, ?? 17? ?? ??, ?? CSV 7?? score.py ? ?? ??? ?? ?? ??? ????.
- ?? score.py CLI?? ?? ?? ?? 32?? ?? ?? ?????. ?? ??/?? ??? ???? ?? ???? ??? ???. HMM ?? ??? ?? ??? ???? ???.
- ? ?? ????? ????? ??? ?? ??? before_after_cases.json? ????. KB?POSCO?????? ?? ??? ??, ?? ?? ??? ??, ?? ?? ??? ?????. HMM? ?? ?? ?? ??? ?? ?? ??? ????.

??? ??: HMM? ??? 25??8? ??? ???? ?? ?? ??, KB??? ?? ??, ??? ?? ?? ??, ?? ?? ??? ???? ?? ??. HMM? ?? ???? ???? 6? 30? -4.15%p(?? -4.14), 9? 8? -0.81%p(?? -0.82), 9? 9? -2.81%p(?? -2.82)?. ???? ???? ????? ??? ??? ????? ???.

????? ?? ?? URL ??? ?? ???? ???? ???? ??, KB?? ?? ??? ?? ??? ?? ??? ?? ??? ?? ?? ????. ???? score.py? ?? ??? ??? ???. commit/push? ?? ???.
