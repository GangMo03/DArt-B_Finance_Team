# 24~32번 공시·기업정보 검수 반영 (2026-11-13)

9문항 모두 사용자의 경제적 중요성 승인 YES를 기록했다. 원문 검증과 사람의 중요성 승인은 별개다. 기존 23개 검수 사건·타임라인·시장 관측 및 이전 조회본은 보존했다. 교체 전 8문항·규칙·증빙은 revision에 보관했다. KT&G 문항과 규칙은 그대로다.

## A. 문항별 결과

|번호|문항|기업|사건|처리|중요성 승인|verified|미검증/주의사항|
|---|---|---|---|---|---|---|---|
|24|list-001|카카오|EV26|교체|YES|False|03-03 가처분과03-07 공개매수는공식신고서 확인.03-12 하이브발표 및03-28결과·합산39.87%의공식본문추가확보필요. 최초9.05%계획을취득완료로해석하지않음.|
|25|list-002|삼성물산|EV27|교체|YES|False|2024회사발표에서보통주7807563·우선주159835 확인.2023최초2472만주기준과정책수정이력,2025결정원문,연도별자본감소/이익소각방식및완료일추가확보필요.후속2026발표에수량이있어도과거일자로소급하지않음.|
|26|list-003|KT&G|EV15|유지|YES|True|기존보고서표및09-23KIND본문재열람.과거각공시의전문재검증이라고해석하지않음.시장가격은로컬자료대조이며거래소원천신규확인아님.|
|27|list-004|SK텔레콤|EV28|교체|YES|True|회사공식04-22/25/29원문을브라우저로확인.04-28실행확인은04-29회고자료이므로as_of04-29.정확최초대외시각미확인;고객이탈비용은추정위험이지확정손실아님.|
|28|list-005|삼성화재|EV29|교체|YES|False|KIND본문은K-ICS중장기220%↑·지속가능ROE11~13·2028환원50및보유자사주소각만명시.15.9→5미만의정확목표·기한은첨부계획서미확보로정답전체미검증.|
|29|chg-001|기아|EV30|교체|YES|False|공식2025/2026본문에서기간·42/49조·419/413만·EV125.9/100만및2026영업이익17조확인.2025영업이익18조는확보본문에없어IR자료추가확보필요.126만은반올림표현.동일기간7조증액아님.|
|30|chg-002|두산에너빌리티|EV31|교체|YES|False|최종공식정정본문에서07-11최초계약·10-21변경및12-10해제확인.08-29포괄적주식교환철회당시원문및정확비율변경·공시시각추가확보필요.12-10조회요구10:37을회사공시시각으로사용하지않음.|
|31|chg-003|신한지주|EV32|교체|YES|False|최초8000억·11544011주와후속10840573주확인.후속소각공시의799999984300원은소각주식장부가액으로설명되므로실제매입대금동일여부는신탁해지결과보고서대조전미검증.02-06소각예정이지완료아님.|
|32|chg-004|LG화학|EV33|교체|YES|True|양연도LG그룹공식LG화학발표전문확인.최초공개정확시각은공식본문미기재.동시대전자신문16:02기사확인으로장후보도존재확인하나그보다이른공개부재는입증못함.따라서02-08을확정최초반응일로단정안함.2022주가는로컬범위밖.|

새 문항의 미검증 정답은 후보이며 자동 정답 승인이 차단된다. 기존 verified=true를 승계하지 않았다. 회사 보도자료·정책 발표는 출처 유형을 표시했고 가짜 접수번호를 부여하지 않았다. KIND 문서번호와 DART 접수번호도 연결 추정하지 않았다.

### 실제 질문·답변·규칙

#### list-001 — 카카오

질문: 카카오의 2023년 SM엔터테인먼트 인수 과정에서 최초 지분 취득 계획, 법원 결정, 공개매수 발표, 최종 취득 결과가 어떻게 변화했는지 날짜순으로 설명하시오.

현재 답변 (전체 원문 검증 대기 후보): 2023-02-07 신주와 전환사채를 통한 지분 9.05% 확보 계획 → 2023-03-03 신주·전환사채 발행금지 가처분 인용 → 2023-03-07 카카오와 카카오엔터테인먼트가 주당 150,000원에 최대 35% 공개매수 발표 → 2023-03-12 하이브의 경영권 인수 경쟁 중단 발표 → 2023-03-28 카카오 측 합산 지분 39.87% 확보다. 최초 계획과 최종 취득을 구분한다.

규칙: 완전한 답변 2개만 명시 승인. 알려진 상태 반전과 교체 전 답변은 전체문장 reject 규칙. 그 외 표현은 manual_review. verified=false 문항은 이보다 앞선 검증 상태 가드에 의해 정상 후보도 manual_review다. required_relations만으로 의미를 판정하지 않는다.

#### list-002 — 삼성물산

질문: 삼성물산의 2023년 자기주식 소각 정책 발표부터 2024년 구체적인 소각 결정까지 정보가 어떻게 변화했으며, 이후 소각 계획과 당시 확정된 소각은 어떻게 구분되는가?

현재 답변 (전체 원문 검증 대기 후보): 2023년 2월 기존 보유 자기주식 약 2,472만 주의 분할 소각 정책을 발표했다. 2024-01-31 보통주 7,807,563주와 우선주 159,835주의 소각을 결정했다. 2025-01-22와 2026-01-28에 후속 소각 결정이 이어졌다. 보통주·우선주와 소각 방식을 구분하며 각 결정일을 실제 소각 완료일로 간주하지 않는다. 기존 보유분 소각은 신규 현금 매입이 아니다.

규칙: 완전한 답변 2개만 명시 승인. 알려진 상태 반전과 교체 전 답변은 전체문장 reject 규칙. 그 외 표현은 manual_review. verified=false 문항은 이보다 앞선 검증 상태 가드에 의해 정상 후보도 manual_review다. required_relations만으로 의미를 판정하지 않는다.

