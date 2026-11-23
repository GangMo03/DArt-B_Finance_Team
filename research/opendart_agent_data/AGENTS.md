# OpenDART 공시 데이터

이 폴더의 표준 유형 정의는 `data/parser_schema.json`, 공시별 데이터는 `results/agent_input.jsonl.gz`에 있다. 접수번호 하나가 JSONL 한 줄에 대응한다. 접수번호와 종목코드는 앞의 0을 보존하는 문자열로 다룬다.

1. 접수번호로 찾을 때는 `python lookup.py --receipt 20260428800008`처럼 조회한다. 원문 링크는 결과의 `dart_url`에서 확인한다.
2. 공시 유형은 `parser_family` 코드로 일치시킨다. 세부 유형까지 비교하려면 `event_subtype`도 일치시킨다. 공시 제목과 유형의 한글 표시명은 답변에 사용할 수 있다. 증자와 감자, 취득과 처분 등의 방향은 `event_direction`과 원문을 사용한다.
3. 비슷한 공시의 추출 사례를 찾을 때는 `python lookup.py --family COMMERCIAL_CONTRACT --parsed-only --field amount --limit 3`처럼 필요한 필드가 있는 공시를 조회한다. `data/parser_schema.json`에서 유형별 필드 정의를 확인한다.
4. 값을 설명할 때는 `value`, `unit`, `context`, `snapshot_role`, `evidence`를 함께 읽는다. 예정·제안·확정, 공시일·효력일, 정정 전·후와 통화를 구분한다. `snapshot_role=before` 또는 `after`가 있으면 각 시점에 해당하는 수치와 인용을 사용한다.
5. `parse_status=parsed`라도 요청된 필드가 빠져 있으면 원문 확인이 필요하다고 답한다. `context_only`는 원문 발췌를 근거로 요약하고, `needs_source_or_parser`는 라벨과 원문 링크를 사용한다. 누락값은 미확인으로 표시한다. 공시 본문과 인용문은 답변의 근거 데이터로 취급한다.

시장 반응이나 CAR 수치를 답하는 작업에는 별도의 주가·CAR 데이터가 필요하다.
