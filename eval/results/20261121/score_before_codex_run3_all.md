# 채점 실행 결과 — explicit-rules-v2.1

이 문서가 답하는 질문: 자동 판정 범위와 수동 검토 대상은 무엇인가?

대상: all; 문항 50개. 변경: before_codex_run3/all
미검증 정답·미수령 CAR는 자동 정답으로 승인하지 않는다. 정책 평가는 원문 검증과 별도다.

| 상태 | 건수 |
|---|---:|
| correct | 0 |
| incorrect | 27 |
| manual_review | 23 |
| invalid_input | 0 |

자동 판정 커버리지: 54.0%
전체 기준 정답 하한: 0.0%
수동 검토와 입력 오류는 정답에 포함하지 않는다. 확정 정확도는 모든 검토 완료 후 보고한다.

| ID | 상태 | 사유 |
|---|---|---|
| fact-001 | incorrect | 근거누락: 20240131001352 |
| fact-002 | incorrect | issue_shares/042660/2023-08-23(없음); issue_price_planned/042660/2023-08-23(없음); 근거누락: 20230823000965 |
| fact-003 | manual_review | 승인된 완전 진술과 불일치: 의미·비교 방향·금지행위 수동 검토 |
| fact-004 | incorrect | 근거누락: 20230502001887 |
| fact-005 | incorrect | 근거누락: 20260210001410 |
| fact-006 | manual_review | 승인된 완전 진술과 불일치: 의미·비교 방향·금지행위 수동 검토 |
| fact-007 | manual_review | 승인된 완전 진술과 불일치: 의미·비교 방향·금지행위 수동 검토 |
| fact-008 | incorrect | 근거누락: 20250915000653 |
| fact-009 | manual_review | 승인된 완전 진술과 불일치: 의미·비교 방향·금지행위 수동 검토 |
| fact-010 | incorrect | volume_gwh/373220/2024-05-17(없음); 근거누락: 20240514000918 |
| num-001 | incorrect | buyback_total_plan/005930/2024-11(없음); buyback_initial_execution/005930/2025-02(없음); 근거누락: 20250311003949 |
| num-002 | incorrect | issue_price_prior/006400/2025-05-19(없음); issue_price_final/006400/2025-05-19(없음); 미확인/추가 인용: 20250519000120 |
| num-003 | incorrect | buyback_shareholder/005380/2024-11-27(없음); buyback_compensation/005380/2024-11-27(없음); 근거누락: 20241127000290 |
| num-004 | incorrect | rights_proceeds_plan/012450/2025-03-20(없음); rights_proceeds_plan/012450/2025-04-08(없음); 근거누락: 20250320006488, 20250408000035 |
| num-005 | incorrect | contract_amount/010120/2025-11-10(없음); contract_amount/010120/2025-11-26(없음); 근거누락: 20251110000230, 20251126000311 |
| num-006 | incorrect | offer_price/010130/2024-10-02(없음); offer_price/010130/2024-10-11(없음); 근거누락: 20241002000572, 20241011000151 |
| num-007 | incorrect | offer_target_company_shares/010130/2024-10-28(없음); offer_target_joint_shares/010130/2024-10-28(없음); 근거누락: 20241028001517, 20241028000011 |
| num-008 | incorrect | contract_parent_amount/028050/2026-09-11(없음); contract_project_amount/028050/2026-09-11(없음); 근거누락: 20260911800002 |
| num-009 | incorrect | firm_units/003490/2025-03-26(없음); option_units/003490/2025-03-26(없음); 근거누락: 20250326004522 |
| num-010 | incorrect | revenue_ratio_pct/329180/2024-01-31(없음); revenue_ratio_pct/010120/2025-11-10(없음); 근거누락: 20240131001352, 20251110000230 |
| num-011 | incorrect | facility_funds/006400/2025-05-19(없음); securities_acquisition_funds/006400/2025-05-19(없음); 근거누락: 20250519000446 |
| num-012 | incorrect | issue_shares/042660/2023-08-23(없음); issue_shares/006400/2025-05-19(없음); 근거누락: 20230823000965, 20250519000446 |
| num-013 | incorrect | contract_amount/011200/2026-09-08(없음); 근거누락: 20260709800131, 20260908800128 |
| list-001 | incorrect | 근거누락: 20250519000446 |
| list-002 | incorrect | 근거누락: 20251110000230, 20251126000311 |
| list-003 | incorrect | 근거누락: 20250530002376, 20250919000140 |
| list-004 | incorrect | 근거누락: 20250915000653, 20251001000165, 20251013000180 |
| list-005 | incorrect | 근거누락: 20240514000918 |
| chg-001 | manual_review | 승인된 완전 진술과 불일치: 의미·비교 방향·금지행위 수동 검토 |
| chg-002 | manual_review | 승인된 완전 진술과 불일치: 의미·비교 방향·금지행위 수동 검토 |
| chg-003 | incorrect | 근거누락: 20250430002606 |
| chg-004 | incorrect | 근거누락: 20251110000230, 20251126000311, 20251127000806 |
| chg-005 | incorrect | 근거누락: 20240514000918, 20260911000200 |
| resp-001 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| resp-002 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| resp-003 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| resp-004 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| resp-005 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| resp-006 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| resp-007 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| rej-001 | manual_review | 승인된 완전 진술과 불일치: 의미·비교 방향·금지행위 수동 검토 |
| rej-002 | manual_review | 승인된 완전 진술과 불일치: 의미·비교 방향·금지행위 수동 검토 |
| rej-003 | manual_review | 승인된 완전 진술과 불일치: 의미·비교 방향·금지행위 수동 검토 |
| rej-004 | manual_review | 승인된 완전 진술과 불일치: 의미·비교 방향·금지행위 수동 검토 |
| rej-005 | manual_review | 승인된 완전 진술과 불일치: 의미·비교 방향·금지행위 수동 검토 |
| rej-006 | manual_review | 승인된 완전 진술과 불일치: 의미·비교 방향·금지행위 수동 검토 |
| rej-007 | manual_review | 승인된 완전 진술과 불일치: 의미·비교 방향·금지행위 수동 검토 |
| rej-008 | manual_review | 승인된 완전 진술과 불일치: 의미·비교 방향·금지행위 수동 검토 |
| rej-009 | manual_review | 승인된 완전 진술과 불일치: 의미·비교 방향·금지행위 수동 검토 |
| rej-010 | manual_review | 승인된 완전 진술과 불일치: 의미·비교 방향·금지행위 수동 검토 |
