# 골든셋 v1 마지막 재현성 오류 해결

2026-11-14. **READY_TO_COMMIT**. 실제 commit/push는 실행하지 않았다. 이는 일반 회귀의 재현성 준비 완료이며, 역사적 검사 전체 통과나 사람 최종 승인 완료를 의미하지 않는다.

## 1. 오류 원인과 확인

남은 오류는 `test_event_market_review.EventMarketReviewRegression.test_three_events_consistent_and_inputs_preserved`였다. 기존 `validate_review.py:135`에서 과거 manifest의 키를 `WORKSPACE / name`으로 해석하고, `review_revision.py:27`의 `path.relative_to(ROOT)`가 이를 현재 분리 저장소의 파일로 처리하려다 `ValueError`를 냈다.

과거 manifest 키는 `DArt-B_Finance_Team/eval/complete_general_golden.py` 같은 **과거 저장소 이름을 포함한 workspace 상대경로**였다. manifest에 드라이브 절대경로가 직접 하드코딩된 경우와 다르다. 이 키를 새 저장소의 상위 폴더에 붙이면 원래 개발자 저장소를 가리킬 수 있었다. 단순 문자열 치환이나 파일명만으로 동일성을 인정하지 않았다.

원본 `protected_inputs_sha256.json` 844항목은 수정하지 않았다. 추출 시 내부 840파일에 대해 실제 현재 바이트와 기존 역사적 replay의 기대 SHA를 모두 검증했다. 외부 4개 원본의 실제 전체 SHA도 기존 manifest와 일치했다. 따라서 이번에 관찰한 오류는 파일 내용 손상이 아니라 경로 재배치와 외부 입력 의존성이었다.

## 2. 경로 처리

`eval/portable_review_inputs.py`는 `__file__`에서 저장소 루트를 구한다. `path_bindings.json`은 원래 키·저장소 상대경로·현재 승인 변경 전 SHA·과거 기대 SHA를 구분한다. 실행 시 다음을 모두 검사한다.

1. 원본 manifest 자체의 SHA와 항목 집합 유지.
2. 경로가 저장소 내부에 있고 `..` 등 경로 이탈이 없는지.
3. 실제 현재 승인 변경을 되감은 파일 바이트와 매핑에 기록한 SHA의 일치.
4. 그 파일의 기존 역사적 replay 결과와 원본 기대 SHA의 일치.

파일 누락은 `FileNotFoundError`, 임의 매핑·해시 불일치는 검사 실패다. 현재 개발자 `C:/pythonstudy/...`를 경로 해석 코드에 넣지 않았다. 원래 키는 증거로 보존하되 filesystem 경로로 직접 실행하지 않는다.

수정한 검증 코드 3개의 원래 바이트는 새 `eval/revisions/20261114_portable_inputs/before/`에 저장했다. `portable_revision.py`가 실제 변경 전후 SHA를 확인해 이전 byte audit에 원래 바이트를 제공한다. 기존 revision과 기대 해시는 변경하지 않았다.

## 3. 외부 CSV와 최소 fixture

입력은 원래 저장소 상위 폴더에 있던 로컬 연구 CSV다. 원래 시장 원자료인지 조정·가공된 시세인지의 최초 생성 경로는 확인하지 못했다. 공식 KRX 시세로 새로 인증한 자료가 아니다. `actual_eda.html`과도 동일한 입력이라고 간주하지 않았다.

| 외부 파일 | 원래 행×열 | 기존 사용 | 내부 재현 입력 |
|---|---|---|---|
| `기업.csv` | 51×8 | 최초 3건 검수의 기업명·종목코드 일치 | 종목명·티커 3행 |
| `주가.csv` | 933×52 | 최초/후속 관측 종가 수익률·다음 거래일 | 종가 20셀 + 원래 거래일 933개 |
| `코스피_코스닥_지수.csv` | 933×3 | 같은 창 코스피 수익률 및 단순 차이 | 날짜·코스피 20행 |
| `기업별_재무정보.csv` | 711×16 | 과거 전체 파일 해시 확인만 사용 | 재무 값 추출 없음; 원본 해시 provenance만 보존 |

