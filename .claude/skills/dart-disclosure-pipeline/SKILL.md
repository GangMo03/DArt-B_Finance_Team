---
name: dart-disclosure-pipeline
description: "OpenDART 공시 데이터 파이프라인 방법론. 공시 수집(dart_collect.py: 기업 선정·공시 목록·원문 ZIP·재무 API·대량보유), 원문 XML 파싱(dart_parse.py: 섹션·표·병합셀·단위·청크), 파싱 정확도 검증(validate), 정정공시 연결, 이벤트 테이블 생성, 검색 색인(BM25+임베딩) 구축과 검색 품질 측정 작업에 반드시 사용. DART, 공시 수집, 파싱, XML, 표 추출, 청킹, 색인, 검색 품질, 접수번호 관련 작업이면 이 스킬."
---

# DART Disclosure Pipeline — 공시 데이터 파이프라인

공시 원문 → 분석·검색 가능한 테이블까지의 표준 공정. 이 학회는 데이터 분석 학회이므로 이 공정의 정확도와 재현성이 발표의 핵심 기여다.

## 1. 수집 (`src/pipeline/dart_collect.py`)

```bash
python src/pipeline/dart_collect.py all --limit-corps 2 --out <시험폴더>   # 먼저 시험
python src/pipeline/dart_collect.py all --out <데이터폴더>                 # 본 수집
```

- 단계: universe → filings → docs → fin → major → summary. 중단돼도 같은 명령으로 이어진다.
- universe 후 `meta/universe_candidates.csv`의 "확인 필요" 행(지주사 등)을 사람이 검토한다. 틀리면 `--include-codes/--exclude-codes`로 고정 후 이후 단계를 다시 실행.
- 수집 범위·제외 규칙은 CLAUDE.md와 `src/pipeline/README.md`. 범위를 바꾸면 manifest.json과 CLAUDE.md를 같이 갱신한다(재현성).
- 공시 목록(`filings_all.csv`)은 모든 유형을 저장하므로, 원문을 안 받은 유형도 나중에 `CATEGORY_RULES`만 고쳐 추가 수집할 수 있다.

## 2. 파싱 (`src/pipeline/dart_parse.py`)

```bash
python src/pipeline/dart_parse.py parse --data <데이터폴더> --workers 4
python src/pipeline/dart_parse.py validate --data <데이터폴더>
python src/pipeline/dart_parse.py inspect --data <데이터폴더> --rcept <접수번호>
```

- 결과: `parsed/sections.jsonl`(섹션 경로·본문), `tables.jsonl`(병합 셀 펼친 2차원 표·단위·배수), `chunks.jsonl`(검색용), `docs_index.csv`(공시별 상태)
- **실제 원문 구조는 `references/dart-xml-structure.md`를 먼저 읽는다.** 파서는 재현 샘플로만 검증됐으므로 첫 실데이터 실행 후 규칙을 다듬어야 한다.
- 개선 루프: `docs_index.csv`의 status≠ok, `validation.csv`의 불일치·파싱_없음 → `inspect`로 원인 확인 → 원인 유형별로 규칙을 일반화 → `parse --redo` → validate 일치율 전후 비교를 `research/{날짜}_parsing_report.md`에 누적
- 실패 원인 분류: 표 구조(다단 헤더·병합) / 단위 누락·혼재 / 계정명 변형 / 인코딩·깨진 XML / 첨부 구조 / 연결·별도 혼동

## 3. 이벤트 테이블

수시공시를 market-event-analyst가 바로 쓸 수 있는 형태로 만든다. 스키마:

| 컬럼 | 설명 |
|---|---|
| rcept_no, corp_code, stock_code | 문자열 |
| rcept_dt | 공시일 (event_date는 분석 쪽에서 거래일 달력으로 계산) |
| category | dart_collect의 분류 (공급계약, 시설투자, 자기주식 …) |
| is_correction, chain_root | 정정 여부, 원공시 접수번호 |
| 규모 피처 | 유형별 정의는 finance-domain-expert의 피처 정의서(`disclosure-feature-design`) |
| same_day_n | 같은 기업 같은 날 다른 공시 수 (겹침 판단용) |

- **정정공시는 기본적으로 원공시의 이벤트로 합친다.** 정정 자체를 이벤트로 볼지는 연구 질문에 따라 다르므로 `is_correction`으로 분리 가능하게만 둔다.
- 정정 체인: 제목 태그(`[기재정정]` 등) + 같은 기업·같은 base_name을 1차 연결하고, 원문 안의 "정정 대상 공시"(원공시 접수번호·제출일) 정보로 확정한다.
- **체인 정확도를 숫자로 보고한다** (표본 추출 20~30건을 원문으로 확인). 에이전트의 정정 비교 기능(`disclosure-agent-dev` 3절)이 이 체인 위에 서 있어서, 체인이 틀리면 엉뚱한 두 공시를 나란히 보여준다. 표본 내 정정공시 건수도 함께 알린다 — 건수가 적으면 그 기능은 시연용으로만 쓴다.

## 4. 검색 색인 (에이전트용)

- **하이브리드 기본**: BM25(정확 매칭: "자기주식", "2025년 3분기", 종목명) + 임베딩(표현 다양성). 결합은 RRF로 시작하고, BM25 단독 대비 성능으로 채택 여부를 판단한다.
- 한국어 BM25는 형태소 분석기(kiwipiepy 등)로 토큰화한다. 조사가 붙은 채로 색인하면 정확 매칭이 깨진다.
- **메타데이터 필터 먼저**: 질문에 기업·기간·공시유형이 있으면 검색 전에 거른다. 50개 기업 공시가 섞인 상태에서 의미 검색만 하면 다른 회사 공시가 섞여 나온다.
- 표는 행 단위로 찢지 않는다. 표 청크에 캡션·단위·섹션 경로를 같이 넣는다 (dart_parse가 이미 이렇게 만든다).
- 인터페이스 계약(변경 시 agent-architect와 사전 합의):
  ```python
  def search(query: str, top_k: int = 5, filters: dict | None = None) -> list[dict]
  # 반환: {chunk_id, rcept_no, corp_name, report_nm, rcept_dt, section_path, kind, text, score}
  # filters 예: {"stock_code": "005930", "rcept_dt_from": "20250101", "category": ["사업보고서"]}
  ```
- 검색 품질: 골든셋 질문별 정답 청크(또는 정답 rcept_no)를 라벨링해 recall@5·MRR 측정, `eval/retrieval_metrics.md`에 변경사항과 짝지어 누적. 50쌍 확보 전에는 파라미터를 튜닝하지 않는다(소표본 과적합).

## 원칙

- **원본 불변**: raw/ ZIP·API 응답은 수정 금지. 가공은 parsed/·processed/에.
- **숫자로 보고**: 수집 건수, 실패율, validate 일치율, recall@k를 항상 함께 적는다.
- **판단은 회부**: 공시 유형 해석·회계 판단은 finance-domain-expert에, 분석 설계 판단은 market-event-analyst에.
- **키는 문자열**: corp_code·stock_code·rcept_no를 숫자로 읽으면 앞자리 0이 사라져 조인이 조용히 깨진다.

## References

- `references/dart-xml-structure.md` — DART 원문 XML 구조, 자주 깨지는 패턴, 파서 확장 포인트. 파서를 고치기 전에 읽기.