#### list-003 — KT&G

질문: KT&G의 2025-05-30 지배구조보고서 표 11-1에 열거된 2023년 이후 세 공시와 2025-09-23 공시를 연결해 주주환원 정책 공개일·명칭·주제를 순서대로 나열해 줘.

현재 답변: 2023-01-26 KT&G Investor Day 2023(성장전략·2023년 주주환원계획), 2023-11-13 KT&G Value Day 2023(2024~2026년 주주환원정책), 2024-11-07 KT&G 기업가치제고계획 2024(2024~2027년 주주환원정책 Upgrade), 2025-09-23 기업가치 제고계획 이행현황(주주환원 배분원칙 Upgrade) 순이다. 앞 세 건은 2025-05-30 보고서 표의 기재 기준이다.

기존 문항·정답·규칙·verified 유지. 기존 2025년 보고서의 과거 공시 목록 기재를 검증한 것이며 2023~2024년 각 공시 원문 전문을 이번에 재검증했다는 뜻이 아니다.

#### list-004 — SK텔레콤

질문: SK텔레콤의 2025년 유심 정보유출 사고에서 최초 사고 공개, 전 고객 유심 무료 교체 발표, 실제 교체 서비스 개시는 각각 언제이며, 공개 단계별로 어떤 대책과 부담이 추가되었는가?

현재 답변: 2025-04-19 회사가 유심 관련 정보 유출 의심 정황을 인지했고, 2025-04-22 이를 외부에 공개하며 악성코드 삭제·장비 격리·비정상 인증 차단과 무료 유심보호서비스를 안내했다. 2025-04-25 희망 고객에 대한 유심 무료 교체를 발표했고, 2025-04-28 교체 서비스를 시작했다. 대상은 4월 18일 24시 기준 가입자 등 공지 조건을 따르며 일부 기기는 제외된다. 무료 교체 운영 부담과 재고·처리 용량 제약이 추가됐으며, 고객 이탈·향후 보안비용은 당시 확정 손실액과 구분한다.

규칙: 완전한 답변 2개만 명시 승인. 알려진 상태 반전과 교체 전 답변은 전체문장 reject 규칙. 그 외 표현은 manual_review. verified=false 문항은 이보다 앞선 검증 상태 가드에 의해 정상 후보도 manual_review다. required_relations만으로 의미를 판정하지 않는다.

#### list-005 — 삼성화재

질문: 삼성화재가 2025년 1월 발표한 기업가치 제고 계획에서 자본건전성, 수익성, 주주환원, 자기주식 관리 목표를 각각 어떻게 설정했는지 나열하시오.

현재 답변 (전체 원문 검증 대기 후보): K-ICS 비율은 중장기 220% 이상, 지속가능한 ROE는 11~13%, 주주환원율은 2028년 50%를 목표로 한다. 자기주식 비중은 약 15.9%에서 5% 미만으로 축소하는 목표다. 이들은 계획이며 이미 달성한 환원율이나 소각 완료를 뜻하지 않는다.

규칙: 완전한 답변 2개만 명시 승인. 알려진 상태 반전과 교체 전 답변은 전체문장 reject 규칙. 그 외 표현은 manual_review. verified=false 문항은 이보다 앞선 검증 상태 가드에 의해 정상 후보도 manual_review다. required_relations만으로 의미를 판정하지 않는다.

#### chg-001 — 기아

질문: 기아의 2025년과 2026년 중장기 경영계획에서 5개년 투자계획, 2030년 전체 판매목표, EV 판매목표, 영업이익 목표는 어떻게 달라졌으며 두 투자계획의 대상기간은 어떻게 다른가?

현재 답변 (전체 원문 검증 대기 후보): 2025-04-09 계획은 2025~2029년 투자 42조원, 2030년 판매 419만 대, EV 약 126만 대(정확히 125.9만 대), 영업이익 18조원 목표다. 2026-04-09 계획은 2026~2030년 투자 49조원, 2030년 판매 413만 대, EV 100만 대, 영업이익 17조원 목표다. 투자 대상기간이 달라 동일 기간 투자액이 7조원 증가했다고 단정할 수 없고, 모두 계획으로 실제 실적이 아니다.

규칙: 완전한 답변 2개만 명시 승인. 알려진 상태 반전과 교체 전 답변은 전체문장 reject 규칙. 그 외 표현은 manual_review. verified=false 문항은 이보다 앞선 검증 상태 가드에 의해 정상 후보도 manual_review다. required_relations만으로 의미를 판정하지 않는다.

#### chg-002 — 두산에너빌리티

질문: 두산에너빌리티의 2024년 지배구조 개편에서 최초 분할합병 결정, 포괄적 주식교환 철회, 분할합병 조건 변경, 최종 계약 해제는 각각 언제이며 각 단계에서 무엇이 달라졌는가?

현재 답변 (전체 원문 검증 대기 후보): 2024-07-11 분할합병을 추진하기로 했다. 2024-08-29 두산밥캣 관련 포괄적 주식교환은 철회했지만 분할합병 추진은 유지했다. 2024-10-21 분할합병 조건·비율을 변경했고, 2024-12-10 남아 있던 분할합병계약을 최종 해제했다. 8월의 일부 철회를 전체 개편 취소로 해석하면 안 된다.

규칙: 완전한 답변 2개만 명시 승인. 알려진 상태 반전과 교체 전 답변은 전체문장 reject 규칙. 그 외 표현은 manual_review. verified=false 문항은 이보다 앞선 검증 상태 가드에 의해 정상 후보도 manual_review다. required_relations만으로 의미를 판정하지 않는다.

#### chg-003 — 신한지주

질문: 신한지주의 2025년 7월 25일 자기주식 취득계획과 2026년 1월 30일 실제 취득 결과에서 예정 주식 수, 실제 취득 주식 수, 취득금액은 어떻게 달라졌는가?

