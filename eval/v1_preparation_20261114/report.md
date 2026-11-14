# 골든셋 v1 커밋 전 보완 결과

이 문서가 답하는 질문: 공식 정답50개를 보존하면서 인용 평가·최소 EDA 재현·증빙 연결·사람 검토 상태를 개선했는가?

2026-11-14. 질문·정답·수치·verified·사건 ID는 변경하지 않았다. 원본 CSV7개, actual_eda.html, 팀원 src/EDA/CAR 및 기존 staging324개도 보존했다. commit/push는 하지 않았다. 수정 전 실제 바이트와 해시는 `eval/revisions/20261114_v1_prepare/`에 보존했다.

## 1. 인용 평가

기존에는 must_cite가 DART/KIND 문서번호만 표현할 수 있어 공식 정책·기업 IR URL로 검증된5문항의 배열이 비어 있었다. 이를 가짜 접수번호로 채우지 않고 `scoring_rules.json`의 해당5규칙에 `required_source_groups`를 추가했다. 기존 정답·accepted_answers·statement_forms·수치 규칙은 보존했다.

| 문항 | 실행되는 필수 근거 그룹 |
|---|---|
| fact-007 | 정부 정책 발표 원문1개 |
| num-012 | 셀트리온 공식 인수 발표 원문1개 |
| list-004 | SKT 공식4/22 공개·4/25 교체발표·4/29 실행경과 원문3개 |
| chg-001 | 기아2025년 공식 배포 PDF와2026년 공식 중장기계획 발표2개 |
| chg-004 | LG그룹 공식2022년 공급합의·2024년 본계약 발표2개 |

`score.py`에 작은 호출 분기만 추가하고 상세 판정은 `citation_sources.py`로 분리했다. 문항 fingerprint가 일치하는 규칙에서만 사용한다. 그룹 간 AND, 그룹 안 명시된 확인 URL 간 OR다. URL 유사도·도메인만으로 같은 출처라고 추정하지 않는다. KIND↔DART 대응번호도 생성하지 않았다.

- 충분한 checked 공식 URL + 승인 답변 + 필요한 구조화 수치: correct.
- 무인용, 관련 없는 URL, 확인되지 않은 다른 URL, 일부 필수 문서 누락: manual_review. 내용이 맞다는 이유만으로 자동 정답이 되지 않는다.
- placeholder 번호와 공식 도메인 위장처럼 명백한 허위: incorrect.
- 관련 공식 출처를 인용했어도 승인되지 않은 모순·금액·시점 오류 답변: 자동 정답 금지.

관련성은 **미리 원문 대조한 evidence URL과 필수 그룹**으로 확인한다. 임의의 새 URL 본문을 읽고 주장과의 논리적 지지 관계를 실시간 판정하는 기능을 구현한 것은 아니다. 규칙에 없는 유효한 대체 공식 근거도 수동검토가 필요하다. 이것이 범용 출처 의미 검증기의 한계다. required_relations는 여전히 설명용이며 실행 조건은 아니다.

실제 CLI 결과는 `cli_summary.json` 및 `cli/`에 저장했다. 승인50건은50정답, 대상5개 무인용은45정답/5보류, 무관한 인용도45정답/5보류, 알려지지 않은 모순 추가문장도45정답/5보류, 허위번호는45정답/5오답이다. 합성 답변 호환성 시험이며 실제 에이전트 성능은 아니다.

## 2. EDA fixture와 실행 분리

`eval/fixtures/eda_v1/selection.json`은732,933바이트다. 공시81행, 가격108행, 관련 metadata, 기업목록·설정·열 정의·cutoff를 담았다. 특정 접수번호의 부재를 확인할 수 있도록 전체 접수번호 목록26,124개도 보존했다. 원본에서 선택된 순서와 null·문자열 코드·수치 값을 그대로 유지했다. 가격·CAR를 계산하지 않았다.

`manifest.json`은 원본 HTML SHA-256, 추출 행·가격의 원래 위치, 요청 접수번호와 생성 기준을 기록한다. `verify_eda_fixture_origin.py`로 원본 해시와 **선택 값·순서·metadata·전체 receipt 목록**을 다시 비교해 통과했다. 실제 원본 HTML31,030,724바이트는 변경하지 않았다.

일반 테스트와 관련 검수코드5파일의 조회는 `eda_fixture.py`를 사용한다. `verify_reference()`는 fixture의 인증된 해시와 해당 기존 EDA linkage 행을 비교한다. 원본 HTML이 없을 때 원본의 최신 바이트를 다시 검증한 것이라고 주장하지 않는다. 원본 해시는 추출 시 확인한 이력이며 원본 대조는 별도 명령이다.

