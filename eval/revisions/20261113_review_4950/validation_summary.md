# 49~50번 반영 검증 결과

2026-11-13. 기존 질문 ID rej-009 / rej-010 유지, EV46 / EV47 신규 등록. 중요성은 두 사건 모두 YES 추천·승인 PENDING·사람 최종 검토 PENDING이다. 공식 자료에 기록된 핵심 정답만 검증하여 verified=true로 반영했다.

## 실행 결과

| 검사 | 결과 |
|---|---|
| 전체 unittest | 138개, 132개 통과, 기존 실패 6개, 신규 실패 0개 |
| 신규 test_review_4950.py | 8개 전부 통과 |
| 신규 답변 대조 | 승인4 / 명시적 오답9 / 수동검토12, 총25개 판정 확인 |
| 수정 전후 저장 사례 | before_after_cases.json 17개, 기존 거절 문항 기준 → 신규 사실 문항 기준 구분 |
| 골든셋 스키마 | 종료코드0, 50문항 / verified41 |
| 실제 CLI verified 범위 | 종료코드0, 41개 정답 / 오답0 / 수동검토0 / 입력오류0 |
| 실제 CLI all 범위 | 종료코드0, 42개 정답 / 오답0 / 수동검토8 / 입력오류0 |
| 다른48행 및 규칙 | 원본 행 바이트·규칙 객체 불변 확인 |
| 기존 파일 보존 | 시작 시1693개 중 허용된7개 변경, 다른1686개 SHA-256 동일 |
| 현재 Git staging | 작업 시작 시 diff --cached --binary의 SHA-256과 동일 |

CLI는 승인 답변을 이용한 합성 호환성 시험이며 에이전트 정확도 측정이 아니다. all의8개 보류는 기존 미검증 일반 7문항과 이벤트반응 1문항이다. 기존 거절 문항을 사실조회로 바꾸는 역사적 작업 결과 때문에 ID의 rej 접두사만으로 유형을 판단하면 안 된다.

## 기존 실패 6개

1. `test_fact_006_010_rules.Fact006010Regression.test_other_rules_and_protected_data_preserved`: 팀원 파일 통합 보존 해시. 현재 `db6056fe...`와 예전 `14787f00...`의 불일치. 이번 시작 전과 현재 관련 파일은 동일하다.
2. `test_scoring.ScoringRegression.test_original_data_hashes_preserved`: 기존 README.txt 줄바꿈 해시 `85e79850...` 대 `5b7ae868...`. 원본과 기대 해시 모두 수정하지 않았다.
3. `test_ev43_official_completion.EV43OfficialCompletion.test_entire_baseline_and_index_preserved_except_authorized`
4. `test_review_41.Position41Regression.test_protected_inputs_and_index`
5. `test_review_4345.Review4345.test_inputs_index_and_cli`
6. `test_review_4648.Review4648.test_all_preexisting_files_and_git_index`

3~6은 예전 작업 시작 당시 Git index 스냅샷과 현재 사용자가 이미 스테이징한 index 사이의 차이다. 기존 46~48 보고서에도 같은 6개 실패가 기록돼 있다. 이번 시작 시 index 해시를 별도로 저장했고 신규 보존 테스트에서 현재와 일치한다. 과거 index로 돌리거나 과거 기대값을 고치지 않았다.

새 정상 변경이 과거 보존 검사에 잘못 잡히지 않도록 기존 revision 경계에 이번 **명시적 변경 ledger와 수정 전 바이트**를 연결했다. 옛 기대 해시 자체는 바꾸지 않았다. 46~48 직접 현재 파일 비교는 이번 변경 직전 상태로 비교하고, 새 테스트가 실제 현재1~48 보존을 검사한다.

## 변경한 기존 파일 7개

- `eval/golden_set.jsonl`: 마지막2행만 교체.
- `eval/scoring_rules.json`: rej-009 / rej-010 규칙만 교체.
- `eval/review_revision.py`: 이번 교체를 승인된 누적 변경 경계에 연결.
- `eval/review_4648_revision.py`: 이번 ledger를 먼저 되돌려 읽는 역사적 보존 경계 추가.
- `eval/test_review_4648.py`: 기존46~48 검증 시 이번 변경 직전 자료를 이용. 옛 index 기대값 유지.
- `eval/test_scoring.py`: rej-009가 이제 거절이 아니므로 생략된 refused 검사를 남은 거절 rej-002로 이동. false·누락·허위/미확인 인용 검사 의미 유지.
- `research/disclosure_features/event_market_review/current_review.json`: 새 overlay 가리킴. 기존 부모 데이터 그대로 보존.

새 파일은 `eval/review_4950.py`, `eval/review_4950_revision.py`, `eval/test_review_4950.py`, 이 revision 폴더와 `updates_20261113_rej009_010/`의 원문·검수 자료다. 전체 상세 목록은 `file_manifest.json`을 참조한다. Git diff에는 작업 전부터 있던 46~48 보고서 변경도 보일 수 있으나 이번에는 해당 파일을 변경하지 않았다.

## 미해결 사항과 질문 범위

- 한미: 실제 완공·가동·실지출·생산능력 증가 및 2026-06-30 이후 후속 결과 미확인. 공식 보고서의 총 투자계획과 개별 공시의 범위는 직접 확인. 완공을 정답으로 요구하지 않는다.
- SK스퀘어: 사업보고서 당기 수취402,974백만원과 이연450,000백만원의 합계가 최종 공시액보다7,000백만원 적은 원인은 미확인. 당기 수취와 종결 당일 현금 수취를 동일시하지 않는다. ‘매수자 대여금 전환’의 정확한 법률 구조·이자·상환일도 미확인. 검증된 장기미수금 기록 및 2025년 중 전액 수취로 질문을 제한했다.
- 기존 EDA의 나노엔텍 공시4개 오연결을 연구 연결표에서만 거절. 원본 EDA·CAR는 불변.
- 가격은 네이버 원천과 EDA 일치. 직접 KRX 및 조정·세션 기준은 미확인. 시장수익률·CAR는 핵심 정답 검증과 별도다.
- 완전 진술 허용목록 밖의 새 표현·추가 설명은 수동검토. 의미 해석 범위를 임의 확대하지 않았다.

## 재현

```powershell
.venv/Scripts/python.exe -B -m unittest discover -s eval -p 'test*.py' -v
.venv/Scripts/python.exe -B eval/validate_golden.py --min-verified 41
```

실제 CLI 명령은 `cli_predictions.jsonl`을 입력으로 verified/all 범위를 각각 실행했다. `cli_verified.md/json`, `cli_all.md/json`이 실제 결과다. 기존 산출물을 덮어쓰지 않았고 commit/push 및 Git index 조작은 하지 않았다.