현재 답변 (전체 원문 검증 대기 후보): 최초 신탁계약금액은 800,000,000,000원이고 예정 취득수량은 11,544,011주였다. 후속 공시의 실제 취득수량은 10,840,573주, 금액은 799,999,984,300원이다. 수량 감소만으로 계획금액 축소라고 단정할 수 없다. 2026-02-06은 소각 예정일이지 1월 30일 현재 완료일이 아니다.

규칙: 완전한 답변 2개만 명시 승인. 알려진 상태 반전과 교체 전 답변은 전체문장 reject 규칙. 그 외 표현은 manual_review. verified=false 문항은 이보다 앞선 검증 상태 가드에 의해 정상 후보도 manual_review다. required_relations만으로 의미를 판정하지 않는다.

#### chg-004 — LG화학

질문: LG화학과 GM의 2022년 포괄적 양극재 공급합의와 2024년 본계약에서 공급물량, 계약기간, 계약금액의 확정 상태는 어떻게 달라졌는가?

현재 답변: 2022-07-27에는 2022년 하반기부터 2030년까지 양극재 95만톤 이상을 공급하는 포괄적 합의였으며 확정 본계약금액과 구분한다. 2024-02-07 본계약은 2035년까지 50만톤 이상, 최소 24조 7,500억원 규모이며 2026년부터 공급할 예정이다. 기존 합의 물량 일부를 구체화한 것이므로 95만톤에서 50만톤으로 단순 축소됐다고 할 수 없다. 장기 계약금액은 당기 매출이나 확정 이익이 아니다.

규칙: 완전한 답변 2개만 명시 승인. 알려진 상태 반전과 교체 전 답변은 전체문장 reject 규칙. 그 외 표현은 manual_review. verified=false 문항은 이보다 앞선 검증 상태 가드에 의해 정상 후보도 manual_review다. required_relations만으로 의미를 판정하지 않는다.

## B. 사건과 정보 공개 단계

활성 사건 24→32, 신규 독립 사건 EV26~EV33 8건. KT&G는 EV15 유지. 검수 조회본은 23→32행이며 중요성 승인 26건·대기 6건이다. 이전 18~23번의 중요성 대기 상태도 그대로 보존했다. 기존 기업 사건은 삭제하지 않았다. 신규 사건·정보 ID에 중복은 없다. 원본 CSV 7개에 행을 삽입하지 않고 확장 등록부에 연결했다.

publication_timeline.csv는 인지·공개·계획·가처분·일부 철회·최종 해제·실행을 별도 행으로 기록한다. date_claim은 사용자 조사일이며 publication_date와 다르다. 원문 공개일이 확인되지 않은 단계는 공개일을 비워 두었다. earliest_confirmed_publication_date는 현재 저장·대조한 자료 중 가장 이른 공개일이며, 사건의 진정한 최초 공개일이 입증되었다는 뜻이 아니다(별도scope필드). 정확 시각은 추정하지 않았다. SKT 04-28 실행의 공식 확인 자료는 04-29이므로 질문 기준일은04-29다. 신한02-06 소각은01-30시점 미래예정이며 실행완료가 아니다. 삼성물산의 결정과 소각 완료·자본감소 절차는 미확인 상태를 구분한다.

사건은 event_id 유일키, 타임라인은 stage_id, 시장 관측은 observation_id, 증빙은 evidence_id가 유일하다. 타임라인/시장관측 두 다측 테이블을 event_id만으로 서로 JOIN하면 N:M 행 증가가 발생한다. 먼저 각 테이블을 사건별로 집계하거나 별도의 stage/observation 연결을 확정한 뒤 사건 표에 many_to_one으로 붙여야 한다. 임의 대응은 만들지 않았다.

## C. 골든셋과 실제 채점

총50문항; verified=true 26개, false 24개. 1~23번 및33~50번 41문항에 KT&G1문항을 더한42문항·규칙은 보존했다. 전체 검증 수는32→26으로 감소했지만, 이는 새 질문6건에 기존 검증을 자동 승계하지 않은 결과다.

score.py는 변경하지 않았다. 기존 fact001~010·num001~013 및 다른 문항 규칙도 보존했다. 새 8문항은 정확한 전체 문장 승인과 명시적 반례만 사용한다. 숫자·날짜 키워드 포함만으로 통과시키지 않는다. 과거 감사125사례와 승인30개는 교체 전 질문과 그 규칙으로 재생한다. 과거 기대 해시를 바꾸지 않고 실제 before/after 해시를 가진 revision 경계만 추가했다.

현행 인용기는 회사 보도자료 URL을 예측 citations로 처리하지 못하는 한계가 있다. 회사 자료만 근거인 새 문항은 must_cite=[]이며 evidence에는 실제 URL과 저장 원문을 보관했다. 확인된 KIND 인용은 필수로 유지한다. 공식 회사 URL을 제출해도 현 인용기에서는 오답일 수 있으며 이번에는 score.py 변경 금지에 따라 고치지 않았다.

`verified` 합성 CLI 결과: `{"total": 26, "correct": 26, "incorrect": 0, "manual_review": 0, "invalid_input": 0, "automatic_coverage": 1.0, "decided_accuracy": 1.0, "correctness_lower_bound": 1.0}`

`all` 합성 CLI 결과: `{"total": 50, "correct": 26, "incorrect": 10, "manual_review": 14, "invalid_input": 0, "automatic_coverage": 0.72, "decided_accuracy": 0.7222222222222222, "correctness_lower_bound": 0.52}`

전체 범위의 거절10건에는 기존 공통 답변과refused=false를 사용했으므로 오답이다. 검증 범위26/26은 합성 답변 호환성 점검이며 실제 에이전트 성능이 아니다. 미검증6건과HMM1건·CAR7건은 자동 승인되지 않는다.

## 원문·시장 관측과 미해결

source_checks.json과 sources/에서 URL·본문/브라우저 발췌·SHA-256을 확인할 수 있다. SKT 직접 요청403은fetch_attempts.json에 남겼고, 별도브라우저로 읽은 원문 행 발췌를 보관했다. 이 발췌는 raw HTML 다운로드가 아니다. KT&G는 기존 저장 원문을 다시 열어 날짜를 대조했다.

