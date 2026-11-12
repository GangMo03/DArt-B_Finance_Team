# eval/ — 무엇이 정본이고 무엇이 작업 흔적인가

> 이 문서가 답하는 질문: `eval/`의 파일 중 어느 것을 믿고 쓰면 되고, 어느 것이 한 번 쓰고 남은 것인가? 파일을 옮기거나 고칠 때 무엇을 조심해야 하는가?

`eval/`은 35개 파일까지 불어나면서 정본과 작업 흔적이 섞였다. 폴더를 나누는 대신 **여기에 분류를 적는다** — 파일 경로가 코드와 해시 검증에 박혀 있어서 함부로 옮기면 깨지기 때문이다(아래 "옮길 때 주의" 참고).

## 1. 정본 — 이걸 쓰면 된다

| 파일 | 역할 |
|---|---|
| `golden_set.jsonl` | **골든셋 50문항**(검증 33). 평가의 기준 |
| `golden_set.example.jsonl` | 새 문항을 쓸 때 복사해 쓰는 형식 예시 |
| `scoring_rules.json` | 문항별 채점 규칙 |
| `score.py` | 규칙 채점기. 정확도·근거·숫자·거절·응답시간 + 직전 대비 변화표 |
| `validate_golden.py` | 골든셋 스키마·유형 배분·홀드아웃 분리 점검. **채점 전 필수** |
| `leakage_check.py` | 미래 정보 누수·분석 설계 점검. FAIL이면 종료코드 1 |
| `key_check.py` | 테이블 간 조인 키 정합성 점검 (ADR-013) |
| `data_paths.py` | 기록된 옛 경로 → 현재 경로 변환. 아래 "옮길 때 주의" 참고 |

## 2. 테스트

| 파일 | 대상 |
|---|---|
| `test_scoring.py` | 채점기 동작 21종 + 원본 데이터 무결성 |
| `test_fact_rules.py`, `test_fact_006_010_rules.py` | 개정된 fact 규칙 |

## 3. 구축·개정 스크립트 — 한 번 돌린 것이지만 지우면 안 된다

골든셋과 채점 규칙을 **어떻게 만들었는지**를 담고 있고, 일부는 테스트가 import한다. 재현성 기록이므로 보존한다.

| 파일 | 한 일 | 비고 |
|---|---|---|
| `build_golden.py` | 골든셋 초기 구축 | |
| `fetch_golden_sources.py` | 근거 원문 수집 | |
| `complete_general_golden.py` | 일반 문항 13개 보강 | **`test_scoring.py`가 import** — 라이브러리 취급 |
| `create_scoring_rules.py` | 채점 규칙 생성 | |
| `revise_fact_rules.py`, `revise_fact_006_010_rules.py` | fact 규칙 개정 | |
| `reverify_golden.py` | 근거 재검증 | |
| `audit_scoring.py` | 채점 감사 | |
| `inspect_classification_review.py` | 유형 라벨 검수 확인 | |

## 4. 산출물·기록

| 경로 | 내용 |
|---|---|
| `results/` | 평가 결과. 날짜별로 쌓는다 |
| `revisions/` | 개정 시점 스냅샷(원본 보존·해시 목록). **수정하지 않는다** |
| `audit/` | 날짜 박힌 검증 산출물. 코드가 참조하지 않는 것만 여기로 내렸다 |
| `classification_review/` | 공시 유형 라벨 검수 자료 |
| 루트의 나머지 json·md | `general_completion_*`, `golden_*`, `scoring_*` 등은 **코드가 경로로 읽고 쓴다.** 옮기려면 참조부터 고쳐야 한다 |

## 5. 옮길 때 주의 — 이미 두 번 깨졌다

이 폴더에는 **파일 내용의 SHA256을 고정해 두고 검사하는 장치**가 있다(`revisions/*/protected_sha256.json`). 바뀌면 안 되는 입력(혁진 님 피처 산출물 등)을 지키려는 것인데, 두 번 사고가 났다.

1. **2026-11-09 스냅샷이 `score.py`를 함께 묶었다.** 이후 승인된 채점 규칙 개정(11-11)으로 `score.py`가 바뀌자 무관한 테스트가 깨졌고, **그 조기 중단이 뒤의 실패 4건을 가렸다.** → 작업 파일은 해시 대신 동작으로 지키도록 고쳤다(`complete_general_golden.verify_current`의 `MUTABLE`).
2. **구조 정리(06e0e77)가 `research/disclosure_features/README.txt`를 편집했다.** 그 파일도 해시 보호 대상이라 지금도 깨져 있다.

그래서 규칙은 이렇다.

- **해시 보호 대상은 "한 번 확정되면 변하지 않는 입력"에만 적용한다.** 작업 파일(`score.py`·`golden_set.jsonl`·`scoring_rules.json`)은 동작 테스트가 지킨다.
- 파일을 옮기면 `data_paths.resolve_recorded_path`에 매핑을 추가한다. `공시피처20개/` → `research/disclosure_features/` 이동 때 쓴 방식이다.
- **`revisions/` 안은 건드리지 않는다.** 과거 기록이다.
- 옮기기 전에 `grep -rl "<파일명>" eval/*.py src` 로 참조를 먼저 확인한다.

## 6. 지금 알려진 실패 (2026-11-12)

`python eval/test_scoring.py` 기준 5건이 실패한다. **전부 근거 원문 해시 불일치**이고, 위 1번 수정으로 조기 중단이 풀리면서 드러났다.

| 실패 | 내용 |
|---|---|
| `fact-004`, `list-003`, `chg-005`, `list-004` | 문항의 `evidence.source_sha256`과 저장된 원문 blob이 다르다 |
| `공시피처20개/README.txt` | 구조 정리(06e0e77) 때 편집돼 보호 해시와 다르다 |

**해시를 현재 값으로 다시 고정해 덮지 말 것.** 그러면 검사가 "지금 상태가 지금 상태와 같다"는 동어반복이 된다. 원문이 왜 달라졌는지(재수집인지 편집인지) 확인하고, 정당한 변경이면 개정 스냅샷을 새로 만들어 기록해야 한다. 담당: 골든셋 작성자.
