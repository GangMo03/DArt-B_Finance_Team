# 11~17번 사용자 승인 검수 반영 (2026-11-12)

현재 누적 조회본은 `current_review.json`이 가리키는 이 폴더다. 과거 3건·7건·10건 데이터 및 기록은 보존했다. 이번 누적 검수는 경제적 중요성 사용자 승인17사건이며 골든셋50문항 전체 사람 최종 검수완료를 뜻하지 않는다.

## 사건 및 문항 처리

|번호/문항|사건|반영 결과와 출처 검증 수준|
|---|---|---|
|11 num-001|EV03 삼성전자|총10조 계획·우선3조 계획 및11-18 첫 정규장 반응. 2025-03사업보고서 사본을 재열람한 회고 근거이며11-15당시3조 전체 원문·장후시각 신규검증 아님. 골든셋 질문은2025-03 회고 기준 그대로 유지|
|12 num-002|EV04 삼성SDI|최초증자/1차146,200원/05-16선행보도/05-19최종140,000원 별도 단계. 정정본문은 기존 검증기록만 확인; 선행보도·주가반응 미검증. 발행가 산식 결과와 주가 인과 구별|
|13 num-003|EV06 현대차|08월정책과11-27구체취득결정 구분,7000억/3000억 계획. 기존 정답 검증기록 확인이며 이번 직접원문 재확보 아님.11-28종가·거래량 검증 대기|
|14 num-004|EV07 한화에어로스페이스|주주배정3.6조→2.3조, 별도제3자약1.3조 추진 구분. 원문은 기존 검증기록만 확인.04-08로컬수익률은 조사값과 반올림일치하나 주식분할·가격조정 기준은 미해결|
|15 num-005|EV08 LS ELECTRIC|동일 상대방이나 데이터센터2차와 신재생은 별개 `contract_reference`. 기존 검증기록만 확인.12-01정정은 데이터센터만 연결. 합산하거나 연결매출증가액으로 단정하지 않음|
|16 num-006|EV12 고려아연|가격조건과10-28회사/공동 예정·실제수량을 한 사건의 단계로 보존. 최초·정정·결과보고서 저장사본4개 직접 재열람, 결과수량 문자열 대조|
|17 num-007|EV22 SK하이닉스|원본4표에 없고 EV21까지 사용 중인 것을 확인하여 EV22 등록. KIND 신공시와 회사 공식 영어 발표를 신규 확보·해시 보관.49문항·49규칙 보존,새문항 원문검증은 새로 수행했고 사람 중요성승인만YES,사람 최종정답검수PENDING|

고려아연 수량 비교의 이전 질문·정답·규칙·근거는 `retired_num007_zinc_history.json` 및 revision의 원래50행 파일에 보존했다. 기존 num-006은 변경하지 않았다. EV12는 삭제/비활성화하지 않았으며 독립 사건은1개다. SK하이닉스 추가로 활성사건20→21,누적중요성승인10→17이다. EV14체코 비활성/EV21요금정책 활성 상태를 유지한다. 20건을 맞추려 다른 사건을 삭제하지 않았다.

## SK하이닉스 새 질문과 정답

질문: 2024년 4월 24일 SK하이닉스의 청주 M15X 투자 계획에서 확정된 팹 건설 투자액과 장기 총투자 계획액 중 어느 쪽이 더 큰가?

정답: 장기 총투자 계획액인 20조 원 이상이 확정된 팹 건설 투자액 5조 2,962억 원보다 크다. 장기 총투자액에는 건설비와 향후 장비투자가 포함되므로 두 금액을 합산해서는 안 된다.