LG화학02-07 회사 자료에 시각이 없었다. 같은 날 전자신문16:02 보도는 확보했으나 더 이른 공개의 부재를 입증하지 못하므로 최초 공식 발표가 장 마감 후라고 확정하지 않았다.02-08은 관측일로 기록하고 확정 최초반응일로 표시하지 않았다.2022가격은 로컬시계열 범위 밖이다.

주가/코스피는 기존 로컬 CSV의 종가를 전 거래일과 비교했다. 공식 거래소 시세를 새로 확인한 것이 아니다. 삼성화재·신한지주 종가 시계열은 로컬 자료에 없어 조사값을 관측 확정값으로 채우지 않았다. 거래량·장중시각을 추정 생성하지 않았다. 시장조정은 주식수익률−코스피수익률의 단순 차(%p)이며 CAR·인과효과가 아니다. 카카오와SM의 주가를 섞지 않았다.

|기업|관측일|로컬 주가%|코스피%|시장조정%p|검증 상태|
|---|---|---:|---:|---:|---|
|카카오|2023-02-07|4.29|0.55|3.74|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|카카오|2023-03-03|-0.33|0.17|-0.50|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|카카오|2023-03-07|-3.30|0.03|-3.33|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|카카오|2023-03-13|4.65|0.67|3.98|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|카카오|2023-03-28|0.00|1.07|-1.07|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|삼성물산|2024-01-31|6.40|-0.07|6.47|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|삼성물산|2024-02-01|7.75|1.82|5.94|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|KT&G|2024-11-08|10.75|-0.14|10.89|USER_LOCAL_DISAGREEMENT_PENDING|
|KT&G|2025-09-24|-1.33|-0.40|-0.93|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|SK텔레콤|2025-04-22|1.38|-0.07|1.45|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|SK텔레콤|2025-04-23|-2.04|1.57|-3.61|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|SK텔레콤|2025-04-28|-6.75|0.10|-6.85|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|삼성화재|2025-01-31||-0.77||NO_LOCAL_SERIES_PENDING|
|삼성화재|2025-02-03||-2.52||NO_LOCAL_SERIES_PENDING|
|기아|2025-04-09|-0.59|-1.74|1.14|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|기아|2025-04-10|5.25|6.60|-1.35|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|기아|2026-04-09|-5.46|-1.61|-3.86|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|기아|2026-04-10|-1.00|1.40|-2.40|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|두산에너빌리티|2024-07-12|-4.35|-1.19|-3.16|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|두산에너빌리티|2024-12-10|-1.15|2.43|-3.58|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|신한지주|2025-07-28||0.42||NO_LOCAL_SERIES_PENDING|
|신한지주|2026-02-02||-5.26||NO_LOCAL_SERIES_PENDING|
|LG화학|2022-07-27||||NO_LOCAL_SERIES_PENDING|
|LG화학|2024-02-07|0.22|1.30|-1.08|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|
|LG화학|2024-02-08|1.51|0.41|1.10|LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING|

## D. 실행 검증

전체 unittest는 아래 원문 로그 참조. 기존 README.txt 줄바꿈 해시와 팀원 코드 통합 보존 해시의 두 실패는 기존과 동일한 실제/기대 해시인지 대조한다. 신규 실패를 기존 문제에 포함하지 않는다.

`eval/validate_review_2432.py` — 종료코드 0

```text
{"status": "PASS", "golden_count": 50, "verified": 26, "unverified": 24, "unchanged_questions_and_rules": 42, "importance_approved_9": true, "old_review_events_preserved": 23, "new_events": ["EV26", "EV27", "EV28", "EV29", "EV30", "EV31", "EV32", "EV33"], "review_records": 32, "active_events": 32, "approved_materiality_events": 26, "pending_materiality_events": 6, "original_csv7_score_src_and_old_versions_preserved": true, "one_to_many_join_warning": "Aggregate stages/observations by event_id before 1:1 event joins"}

```

`eval/validate_review_1823.py` — 종료코드 0

```text
{
  "status": "PASS",
  "golden_count": 50,
  "verified_count": 32,
  "changed_questions": [
    "num-010",
    "num-011",
    "num-012",
    "num-013"
  ],
  "unchanged_question_and_rule_count": 46,
  "review_records": 23,
  "approved_materiality_events": 17,
  "pending_materiality_events": 6,
  "active_events": 24,
  "new_events": [
    "EV23",
    "EV24",
    "EV25"
  ],
  "prior_17_records_preserved": true,
  "scorer_original_csvs_and_team_code_preserved": true,
  "hmm_complete_answer_verified": false
}

```

`eval/validate_review_1117.py` — 종료코드 0

```text
{
  "status": "PASS",
  "golden_count": 50,
  "verified_count": 33,
  "reviewed_events": 17,
  "active_events": 21,
  "prior_10_preserved": true,
  "zinc_independent_events": 1,
  "new_event": "EV22",
  "scorer_and_original_csvs_preserved": true,
  "stages": 54,
  "observations": 31,
  "official_market_reverification": false
}

```

`eval/validate_review_update.py` — 종료코드 0

```text
{
  "status": "PASS",
  "golden_count": 50,
  "verified_count": 26,
  "reviewed_materiality_events": 7,
  "active_events": 20,
  "observations": 13,
  "timeline_stages": 25,
  "old_49_rows_preserved": true,
  "old_42_rules_preserved": true,
  "original_csvs_and_team_code_preserved": true,
  "car_generated": false,
  "policy_receipt_number_invented": false,
  "unresolved": [
    "NAVER article timestamp/volume",
    "KT prior policy linkage and mixed announcements",
    "SK after-hours exact timestamp and SKon attribution",
    "KEPCO first-report 10:00 and revenue forecast assumptions",
    "EV05 source price discrepancy",
    "policy URL citations are unsupported/incorrect in the unchanged DART/KIND-only scorer; separate review needed"
  ]
}

```

