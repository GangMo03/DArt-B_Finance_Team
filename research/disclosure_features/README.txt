공시·뉴스 AI 에이전트 검증용 CSV 패키지

원본: 공시유형별_피처정의서_정답샘플20건.xlsx (사용자와 앞서 작성한 6개 시트)
인코딩: UTF-8 BOM (utf-8-sig, 엑셀 한글 호환)

feature_dictionary.csv: 피처 명세 47행
event_master.csv: 경제적 사건 20행 (한 사건 = 한 행)
information_history.csv: 공개 이력 72행, information_id를 추가함
golden_samples.csv: 정보 공개 이력의 당시 공개 피처/값 문자열에서 키=값을 분리한 장문형 정답 후보. 원문 독립 대조가 끝났다는 의미는 아님.
golden_events_20.csv: 20개 사건의 대표 추출값을 한 줄씩 보존한 리뷰용 표
validation_issues.csv: 이슈/조건부 판단
validation_rules.csv: 누락/시점/중복 처리 규칙

연결: event_master.event_id (사건 ID) = information_history.event_id (사건 ID) = golden_samples.event_id
        information_history.information_id = golden_samples.information_id
고려사항: 72개 공개 이력이 곧 72개의 독립 사건은 아님. 원본 상태가 '미검증'이거나 링크가 누락된 경우 정답으로 단정하면 안 됨.
미공개·추정·불확실한 값은 0으로 대체하지 말 것. 장후 발표는 다음 거래일 기준.
주가 수익률 CSV는 이번 XLSX의 6개 시트에 포함되지 않았으므로 새로 생성하지 않음.