기능상 직접 참조하던 곳은 `event_market_review/validate_review.py`와 `eval/validate_review_update.py`다. 두 검증기가 이제 저장소 내부 `eval/fixtures/review_workspace_v1/selection.json`을 사용한다. 생성용 과거 스크립트와 역사적 원본 기록은 변경하지 않았다.

선택값·문자열·행 순서·원본 행 위치를 실제 원본과 대조했다. 가격을 새로 계산하거나 조정하지 않았다. 933개 날짜 전체를 보존해 부분 관측일 집합으로 다음 거래일을 잘못 판정하지 않는다. 현재 관측 20개와 기존 `eda_v1` 가격의 종목·날짜 겹침은 0개여서 가격 재사용 대상이 없었다.

fixture의 `manifest.json`은 네 원본 SHA·행/열·추출 기준·선택 SHA를, `path_bindings.json`은 840개 내부 경로의 동일성 검증을 기록한다. 데이터·메타데이터 전체는 약 0.44MB다. `build_inputs.py`는 실제 추출/원본 비교 방법을 기록한 일회성 생성 코드이며 일반 실행에서 외부 원본을 다시 읽지 않는다.

## 4. 검사 강도와 역사적 검사 분리

기존 일반 테스트 146개의 ID는 모두 유지했다. 기존 테스트에 skip을 추가하지 않았다. ID 대조는 `test_identity_comparison.json`에 있다. 날짜·귀속·반례·Decimal 수익률·증빙 해시 등 기존 기능 assertion을 삭제하지 않았다.

외부 원본 **전체 파일의 현재 해시** 확인은 과거 작업환경 감사다. 일반 검사는 고정 fixture 무결성 및 기록된 출처와 내부 840개 파일의 현재/과거 동일성을 검증한다. 외부 원본 전체가 지금도 존재하고 변경되지 않았다고 가장하지 않도록 일반 실행의 `original_inputs_unchanged`는 null이며, `input_verification`에 확인 범위를 명시한다.

`DARTB_RUN_HISTORICAL=1`에서는 여전히 외부 원본 4개를 실제 읽어 전체 기대 SHA와 비교한다. 추가한 역사적 테스트도 원본이 없거나 다르면 실패한다. 원본을 확인할 수 없는 상태를 통과로 숨기지 않는다.

신규 일반 테스트 5개는 fixture 범위·provenance, 다른 CWD, fixture 변조 거부, 매핑/경로 이탈/파일 누락 거부, 외부 fallback 부재를 확인한다. 신규 역사적 테스트 1개는 외부 원본 전체 SHA를 확인한다. 기존 171개를 유지하고 총 177개가 발견된다.

## 5. 분리 환경 검증

새 `v1_portable_isolation_20261114/windows`, `/lf` 아래에서 실행했다. 그 상위 디렉터리에 원본 CSV는 없으며 `actual_eda.html`도 두 저장소에 없다. CWD는 저장소 밖의 별도 디렉터리다. Python 3.14의 기존 가상환경을 재사용했고 의존성 설치는 하지 않았다. 실제 Linux OS 실행은 아니며 Windows에서 두 Git checkout 설정을 비교했다.

`portable_runner.py`와 child `sitecustomize.py`는 저장소 밖 CSV/JSON/HTML/ZIP/Python 프로젝트 파일의 open을 차단한다. 표준 라이브러리와 가상환경 패키지 경로는 런타임으로 허용한다. 원래 개발자 프로젝트 코드·원본 데이터는 허용된 입력으로 쓰지 않는다. 자식 프로세스에도 접근 감사를 적용했다.

| 실행 | 발견 | 일반 실행·통과 | 역사적 제외 | 실패/오류 | 감사 Python 프로세스 | 금지 입력 접근 시도 |
|---|---:|---:|---:|---:|---:|---:|
| Windows `core.autocrlf=true` | 177 | **151/151** | 26 | 0/0 | 6 | 0 |
| LF 기본 `core.autocrlf=false, core.eol=lf` | 177 | **151/151** | 26 | 0/0 | 6 | 0 |