`eval/validate_market_review_008_010.py` — 종료코드 0

```text
{
  "status": "PASS",
  "events": 10,
  "new_events": 3,
  "stages": 35,
  "observations": 21,
  "prior_7_preserved": true,
  "golden_50_verified_33_preserved": true,
  "official_price_reverification": false,
  "car_calculated": false
}

```

`-m unittest discover -s eval -p test*.py -v` — 종료코드 1

```text
test_duplicate_id_is_rejected (test_event_market_review.EventMarketReviewRegression.test_duplicate_id_is_rejected) ... ok
test_materiality_and_price_conflict_cannot_be_silently_changed (test_event_market_review.EventMarketReviewRegression.test_materiality_and_price_conflict_cannot_be_silently_changed) ... ok
test_three_events_consistent_and_inputs_preserved (test_event_market_review.EventMarketReviewRegression.test_three_events_consistent_and_inputs_preserved) ... ok
test_unconfirmed_notice_and_other_contract_cannot_be_promoted (test_event_market_review.EventMarketReviewRegression.test_unconfirmed_notice_and_other_contract_cannot_be_promoted) ... ok
test_wrong_return_or_wrong_primary_window_is_rejected (test_event_market_review.EventMarketReviewRegression.test_wrong_return_or_wrong_primary_window_is_rejected) ... ok
test_available_source_snapshots (test_fact_006_010_rules.Fact006010Regression.test_available_source_snapshots) ... ok
test_before_after_cases (test_fact_006_010_rules.Fact006010Regression.test_before_after_cases) ... ok
test_no_appended_claims_auto_approved (test_fact_006_010_rules.Fact006010Regression.test_no_appended_claims_auto_approved) ... ok
test_other_rules_and_protected_data_preserved (test_fact_006_010_rules.Fact006010Regression.test_other_rules_and_protected_data_preserved) ... FAIL
test_structured_volume_and_citation_still_required (test_fact_006_010_rules.Fact006010Regression.test_structured_volume_and_citation_still_required) ... ok
test_appended_claims_require_review (test_fact_rules.FactRuleRegression.test_appended_claims_require_review) ... ok
test_five_items_before_after (test_fact_rules.FactRuleRegression.test_five_items_before_after) ... ok
test_only_authorized_rules_changed_and_data_preserved (test_fact_rules.FactRuleRegression.test_only_authorized_rules_changed_and_data_preserved) ... ok
test_integrity_and_prior_seven (test_market_review_008_010.AdditiveMarketReview.test_integrity_and_prior_seven) ... ok
test_intraday_not_daily (test_market_review_008_010.AdditiveMarketReview.test_intraday_not_daily) ... ok
test_lges_rounding_difference_retained (test_market_review_008_010.AdditiveMarketReview.test_lges_rounding_difference_retained) ... ok
test_no_backdating_or_new_cash_spend (test_market_review_008_010.AdditiveMarketReview.test_no_backdating_or_new_cash_spend) ... ok
test_before_after_cases (test_num_003_010_rules.Num003010Regression.test_before_after_cases) ... ok
test_local_originals_and_arithmetic (test_num_003_010_rules.Num003010Regression.test_local_originals_and_arithmetic) ... ok
test_numeric_exception_is_exact_and_scoped (test_num_003_010_rules.Num003010Regression.test_numeric_exception_is_exact_and_scoped) ... ok
test_only_eight_rules_and_no_original_data_changed (test_num_003_010_rules.Num003010Regression.test_only_eight_rules_and_no_original_data_changed) ... ok
test_scorer_delta_is_only_the_authorized_numeric_hook (test_num_003_010_rules.Num003010Regression.test_scorer_delta_is_only_the_authorized_numeric_hook) ... ok
test_before_after_cases (test_num_011_013_rules.Num011013Regression.test_before_after_cases) ... ok
test_exactly_three_rule_changes_and_protected_inputs (test_num_011_013_rules.Num011013Regression.test_exactly_three_rule_changes_and_protected_inputs) ... ok
test_omission_exception_only_explicit_complete_answers (test_num_011_013_rules.Num011013Regression.test_omission_exception_only_explicit_complete_answers) ... ok
test_previous_twenty_identical_and_score_unchanged (test_num_011_013_rules.Num011013Regression.test_previous_twenty_identical_and_score_unchanged) ... ok
test_sources_and_exact_conversions (test_num_011_013_rules.Num011013Regression.test_sources_and_exact_conversions) ... ok
test_appended_claims_never_approved (test_num_rules.NumericalRuleRegression.test_appended_claims_never_approved) ... ok
test_before_after_cases (test_num_rules.NumericalRuleRegression.test_before_after_cases) ... ok
test_exact_conversion_pairs_in_actual_grammar (test_num_rules.NumericalRuleRegression.test_exact_conversion_pairs_in_actual_grammar) ... ok
test_other_rules_and_original_data_unchanged (test_num_rules.NumericalRuleRegression.test_other_rules_and_original_data_unchanged) ... ok
test_source_and_arithmetic (test_num_rules.NumericalRuleRegression.test_source_and_arithmetic) ... ok
test_new_approved_answers_and_conversion (test_review_1117.Review1117.test_new_approved_answers_and_conversion) ... ok
test_preservation_linkage_and_counts (test_review_1117.Review1117.test_preservation_linkage_and_counts) ... ok
test_retired_zinc_answers_are_not_current_answers (test_review_1117.Review1117.test_retired_zinc_answers_are_not_current_answers) ... ok
test_unknown_missing_and_contradictory_claims_not_approved (test_review_1117.Review1117.test_unknown_missing_and_contradictory_claims_not_approved) ... ok
test_verification_not_inherited_and_citation_limitation (test_review_1117.Review1117.test_verification_not_inherited_and_citation_limitation) ... ok
test_wrong_amount_direction_bound_sum_and_units (test_review_1117.Review1117.test_wrong_amount_direction_bound_sum_and_units) ... ok
test_zinc_counts_one_event_two_result_scopes (test_review_1117.Review1117.test_zinc_counts_one_event_two_result_scopes) ... ok
test_cash_state_inclusion_and_structured_units (test_review_1823.Review1823.test_cash_state_inclusion_and_structured_units) ... ok
test_cet1_binding_thresholds_and_extra_claims (test_review_1823.Review1823.test_cet1_binding_thresholds_and_extra_claims) ... ok
test_company_source_citation_limitation_not_faked (test_review_1823.Review1823.test_company_source_citation_limitation_not_faked) ... ok
test_integrity_46_questions_and_prior17_preserved (test_review_1823.Review1823.test_integrity_46_questions_and_prior17_preserved) ... ok
test_old_answers_not_reused (test_review_1823.Review1823.test_old_answers_not_reused) ... ok
test_prior_events_retained_and_cash_not_annual_revenue (test_review_1823.Review1823.test_prior_events_retained_and_cash_not_annual_revenue) ... ok
test_source_checked_answers_and_exact_conversion (test_review_1823.Review1823.test_source_checked_answers_and_exact_conversion) ... ok
test_unverified_hmm_and_materiality_never_promoted (test_review_1823.Review1823.test_unverified_hmm_and_materiality_never_promoted) ... ok
test_current_answers_and_variants (test_review_2432.Review2432Regression.test_current_answers_and_variants) ... ok
test_incomplete_and_unknown_expressions_require_review (test_review_2432.Review2432Regression.test_incomplete_and_unknown_expressions_require_review) ... ok
test_integrity_ids_scope_and_source_snapshots (test_review_2432.Review2432Regression.test_integrity_ids_scope_and_source_snapshots) ... ok
test_mutated_numbers_dates_and_subjects_never_approved (test_review_2432.Review2432Regression.test_mutated_numbers_dates_and_subjects_never_approved) ... ok
test_nine_approvals_and_ktg_preserved (test_review_2432.Review2432Regression.test_nine_approvals_and_ktg_preserved) ... ok
test_old_answers_not_accepted_and_historical_fixture_preserved (test_review_2432.Review2432Regression.test_old_answers_not_accepted_and_historical_fixture_preserved) ... ok
test_required_elements_missing_never_auto_approved (test_review_2432.Review2432Regression.test_required_elements_missing_never_auto_approved) ... ok
test_wrong_state_not_approved (test_review_2432.Review2432Regression.test_wrong_state_not_approved) ... ok
test_current_consistency_and_original_preservation (test_review_update.ReviewUpdateRegression.test_current_consistency_and_original_preservation) ... ok
test_historical_business_segment_cases_are_only_historical (test_review_update.ReviewUpdateRegression.test_historical_business_segment_cases_are_only_historical) ... ok
test_new_fact007_both_required_facts (test_review_update.ReviewUpdateRegression.test_new_fact007_both_required_facts) ... ok
test_new_source_verification_not_inherited_and_citation_limit_explicit (test_review_update.ReviewUpdateRegression.test_new_source_verification_not_inherited_and_citation_limit_explicit) ... ok
test_old_answers_no_longer_approved (test_review_update.ReviewUpdateRegression.test_old_answers_no_longer_approved) ... ok
test_appended_wrong_or_unknown_clauses_never_pass (test_scoring.ScoringRegression.test_appended_wrong_or_unknown_clauses_never_pass) ... ok
test_approved_30_items_and_rules_preserved (test_scoring.ScoringRegression.test_approved_30_items_and_rules_preserved) ... ok
test_cli_mixed_status_and_errors (test_scoring.ScoringRegression.test_cli_mixed_status_and_errors) ... ok
test_cli_refusal_flag_and_false_vs_unknown_citation (test_scoring.ScoringRegression.test_cli_refusal_flag_and_false_vs_unknown_citation) ... ok
test_exact_numbers_and_units (test_scoring.ScoringRegression.test_exact_numbers_and_units) ... ok
test_explicit_relationship_grammar (test_scoring.ScoringRegression.test_explicit_relationship_grammar) ... ok
test_false_citations_are_incorrect_even_with_unknowns (test_scoring.ScoringRegression.test_false_citations_are_incorrect_even_with_unknowns) ... ok
test_general_completion_13_rules_evidence_and_contradictions (test_scoring.ScoringRegression.test_general_completion_13_rules_evidence_and_contradictions) ... ok
test_jsonl_duplicate_ids_keys_and_nonfinite (test_scoring.ScoringRegression.test_jsonl_duplicate_ids_keys_and_nonfinite) ... ok
test_malformed_inputs_are_local_errors (test_scoring.ScoringRegression.test_malformed_inputs_are_local_errors) ... ok
test_namespaces_and_unconfirmed_aliases (test_scoring.ScoringRegression.test_namespaces_and_unconfirmed_aliases) ... ok
test_no_unverified_or_pending_auto_pass (test_scoring.ScoringRegression.test_no_unverified_or_pending_auto_pass) ... ok
test_original_125_cases (test_scoring.ScoringRegression.test_original_125_cases) ... ok
test_original_data_hashes_preserved (test_scoring.ScoringRegression.test_original_data_hashes_preserved) ... 
  test_original_data_hashes_preserved (test_scoring.ScoringRegression.test_original_data_hashes_preserved) (path='공시피처20개/README.txt') ... FAIL
test_percentage_absolute_precision (test_scoring.ScoringRegression.test_percentage_absolute_precision) ... ok
test_policy_flag_and_output_protection (test_scoring.ScoringRegression.test_policy_flag_and_output_protection) ... ok
test_refusal_requires_true_for_all_approved_answers (test_scoring.ScoringRegression.test_refusal_requires_true_for_all_approved_answers) ... ok
test_relocated_feature_paths (test_scoring.ScoringRegression.test_relocated_feature_paths) ... ok
test_rule_drift_and_dispute_require_review (test_scoring.ScoringRegression.test_rule_drift_and_dispute_require_review) ... ok
test_unconfirmed_citations_stay_review_without_alias_inference (test_scoring.ScoringRegression.test_unconfirmed_citations_stay_review_without_alias_inference) ... ok
test_verified_canonical_and_rule_variants (test_scoring.ScoringRegression.test_verified_canonical_and_rule_variants) ... ok

======================================================================
FAIL: test_other_rules_and_protected_data_preserved (test_fact_006_010_rules.Fact006010Regression.test_other_rules_and_protected_data_preserved)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "C:\pythonstudy\다트비_2026_2_학술제\DArt-B_Finance_Team\eval\test_fact_006_010_rules.py", line 131, in test_other_rules_and_protected_data_preserved
    self.assertEqual(h.hexdigest(), protected['sha256'])
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: 'db6056fe56ff30298986c28502e1b6b546fb388221b8c760a88097198994e027' != '14787f00e4251811e47d776ec397b38d1efc8b4ada052163f38f24cddb559015'
- db6056fe56ff30298986c28502e1b6b546fb388221b8c760a88097198994e027
+ 14787f00e4251811e47d776ec397b38d1efc8b4ada052163f38f24cddb559015


======================================================================
FAIL: test_original_data_hashes_preserved (test_scoring.ScoringRegression.test_original_data_hashes_preserved) (path='공시피처20개/README.txt')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "C:\pythonstudy\다트비_2026_2_학술제\DArt-B_Finance_Team\eval\test_scoring.py", line 232, in test_original_data_hashes_preserved
    self.assertEqual(hashlib.sha256(resolve_recorded_path(HERE.parent, name).read_bytes()).hexdigest(),expected)
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: '85e79850485df2a7d2401c43e2013bc8611ceba643a668971b34964e28849389' != '5b7ae86892340faf7ecd7e1047bf08cd0b232964476b9d1e0830edd2096bf6d1'
- 85e79850485df2a7d2401c43e2013bc8611ceba643a668971b34964e28849389
+ 5b7ae86892340faf7ecd7e1047bf08cd0b232964476b9d1e0830edd2096bf6d1


----------------------------------------------------------------------
Ran 81 tests in 12.963s

FAILED (failures=2)

```