- [KIND 건설 투자 결정](https://kind.krx.co.kr/external/2024/04/24/000613/20240424001620/61361.htm): 5,296,200,000,000원. SK스퀘어의 자회사 SK하이닉스 주요경영사항 신고이며 SK스퀘어 직접 투자로 기록하지 않음. 결정금액은 집행완료·불변금액을 뜻하지 않음.
- [SK하이닉스 공식 발표](https://news.skhynix.com/en/sk-hynix-to-produce-dram-from-m15x-in-cheongju/): 건설약5.3조와 순차장비투자 포함 장기20조원 초과 계획. 2022선행계획은 KIND의 관련공시 참조로만 확인; 당시본문 미재열람. 정확 최초시각·두 공식출처 선후는 미확정.
- event/group=`EV22`,information=`EV22-I01`(KIND)/`EV22-I02`(회사발표),종목=`000660`. sample_id는 원본샘플을 임의생성하지 않고 빈 목록. 원본 연구CSV 대신 확장 등록부에 정보ID와 출처를 등록.
- 완전진술 허용목록·제한된 전체문장 문법으로 수치·단위·하한·방향·합산금지를 검사. 정확5.2962조 환산 허용. 다른 추가문장은manual_review. 기존 고려아연 답변은 명시적 오답. score.py는 변경하지 않음.
- 인용기 제한: 회사 보도자료는 원문증빙에 저장하지만 현행 scorer는 KIND/DART만 지원한다. 필수인용은 확인한 KIND번호이며 회사발표 URL을 예측citations에 넣으면 오답 처리된다. 이 한계는 이번 범위에서 수정하지 않았다. KIND와 DART 대응번호를 생성하지 않음.

## 시장 관측과 미해결

로컬 주가·코스피 CSV를 전거래일 종가대비 재계산했다. 공식 거래소 원천을 새로 열람한 것은 아니며 조정가격 기준·거래량은 미검증이다. 사용자 수치와 재계산 수치를 별도 보존하고, 단순수익률 차이를 CAR나 인과효과로 부르지 않았다. 삼성전자11-15 장중을 사후반응으로 사용하지 않았다. SK하이닉스04-25실적과 미국반도체주 약세를 동시영향으로 기록했다.

|사건|날짜|로컬 종가|주가%|코스피%|단순 시장조정%p|조사값 일치|
|---|---|---:|---:|---:|---:|---|
|EV03|2024-11-18|56700|5.98|2.16|3.82|True|
|EV06|2024-11-27|221000|-1.12|-0.69|-0.43|True|
|EV07|2025-03-21|618395|-13.02|0.23|-13.25|True|
|EV07|2025-04-08|687324|8.72|0.26|8.46|True|
|EV08|2025-11-11|98300|2.82|0.81|2.01|True|
|EV08|2025-11-27|93400|4.12|0.66|3.47|False|
|EV12|2024-10-02|713000|3.63|-1.22|4.85|True|
|EV12|2024-10-11|794000|0.63|-0.09|0.72|True|
|EV22|2024-04-25|170600|-5.12|-1.76|-3.36|True|
|EV22|2024-04-26|177800|4.22|1.05|3.17|True|

LS ELECTRIC11-27은 반올림 전 수익률 차감시+3.47%p,조사값+3.46%p라 확정하지 않았다. 한화에어로스페이스04-08은 로컬표시값+8.72%/+8.46%p가 일치하지만 기사별차이와 조정기준은 미해결로 유지한다. 삼성SDI최종가 시장반응은 관측행을 만들지 않았다. 거래량은 생성하지 않았다.

## 보존과 재현

원본CSV7·score.py·src·기존10건CSV는 시작해시 그대로 검사한다. `eval/revisions/20261112_review_1117/before/`에는 변경한 기존파일만1회 백업하고, `before_hashes.json`/`authorized_changes.json`에 실제 전후 해시를 기록했다. 이전 기대해시·이전 revision파일은 수정하지 않았다. 역사회귀는 이전 고려아연 질문으로 재생하고 새SK하이닉스는 별도 회귀로 검사한다. 검증코드의 보존검사는 승인된 전후변경만 인식하도록 확장했으며 팀원코드 해시실패를 면제하지 않았다.

주요 파일: `event_market_review.csv`, `publication_timeline.csv`, `market_observations.csv`, `evidence_registry.csv`, `active_events.csv`, `active_event_mapping.csv`, `event_registry_additions.csv`, `information_registry_additions.csv`, `source_checks.json`, `source_assertions.json`, `user_review_claims.json`, `retired_num007_zinc_history.json`, `sources/`, `validation_results.json`.

읽기 전용 재검증: `python -B eval/validate_review_1117.py`. 생성 스크립트는 일회성이며 기존 결과를 덮어쓰지 않는다.

## 실제 실행 결과

`eval/validate_review_1117.py` 종료코드0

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

`eval/validate_review_update.py` 종료코드0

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

`eval/validate_market_review_008_010.py` 종료코드0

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

`-c import sys,json;sys.path.insert(0,'research/disclosure_features/event_market_review');import validate_review;print(json.dumps(validate_review.check(),ensure_ascii=False))` 종료코드0

```text
{"status": "PASS", "events": 3, "stages": 13, "observations": 5, "evidence_rows": 8, "keys_unique": true, "foreign_keys_valid": true, "original_inputs_unchanged": true, "car_calculated": false, "review_complete_claim": false, "calculations": [{"observation_id": "EV01-MR-20261112-O1", "stock_return": "-0.9548611111111111111111111100", "market_return": "-0.0688327643958524257546592200", "market_adjusted_return_pp": "-0.8860283467152586853564518900"}, {"observation_id": "EV01-MR-20261112-O2", "stock_return": "-1.139351446099912357581069240", "market_return": "1.816914888930715352670508500", "market_adjusted_return_pp": "-2.956266335030627710251577740"}, {"observation_id": "EV01-MR-20261112-O3", "stock_return": "-2.083333333333333333333333330", "market_return": "1.746831491790092083831904000", "market_adjusted_return_pp": "-3.830164825123425417165237330"}, {"observation_id": "EV02-MR-20261112-O1", "stock_return": "-5.033246861675164743417717740", "market_return": "0.276626275510204081632653100", "market_adjusted_return_pp": "-5.309873137185368825050370840"}, {"observation_id": "EV05-MR-20261112-O1", "stock_return": "-0.5622338082470401105912980200", "market_return": "-1.763028297165734043037168460", "market_adjusted_return_pp": "1.200794488918693932445870440"}], "unresolved": ["EV01 earliest-publication scope and earlier reports", "EV05 different-contract mapping and timestamp", "EV05 differing price values/basis", "EV02 volume and clarification original", "news bodies and exact publication times"]}

```

`-m unittest discover -s eval -p test*.py -v` 종료코드1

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
  File "C:\pythonstudy\다트비_2026_2_학술제\DArt-B_Finance_Team\eval\test_scoring.py", line 226, in test_original_data_hashes_preserved
    self.assertEqual(hashlib.sha256(resolve_recorded_path(HERE.parent, name).read_bytes()).hexdigest(),expected)
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: '85e79850485df2a7d2401c43e2013bc8611ceba643a668971b34964e28849389' != '5b7ae86892340faf7ecd7e1047bf08cd0b232964476b9d1e0830edd2096bf6d1'
- 85e79850485df2a7d2401c43e2013bc8611ceba643a668971b34964e28849389
+ 5b7ae86892340faf7ecd7e1047bf08cd0b232964476b9d1e0830edd2096bf6d1


----------------------------------------------------------------------
Ran 65 tests in 7.320s

FAILED (failures=2)

```

`eval/validate_golden.py --file eval/golden_set.jsonl --min-verified 33` 종료코드0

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

## 이번 변경 파일

- `eval/complete_general_golden.py`
- `eval/golden_set.jsonl`
- `eval/review_revision.py`
- `eval/scoring_rules.json`
- `eval/test_fact_006_010_rules.py`
- `eval/test_fact_rules.py`
- `eval/test_num_003_010_rules.py`
- `eval/test_num_011_013_rules.py`
- `eval/test_num_rules.py`
- `eval/test_scoring.py`
- `eval/validate_market_review_008_010.py`
- `eval/validate_review_update.py`
- `research/disclosure_features/event_market_review/current_review.json`

신규 스크립트: apply_review_1117.py,record_review_1117.py,validate_review_1117.py,test_review_1117.py. 새누적폴더 및 최소revision기록 추가.

## Git 상태 (기존 미커밋 포함)

```text
 eval/complete_general_golden.py |  10 +-
 eval/golden_set.jsonl           |   4 +-
 eval/golden_set_report.md       |   2 +
 eval/score.py                   |  12 +-
 eval/scoring_rules.json         | 631 ++++++++++++++++++++++++++++++++++++----
 eval/test_fact_006_010_rules.py |  28 +-
 eval/test_fact_rules.py         |  16 +-
 eval/test_scoring.py            |  12 +-
 8 files changed, 647 insertions(+), 68 deletions(-)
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
?? eval/review_revision.py
?? eval/revise_num_001_005_rules.py
?? eval/revise_num_003_010_rules.py
?? eval/revise_num_011_013_rules.py
?? eval/revisions/20261112_num_001_005_rules/
?? eval/revisions/20261112_num_003_010_rules/
?? eval/revisions/20261112_num_011_013_rules/
?? eval/revisions/20261112_review_1117/
?? eval/revisions/20261112_review_update/
?? eval/test_event_market_review.py
?? eval/test_market_review_008_010.py
?? eval/test_num_003_010_rules.py
?? eval/test_num_011_013_rules.py
?? eval/test_num_rules.py
?? eval/test_review_1117.py
?? eval/test_review_update.py
?? eval/validate_market_review_008_010.py
?? eval/validate_num_003_010_rules.py
?? eval/validate_num_011_013_rules.py
?? eval/validate_review_1117.py
?? eval/validate_review_update.py
?? research/disclosure_features/event_market_review/
```

## ?? ??

?? unittest 65? ?63? ??. ?? README.txt????????????????2? ??? ??. ?? ?? ? ??? ??? ???????EV22??? ?? ??? ???? ?????? ????. ?? ????? ???? ???.

??? ?? ??? `num007_before_after_cases.json` ??. ? ??????? ???????, ????????????????, ?????????????????. ???????????????????????????.

?? score.py CLI ?????: verified33???/??0/??0/????0. ??????????. `verified_cli.json`? `verified_cli.md`???.
