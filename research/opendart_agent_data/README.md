# DArtB OpenDART 에이전트 데이터

기존 33개 유형의 라벨·파싱 결과와 Opus에서 추가 채택된 603건을 하나로 합쳤다. 이전 릴리스의 `REVIEW` 654건 중 603건을 새 라벨과 파싱 결과로 교체했다. 최종 보류 51건을 제외한 **19,178건**이 접수번호마다 한 줄씩 들어 있다.

| 파싱 상태 | 공시 수 | 사용 가능한 자료 |
| --- | ---: | --- |
| `parsed` | 15,610 | 유형별 필드가 하나 이상 있으며 값·단위·원문 근거를 확인할 수 있음 |
| `context_only` | 193 | 라벨과 제목·본문 발췌 등의 근거 |
| `needs_source_or_parser` | 3,375 | 라벨, 공시 정보, 원문 링크 |
| 합계 | 19,178 | 33개 파싱 유형 |

33개 유형 전체의 접수번호와 유형명을 최종 분류표와 대조했다. 기존 18,575건의 파싱 레코드는 그대로 유지했다. 추가 채택 603건의 결과에서 477건은 유형별 필드를, 126건은 제목·본문 등 원문 근거를 담고 있다.

## 조회 데이터 준비

팀 공유 배포 ZIP에서 `results/` 폴더를 가져와 이 README와 같은 폴더에 둔다. `data/parser_schema.json`은 저장소에 포함되어 있다. 조회 규칙은 `AGENTS.md`에 있다.

## 조회

이 폴더에서 실행한다. Python 표준 라이브러리로 읽을 수 있다.

```sh
python lookup.py --receipt 20260428800008
python lookup.py --family COMMERCIAL_CONTRACT --parsed-only --field amount --limit 3
```

`lookup.py`의 출력은 JSONL이다. 팀 애플리케이션에서 파일을 직접 읽으려면 같은 폴더의 `lookup.py`에서 `iter_filings()`를 가져오거나 Python의 `gzip.open(..., "rt", encoding="utf-8")`으로 읽는다. 유형은 `parser_family`, 세부 유형은 `event_subtype`, 사건 방향은 `event_direction`으로 확인한다.

## 검증·공유 파일

| 경로 | 내용 |
| --- | --- |
| `results/filings.csv` | 접수번호별 공시 색인, 유형, 상태와 DART 링크 |
| `results/fields.csv.gz` | 추출 필드와 근거를 한 값에 한 행씩 정리 |
| `results/type_coverage.csv` | 33개 유형별 기존 건수, 추가 건수, 통합 파싱 상태 |
| `results/summary.json` | 투입 파일 및 건수 검증 요약 |

공시별 실제 수치를 사용하기 전 필요한 필드, 단위, 정정 시점 정보가 있는지 확인한다. CSV의 `rcept_no` 등 식별자는 텍스트 형식으로 불러오는 것을 권장한다.