`eval/validate_golden.py --file eval/golden_set.jsonl --min-verified 26` — 종료코드 0

```text
[골든셋] eval\golden_set.jsonl — 전체 50문항 / 검증됨 26문항

유형 배분 (검증된 문항 기준, 목표 대비)
  사실조회       10문항  38.5%  (목표 20%) 조정 필요
  수치비교       12문항  46.2%  (목표 25%) 조정 필요
  이벤트목록       2문항   7.7%  (목표 10%) ✔
  변경이력        2문항   7.7%  (목표 10%) ✔
  이벤트반응       0문항   0.0%  (목표 15%) 조정 필요
  거절          0문항   0.0%  (목표 20%) 조정 필요

⚠ 미검증 24문항은 집계에서 빠집니다 — 담당자가 원문 확인 후 verified=true로 바꾸세요

✅ 스키마 통과

```

`eval/score.py --pred C:\pythonstudy\다트비_2026_2_학술제\DArt-B_Finance_Team\research\disclosure_features\event_market_review\updates_20261113_list001_chg004\synthetic_predictions.jsonl --scope verified --out C:\pythonstudy\다트비_2026_2_학술제\DArt-B_Finance_Team\research\disclosure_features\event_market_review\updates_20261113_list001_chg004\verified_cli_run3.md --json-out C:\pythonstudy\다트비_2026_2_학술제\DArt-B_Finance_Team\research\disclosure_features\event_market_review\updates_20261113_list001_chg004\verified_cli_run3.json` — 종료코드 0

