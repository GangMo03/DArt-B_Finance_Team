# fact-001~007 누적 검수와 한국전력 사례 교체

2026-11-12. `../current_review.json`이 이 폴더를 가리킨다. 기존 3건 패키지의 CSV·입력·검증 기록은 보존했다. 이 폴더는 동일 스키마를 확장한 **현재 조회본**이며 기존 표와 합쳐 중복 집계하지 않는다.

| 파일 | 단위 / 키 | 내용 |
|---|---|---|
| event_market_review.csv | 사건 검수 / review_id | EV01·02·05 재사용, EV09·10·11 및 신규 EV21 추가: 총 7건 |
| publication_timeline.csv | 공개 단계 / stage_id | 보도·미확정·확정·집행·시행일을 분리. 공개일을 모르는 집행/시행일은 occurrence_date만 기록 |
| market_observations.csv | 관측 구간 / observation_id | 기존 5개와 신규 8개. 같은 창의 종가/코스피 수익률 차이, CAR 아님 |
| evidence_registry.csv | 근거 / evidence_id | 사용자 검수, 기존 기록, 저장 공식 본문 직접 확인을 구분 |
| active_event_mapping.csv | 전체 사건 등록부 / event_id | 원본 20건+EV21=21행, EV14만 비활성 |
| active_events.csv | 분석 활성 사건 / event_id | 20행/20기업. EV14 대신 동일 기업 한국전력의 EV21 포함 |
| event_registry_additions.csv | 신규 사건 / event_id | EV21 산업용 전기요금 정책. 기존 EV14 체코 원전 사건 덮어쓰기 없음 |
| information_registry_additions.csv | 신규 이력 / information_id | EV21-I01=10-23 발표, EV21-I02=10-24 시행(새 공개 아님) |
| user_review_claims.json | 이번 사용자 검수 주장 | 수익률·시각·동시 사건을 독립 검증 상태와 분리 |
| policy_sources/ | 공식 정책 원문 | 2024-10-23 한국전력 제공 정책브리핑 HTML·SHA-256, 새 정답 9.7%/10-24 확인 |
| validation_results.json / review_report.md | 실행 결과 / 보고서 | 현재 정합성·전체 테스트·변경 파일·미해결 사항 |

## 승인 범위와 출처

`human_materiality_approved=YES`는 사용자 **경제적 중요성** 승인이다. `human_final_answer_review_status=PENDING`과 원문 검증 상태는 별도다. 음의 주가 반응으로 중요성을 낮추지 않는다. fact-008~010의 중요성은 승인되지 않았으며 매핑에서도 `PENDING`이다. 골든셋의 기존 정답·규칙은 그대로다.

NAVER는 EV09로 연결됐다. 저장 공정공시에서 향후 3년 매년 발행주식수 1% 소각 계획을 읽었다. 기사 08:08은 접근 실패로 재검증하지 못했고 거래량 2.26배는 원자료 미확보다. 실적·AI 발표와 혼재한다.

KT는 EV10의 구체적 신탁 집행 결정이다. 2026-02-10 결정과 03-10 시작·09-09 종료를 분리한다. 과거 CSV는 2024-11 계획을 기록하지만 이번 신탁 근거에는 2025-11-11 계획 참조도 있어, 원래 계획과의 연결 전체를 확정하지 않았다. 실적·배당 영향 역시 미확정이다.

SK이노베이션은 EV11이다. 06-20 선행 보도, 07-17 장후 합병결정, 07-18 정규장 반응을 분리한다. **07-17 +5.65%는 장후 공시 이후 반응이 아니다.** 해당 관측의 reaction_phase를 `BEFORE_AFTER_HOURS_FORMAL_ANNOUNCEMENT`로 기록했다. 정확한 장후 시각과 SK온 재편 영향은 추가 확인이 필요하다.

EV01 기존 선행 보도와 같은 계약인지, EV05 사용자/로컬 가격 기준 차이는 계속 미해결이다. 원래 3건의 개별 필드는 덮어쓰지 않고 fact_id와 승인 범위 등 보충 열만 추가했다.

## 한국전력 교체와 채점

fact-007만 새 요금 질문으로 교체했으며 50문항을 유지했다. 기존 질문·정답·규칙과 원래 EV14 연결은 `eval/revisions/20261112_review_update/before/`에 보존했다. 원본 CSV 7개와 EV14의 정보·피처 이력, EV14를 참조하는 거절 문항도 수정하지 않았다. 분석에서 EV14를 제외하려면 **active_events.csv를 명시적으로 사용해야 한다**. 팀원 파이프라인에 자동 적용하지 않았다.

공식 [정책브리핑](https://www.korea.kr/news/policyNewsView.do?newsId=148935391)에서 질문 전체(산업용 평균 9.7%, 10-24 적용)를 새로 대조했다. 새 verified=true는 이전 문항에서 승계한 값이 아니다. 원문 파일·새 확인일·확인자가 별도 기록돼 있다. 사용자 중요성 승인과 사람의 최종 정답 검수 완료는 동일하지 않다.

원천은 정부·한국전력 정책 발표이며 DART/KIND 문서가 아니다. 식별번호를 임의 생성하지 않았다. 현행 `must_cite` 스키마는 14자리 번호만 지원해 빈 배열을 쓰고 공식 URL은 evidence에 기록했다. **기존 score.py는 정책 URL을 인용 형식 위반으로 판정해 citations에 그 URL을 제출하면 incorrect가 된다.** 이번 작업에서는 score.py를 보존했다. 따라서 새 문항의 자동 채점은 답변 의미만 평가하며, 정책 근거 인용의 자동 평가는 아직 지원하지 않는다. 실제 에이전트 평가에는 별도 인용 검토 또는 후속 채점기 수정이 필요하다. 금액 4.7조원은 추정 증수이며 실현 수익이나 계약액이 아니다. 최초 보도 10시는 검증 대기다.

평균 인상률·시행일 두 요소가 모두 맞는 완전 문장만 승인한다. 기존 한국전력/한수원 사업부문 답변은 명시적으로 오답이다. 수치·방향·날짜의 파싱 가능한 모순은 incorrect, 새로운 표현·모순 추가 문장은 manual_review다.

## JOIN과 검사

현재 표의 event_id는 원본 event_master의 사건 ID에 신규 등록부 EV21을 합친 집합을 참조한다. 기존 information_id는 원본 이력에, 신규 EV21-I01/I02는 보조 이력 등록부에 연결한다. `sample_id`는 새로 꾸며 넣지 않았다. 타임라인·관측을 event_id만으로 동시 JOIN하면 M×N 중복이 생기므로 대표 관측은 primary_observation_id로 연결한다.

프로젝트 루트에서 `python -B eval/validate_review_update.py`로 읽기 전용 검사한다. 이전 보존 해시는 바꾸지 않았고, 사용자 승인 변경은 before/after 원장을 통해서만 구별한다. 새 검사는 다른 49문항의 바이트·42개 규칙, 원본 CSV와 팀원 코드, 기존 3건 값의 보존까지 함께 확인한다.
