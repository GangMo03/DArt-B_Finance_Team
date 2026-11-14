# EDA 최소 고정 입력

이 문서가 답하는 질문: 일반 회귀검사에 실제 EDA HTML 전체가 필요한가?

원본 `actual_eda.html`은 변경하지 않았다. `manifest.json`에 원본 SHA-256, 선택 행과 가격의 원래 위치, 추출 기준 및 생성 방법을 기록했다.

- `selection.json`: 원본 순서의 공시81행, 가격108행, 관련 metadata, 기업목록·설정·열 정의·cutoff.
- 전체 receipt 목록26,124개는 특정 계약의 **부재**를 검증하기 위해 보존했다. 전처리·CAR 재계산은 하지 않았다.
- `apply_v1.py`의 추출 로직을 사용했다. 이 스크립트는 일회성 상태 수정도 포함하므로 기존 작업에 다시 실행하지 않는다.
- 독립적인 원본 대조: `python eval/verify_eda_fixture_origin.py`. 원본 HTML이 있을 때만 실행하며 해시·선택 값·정렬·메타데이터를 직접 비교한다.
- 일반 회귀: `python eval/run_tests.py --without-eda`. 원본 파일을 실제로 옮기거나 지우지 않고 해당 HTML 읽기를 차단해 검사한다.

일반 검사에서 fixture의 해시와 값만 검증한다. 원본 HTML이 없는 실행을 원본의 최신 바이트를 다시 검증한 것이라고 설명하지 않는다. 원본 SHA는 추출 시 확인한 출처 이력이다.