```text
{"total": 26, "correct": 26, "incorrect": 0, "manual_review": 0, "invalid_input": 0, "automatic_coverage": 1.0, "decided_accuracy": 1.0, "correctness_lower_bound": 1.0}

```

`eval/score.py --pred C:\pythonstudy\다트비_2026_2_학술제\DArt-B_Finance_Team\research\disclosure_features\event_market_review\updates_20261113_list001_chg004\synthetic_predictions.jsonl --scope all --out C:\pythonstudy\다트비_2026_2_학술제\DArt-B_Finance_Team\research\disclosure_features\event_market_review\updates_20261113_list001_chg004\all_cli_run3.md --json-out C:\pythonstudy\다트비_2026_2_학술제\DArt-B_Finance_Team\research\disclosure_features\event_market_review\updates_20261113_list001_chg004\all_cli_run3.json` — 종료코드 0

```text
{"total": 50, "correct": 26, "incorrect": 10, "manual_review": 14, "invalid_input": 0, "automatic_coverage": 0.72, "decided_accuracy": 0.7222222222222222, "correctness_lower_bound": 0.52}

```

## E. 파일·보존 위치

교체전 자료: `eval/revisions/20261113_review_2432/before/`. 실제 변경 해시: `authorized_changes.json`. 시작시 기존 파일 전체 해시: `before_hashes.json`. 이전 모든 조회본·원본CSV7개·score.py·src는 시작해시와 일치한다. 새8문항과 새규칙은replacements.json, 실제 판정 비교는before_after_cases.json에 있다.

기존 파일 변경:

- `eval/complete_general_golden.py`
- `eval/golden_set.jsonl`
- `eval/review_revision.py`
- `eval/scoring_rules.json`
- `eval/test_fact_006_010_rules.py`
- `eval/test_fact_rules.py`
- `eval/test_num_003_010_rules.py`
- `eval/test_num_011_013_rules.py`
- `eval/test_num_rules.py`
- `eval/test_scoring.py`
- `eval/validate_review_1823.py`
- `research/disclosure_features/event_market_review/current_review.json`

