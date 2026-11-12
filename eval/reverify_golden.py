"""2026-11-09 공식 원문 추가 대조 기록. 네트워크 재수집 없이 검토 기록을 재현한다.

검색 결과 요약/회사 FAQ는 승격 근거로 쓰지 않는다. 확인한 KIND 본문만 정답에 반영한다.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from urllib.parse import urlparse

DATE = '2026-11-09'
PROMOTED = {'fact-008', 'num-003', 'num-004', 'chg-001', 'chg-004'}
GENERAL = {'fact-003','fact-004','fact-007','fact-008','fact-009',
           'num-001','num-003','num-004','num-006','num-007','num-008','num-013',
           'list-003','list-004','chg-001','chg-003','chg-004','chg-005'}


def source(info, company, date, url, title, locator, finding):
    """KIND 식별자와 공개일을 별도 저장한다. URL 내부 날짜를 공개일로 사용하지 않는다."""
    parts = urlparse(url).path.split('/')
    return dict(information_id=info, company=company, published_date=date,
                document_id=parts[-2], citation_namespace='KIND_document',
                dart_rcept_no=None, dart_mapping_status='미확인; KIND 번호를 DART 번호로 간주하지 않음',
                title=title, url=url, original_checked=True, checked_date=DATE,
                checked_by='Codex (AI 원문 직접 대조)', locator=locator,
                checked_finding=finding, source_status='이번 작업에서 공식 KIND 본문 직접 확인',
                publication_date_basis='KIND 공개 경로의 연월일 및 본문 결정일/정정일/후속 정정표 대조',
                url_document_date=parts[-2][:8],
                date_note='문서번호 앞 8자리와 공개일이 다를 수 있음. 번호를 날짜로 해석하지 않음.')


NEW = {
    'EV02-I04': source('EV02-I04','한화오션','2023-09-21',
        'https://kind.krx.co.kr/external/2023/09/21/000043/20230921000071/10001.htm',
        '[발행조건확정]증권신고서(지분증권)', '표지·제출이력 및 제1부 I.1 공모개요 주2',
        '2023-09-21 1차 발행가액 확정 공시. 89,485,500주, 21,850원. 최종 확정가가 아닌 1차 발행가액 기준 예정금액.'),
    'EV02-I05': source('EV02-I05','한화오션','2023-11-06',
        'https://kind.krx.co.kr/external/2023/11/06/000012/20231106000016/11306.htm',
        '[정정]주요사항보고서(유상증자결정)', '상단 정정일·정정사항 6·본문 1,6',
        '정정일 2023-11-06. 정정 전 21,850원에서 최종 확정발행가 16,730원. 본문 최초 제출일 08-23과 정정일을 구분.'),
    'EV06-I02': source('EV06-I02','현대자동차','2024-11-27',
        'https://kind.krx.co.kr/external/2024/11/27/000112/20241127000290/11332.htm',
        '주요사항보고서(자기주식취득결정)', '본문 9 취득결정일, 11 기타사항 중 4항 및 5항 설명',
        '11-27 이사회 기준 약 7,000억원은 주주가치 제고, 약 3,000억원은 주식기준보상 등 목적. 합계 1조원 계획.'),
    'EV07-I01': source('EV07-I01','한화에어로스페이스','2025-03-20',
        'https://kind.krx.co.kr/external/2025/03/20/001597/20250320006488/11306.htm',
        '주요사항보고서(유상증자결정)', '본문 1,4,6,19',
        '5,950,500주, 예정가 605,000원. 시설자금 1,200,052,500,000원, 타법인증권취득자금 2,400,000,000,000원.'),
    'EV07-I02': source('EV07-I02','한화에어로스페이스','2025-04-08',
        'https://kind.krx.co.kr/external/2025/04/08/000016/20250408000035/11306.htm',
        '[정정]주요사항보고서(유상증자결정)', '상단 정정일·정정사항 1,4·본문 6,19',
        '04-08 조건변경. 신주 4,267,200주, 예정가 539,000원. 시설자금 700,020,800,000원, 타법인증권취득자금 1,600,000,000,000원. 이 문서로 제3자배정 검토 문구 전체는 확인 못함.'),
    'EV08-I04': source('EV08-I04','LS ELECTRIC','2025-12-01',
        'https://kind.krx.co.kr/external/2025/12/01/000009/20251127000806/91370.htm',
        '[정정]단일판매ㆍ공급계약 체결', '정정일·정정대상 2025-11-10·정정표 2 및 본문 계약명',
        '12-01 계약금액 변경. 132,910,198,720→190,477,893,840원, 매출비 2.92→4.18%. Big Tech Data Center PJT(2차). 11-26 신재생 계약과 별개.'),
    'EV17-I04': source('EV17-I04','LG전자','2025-09-30',
        'https://kind.krx.co.kr/external/2025/09/30/000083/20250915000653/61382.htm',
        '타법인 주식 및 출자증권 처분결정', '본문 1~3,6 및 9 기타사항 4,6; 10-01 정정표의 원공시일',
        '결정일 09-30. 인도법인 구주 101,815,859주 처분, 처분 후 지분 85%. 금액은 가격범위 확정 전이라 미기재. 15%는 100%-85%로 구분.'),
}

# 당시 공시 전체를 입증하지 못한 자료도 추적 가능하게 보존한다. 이후 자료를 당시 입력으로 소급하지 않는다.
REASONS = {
 'fact-003': ('DART 20260910800388 원문 접근 실패. 유럽 소재·실명 유보는 외부 재전재에서만 확인되어 공식 본문 대조 미완료.',
              ['https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260910800388']),
 'fact-004': ('KIND의 2024 통합보고서는 2023년 5월 및 3년간 매년 1% 정책을 뒷받침하지만 2023-05-08 당시 공시 본문·식별번호는 미확보. 후속 보고서로 당시 정답 전체를 검증하지 않음.',
              ['https://kind.krx.co.kr/external/2024/06/26/000486/20240625001176/NAVER_Integrated_Report_2023_ver3.pdf']),
 'fact-007': ('한국전력·한수원·체코·2025-06-04 조건으로 DART/KIND 공식 공시 검색. 해당 날짜의 직접 계약 당사자와 한전 귀속 범위를 입증하는 공시 본문·식별번호 미확보.', []),
 'fact-009': ('SK 회사 FAQ는 보유 자기주식 소각을 설명하나 공식 공시가 아님. DART 후보 20260310801475는 502 접근 실패. 공식 본문 대조 전 false 유지.',
              ['https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260310801475','https://www.sk-inc.com/kr/ir/faq.aspx']),
 'num-001': ('삼성전자 11-15 총 10조원 계획의 DART 후보 20241115800593 접근 실패. 10조 계획과 우선 3조 집행을 모두 담은 당시 공식 본문 미확보. 언론/재전재 수치를 승계하지 않음.',
              ['https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20241115800593']),
 'num-006': ('고려아연 공식 10-04 공시에는 10-02 결정이 기재되어 있음. 10-11 정정 원문 및 10-02 당시 공개 여부는 미확인. MBK 측 공개매수와 혼동하지 않고 보류.',
              ['https://kind.krx.co.kr/external/2024/10/04/000005/20241004000007/11332.htm']),
 'num-007': ('공식 10-28 결과보고서의 취득예정 3,623,075주 및 후속 공시의 공동매수 수량은 확인 가능하나 10-11 원공시의 주체별 목표비율·분모를 직접 대조하지 못함.',
              ['https://kind.krx.co.kr/external/2024/10/28/000669/20241028001517/00681.htm']),
 'num-008': ('SAN-7의 DART 후보 20260911800002 접근 실패. 본사와 해외법인 포함 총액을 나누는 공식 본문 미확보. 외부 요약의 2.49조·4.7조는 검증 근거로 사용하지 않음.',
              ['https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260911800002']),
 'num-013': ('HMM의 09-08 DART 후보 20260908800128 접근 실패. 07-08 수치는 보도 추정인 점과 실제 계약/공개일 구분까지 포함한 정답 전체를 공식 원문으로 대조하지 못함.',
              ['https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260908800128']),
 'list-003': ('KIND 2025 지배구조보고서는 2023-11-13·2024-11-07 정책, 2026 보고서는 2025-09-23 정책을 회고함. 2024-08-08을 가치제고 예고로 분류하는 당시 본문 미확보로 4단계 전체 미검증.',
              ['https://kind.krx.co.kr/external/2025/05/30/001245/20250530002376/99667.htm','https://kind.krx.co.kr/external/2026/05/29/001917/20260529003069/99667.htm']),
 'list-004': ('09-30 처분결정 원문 확인. 10-14 게시된 정정문은 정정일이 10-13으로 표기됨. 2024-05-28 검토 보도 및 12-06 DRHP의 공식 제출·공개일을 모두 대조하지 못해 전체 목록 보류.',
              ['https://kind.krx.co.kr/external/2025/09/30/000083/20250915000653/61382.htm','https://kind.krx.co.kr/external/2025/10/14/000001/20251013000180/61382.htm']),
 'chg-003': ('04-08 주요사항보고서에서 주주배정 변경은 확인. 04-30 증권신고서는 04-18 제3자배정 결정·04-28 납입을 회고하나, 04-08 검토 단계의 해당일 원문 전체 및 당시 공개 근거가 미완료. 후속 자료를 04-28에 소급하지 않음.',
              ['https://kind.krx.co.kr/external/2025/04/08/000016/20250408000035/11306.htm','https://kind.krx.co.kr/external/2025/04/30/001099/20250430002606/10001.htm']),
 'chg-005': ('05-17 공식 원문의 4.8GWh·금액 유보는 재확인. 02-04 보도 추정과 2026-10-01 사후 정정의 공식 본문·식별번호는 미확보. 사후 실현금액을 과거에 소급하지 않음.',
              ['https://kind.krx.co.kr/external/2024/05/17/000071/20240514000918/91370.htm']),
}


def apply_revision(items):
    """초기 생성 결과에 공식 대조 내용만 반영한다. 거절·이벤트반응 객체는 변경하지 않는다."""
    protected = {x['id']: deepcopy(x) for x in items if x['id'].startswith(('rej-', 'resp-'))}
    for x in items:
        if x['id'] in protected:
            continue
        if x['verified']:
            x['recheck'] = dict(date=DATE, status='본문 정답·KIND 문서 식별자 재대조 일치',
                                dart_mapping_status='미확인; DART 접수번호로 승격하지 않음')
        for idx, s in enumerate(x['evidence']):
            info = s['information_id']
            if info in NEW:
                x['evidence'][idx] = dict(NEW[info], event_id=s['event_id'])
            elif s['original_checked']:
                s['document_id'] = s['url'].split('/')[-2]
                s['dart_rcept_no'] = None
                s['dart_mapping_status'] = '미확인; KIND 문서 식별자만 직접 확인'
                s['rechecked_date'] = DATE
                s['date_note'] = 'URL 내부 문서번호 앞 8자리는 공개일 근거가 아님. KIND 공개경로·본문 날짜를 별도 대조.'
        if x['id'] in REASONS:
            reason, urls = REASONS[x['id']]
            x['verification_reason'] = reason
            x['additional_verification'] = dict(date=DATE, status='partial_or_unavailable',
                attempted_urls=urls, method='DART/KIND 공식 사이트 검색 및 공식 본문 열람 시도. 보조자료만으로 verified를 변경하지 않음.')
        if x['id'] in PROMOTED:
            x.update(verified=True, verified_by='Codex (AI 공식 KIND 원문 직접 대조)',
                     verified_date=DATE, verification_reason=None)
            x['additional_verification'] = dict(date=DATE, status='complete',
                                               scope='질문·답변 전체·수치·기준일·KIND 문서 식별자')
            assert all(s['original_checked'] for s in x['evidence']), x['id']
        if x['id'] == 'fact-008':
            x['answer'] = '2025-09-30 결정 당시 처분금액은 공모가액 범위 확정 전이어서 미확정이다. 구주 101,815,859주를 처분하고 처분 후 지분은 85.0%로 예정되어 있어, 100% 보유분 중 15% 구주매출에 해당한다. 10-01 이후 공개된 금액은 소급하지 않는다.'
            x['derivation'] = '원문 처분후 지분 85.0%, IPO 별도 신주발행 없음: 100%-85%=15%. 처분주식수·발행주식총수도 대조.'
        elif x['id'] == 'num-003':
            x['answer'] = '2024-11-27 이사회 기준 주주가치 제고 목적 약 7,000억원이 주식기준보상 등 목적 약 3,000억원보다 크다. 실제 집행 완료액이 아닌 취득 계획이다.'
            x['answer_key'] = ['7,000억', '3,000억', '주주가치 제고']
            for number in x['numbers']:
                number['unit'] = '원(공시상 약 금액)'
        elif x['id'] == 'num-004':
            # 질문은 주주배정 금액 비교만 요구한다. 확인하지 못한 별도 제3자배정 설명은 답변에서 제외.
            x['answer'] = '주주배정 조달 계획은 약 3.6조원에서 약 2.3조원으로 축소됐다. 03-20 시설자금·타법인취득자금 합계는 3,600,052,500,000원, 04-08 정정 후 합계는 2,300,020,800,000원이다. 예정발행가 기준 계획의 비교다.'
            x['numbers'][0]['value'] = 1200052500000 + 2400000000000
            x['numbers'][1]['value'] = 700020800000 + 1600000000000
            for number in x['numbers']:
                number['unit'] = '원'
            x['derivation'] = '각 당시 공식 본문 4 자금조달 목적 중 시설자금+타법인증권취득자금. 단순 합계는 Python 정수 덧셈. CAR/주가 분석과 무관.'
        elif x['id'] == 'chg-001':
            x['answer'] = '2023-08-23 예정발행가 22,350원 → 2023-09-21 공시의 1차 발행가액 21,850원 → 2023-11-06 정정 공시의 최종 확정발행가 16,730원이다. 11-03 산정일과 11-06 공개일을 구분한다.'
        elif x['id'] == 'chg-004':
            x['answer'] = '11-10 데이터센터 2차 계약 132,910,198,720원이 12-01 정정에서 190,477,893,840원으로 증액됐다. 매출비는 2.92%에서 4.18%로 변경됐다. 11-26 북미 신재생에너지 계약 459,802,988,265원은 별도 계약이다.'
            x['answer_key'] = ['11-10','12-01','11-26','별도','190,477,893,840']
        if x['id'] in GENERAL or x['verified']:
            x['must_cite'] = list(dict.fromkeys(s['document_id'] for s in x['evidence'] if s.get('original_checked') and s.get('document_id')))
    assert {x['id']: x for x in items if x['id'] in protected} == protected


def render_report(items):
    ver = [x for x in items if x['verified']]
    pending = [x for x in items if not x['verified']]
    old = [x for x in ver if x['id'] not in PROMOTED]
    L = ['# 골든셋 구축·정답 검증 보고서', '',
         '이 문서가 답하는 질문: 일반 공시 미검증 18문항의 추가 대조 결과와 기존 검증 15문항 재점검 결과는 무엇인가?', '',
         f'작성일: {DATE} (Asia/Seoul). 검증자: Codex(AI). 사람 최종 승인과 별개.', '',
         f'전체 50문항 / verified=true **{len(ver)}문항** / 미검증 **{len(pending)}문항**.',
         '이번 일반 공시 18문항 중 5문항을 추가 검증했고 13문항은 부분 확인 또는 원문 접근 불가로 false를 유지했다. 기존 검증 15문항은 본문 정답과 KIND 문서 식별자가 일치함을 재점검했다.',
         '이벤트반응 7문항과 거절 10문항은 문항 객체 전체를 변경하지 않았다. CAR 계산·이벤트 스터디·주가 반응 분석은 수행하지 않았다.', '',
         '## 배분', '', '| 유형 | 전체 | 비중 | 검증 완료 |', '|---|---:|---:|---:|']
    for typ, count in Counter(x['type'] for x in items).items():
        L.append(f"| {typ} | {count} | {count*2}% | {sum(x['type']==typ for x in ver)} |")
    L += ['', '목표 20/25/10/10/15/20%를 50문항에 배분해 10/13/5/5/7/10으로 구성했다. 검증된 부분집합은 목표 비중과 다르며 미검증 문항을 승격해 비중을 맞추지 않는다.', '',
          '## 이번에 추가 검증한 5문항', '', '| ID | 수정·확인 사항 |', '|---|---|',
          '| fact-008 | LG전자 09-30 처분금액 미확정·가격범위 미결정. 처분 후 85%와 구주 수량 대조. 15%는 100%-85%이며 산식을 기록. |',
          '| num-003 | 현대차 11-27 본문 11에서 약 7,000억원/약 3,000억원의 목적별 계획 확인. 숫자 단위에 약 금액 표시. |',
          '| num-004 | 한화에어로스페이스 03-20·04-08 각각의 원문 대조. 조달목적 항목 합계 3,600,052,500,000원→2,300,020,800,000원. 질문 범위 밖의 미검증 제3자배정 설명을 기대 답변에서 제거. |',
          '| chg-001 | 한화오션 08-23 예정 22,350원→09-21 1차 21,850원→11-06 최종 16,730원. 공개일과 산정일 구분. |',
          '| chg-004 | LS 12-01 공식 정정표의 정확한 증액 후 금액 190,477,893,840원 반영. 11-26 신재생은 별도 계약. |', '',
          '## 문서번호·기준일 재점검', '',
          '- must_cite는 KIND 공식 URL의 문서 식별자다. DART 접수번호와 같다고 검증한 것이 아니며 dart_rcept_no=null·매핑 미확인을 명시했다. DART만 인용하는 에이전트와 공식 평가하기 전 대응표가 필요하다.',
          '- KIND URL의 내부 문서번호 날짜는 실제 공개일과 다를 수 있다. EV19-I05는 공개경로 2024-05-17/문서번호 20240514000918, EV08-I04는 정정일 2025-12-01/문서번호 20251127000806, EV17-I04는 결정일 2025-09-30/문서번호 20250915000653이다. 번호 앞 8자리로 날짜를 변경하지 않았다.',
          '- HD현대중공업·LS ELECTRIC·대한항공 일부 원문은 모회사의 자회사 주요경영사항신고다. 본문에 명시된 자회사 사건을 대조했다. DART 원공시와의 일대일 번호 매핑은 확인하지 못했다.',
          '- 삼성SDI list-001은 05-19 문서의 제출이력 표, LGES list-005는 05-17 문서의 관련공시 목록만 검증했다. 각 과거 원문 전문 검증으로 확대하지 않는다.',
          '- 신규 공식 근거는 KIND 본문 열람으로 확인했다. DART 뷰어는 일부 URL 접근 불가/502, 한화 04-08 증권신고서는 시간초과였다. 회사 FAQ·언론·재전재와 후속 보고서의 회고는 당시 공시 전체의 검증을 대신하지 않는다.', '',
          '## 검증 완료 전체 목록', '',
          '기존 15문항 재확인: ' + ', '.join(x['id'] for x in old) + '.',
          '추가 5문항: ' + ', '.join(sorted(PROMOTED)) + '.', '',
          '| ID | 공시 공개일 | KIND 문서 식별자·직접 원문 | 대조 위치 |', '|---|---|---|---|']
    for x in ver:
        dates = ', '.join(s['published_date'] for s in x['evidence'])
        refs = '; '.join(f"[{s['document_id']}]({s['url']})" for s in x['evidence'])
        loc = '; '.join(s['locator'] for s in x['evidence'])
        L.append(f"| {x['id']} | {dates} | {refs} | {loc} |")
    L += ['', '## 일반 공시 미검증 13문항 및 확인 시도', '', '| ID | 미검증 사유·추가 확인 사항 | 공식 원문 후보/부분 근거 |', '|---|---|---|']
    for x in items:
        if x['id'] in GENERAL and not x['verified']:
            urls = x['additional_verification']['attempted_urls']
            refs = '; '.join(f'[확인 시도/부분 근거]({u})' for u in urls) or '공식 원문 후보 미확보'
            L.append(f"| {x['id']} | {x['verification_reason']} | {refs} |")
    L += ['', '## 그 밖의 미검증 17문항', '',
          '- 이벤트반응: resp-001, resp-002, resp-003, resp-004, resp-005, resp-006, resp-007. 팀원 확정 결과·설정·관측 창·N·관측완료·동시 사건 정보 대기. 계산하지 않았으며 수치 없음.',
          '- 거절: rej-001, rej-002, rej-003, rej-004, rej-005, rej-006, rej-007, rej-008, rej-009, rej-010. 기존 검증 상태 및 답변·정책 기준을 그대로 보존.', '',
          '## 검증 범위와 추가 작업', '',
          '미검증 정답은 기존 조사 후보이며 공식 성능의 정답으로 사용할 수 없다. 부분 확인된 공개행이 있어도 질문 전체가 미확인이면 false다. 2026 사후금액·후속 보고서 내용을 당시 입력으로 소급하지 않는다.',
          'as_of는 질문의 기준 시점이며 실제 모델 입력에 원문을 주입할 때는 공시의 실제 공개시각을 별도 확인해야 한다. 공개일 이후 자료는 과거 입력으로 사용하지 않는다.',
          '공식 평가 전 KIND↔DART 대응표와 사건 단위 holdout을 확정한다. 동일 event_ids/group_ids 문항은 같은 분할에 둔다. 기본 score.py는 verified=true만 집계하므로 현재 거절·이벤트반응 성능은 집계되지 않는다.',
          '기존 채점기는 부분문자열/금지어 방식이어서 문장 변형·부정문에 한계가 있다. 스키마 및 합성 답변 호환성 점검은 실제 에이전트 성능 평가가 아니다.', '',
          '## 변경·실행 기록', '',
          '- 수정: golden_set.jsonl, golden_set_report.md, golden_validation.txt, build_golden.py.',
          '- 추가: reverify_golden.py (공식 원문 대조 기록·문항별 수정·보고서 재현).',
          '- eval/revisions/20261109_before_additional_verification/에 기존 골든셋·보고서·실행 로그·생성 코드 4개를 보존했다. 비교 기준이며 중복 평가 입력이 아니다.',
          '- golden_source_manifest.json의 CSV 7개·기존 JSONL·평가 코드 3개 SHA-256을 재검사했다. 원본 CSV와 기존 validate_golden.py/score.py/leakage_check.py는 수정하지 않았다.',
          '- 재현: python eval/build_golden.py (동일 확인). 명시적 산출물 갱신은 --refresh를 사용하며 변경 전 파일이 revision 폴더에 보존돼 있어야 한다.',
          '- 검증: python eval/validate_golden.py --file eval/golden_set.jsonl --min-verified 20. 실제 종료코드와 추가 점검 결과는 golden_validation.txt에 저장.', '']
    return '\n'.join(L)