증빙용 고정 바이트 경로는 기존 `.gitattributes`가 우선한다. LF 설정이라고 증빙을 강제로 LF로 바꾼 것은 아니다. 이번 추가 파일과 실제 수정 파일에는 `-text !eol`을 명시해 승인된 raw SHA를 보존했다. 원본 파일 일괄 변환·재정규화는 실행하지 않았다.

두 실행 모두 골든셋 50개/verified 50개 및 골든셋·규칙 원시 해시를 확인했다. 공식 증빙 160개 전체 경로·SHA 검사, 신규 경로 검사와 기존 CLI 회귀도 일반 suite에 포함되어 통과했다. 원본 HTML·외부 CSV·옛 개발자 저장소 없이 통과했으므로 마지막 재현성 차단은 해소됐다.

## 6. 역사적 결과

원래 작업 폴더에서 과거와 같은 attributes 문맥(`GIT_ATTR_SOURCE=HEAD`)으로 **26개 실행 / 실패 기록 20개**다. 기존 25개에 외부 전체 SHA 테스트 1개가 추가됐고 그 신규 검사는 통과했다. 일반 실행 결과와 합산하지 않았다.

README CRLF/LF, 과거 통합 보호 해시 및 index/승인 상태 시점 차이 등 이전 실패 기록은 남아 있다. 정확한 aggregate 원인 파일 미확정이라는 한계도 유지한다. 이를 숨기거나 과거 기대 해시를 바꾸지 않았다. 기록은 `historical_tests.txt`다. 일반 기능·정답 회귀가 실패한다는 증거와 구분한다.

## 7. 실제 파일 변경과 후보

기존 파일 수정은 `.gitattributes` 및 다음 검증 파일 3개뿐이다.

- `research/disclosure_features/event_market_review/validate_review.py`: 내부 fixture 및 SHA 기반 manifest 매핑, 검증 범위 메타데이터.
- `eval/validate_review_update.py`: 관측용 외부 시계열 대신 동일 값 fixture 조회.
- `eval/v1_revision.py`: 실제 portability 변경 전 바이트 replay 연결.

새 파일은 `portable_review_inputs.py`, `portable_revision.py`, `portable_runner.py`, `portable_access_guard.py`, `portable_bootstrap/sitecustomize.py`, `test_portable_review_inputs.py`, fixture 4개, 수정 전 revision과 변경 ledger, 이 보고 폴더의 생성/검증 코드·결과다. 정확한 목록은 `changed_files.csv`와 `commit_candidates_latest.csv`에 있다. 임시 index와 중간 baseline은 커밋 후보에서 제외했다.

최신 후보: **1091개 / 62499203바이트**. `candidate_latest.json`이 최종 tree와 파일 수·바이트를 기록한다. 기능 검증 tree에 최종 보고·로그만 추가했으며 검증된 코드·fixture·규칙의 blob을 다시 바꾸지 않았다.

## 8. 보존 및 결론

main HEAD `38ce7796be52543b39ad8c6dc14c9c0438977e11`, staging 324개, 원 index SHA `fcce9fda55529c69bb466d30e7c61bc8eaf29e5159c368ff2d84583bdfb4c5cb`를 보존했다. cached diff도 작업 전과 동일한 attributes 문맥에서 일치한다. 허용 변경 외의 기존 파일 바이트 변경은 없다(`preservation.json`).

골든셋·채점 규칙·score.py·원본 CSV 7개·외부 원본 CSV·팀원 src/EDA/CAR·원본 HTML·기존 역사적 원문 증빙은 변경하지 않았다. 중요성 승인/verified/사람 최종 검토 상태도 바꾸지 않았다. 이번 변경 전 실제 바이트만 새 revision에 보관했다.

**READY_TO_COMMIT — 일반 재현성 검증 완료, 역사적 실패는 명시적으로 유지. 실제 Git commit/push, HEAD 이동, index 변경은 미실행.**