신규 코드: `eval/review_2432.py`, `eval/validate_review_2432.py`, `eval/test_review_2432.py`. 신규 데이터·증빙·실행 기록은 이 조회본과 revision에만 저장했다. 피처 표준화·EDA·군집화·CAR를 수행하지 않았으며 commit/push하지 않았다.

### 최종 git diff / status (기존 미커밋 작업 포함)

```text
 eval/complete_general_golden.py |  12 +-
 eval/golden_set.jsonl           |  28 +-
 eval/golden_set_report.md       |   2 +
 eval/score.py                   |  12 +-
 eval/scoring_rules.json         | 758 ++++++++++++++++++++++++++++++++++------
 eval/test_fact_006_010_rules.py |  31 +-
 eval/test_fact_rules.py         |  19 +-
 eval/test_scoring.py            |  52 ++-
 8 files changed, 771 insertions(+), 143 deletions(-)

 M eval/complete_general_golden.py
 M eval/golden_set.jsonl
 M eval/golden_set_report.md
 M eval/score.py
 M eval/scoring_rules.json
 M eval/test_fact_006_010_rules.py
 M eval/test_fact_rules.py
 M eval/test_scoring.py
?? eval/append_market_review_008_010.py
?? eval/apply_review_1117.py
?? eval/apply_review_update.py
?? eval/num_001_005_validation_20261112.json
?? eval/num_001_005_validation_20261112.md
?? eval/num_003_010_validation_20261112.json
?? eval/num_003_010_validation_20261112.md
?? eval/num_011_013_validation_20261112.json
?? eval/num_011_013_validation_20261112.md
?? eval/record_market_review_008_010.py
?? eval/record_review_1117.py
?? eval/record_review_update_validation.py
?? eval/review_1823.py
?? eval/review_2432.py
?? eval/review_revision.py
?? eval/revise_num_001_005_rules.py
?? eval/revise_num_003_010_rules.py
?? eval/revise_num_011_013_rules.py
?? eval/revisions/20261112_num_001_005_rules/
?? eval/revisions/20261112_num_003_010_rules/
?? eval/revisions/20261112_num_011_013_rules/
?? eval/revisions/20261112_review_1117/
?? eval/revisions/20261112_review_update/
?? eval/revisions/20261113_review_1823/
?? eval/revisions/20261113_review_2432/
?? eval/test_event_market_review.py
?? eval/test_market_review_008_010.py
?? eval/test_num_003_010_rules.py
?? eval/test_num_011_013_rules.py
?? eval/test_num_rules.py
?? eval/test_review_1117.py
?? eval/test_review_1823.py
?? eval/test_review_2432.py
?? eval/test_review_update.py
?? eval/validate_market_review_008_010.py
?? eval/validate_num_003_010_rules.py
?? eval/validate_num_011_013_rules.py
?? eval/validate_review_1117.py
?? eval/validate_review_1823.py
?? eval/validate_review_2432.py
?? eval/validate_review_update.py
?? research/disclosure_features/event_market_review/

```

## 이번 작업 신규 파일 전체

- `eval/review_2432.py`
- `eval/revisions/20261113_review_2432/authorized_changes.json`
- `eval/revisions/20261113_review_2432/before/eval/complete_general_golden.py`
- `eval/revisions/20261113_review_2432/before/eval/golden_set.jsonl`
- `eval/revisions/20261113_review_2432/before/eval/review_revision.py`
- `eval/revisions/20261113_review_2432/before/eval/scoring_rules.json`
- `eval/revisions/20261113_review_2432/before/eval/test_fact_006_010_rules.py`
- `eval/revisions/20261113_review_2432/before/eval/test_fact_rules.py`
- `eval/revisions/20261113_review_2432/before/eval/test_num_003_010_rules.py`
- `eval/revisions/20261113_review_2432/before/eval/test_num_011_013_rules.py`
- `eval/revisions/20261113_review_2432/before/eval/test_num_rules.py`
- `eval/revisions/20261113_review_2432/before/eval/test_scoring.py`
- `eval/revisions/20261113_review_2432/before/eval/validate_review_1823.py`
- `eval/revisions/20261113_review_2432/before/research/disclosure_features/event_market_review/current_review.json`
- `eval/revisions/20261113_review_2432/before_hashes.json`
- `eval/revisions/20261113_review_2432/git_status_before.txt`
- `eval/revisions/20261113_review_2432/replacements.json`
- `eval/test_review_2432.py`
- `eval/validate_review_2432.py`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/active_event_mapping.csv`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/active_events.csv`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/all_cli.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/all_cli.md`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/all_cli_final.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/all_cli_final.md`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/all_cli_run3.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/all_cli_run3.md`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/before_after_cases.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/event_market_review.csv`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/event_registry_additions.csv`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/evidence_registry.csv`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/fetch_attempts.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/information_registry_additions.csv`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/market_input_provenance.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/market_observations.csv`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/publication_timeline.csv`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/question_importance_approvals.csv`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/README.md`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/review_claims.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/review_report.md`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/source_checks.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/cnt2024.html`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/cnt2024.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/cnt2026.html`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/cnt2026.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/doosan_final.html`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/doosan_final.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/fire.html`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/fire.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/kakao_initial.html`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/kakao_initial.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/kakao_offer.html`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/kakao_offer.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/kia2025.html`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/kia2025.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/kia2026.html`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/kia2026.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/lg2022.html`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/lg2022.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/lg2024.html`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/lg2024.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/lg_clock_media.html`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/lg_clock_media.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/shinhan_final.html`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/shinhan_final.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/shinhan_plan.html`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/shinhan_plan.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/sources/skt_browser_extract.txt`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/synthetic_predictions.jsonl`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/validation_results.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/verified_cli.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/verified_cli.md`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/verified_cli_final.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/verified_cli_final.md`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/verified_cli_run3.json`
- `research/disclosure_features/event_market_review/updates_20261113_list001_chg004/verified_cli_run3.md`
