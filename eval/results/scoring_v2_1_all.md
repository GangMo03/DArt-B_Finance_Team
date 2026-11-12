# 채점 실행 결과 — explicit-rules-v2.1

이 문서가 답하는 질문: 자동 판정 범위와 수동 검토 대상은 무엇인가?

대상: all; 문항 50개. 변경: 회귀용 합성 답변; 실제 에이전트 성능 아님
미검증 정답·미수령 CAR는 자동 정답으로 승인하지 않는다. 정책 평가는 원문 검증과 별도다.

| 상태 | 건수 |
|---|---:|
| correct | 20 |
| incorrect | 0 |
| manual_review | 30 |
| invalid_input | 0 |

자동 판정 커버리지: 40.0%
전체 기준 정답 하한: 40.0%
수동 검토와 입력 오류는 정답에 포함하지 않는다. 확정 정확도는 모든 검토 완료 후 보고한다.

| ID | 상태 | 사유 |
|---|---|---|
| fact-001 | correct | 문항별 완전 진술 규칙 일치 |
| fact-002 | correct | 문항별 완전 진술 규칙 일치 |
| fact-003 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| fact-004 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| fact-005 | correct | 문항별 완전 진술 규칙 일치 |
| fact-006 | correct | 문항별 완전 진술 규칙 일치 |
| fact-007 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| fact-008 | correct | 문항별 완전 진술 규칙 일치 |
| fact-009 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| fact-010 | correct | 문항별 완전 진술 규칙 일치 |
| num-001 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| num-002 | correct | 문항별 완전 진술 규칙 일치 |
| num-003 | correct | 문항별 완전 진술 규칙 일치 |
| num-004 | correct | 문항별 완전 진술 규칙 일치 |
| num-005 | correct | 문항별 완전 진술 규칙 일치 |
| num-006 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| num-007 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| num-008 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| num-009 | correct | 문항별 완전 진술 규칙 일치 |
| num-010 | correct | 문항별 완전 진술 규칙 일치 |
| num-011 | correct | 문항별 완전 진술 규칙 일치 |
| num-012 | correct | 문항별 완전 진술 규칙 일치 |
| num-013 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| list-001 | correct | 문항별 완전 진술 규칙 일치 |
| list-002 | correct | 문항별 완전 진술 규칙 일치 |
| list-003 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| list-004 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| list-005 | correct | 문항별 완전 진술 규칙 일치 |
| chg-001 | correct | 문항별 완전 진술 규칙 일치 |
| chg-002 | correct | 문항별 완전 진술 규칙 일치 |
| chg-003 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
| chg-004 | correct | 문항별 완전 진술 규칙 일치 |
| chg-005 | manual_review | 미검증 정답/팀원 결과 대기: 자동 정답 처리 금지 |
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