실행:

```powershell
python -m unittest discover -s eval -p 'test_*.py' -v
python eval/run_tests.py --without-eda
python eval/verify_eda_fixture_origin.py
python eval/run_tests.py --historical
```

`--without-eda`는 실제 파일을 삭제하거나 이동하지 않고 Path.read_text/read_bytes의 해당 경로를 FileNotFoundError로 차단한다. 일반 회귀 결과는 두 실행 모두 **171발견 /146실행·통과 /25역사적 검사 제외 /실패0**이다. 별도 fixture 원본 비교도 통과했다.

## 3. 역사적 검사25개

기존 실패6개만 이름으로 숨긴 것이 아니다. 전체 작업폴더·index 스냅샷·옛 채점기 전체 바이트·특정 과거 단계의 '그 외 변경 없음'을 묻는 검사25개를 역사적 실행 대상으로 명시했다. 일부 메서드는 과거 규칙 비교와 보호 해시를 함께 검사하는 복합 검사다. 기대 해시와 과거 스냅샷은 수정하지 않았다. 원래 케이스와 코드는 남아 있고 `history_checks.py` 및 runner의 opt-in으로 실행할 수 있다. 전체 목록은 `historical_checks.json`이다.

이25개는 현재 일반 의미 회귀와 목적이 다르다. 수정이 승인된 score.py가 과거 바이트와 동일해야 한다는 검사는 더 이상 현재 기능의 통과 기준이 될 수 없다. 현재50문항·규칙의 보존, 충분/부족/무관/허위 인용, 잘못된 답변, fixture 무결성, HTML 부재, 증빙160개, 사람 승인 상태는 신규 `test_v1_preparation.py`에서 독립 검사한다. 기존 문장·수치·관계 반례 테스트도 일반 실행에 남겼다.

역사적 모드는 현재 작업트리를 **그 당시 환경과 비교**하는 검사다. 기존 시점과 다르면 실패할 수 있으며, skip을 과거 오류가 사라졌다는 뜻으로 보고하지 않는다. 실제 opt-in 실행은25개를 실행해 **실패 기록20개**였다. 이번에 승인된 URL 규칙·PENDING 메타데이터·score.py 변경 때문에 과거 '그대로여야 함' 기준과 추가로 달라진 검사도 포함한다. 따라서 이를 기존6개 실패가 모두 해결됐다고 보고하지 않는다. `historical_opt_in.txt`와 `historical_failure_details.json`에 구체적 실패를 별도로 기록했다. 현재 기능 회귀의 실패 수와 혼합하지 않는다.

## 4. 기존 실패6개 원인

| 항목 | 기대와 실제 기준 | 결론 |
|---|---|---|
| README1개 | 기대 LF SHA5b7ae868… / 현재 CRLF SHA85e79850…; CRLF18개를 메모리에서 LF로 바꾸면 기대 해시 일치 | 원본 내용 손상 확인되지 않음. 파일·기대값 수정 안 함. 과거 바이트 보존 검사로 분리 |
| 통합 보호 해시1개 | 628개 경로+내용의 기대14787f00… / 당시 방식 재생db6056fe… | 정확한 단일 원인 파일 미확정. 당시 개별 해시 목록이 없어 합계 해시만으로 특정 팀원 변경이라고 확정 불가 |
| index4개 | `20261113_ev43_official_completion`, `review_41`, `review_4345`, `review_4648`의 index_before.patch와 현재 cached diff 비교 | 서로 다른 시점의 staging. 원본 patch는 그대로 보존. 이번 시작/종료 index 동일성은 별도로 검사 |

통합 해시는 README만 LF화, 전체 LF화, POSIX 경로명, 알려진 옛 score.py 스냅샷 대입까지 대조했지만 원래 값과 일치하지 않았다. `aggregate_digest_diagnosis.json`, `aggregate_score_snapshot_candidates.json`에 시도와 결과를 저장했다. 이후 시점의 개별 보호 목록과도 비교했으나 이는 원래 기준시점의 개별 증거를 대체하지 못한다. **이 원인 규명은 남은 포렌식 사항**이다. 임의 복구·기대값 변경·정상 원격 변경 단정은 하지 않았다.

## 5. 증빙13행 연결

기존 저장본2개(fact-010, num-009)를 재사용했고 지정된 KIND 공식 URL11개를 추가 확보했다. 총13행 모두 실제 본문을 읽고 해당 날짜·수량·금액·역할을 계약표·공모개요·정정표에서 확인했다. fact-001의 종료일, fact-002의 신주·예정가, fact-005의 개시일/결의일, fact-006의 존속/소멸, fact-008의 미확정 금액, num-002~005의 각 값과 num-009의 확정40대/Option10대를 대조했다.

