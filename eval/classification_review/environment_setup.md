# DART 수집 환경 준비 결과

2026-11-09. 이전 `execution_status.md`의 패키지 누락 문제를 해결했다. **가상환경과 기업 입력은 준비 완료, 실제 수집 및 100건 원문 검수는 API 키 입력 대기다.** 이전 실패 기록은 이력으로 보존했다.

## 수행 및 검증

- 기존 프로젝트·상위 폴더에 가상환경을 찾지 못해 프로젝트 루트에 `.venv`를 생성했다. Python 3.14. 기존 `.gitignore`가 `.venv/`를 제외한다.
- 기존 `requirements.txt` 전체를 해당 가상환경에 설치했다. 최초 설치는 샌드박스의 네트워크 제한(WinError 10013)으로 실패했으나 허용된 네트워크 실행으로 재시도해 종료코드 0으로 완료했다. 의존성 파일은 변경하지 않았다.
- `pandas=3.1.1`, `requests=2.34.2` import 성공. 나머지 직접 의존성 numpy·scipy·urllib3·lxml·FinanceDataReader·statsmodels도 import 성공. `pip check`: `No broken requirements found.`
- 기존 수집기의 `--help` 종료코드 0. API 키를 제외한 테스트 실행은 import 오류 없이 실제 키 검사까지 도달했으며, `DART_API_KEY` 설정 필요 메시지와 종료코드 1을 확인했다. 실제 키 유효성이나 API 통신 성공을 확인한 것은 아니다.
- `run_collection_secure.ps1` PowerShell 구문 검사 오류 0건. 키 입력과 실제 통신을 포함한 종단 실행은 키 미제공으로 수행하지 않았다.
- 기존 `기업.csv` 51개 기업을 `collection_data/meta/universe.csv`에 별도로 복사했다. 기업 순서·구성·DART 고유번호를 보존하고, 종목코드만 6자리로 앞자리 0을 복원했다. 코드 형식 및 고유 기업 코드 검사를 통과했다. 분류 규칙과 기업 선정 알고리즘은 변경하지 않았다.
- 이전 인벤토리의 골든셋·채점기·분류 코드·원본 CSV 등 보호 대상 실행 전후 SHA-256 일치. CAR 계산·분석 및 파일 변경은 수행하지 않았다.

상세 검증은 `environment_validation.json`, 설치된 패키지 버전은 `environment_packages.txt`에 있다. 이전 `collection_attempt.json`은 패키지 설치 전 실패 기록이므로 현재 환경 상태와 구별한다.

## 안전한 키 입력 및 실행

수집기는 환경변수 **`DART_API_KEY`**를 읽는다. 기존 `--key` 옵션도 있지만 명령줄·히스토리에 키를 남기지 않기 위해 사용하지 않는다. 키를 코드, `.env`, 로그, Git 또는 대화에 저장할 필요가 없다.

프로젝트 루트의 로컬 PowerShell에서 다음 명령을 실행한다. 입력 프롬프트에는 키가 표시되지 않는다. 실행 스크립트는 현재 프로세스에서만 키를 환경변수로 전달하고, 성공·실패와 관계없이 종료 시 이전 환경변수 상태를 복원한다. 사용자·시스템 환경변수를 영구 설정하지 않는다. 실행 정책 변경도 아래 PowerShell 프로세스에만 적용된다.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\eval\classification_review\run_collection_secure.ps1
```

스크립트가 사용하는 실제 수집 명령은 다음과 같다. 가상환경 활성화 없이 해당 Python을 직접 사용한다.

```powershell
.\.venv\Scripts\python.exe .\src\pipeline\dart_collect.py filings --out .\eval\classification_review\collection_data --start 20230101 --end 20261031
.\.venv\Scripts\python.exe .\src\pipeline\dart_collect.py summary --out .\eval\classification_review\collection_data --start 20230101 --end 20261031 --n-corps 51
```

기존 기본 분류 groups를 유지한다. 제외·기타도 보존하는 `meta/filings_all.csv` 및 선택된 공시의 `meta/filings_selected.csv`, 규칙을 포함한 `manifest.json`이 성공 시 생성된다. `all` 단계는 실행하지 않는다. 키를 입력해 목록 수집을 완료한 뒤에는 제외·기타를 포함해 서로 다른 접수번호 100건을 선정하고 공식 원문을 독립 대조해야 한다. 목록 수집만으로 검수 완료가 되지는 않는다.

새 파일: `prepare_collection_environment.py`, `run_collection_secure.ps1`, `environment_validation.json`, `environment_packages.txt`, 이 문서 및 `collection_data/meta/universe.csv`. `.venv` 이외의 기존 프로그램·골든셋·원본 CSV는 수정하지 않았다.
