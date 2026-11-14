# 40·42번 실제 반영·전체 검증 결과

2026-11-13. 시작 상태50문항/verified41, 반영 후50문항/verified43. 40번resp-007→EV48 효성중공업,42번rej-002→EV49 현대글로비스. 두 문항은 공식 필수 정답을 직접 대조하여verified=true. 중요성은YES추천·승인PENDING·사람최종검토PENDING이다.

## 실행 결과

| 검사 | 결과 |
|---|---|
| 전체 unittest 최종 | 146개 / 140통과 / 기존실패6 / 신규실패0 |
| 신규 test_review_4042.py | 8개 전부 통과 |
| 문항별 답변 대조 | 35사례: 승인4 / 오답12 / 수동검토19 |
| 골든셋 스키마 | 종료코드0,50문항,verified43 |
| 실제 CLI verified | 종료코드0,43정답/오답0/수동검토0/입력오류0 |
| 실제 CLI all | 종료코드0,43정답/오답0/수동검토7/입력오류0 |
| 다른48문항 | 원본행바이트·채점규칙객체 동일 |
| 보호한 기존 파일 | 시작1804개 중 허용11개 변경, 나머지1793개SHA-256 동일 |
| staging | 작업시작diff --cached --binary 해시와 동일 |

CLI는 합성 승인답변 호환성 점검이며 실제 에이전트 성능이 아니다. 미검증7문항은 num-013/list-001/list-002/list-005/chg-001/chg-002/chg-003이다. 사유와전체50문항 상태는 새검수폴더 `golden_verification_inventory.csv` 및 `review_report.md`에 있다.

## 기존 실패6개: 정확한 현재 원인

| 테스트 | 현재 실패 이유 | 이번 변경과의 관계 |
|---|---|---|
| test_scoring.ScoringRegression.test_original_data_hashes_preserved | 연구README.txt 실제CRLF해시85e79850…와기대LF해시5b7ae868… 차이 | 읽은바이트를메모리에서LF정규화하면기대해시와정확히일치. 원본파일은변경하지않음. |
| test_fact_006_010_rules.Fact006010Regression.test_other_rules_and_protected_data_preserved | 여러평가자료·원본·팀원코드를묶은옛protected_digest 기대14787f00…와현재db6056fe… 불일치 | 직전49~50최종로그와같은통합해시불일치. 이번시작이후허용파일외변화없음. 이통합해시하나만으로어느단일팀원파일이원인인지추가확정하지않음. |
| test_ev43_official_completion.EV43OfficialCompletion.test_entire_baseline_and_index_preserved_except_authorized | 과거index_before.patch와현재사용자staging내용상이 | 이번시작index해시와현재는동일. 과거스냅샷으로되돌리지않음. |
| test_review_41.Position41Regression.test_protected_inputs_and_index | 동일한과거index스냅샷비교 | 기존실패유지,현재staging보존. |
| test_review_4345.Review4345.test_inputs_index_and_cli | 동일한과거index스냅샷비교 | 기존실패유지,현재staging보존. 해당검사는index단계에서실패하므로별도CLI를실행해확인. |
| test_review_4648.Review4648.test_all_preexisting_files_and_git_index | 동일한과거index스냅샷비교 | 파일보존비교통과후옛index비교에서실패. |

기존 기대 해시·과거index스냅샷을 수정하지 않았다. `unittest_final.txt`에 실제 traceback을 기록했다. 직전49~50최종로그의실패목록과같으며 `known_failure_comparison.json`에 비교를 저장한다.

## 첫 통합 실행에서 발견·수정한 호환성 문제

`unittest_full.txt` 첫 실행은146개중9실패였다. 예전검사4개가새로추가된resp-007규칙을허용하지않는것이원인이었다. 이중1개는그다음에기존통합해시실패도갖고있어최종실패수증가는3개였다.

공식검증후새로생긴규칙을`top_replacements()`의명시적revision에서`prior_rule=None`인경우에만추가허용하도록목록검사를갱신했다. 다른48개규칙불변은새테스트에서별도로강제한다. 원본해시나정답을테스트통과용으로바꾸지않았다. 최종재실행은기존6실패만남았다.

현재거절유형이남지않았으므로거절안전성테스트가빈반복문으로통과하지않도록과거10개거절문항·규칙을현재score.py로검사한다. CLI에서는신규일반문항에refused=true를보내실패하는지를검사하고,거절문항의refused누락은과거fixture로검사한다. 채점엔진은변경하지않았다.

## 변경한 기존 파일11개

- `eval/golden_set.jsonl`: 위치40·42 두행만교체.
- `eval/scoring_rules.json`: resp-007신규규칙,rej-002교체;다른규칙보존.
- `research/disclosure_features/event_market_review/current_review.json`: 부모49~50검수overlay를상속하는새overlay가리킴.
- `eval/review_4950_revision.py`, `eval/review_revision.py`: 실제수정전바이트·해시에기초한새revision경계연결.
- `eval/test_review_4950.py`: 과거49~50검사에는이번수정직전자료사용;현재다른48행검사는신규테스트담당.
- `eval/test_scoring.py`: 현재마지막거절문항교체에따른과거정책fixture검사유지.
- `eval/test_fact_rules.py`, `eval/test_fact_006_010_rules.py`, `eval/test_num_rules.py`, `eval/test_num_003_010_rules.py`: 승인된새규칙의명시적추가만허용하는규칙목록검사.

새코드: `eval/review_4042.py`, `eval/review_4042_revision.py`, `eval/test_review_4042.py`.

새원문·사건·시장자료·보고서: `research/disclosure_features/event_market_review/updates_20261113_resp007_rej002/`.

수정전원문행·규칙·변경전코드·해시·staging해시·원문후보EDA스냅샷·실제로그: 이revision폴더.

정확한신규파일전체목록·변경기존파일목록은`file_manifest.json`,최종상태는`git_status_after.txt`,diff통계는`git_diff_stat.txt`다. 기존대량staging및미커밋작업에는손대지않았다.

## 미확인사항

- EV48: 두공시계약일표기불일치(2025-12-31대2026-01-02)는원문그대로보존하고필수정답에서제외. 실제손실·위약금·후속소송/합의는미확인.
- EV49: 일별납입실행일및2030년전체출자완료는미확인. 2026년8월공개된상반기실제액을5월정보로소급하지않음.
- 주가: 네이버일별원천과EDA일치지만직접KRX·세션·조정종가기준검증은미완료. 8월은EDA범위밖.
- 최초언론보도전수확인·독립적시장인과효과는미확인. 신규CAR계산안함.
- 다른7문항은기존미검증상태유지. 전체50문항완료라고표시하지않음.

## 재현 명령

```powershell
.venv/Scripts/python.exe -B -m unittest discover -s eval -p 'test*.py' -v
.venv/Scripts/python.exe -B eval/validate_golden.py --min-verified 43
.venv/Scripts/python.exe -B eval/score.py --pred eval/revisions/20261113_review_4042/cli_predictions.jsonl --scope verified --out <새결과.md> --json-out <새결과.json>
```

`cli_verified.md/json`및`cli_all.md/json`은실제로실행한결과다. 기존산출물덮어쓰기나Gitcommit/push,reset/clean/restore는하지않았다.
