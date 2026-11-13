# fact-001~007 검수 누적 및 한국전력 사례 교체 결과

최종 결과: 정합성 PASS, 골든셋 50문항/verified 33, 중요성 승인 7건, 활성 사건 20건/20기업. 전체 unittest 54개 중 52개 통과, 기존 해시 실패 2건만 유지됐고 신규 실패는 없다. 스키마·기존 CSV README/JOIN 검증도 통과했다.

미지원 기능은 별도 남아 있다. 새 fact-007의 정책 URL을 현 score.py의 citations에 제출하면 incorrect가 된다. 이번에는 score.py를 보존했으므로 새 문항의 의미 판정과 정부 정책 근거 인용 평가는 별도로 검토해야 한다. 이 제약을 자동 인용 검증 완료로 보고하지 않는다.

2026-11-12 (Asia/Seoul). 중요성 승인 7건을 누적 조회본에 반영했다. 원본 CSV 7개·다른 49문항·다른 42개 규칙·score.py·팀원 코드는 보존했다. 피처 표준화·EDA·군집화·CAR 계산·commit/push는 수행하지 않았다.

## 반영 상태

| 문항 | 사건 | 반영 | 원문·시장 대조 및 제한 |
|---|---|---|---|
| fact-001 | EV01 | 기존 ID·관측 재사용 | 1,533,700,000,000원·2022 연결 매출 대비 16.96%; 과거 검증 기록. 2023 보도 동일 프로젝트/계약 여부·독립 영향 미확정 |
| fact-002 | EV02 | 기존 ID·관측 재사용 | 08-21 보도와 08-23 신주·예정가, 후속 1차·최종가 분리. -5.03%/-5.31%p 로컬 반올림 일치 |
| fact-003 | EV05 | 기존 ID·가격 차이 보존 | 저장 공식 원문 350,773,297,800원·7.70%·유럽 고객 실명 비공개. 가격 기준 충돌·동시 정정 영향 미해결 |
| fact-004 | EV09 | 추가 | NAVER 저장 공정공시의 3년 매년 1% 계획 확인. +5.56%/+5.07%p 일치. 08:08 기사 접근 실패·거래량 2.26배 원자료 미확보. 실적/AI 혼재 |
| fact-005 | EV10 | 추가 | 2,500억원 기존 계획 집행 구체화. 결정 02-10/개시03-10/종료09-09 분리. +2.36%,+3.29% 일치. 2024-11 선행계획과 2025-11-11 원문 참조 연결 추가 확인 |
| fact-006 | EV11 | 추가 | 06-20 보도, 07-17 장후 결정, 07-18 정규장 반응 분리. +15.57%,+5.65%,-3.17% 일치. 07-17 상승은 확정 공시 이후 반응 아님. SK온 동시 재편 미해결 |
| fact-007 | EV21 | 문항 교체·사건 추가 | 정부·한국전력 공식 정책 원문에서 9.7%·10-24 적용을 신규 확인. +0.69%,+5.01%/+5.73%p 일치. 첫 보도 10시·연간4.7조 추정 원자료/가정은 미확정 |

## 새 fact-007

**질문**

2024년 10월 23일 한국전력이 발표한 산업용 전기요금의 평균 인상률과 시행일은?

**정답**

산업용 전기요금을 평균 9.7% 인상하며, 2024년 10월 24일부터 적용한다.

평균 인상률과 시행일 모두 필요하다. 기존 법인 구분 승인 문장은 명시적 incorrect로 바뀌었다. 수치·날짜·방향이 파싱되는 모순은 incorrect, 미지원 새 표현/필수 사실 누락/추가 모순 문장은 manual_review다.
새 verified=true는 공식 정책브리핑 원문을 이번에 대조한 결과다. 이전 질문의 verified/확인자를 승계하지 않았다. 사용자 중요성 승인 YES와 사람 최종 정답 검수 PENDING은 분리했다.
공식 출처: https://www.korea.kr/news/policyNewsView.do?newsId=148935391
정부 정책 URL은 현 score.py의 DART/KIND 인용 검사에서 지원하지 않는다. must_cite에 가짜 번호를 넣지 않았으며 답변 의미의 자동 판정과 정책 근거 인용 검토를 분리했다. **정책 URL을 predictions.citations로 제출하면 현재 incorrect가 된다.** 실제 에이전트 평가에 사용하려면 정책 인용 지원을 별도로 수정하거나 사람 검토가 필요하다. 이번에는 score.py를 변경하지 않았다.

## 사건·공개이력·승인 정합성

- 원본 EV14 체코 원전 마스터/이력/피처/기존 참조는 그대로다. 신규 EV21 및 EV21-I01 발표·EV21-I02 시행을 보조 등록부에 추가했다. sample_id는 임의 생성하지 않았다.
- 활성 사건 20개/기업20개에서만 EV14를 제외하고 EV21을 포함한다. 전체 매핑은 원본20+신규1의21행이다. active_events.csv 사용을 명시해야 하며 팀원 분석 코드에 자동 적용하지 않았다.
- 기존3건은 동일 review_id를 재사용하고 개별 필드를 보존했다. 신규4건을 더한 현재 검수본은7행이다. 이전 표와 현재 표를 합쳐 중복 집계하지 않는다.
- fact-008(LG전자 EV17), fact-009(SK EV18), fact-010(LGES EV19)은 기존 질문·정답·규칙을 보존하고 중요성 승인은 PENDING으로 유지했다.
- 최초 보도·공식 발표·계약 개시·정책 시행일은 별도 단계다. 실제 수익률은 같은 구간의 종가/코스피 비교이며 CAR 또는 인과적 효과가 아니다.
- 초기 3건 생성기와 과거 검증 로그는 그대로다. current_review.json이 새 조회본을 가리키고, 이전 해시는 바꾸지 않은 채 이번 승인된 변경의 before/after 원장만 추가했다.

