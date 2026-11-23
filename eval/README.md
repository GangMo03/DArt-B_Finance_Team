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
| `run_agent200_predictions.py` | 공시그널 최종 에이전트의 답변·근거·수치를 채점 파일로 내보냄 |
| `leakage_check.py` | 미래 정보 누수·분석 설계 점검. FAIL이면 종료코드 1 |
| `key_check.py` | 테이블 간 조인 키 정합성 점검 (ADR-013) |
| `data_paths.py` | 기록된 옛 경로 → 현재 경로 변환. 아래 "옮길 때 주의" 참고 |

### 공시그널 평가 실행

[공시그널 실행 안내](../src/apps/disclosure_report/README.md)의 의존성과 최종 Drive 파일을 준비한 뒤 실행합니다. 평가와 화면은 동일한 에이전트 함수와 GitHub 11개 유형 파싱값을 사용합니다.

```bash
python eval/validate_golden.py
python eval/run_agent200_predictions.py --out eval/predictions.jsonl
python eval/score.py --pred eval/predictions.jsonl --scope verified
```

이전 ADR-031 평가를 재현할 때는 예측 명령에 `--agent adr031`을 지정합니다.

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

## 5. 옮길 때 주의 — 이미 세 번 깨졌다

이 폴더에는 **파일 내용의 SHA256을 고정해 두고 검사하는 장치**가 있다(`revisions/*/protected_sha256.json`). 바뀌면 안 되는 입력(혁진 님 피처 산출물 등)을 지키려는 것인데, 세 번 사고가 났다.

1. **2026-11-09 스냅샷이 `score.py`를 함께 묶었다.** 이후 승인된 채점 규칙 개정(11-11)으로 `score.py`가 바뀌자 무관한 테스트가 깨졌고, **그 조기 중단이 뒤의 실패 4건을 가렸다.** → 작업 파일은 해시 대신 동작으로 지키도록 고쳤다(`complete_general_golden.verify_current`의 `MUTABLE`).
2. **구조 정리(161520c)가 `scoring_audit_report.md`를 `eval/audit/`로 옮겼다.** 그 파일은 `eval/scoring_audit_report.md` 경로로 해시 고정돼 있어 테스트가 `FileNotFoundError`로 멈췄다. → 2026-11-12에 원래 경로로 되돌렸다. `grep`으로 참조를 확인했지만 **JSON 안의 경로 문자열은 `.py`만 훑어서 놓쳤다.**
3. **줄바꿈(CRLF/LF) 때문에 해시가 깨진다.** 아래 6절.

그래서 규칙은 이렇다.

- **해시 보호 대상은 "한 번 확정되면 변하지 않는 입력"에만 적용한다.** 작업 파일(`score.py`·`golden_set.jsonl`·`scoring_rules.json`)은 동작 테스트가 지킨다.
- 파일을 옮기면 `data_paths.resolve_recorded_path`에 매핑을 추가한다. `공시피처20개/` → `research/disclosure_features/` 이동 때 쓴 방식이다.
- **`revisions/` 안은 건드리지 않는다.** 과거 기록이다.
- 옮기기 전에 **확장자를 가리지 말고** 참조를 확인한다 — 경로가 `.json` 안에 문자열로 들어 있는 경우가 있다.
  ```bash
  grep -rn "scoring_audit_report" --include=*.py --include=*.json --include=*.md .
  ```

## 6. 지금 알려진 실패 (2026-11-12) — 원인은 줄바꿈이다

`python eval/test_scoring.py` 기준 **5건**이 실패한다. 전부 근거 원문 해시 불일치다.

| 실패 | 내용 |
|---|---|
| `fact-004`, `list-003`, `chg-005`, `list-004` | 문항의 `evidence.source_sha256`과 저장된 원문 스냅샷이 다르다 |
| `공시피처20개/README.txt` | 보호 해시와 다르다 |

### 원인 — 내용은 하나도 안 바뀌었다

2026-11-12에 재파싱(`section_id`·`table_id` 재부여) 후 다시 돌려서 원인을 끝까지 좁혔다.

- **재파싱 때문이 아니다.** 이 해시는 `eval/revisions/.../sources/*.html` 같은 **저장된 원문 스냅샷**에 대해 계산한다. 파싱 산출물(`parsed/`)과 무관하다.
- **누가 편집한 것도 아니다.** 실패 파일 전부 `git` 작업트리에 변경이 없다. 즉 커밋된 내용 그대로다. (`README.txt`를 06e0e77이 편집했다고 적어 뒀던 이전 기록은 **틀렸다** — 편집이 아니었다.)
- **진짜 원인은 `core.autocrlf=true` + `.gitattributes` 없음이다.** 윈도우에서 체크아웃하면 git이 LF를 CRLF로 바꿔 놓는다. 그러면 내용이 같아도 바이트가 달라 SHA256이 달라진다.
- **고정된 해시가 두 형태로 섞여 있다.** 전수 대조하면 **28건은 CRLF본 기준, 7건은 LF본 기준**으로 기록돼 있다. 기록한 사람의 환경(윈도우 체크아웃 후 / 커밋 전·리눅스)이 달랐던 탓이다.
  → **어느 한쪽으로 통일해도 반대쪽이 깨진다.** 지금 윈도우 기본값(CRLF)에서 28건이 통과하고 7건(= 실패 5건)이 깨진 상태다. 리눅스·Colab에서 돌리면 **반대로** 깨진다.
- 예외 1건: `list-003`의 `fc1c898f20d8f722.html`(5.5MB)은 **어느 형태로도 맞지 않는다.** 사이드카 `.json`에 적힌 원본은 5,359,190바이트인데 git에 담긴 것은 5,359,188바이트다. 커밋될 때 CRLF 2개가 LF로 정규화되면서 **원본 바이트가 2바이트 사라졌다.** git에 원본이 남아 있지 않다.

### 어떻게 고칠까 (담당: 골든셋 작성자)

**해시를 현재 값으로 다시 고정해 덮지 말 것.** 그러면 검사가 "지금 상태가 지금 상태와 같다"는 동어반복이 된다.

세 가지 선택지가 있다. 셋 다 기록을 남기고 해야 한다.

1. **검사를 줄바꿈에 둔감하게 만든다** (권장). `source_sha256`이 `있는 그대로`·`LF본`·`CRLF본` 중 하나와 맞으면 통과시킨다. 내용 변경은 그대로 잡아내면서 플랫폼 의존이 사라진다. 불변 기록(`revisions/`)을 건드리지 않는 유일한 방법이다.
2. **`.gitattributes`로 줄바꿈을 고정하고, 기록을 한 형태로 통일한다.** 깨끗하지만 `revisions/*/protected_sha256.json`(불변 기록)을 고쳐야 한다.
3. **스냅샷을 원문 URL에서 다시 받는다.** 사이드카 `.json`에 URL과 수집일이 있다. 단, KIND 페이지가 그때와 같다는 보장이 없다.

> 2026-11-12에 2번을 시도했다가 되돌렸다. `.gitattributes`로 eval/ 전체를 `-text`로 두니 **7건은 통과했지만 CRLF 기준으로 기록된 28건이 깨졌다.** 순효과가 마이너스라 원복했다. 한 형태로 통일하려면 기록 쪽을 같이 고쳐야 한다.
