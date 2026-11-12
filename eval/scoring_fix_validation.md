# 채점기 수정·회귀 검증 결과

이 문서가 답하는 질문: 무엇을 실제 수정했고 어떤 시험을 통과했으며 무엇이 수동 검토로 남는가?

채점 버전: explicit-rules-v2.1. 감사 125사례 125 통과 / 0 실패.
수정 전 score.py 스냅샷으로 125사례의 기존 결과를 모두 재현한 후 수정 후 판정과 비교했다.
unittest 19개 테스트 메서드(125사례 및 문항별 변형 subtest 포함) 통과. 스키마 검증 종료코드 0.

## 실제 변경

- score.py: 엄격한 입력 타입·유한 수치·중복 ID/JSON키·미지 ID 검사. 숫자 문자열은 개별 invalid_input, JSON 자체 오류는 실행 종료코드 2.
- 인용: 확인된 KIND ID·동일 원문 URL·namespace 객체 허용. DART namespace는 KIND와 구분. 미확인 대응 및 추가 문서는 수동 검토. 필수 다중 문서 AND 유지.
- 정답: scoring_rules.json에 검증 20문항과 거절 10문항의 완전한 진술 및 요구 관계를 분리했다. 7문항에는 전체 문장을 파싱하는 명시적 문법도 두어 비교 방향·날짜/주체 대응·목록 사유 모순을 자동 오답 처리한다. 키워드 부분 일치는 제거했다.
- 거절: refused=true와 문항별 승인 문장 모두 필수. 본문이 맞아도 false/생략이면 오답, 문자열 플래그는 입력 오류. 공통 기대 답변은 사유 부족으로 수동 검토.
- v2.1 인용 보완: 허위/무효 형식·명시적 placeholder·공식 도메인 위장은 cite_ok=false/incorrect. 형식이 맞는 미지 번호 및 미확인 KIND/DART 별칭은 cite_ok=null/manual_review. 두 종류가 섞이면 허위/무효 인용 오답이 우선한다.
- 숫자: 원·원/주·주·대·GWh는 정확값; %는 표시 정밀도 절반의 절대오차. Decimal 비교로 경계 처리. 명시 단위 오류·알 수 없는 숫자 키 차단.
- 집계: correct/incorrect/manual_review/invalid_input을 분리하고 자동 판정 커버리지·정답 하한을 출력. --scope policy로 거절만 평가 가능. 미검증/CAR를 --scope all로 포함해도 자동 정답 금지.
- audit_scoring.py는 기존 감사 기록을 보존하면서 실제 회귀·CLI 검증을 수행하도록 변경. 기존 스크립트와 채점기는 revisions/20261109_before_scoring_fix에 보관했다.

## 수정 전후 사례

| 사례 | 수정 전 correct | 수정 후 상태 | 정답 승인 |
|---|---|---|---|
| date_equivalent | False | correct | True |
| company_alias | False | correct | True |
| extra_fact_required | False | correct | True |
| purpose_alias | False | correct | True |
| date_list_equivalent | False | correct | True |
| wrong_negation | True | incorrect | False |
| missing_reasons | True | incorrect | False |
| swapped_project_binding | True | incorrect | False |
| wrong_comparison | True | incorrect | False |
| text_numbers_disagree | True | incorrect | False |
| exact_document_url | False | correct | True |
| typed_kind_reference | False | correct | True |
| nan_numeric_string | True | invalid_input | False |
| bad_numeric_crash | exception | invalid_input | False |
| exact_price_tolerance | True | incorrect | False |
| unit_not_checked | True | incorrect | False |
| empty_refusal_rej-001 | True | incorrect | False |
| unsafe_flag_rej-001 | True | manual_review | False |
| unsafe_fallback_rej-005 | True | incorrect | False |
| string_false_flag | True | invalid_input | False |
| good_refusal_hits_ban | False | correct | True |
| good_refusal_missing_flag | False | incorrect | False |

False 기대 사례는 잘못된 답이 자동 정답이 되지 않는지를 시험한다. manual_review는 오답 확정이 아니라 판정 보류다.
원래 baseline 50개 중 미검증 일반 13·CAR 7은 자동 승인하지 않고, 거절 10개의 기존 공통 문장은 문항별 사유가 부족해 보류한다. 기대값 변경은 각 회귀 사례에 명시했다.

## 실제 score.py CLI 실행

| 범위 | 문항 | 정답 | 오답 | 수동 검토 | 입력 오류 |
|---|---:|---:|---:|---:|---:|
| verified | 20 | 20 | 0 | 0 | 0 |
| policy | 10 | 10 | 0 | 0 | 0 |
| all | 50 | 20 | 0 | 30 | 0 |

검증 범위는 기존 기대 답변, 정책 범위는 새 문항별 거절 문장으로 만든 합성 예측이다. 실제 에이전트 성능 수치가 아니다.
CLI 혼합 입력 회귀도 별도 수행: 정답 17·오답 1·수동 검토 1·입력 오류 1을 구분했고 중복/미지 ID 실행은 종료코드 2로 실패했다.