## 무결성 결과

```json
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

## 실제 테스트와 스키마 실행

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
Ran 54 tests in 4.590s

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

기존 README.txt 줄바꿈 해시와 팀원 코드 통합 보존 해시의 실패 2건은 원래 기대 해시를 그대로 유지한 결과다. 이 둘을 통과시키기 위해 원본 데이터나 역사적 해시를 수정하지 않았다.

## 변경 파일

기존 파일의 승인 변경:

- `eval/complete_general_golden.py`
- `eval/golden_set.jsonl`
- `eval/golden_set_report.md`
- `eval/scoring_rules.json`
- `eval/test_fact_006_010_rules.py`
- `eval/test_fact_rules.py`
- `eval/test_num_003_010_rules.py`
- `eval/test_num_011_013_rules.py`
- `eval/test_num_rules.py`
- `eval/test_scoring.py`
- `research/disclosure_features/event_market_review/README.md`
- `research/disclosure_features/event_market_review/validate_review.py`

신규 파일(백업은 이번 교체 전 필요한 파일에 한정):

- `eval/apply_review_update.py`
- `eval/record_review_update_validation.py`
- `eval/review_revision.py`
- `eval/revisions/20261112_review_update/authorized_changes.json`
- `eval/revisions/20261112_review_update/before/eval/complete_general_golden.py`
- `eval/revisions/20261112_review_update/before/eval/golden_set.jsonl`
- `eval/revisions/20261112_review_update/before/eval/golden_set_report.md`
- `eval/revisions/20261112_review_update/before/eval/scoring_rules.json`
- `eval/revisions/20261112_review_update/before/eval/test_fact_006_010_rules.py`
- `eval/revisions/20261112_review_update/before/eval/test_fact_rules.py`
- `eval/revisions/20261112_review_update/before/eval/test_num_003_010_rules.py`
- `eval/revisions/20261112_review_update/before/eval/test_num_011_013_rules.py`
- `eval/revisions/20261112_review_update/before/eval/test_num_rules.py`
- `eval/revisions/20261112_review_update/before/eval/test_scoring.py`
- `eval/revisions/20261112_review_update/before/research/disclosure_features/event_market_review/README.md`
- `eval/revisions/20261112_review_update/before/research/disclosure_features/event_market_review/validate_review.py`
- `eval/revisions/20261112_review_update/before_hashes.json`
- `eval/revisions/20261112_review_update/fact007_replacement.json`
- `eval/revisions/20261112_review_update/git_status_before.txt`
- `eval/test_review_update.py`
- `eval/validate_review_update.py`
- `research/disclosure_features/event_market_review/current_review.json`
- `research/disclosure_features/event_market_review/updates_20261112/README.md`
- `research/disclosure_features/event_market_review/updates_20261112/active_event_mapping.csv`
- `research/disclosure_features/event_market_review/updates_20261112/active_events.csv`
- `research/disclosure_features/event_market_review/updates_20261112/event_market_review.csv`
- `research/disclosure_features/event_market_review/updates_20261112/event_registry_additions.csv`
- `research/disclosure_features/event_market_review/updates_20261112/evidence_registry.csv`
- `research/disclosure_features/event_market_review/updates_20261112/information_registry_additions.csv`
- `research/disclosure_features/event_market_review/updates_20261112/market_observations.csv`
- `research/disclosure_features/event_market_review/updates_20261112/policy_sources/kepco_148935391.html`
- `research/disclosure_features/event_market_review/updates_20261112/policy_sources/source_check.json`
- `research/disclosure_features/event_market_review/updates_20261112/publication_timeline.csv`
- `research/disclosure_features/event_market_review/updates_20261112/review_report.md`
- `research/disclosure_features/event_market_review/updates_20261112/user_review_claims.json`
- `research/disclosure_features/event_market_review/updates_20261112/validation_results.json`

## 최종 Git 상태

이전 미커밋 작업이 포함된 누적 diff이며, 이번에 다른 팀원 변경을 덮어쓰지 않았다.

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
?? eval/apply_review_update.py
?? eval/num_001_005_validation_20261112.json
?? eval/num_001_005_validation_20261112.md
?? eval/num_003_010_validation_20261112.json
?? eval/num_003_010_validation_20261112.md
?? eval/num_011_013_validation_20261112.json
?? eval/num_011_013_validation_20261112.md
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
?? eval/test_num_003_010_rules.py
?? eval/test_num_011_013_rules.py
?? eval/test_num_rules.py
?? eval/test_review_update.py
?? eval/validate_num_003_010_rules.py
?? eval/validate_num_011_013_rules.py
?? eval/validate_review_update.py
?? research/disclosure_features/event_market_review/

```


## Final recheck after description/time-provenance refinement

`-m unittest discover -s eval -p test*.py -v` exit=1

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
Ran 54 tests in 5.305s

FAILED (failures=2)

```
`eval/validate_golden.py --file eval/golden_set.jsonl --min-verified 33` exit=0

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