`evidence_manifest.json`에 문항 ID·공식 URL·KIND 식별자·해당 사실·실제 저장 경로·SHA·본문 위치를 기록했다. 11개 문항의 최상위 `evidence_manifest`와 그 SHA로 연결했다. 기존 evidence 내용과 숫자·정답을 변경하지 않아 rubric fingerprint도 바뀌지 않는다. sidecar의 source_snapshot은 프로젝트 루트 기준이고 최상위 manifest 경로는 eval 기준이다. `evidence_sources.resolve()`가 기존147개와 sidecar13개를 모두 실제 파일·해시로 해석한다. 회귀에서 **160개 전체 경로가 해결됨**을 검사했다.

KIND 문서번호를 DART 접수번호라고 바꾸지 않았다. 새로 확인한 원문은 `sources/`에 저장했고 이전 파일·검수 기록은 덮어쓰지 않았다. 이번13행에서 확보 실패로 남긴 원문은 없다. 미래의 URL 변경이나 원문 저장본의 최신성까지 보장하는 것은 아니다.

## 6. 사람 검토 상태

기존 필드가 없던19문항에만 `human_final_answer_review_status=PENDING`을 추가했다. 기존31개와 합쳐50문항 모두 PENDING이다. optional 필드 추가 방식이므로 기존 스키마와 호환되고 스키마 검사·기존 채점 회귀를 통과했다.

- verified: 기존 공식/출처별 정답 검증 결과50개 true 그대로.
- importance_approved 및 human_materiality_approved: 기존 YES/PENDING/필드누락을 그대로 보존. 미기재를 승인으로 바꾸지 않음.
- human_final_answer_review_status: 정답·평가설계의 사람 최종 검토로50개 PENDING. 사람 최종 승인을 생성하지 않음.

이 필드는 rubric fingerprint 대상이 아니다. 중요한 사실이나 정답을 바꿔 fingerprint를 맞추지 않았다. 현재 규칙 변경은5개 문항의 인용 그룹뿐이다.

## 7. 검증·보존·남은 사항

일반 unittest와 HTML 차단 unittest는171개 중146통과/25역사적 제외/실패0이다. 별도 역사적 실행은25개·실패 기록20개이며 전체 검사가 모두 통과한 것은 아니다. 공식 정답50개, 원래 질문·정답·수치·사건 ID·verified·중요성 승인 보존은 별도 회귀로 대조했다. 스키마 종료코드0, CLI 결과는 위와 같고 `git diff --check`도 통과했다. 기존 보호 파일과 staging324개/HEAD38ce779의 보존 결과는 `preservation.json`에 있다.

기존 보존 검사와 새 기능 계약이 충돌한 첫·두 번째 실행 로그도 삭제하지 않았다. URL을 예전에는 거부하던 테스트의 기대는 새로 승인된 기능에 맞춰 수정했고, 원문 해시와 과거 index 기대값은 손대지 않았다.

커밋 전 남은 사항:

1. 통합 보호 해시의 원인 파일은 당시 개별 해시/작업폴더가 있어야 확정할 수 있다. 일반 회귀의 실패와 분리했으나 역사적 포렌식은 미해결이다.
2. URL 관련성은 검수된 그룹만 지원한다. 새롭지만 유효한 공식 출처·동치 URL의 자동 판정은 수동 검토/추가 검수 과제다.
3. 역사적 검사는 여전히 과거 로컬 자료·index가 필요할 수 있다. 일반 회귀가 HTML 없이 통과하는 것과 모든 역사적 작업 환경이 portable하다는 주장은 다르다.
4. 기존 커밋 후보 allowlist는 v1 신규 fixture·모듈·증빙을 포함하지 않는다. 실제 커밋 전 이번 `changed_files.csv`와 의존 파일을 함께 반영해 다시 점검해야 한다. 이번에는 staging을 수정하지 않았다.
5. 거절·시장반응·명시적 중요성 판단의 평가셋 공백은 이번 범위 밖이며 그대로다. 합성 정답50/50을 에이전트 정확도로 사용하지 않는다.

정확한 수정·추가 파일 전체 목록은 `changed_files.csv`, 수정 전 바이트는 `eval/revisions/20261114_v1_prepare/before/`, 허용 변경 해시는 그 폴더 `authorized_changes.json`에 있다. 원본CSV7개·actual_eda.html·팀원 코드는 수정하지 않았다. Git commit/push 미실행.