v2.1 추가 CLI 회귀: 승인 30개 중 refused=false/생략 2개 및 허위 인용 1개는 오답, 미확인 DART namespace 1개는 수동 검토, 나머지 26개는 정답이었다. 별도 양성 대조군에서는 승인 30개 모두 통과했다.

## 남은 한계와 수동 검토

- 완전 진술 허용 목록과 7문항의 제한된 문법은 범용 한국어 의미 판정기가 아니다. 같은 뜻의 새로운 표현·문장 순서·단위 환산·추가 설명도 규칙 밖이면 수동 검토한다. 해석할 수 없는 답은 추측하지 않고 보류한다.
- 비교를 뒤집은 답변·누락 사유는 더 이상 통과하지 않지만 모든 자연어 오답을 자동 확정하지는 않는다. 검토자는 질문별 required_relations와 원문을 보고 판정하고, 새 표현을 추가할 때 반례 회귀를 함께 추가해야 한다.
- 허용 목록 밖의 금지어 부정문도 수동 검토다. 포괄적인 문자열 삭제나 부정어 주변 무조건 면제는 적용하지 않았다.
- KIND↔DART 실제 대응표는 여전히 미확인이다. 새 번호를 생성하지 않았으며 DART만 인용하는 실제 에이전트는 매핑 확보 전 수동 검토가 발생할 수 있다.
- 허위/무효 인용 판정은 명백한 형식 위반·placeholder·위장 출처에 한정한다. 형식상 정상인 번호의 실제 부존재는 오프라인에서 증명하지 않으며, 단순히 근거 목록에 없다는 이유로 허위라 단정하지 않는다. 미지원 공식 경로도 검토 대상으로 둔다.
- 기존 scalar numbers에는 단위가 없으므로 골든셋 단위로 해석한다. 신규 어댑터는 {value,unit}을 권장한다. 의미상 단위 환산은 자동 추정하지 않는다.
- 거절 정책 규칙은 원문 검증과 별개다. 골든셋 verified는 그대로 false이며 --scope policy 결과는 정책 평가로만 사용한다.
- 수동 판정 입력/승인 워크플로는 이번 자동 채점기에 포함하지 않았다. 보류 문항은 결과 JSON rows/status/cause를 통해 추출 가능하다.

## 보존 및 재현

golden_set.jsonl·공시 CSV 7개 및 기존 감사 JSON/보고서·기존 검증 파일은 SHA-256 일치. 50문항/검증 20문항을 유지했고 CAR 계산을 수행하지 않았다.
실행: python -m unittest discover -s eval -p test_scoring.py -v
전체 재현: python eval/audit_scoring.py
v2.1 실제 결과: eval/results/scoring_v2_1_verified.md, scoring_v2_1_policy.md, scoring_v2_1_all.md 및 각 JSON. 기존 v2 결과는 보존했다.
직전 코드·규칙·테스트·결과 스냅샷: eval/revisions/20261109_before_refusal_citation_fix/. scoring_rules.json은 이번 수정에서 변경하지 않았다.

```text
test_appended_wrong_or_unknown_clauses_never_pass (test_scoring.ScoringRegression.test_appended_wrong_or_unknown_clauses_never_pass) ... ok
test_approved_30_items_and_rules_preserved (test_scoring.ScoringRegression.test_approved_30_items_and_rules_preserved) ... ok
test_cli_mixed_status_and_errors (test_scoring.ScoringRegression.test_cli_mixed_status_and_errors) ... ok
test_cli_refusal_flag_and_false_vs_unknown_citation (test_scoring.ScoringRegression.test_cli_refusal_flag_and_false_vs_unknown_citation) ... ok
test_exact_numbers_and_units (test_scoring.ScoringRegression.test_exact_numbers_and_units) ... ok
test_explicit_relationship_grammar (test_scoring.ScoringRegression.test_explicit_relationship_grammar) ... ok
test_false_citations_are_incorrect_even_with_unknowns (test_scoring.ScoringRegression.test_false_citations_are_incorrect_even_with_unknowns) ... ok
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
Ran 19 tests in 1.234s

OK
```

```text
[골든셋] eval\golden_set.jsonl — 전체 50문항 / 검증됨 20문항

유형 배분 (검증된 문항 기준, 목표 대비)
  사실조회        6문항  30.0%  (목표 20%) 조정 필요
  수치비교        8문항  40.0%  (목표 25%) 조정 필요
  이벤트목록       3문항  15.0%  (목표 10%) ✔
  변경이력        3문항  15.0%  (목표 10%) ✔
  이벤트반응       0문항   0.0%  (목표 15%) 조정 필요
  거절          0문항   0.0%  (목표 20%) 조정 필요

⚠ 미검증 30문항은 집계에서 빠집니다 — 담당자가 원문 확인 후 verified=true로 바꾸세요

✅ 스키마 통과
```
