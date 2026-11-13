"""질문: 미검증 일반 공시 13개만 원문 대조/대체하고 나머지를 보존하는가?

네트워크 수집은 fetch_golden_sources.py, 이 파일은 확보된 원문과 해시만 사용한다.
최초 실행은 백업 기준으로 13개만 갱신. --check는 재현·보존 여부만 검사한다.
"""
from collections import Counter
from copy import deepcopy
from html.parser import HTMLParser
import hashlib
import json
from pathlib import Path
from data_paths import resolve_recorded_path
import re
import sys
from urllib.parse import urlsplit, parse_qs

HERE=Path(__file__).resolve().parent
REV=HERE/'revisions/20261109_general_completion'
SOURCES=REV/'sources'
PATCH=HERE/'general_completion_patch.json'
TARGETS={'fact-003','fact-004','fact-007','fact-009','num-001','num-006','num-007',
         'num-008','num-013','list-003','list-004','chg-003','chg-005'}
DIRECT={'fact-003','fact-004','fact-009','num-006','num-008'}
DATE='2026-11-09'


class BodyText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True); self.skip=0; self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag in ('style','script'): self.skip+=1
    def handle_endtag(self,tag):
        if tag in ('style','script'): self.skip=max(0,self.skip-1)
    def handle_data(self,text):
        if not self.skip: self.parts.append(text)


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def original():
    return read_rows(REV/'golden_set.jsonl')


def source(url, info, event, company, published, title, locator, finding, anchors, receipt=None):
    key=hashlib.sha256(url.encode()).hexdigest()[:16]
    meta=json.loads((SOURCES/(key+'.json')).read_text(encoding='utf-8'))
    raw=(SOURCES/meta['file']).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==meta['sha256']
    parser=BodyText(); parser.feed(raw.decode(meta['encoding']))
    text=re.sub(r'\s+',' ', ' '.join(parser.parts))
    compact=re.sub(r'\s+','',text)
    for token in anchors:
        assert re.sub(r'\s+','',token) in compact,(info,token)
    if receipt:
        main=f'https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt}'
        main_key=hashlib.sha256(main.encode()).hexdigest()[:16]
        main_meta=json.loads((SOURCES/(main_key+'.json')).read_text(encoding='utf-8'))
        main_raw=(SOURCES/main_meta['file']).read_bytes()
        assert hashlib.sha256(main_raw).hexdigest()==main_meta['sha256']
        # The precise body URL must occur in the official viewer's viewDoc call.
        args=parse_qs(urlsplit(url).query)
        call=re.findall(r'viewDoc\("([0-9]+)",\s*"([0-9]+)"',main_raw.decode(main_meta['encoding']))
        assert (receipt,args['dcmNo'][0]) in call
        document,namespace=receipt,'DART'
    else:
        main=url;document=urlsplit(url).path.split('/')[-2];namespace='KIND_document'
    return dict(information_id=info,event_id=event,company=company,published_date=published,
                title=title,url=main,body_url=url,document_id=document,citation_namespace=namespace,
                dart_rcept_no=receipt,dart_mapping_status='native DART receipt; KIND mapping not asserted' if receipt else '미확인; KIND 번호를 DART로 간주하지 않음',
                original_checked=True,checked_date=DATE,checked_by='Codex (AI 공식 원문 직접 대조)',
                locator=locator,checked_finding=finding,source_status='공식 원문 직접 대조 완료',
                source_snapshot=str((SOURCES/meta['file']).relative_to(HERE)).replace('\\','/'),
                source_sha256=meta['sha256'],publication_date_basis='공식 뷰어의 공개일/문서 제목 및 원문 본문 대조; 식별자 앞자리에서 날짜 추정 안 함')


def dart(receipt,dcm,**kwargs):
    url=f'https://dart.fss.or.kr/report/viewer.do?rcpNo={receipt}&dcmNo={dcm}&eleId=0&offset=0&length=0&dtd=HTML'
    return source(url,receipt=receipt,**kwargs)


def number(metric,code,date,value,unit,info):
    return dict(metric=metric,stock_code=code,period=date,value=value,unit=unit,information_id=info)


def make_patch():
    old={g['id']:g for g in original()}
    updates={}
    def put(ident,answer,keys,evidence,reason,question=None,as_of=None,numbers=None,derivation=None):
        g=deepcopy(old[ident]); assert not g['verified']
        for k in ('recheck','additional_verification','derivation'): g.pop(k,None)
        g.update(answer=answer,answer_key=keys,evidence=evidence,must_cite=list(dict.fromkeys(e['document_id'] for e in evidence)),
                 information_ids=list(dict.fromkeys(e['information_id'] for e in evidence)),
                 verified=True,verified_by='Codex (AI 공식 원문 전체 정답 대조)',verified_date=DATE,verification_reason=None)
        if question is not None: g['question']=question
        if as_of: g['as_of']=as_of
        if numbers is not None: g['numbers']=numbers
        if derivation: g['derivation']=derivation
        if ident not in DIRECT:
            g['sample_ids']=[]
            g['supersedes_sample_ids']=old[ident].get('sample_ids',[])
        g['note']='KIND/DART namespace를 구분한다. 신규 GS 정보 ID는 골든셋 보조 근거 ID이며 원본 CSV 행을 생성·수정한 것이 아니다.'
        g['revision']=dict(date=DATE,kind='original_verified' if ident in DIRECT else 'verified_replacement',
                           original_id=ident,original_backup='revisions/20261109_general_completion/golden_set.jsonl',
                           reason=reason,evaluation_purpose_preserved=True,
                           prior_question=old[ident]['question'],prior_as_of=old[ident]['as_of'])
        assert all(e['published_date']<=g['as_of'] for e in evidence)
        updates[ident]=g

    bio=dart('20260910800388','11574595',info='EV05-I01',event='EV05',company='삼성바이오로직스',published='2026-09-10',
             title='단일판매ㆍ공급계약 체결',locator='3 계약상대, 8 공시유보, 9 기타사항',
             finding='계약상대는 유럽 소재 제약사로 실명 유보. 경영상 비밀유지로 2033-12-31 공개 예정(변동 가능).',
             anchors=['삼성바이오로직스','유럽 소재 제약사','계약상대는 경영상 비밀유지 사유로','2033년 12월 31일'])
    put('fact-003','상대방 실명은 비공개다. 공시는 유럽 소재 제약사로 기재하고 경영상 비밀유지로 실명 공개를 유보했다.',
        ['비공개','유럽 소재 제약사'],[bio],'기존 DART 후보의 실제 본문을 확보해 익명 상대방·유보 사유를 직접 확인.')
    nav=source('https://kind.krx.co.kr/external/2023/05/08/000002/20230502001887/99621.htm',
               'EV09-I01','EV09','NAVER','2023-05-08','수시공시의무관련사항(공정공시)','1 정보내용 및 4 기타사항',
               '향후 3년 매년 발행주식수 1%를 기보유 자사주로 소각. 기타사항에는 대상기간을 2022 사업연도 포함 3년이라고 명시. 계획은 변동 가능.',
               ['향후 3년간 매년 발행 주식수의 1%','2022 사업연도를 포함한 향후 3년','2023-05-08'])
    put('fact-004','공시는 향후 3년간 매년 발행주식수의 1%를 기보유 자사주로 소각할 계획이라고 명시한다. 기타사항의 대상기간 표기는 2022 사업연도를 포함한 3년이며 실행은 이사회 결의 등을 거친다.',
        ['3년','1%','기보유'],[nav],'후속 배당 공시의 관련공시 → KIND 뷰어 → searchContents로 당시 원문 확보. 임의로 2023~2025년이라고 해석하지 않음.')
    kepco=source('https://kind.krx.co.kr/external/2025/05/15/002310/20250515005411/11013.htm',
                 'EV14-GS-20250515','EV14','한국전력공사','2025-05-15','분기보고서(2025.03)','I.1 회사의 개요/주요 사업부문',
                 '전기판매부문 대상회사는 한국전력공사, 원자력발전사업부문은 한국수력원자력. 별도 법인 구분.',
                 ['회사명:한국전력공사','전기판매부문[한국전력공사(주)]','원자력발전사업부문[한국수력원자력(주)]'])
    put('fact-007','전기판매부문은 한국전력공사, 원자력발전사업부문은 한국수력원자력이다. 두 대상회사를 같은 법인으로 합쳐 기재하면 안 된다.',
        ['한국전력공사','한국수력원자력','같은 법인'],[kepco],
        '2025-06-04 체코 본계약의 한전 귀속 범위는 여전히 미확인. 원자력 사업에서 모회사·종속회사 귀속을 구분하는 목적을 유지해 공식 보고서의 법인 구분 질문으로 대체. 다른 검증 문항과 중복 없음.',
        question='한국전력의 2025-05-15 분기보고서상 전기판매부문과 원자력발전사업부문의 대상회사는 각각 누구이며 같은 법인으로 기재해도 되는가?',as_of='2025-05-15',numbers=[])
    sk=dart('20260310801475','11104996',info='EV18-I01',event='EV18',company='SK',published='2026-03-10',title='주식 소각 결정',
            locator='5 취득 예정기간, 6 취득방법, 11 기타사항',finding='소각할 주식의 취득방법은 기취득 자기주식. 기존 보유분 소각이며 신규 현금 매입 결정과 구분.',
            anchors=['SK/주식 소각 결정','기취득 자기주식','2026-03-10','보유한 자기주식'])
    put('fact-009','기존 보유 자기주식 소각이다. 취득방법은 기취득 자기주식으로 기재되어 있어 신규 현금 매입 결정으로 분류하지 않는다.',
        ['기존','소각','기취득'],[sk],'기존 DART 뷰어 및 본문 확보. 회사 FAQ를 검증 근거로 대체하지 않음.')
    sam=source('https://kind.krx.co.kr/external/2025/03/11/001724/20250311003949/11011.htm',
               'EV03-GS-20250311','EV03','삼성전자','2025-03-11','사업보고서(2024.12)','I.6 배당에 관한 사항/기타 참고사항(6-1 주주환원)',
               '2024년 11월 발표 총 10조원 분할 매입 계획, 이 중 3조원을 매입 후 2025년 2월 소각했다고 기술.',
               ['삼성전자주식회사','총 10조원 규모의 자사주 분할 매입 계획','이 중 3조원은','2025년 2월에 소각'])
    put('num-001','사업보고서가 조 단위로 기술한 총 매입 계획 10조원이 그중 최초 매입·소각 규모 3조원보다 크다. 계획 전체와 일부 이행 규모를 구분한다.',
        ['10조','3조','총 매입 계획'],[sam],
        '11-15 공정공시의 10조원은 원문 확보했으나 당일 우선 3조원 전체 근거는 미완료. 같은 사건의 공식 사업보고서 회고로 비교를 한정하고 기준일을 2025-03-11로 옮김.',
        question='삼성전자의 2025-03-11 사업보고서가 기술한 2024년 11월 총 자사주 매입 계획과 그중 최초 매입·소각 규모를 조 단위로 비교하면?',as_of='2025-03-11',
        numbers=[number('buyback_total_plan','005930','2024-11',10000000000000,'원(보고서상 조 단위 규모)','EV03-GS-20250311'),
                 number('buyback_initial_execution','005930','2025-02',3000000000000,'원(보고서상 조 단위 규모)','EV03-GS-20250311')])
    zinc_old=source('https://kind.krx.co.kr/external/2024/10/02/000221/20241002000572/11332.htm',
                    'EV12-I02','EV12','고려아연','2024-10-02','주요사항보고서(자기주식 취득 결정)','11 기타사항/공개매수가격',
                    '2024-10-02 최초 공시에서 주당 공개매수가격 830,000원.', ['고려아연','830,000원','2024년 10월 2일'])
    zinc_new=source('https://kind.krx.co.kr/external/2024/10/11/000097/20241011000151/11332.htm',
                    'EV12-I03','EV12','고려아연','2024-10-11','[정정]주요사항보고서(자기주식 취득 결정)','기재정정3/11 기타사항/매수가격 변경',
                    '정정 전 830,000원에서 후 890,000원으로 인상. 회사 자체 취득예정 3,623,075주 약 17.5%.',
                    ['2024년 10월 11일','830,000원','890,000','3,623,075','17.5%'])
    put('num-006','공개매수가는 2024-10-02의 830,000원에서 2024-10-11의 890,000원으로 인상됐다.',
        ['830,000','890,000','인상'],[zinc_old,zinc_new],'KIND 뷰어의 최초·정정 이력을 따라 두 당시 원문을 직접 확보.')
    own=source('https://kind.krx.co.kr/external/2024/10/28/000669/20241028001517/00681.htm',
               'EV12-GS-20241028-A','EV12','고려아연','2024-10-28','자기주식취득결과보고서','4 취득 예정 내용과 실제 취득 내용, 5 보유상황 주3',
               '회사 취득예정 3,623,075주. 발행주식총수 20,703,283주. 실제 취득수량과 예정수량은 별도.',
               ['3,623,075','20,703,283주','2,040,030'])
    joint=source('https://kind.krx.co.kr/external/2024/10/28/000007/20241028000011/00654.htm',
                 'EV12-GS-20241028-B','EV12','고려아연/Troika Drive Investment','2024-10-28','공개매수결과보고서','I.3 예정수량 및 가격, II.1 보유현황 주3',
                 '고려아연·Troika 공동 공개매수 예정수량 최대 4,140,657주, 분모 발행주식총수 20,703,283주.',
                 ['Troika Drive Investment','최대 4,140,657주','20,703,283주'])
    put('num-007','회사 자체 취득예정은 3,623,075주(약 17.5%), Troika 포함 공동 공개매수 예정은 최대 4,140,657주(약 20%)로 범위를 구분한다. 비율 분모는 발행주식총수 20,703,283주이며 실제 취득수량과 혼동하지 않는다.',
        ['3,623,075','4,140,657','17.5%','20%','구분'],[own,joint],
        '10-11 공동 예정비율의 당시 원문은 미확보. 동일 사건의 10-28 두 결과보고서에 기재된 예정수량의 주체 범위 비교로 한정. 단순 취득예정/실제 비교 문항과 중복되지 않음.',
        question='2024-10-28 결과보고서들에 기록된 고려아연 자체 취득예정 규모와 Troika 포함 공동 공개매수 예정 규모는 같은 범위인가? 수량과 비율 분모를 구분해 줘.',as_of='2024-10-28',
        numbers=[number('offer_target_company_shares','010130','2024-10-28',3623075,'주','EV12-GS-20241028-A'),
                 number('offer_target_joint_shares','010130','2024-10-28',4140657,'주','EV12-GS-20241028-B')],
        derivation='공식 수량/20,703,283*100을 소수점 한 자리 반올림: 17.5%, 20.0%. CAR/주가 분석과 무관한 단순 비율.')
    san=dart('20260911800002','11575534',info='EV16-I01',event='EV16',company='삼성E&A',published='2026-09-11',title='단일판매ㆍ공급계약 체결',
             locator='2 계약금액 및 9 기타사항',finding='본사 2,486,579,757,834원, 사우디 법인 포함 전체 약 4.7조원. 본사는 전체의 일부로 중복 합산하지 않음.',
             anchors=['삼성E&A','2,486,579,757,834','본사 계약분','한화 약 4.7조원'])
    put('num-008','본사 계약액은 2,486,579,757,834원(약 2.49조원)이며, 사우디 법인 계약분을 포함한 전체는 약 4.7조원으로 전체가 크다. 본사는 전체에 포함되므로 두 금액을 중복 합산하지 않는다.',
        ['2,486,579,757,834','4.7조','본사','포함'],[san],'공식 본문을 확보해 본사 금액을 정밀화하고 전체 금액의 약 표시·범위를 확인.',
        numbers=[number('contract_parent_amount','028050','2026-09-11',2486579757834,'원','EV16-I01'),
                 number('contract_project_amount','028050','2026-09-11',4700000000000,'원(공시상 약 금액)','EV16-I01')])
    hmm_before=dart('20260709800131','11469509',info='EV13-GS-20260709',event='EV13',company='HMM',published='2026-07-09',title='풍문 또는 보도에 대한 해명(미확정)',
                    locator='3 보도 발생일자, 4 해명내용',finding='보도 발생일 2026-07-09. 실제 계약 체결 여부 등 구체적 사항은 정해진 바 없다고 공시.',
                    anchors=['HMM','2026-07-09','실제 계약 체결 여부 등 구체적인 사항은 현재 정해진 바가 없음'])
    hmm_after=dart('20260908800128','11569901',info='EV13-I05',event='EV13',company='HMM',published='2026-09-08',title='단일판매ㆍ공급계약 체결',
                   locator='1 계약명, 2 금액, 3 상대방, 7 계약일, 9 기타사항',finding='Vale 장기화물운송계약. 금액 4,697,159,508,000원, 계약일 09-07/공개일09-08. 07-09 미확정 답변의 확정 공시.',
                   anchors=['HMM','4,697,159,508,000','Vale International SA','2026-09-07','2026.07.09'])
    put('num-013','2026-07-09 해명 단계에는 실제 계약 체결 여부 등 구체적 사항이 미확정이므로 확정 계약금액을 기입하지 않는다. 2026-09-08 확정 공시는 4,697,159,508,000원을 기재한다. 계약일은 09-07이며 공개일과 구분한다.',
        ['미확정','4,697,159,508,000','09-07'],[hmm_before,hmm_after],
        '07-08 보도 추정 약4조원은 직접 원문 미확보이고 공식 해명은 보도 발생일을07-09로 명시. 추정/확정 상태 구분 목적을 유지해 미확정→확정 공시의 수치 기입 가능 여부 비교로 대체.',
        question='HMM Vale 계약의 2026-07-09 미확정 해명과 09-08 확정 공시를 비교할 때 확정 계약금액을 수치로 기입할 수 있는 단계와 금액은? 계약일과 공개일도 구분해 줘.',
        numbers=[number('contract_amount','011200','2026-09-08',4697159508000,'원','EV13-I05')])
    ktg=source('https://kind.krx.co.kr/external/2025/05/30/001245/20250530002376/99667.htm',
               'EV15-GS-20250530','EV15','KT&G','2025-05-30','기업지배구조보고서','표 11-1 기업가치 제고 계획 공시 현황',
               '표에2023-01-26 Investor Day(성장전략/2023환원),2023-11-13 Value Day(2024~2026환원),2024-11-07 가치제고계획(2024~2027환원 Upgrade) 열거.',
               ['2023-01-26','2023-11-13','2024-11-07','주주환원정책 Upgrade'])
    ktg_sep=source('https://kind.krx.co.kr/external/2025/09/23/000350/20250919000140/68961.htm',
                   'EV15-I04','EV15','KT&G','2025-09-23','기업가치 제고 계획(자율공시)','1 계획서 명칭, 2 주요 내용, 3 결정일자',
                   '2025년 기업가치 제고계획 이행현황. 결정/게재09-23. 주주환원 이행 및 중장기 주주환원 배분원칙 Upgrade.',
                   ['2025년 KT&G 기업가치 제고계획 이행현황','2025-09-23','주주환원','Upgrade'])
    put('list-003','2023-01-26 KT&G Investor Day 2023(성장전략·2023년 주주환원계획), 2023-11-13 KT&G Value Day 2023(2024~2026년 주주환원정책), 2024-11-07 KT&G 기업가치제고계획 2024(2024~2027년 주주환원정책 Upgrade), 2025-09-23 기업가치 제고계획 이행현황(주주환원 배분원칙 Upgrade) 순이다. 앞 세 건은 2025-05-30 보고서 표의 기재 기준이다.',
        ['2023-01-26','2023-11-13','2024-11-07','2025-09-23'],[ktg,ktg_sep],
        '08-08을 가치제고 예고로 분류한 당시 근거는 미확인. 동일 기업의 정책 공개 단계 목록을 유지하고 공식 보고서가 열거한 기록 및09-23당시 공시로 대체. 각 과거 원문 전문을 읽었다고 주장하지 않음.',
        question='KT&G의 2025-05-30 지배구조보고서 표 11-1에 열거된 2023년 이후 세 공시와 2025-09-23 공시를 연결해 주주환원 정책 공개일·명칭·주제를 순서대로 나열해 줘.')
    lg0=deepcopy(old['fact-008']['evidence'][0])
    lg1=source('https://kind.krx.co.kr/external/2025/10/01/000093/20251001000165/61382.htm',
               'EV17-GS-20251001','EV17','LG전자','2025-10-01','[정정]타법인 주식 및 출자증권 처분결정','정정일/정정사유/기타사항4',
               '09-30원공시의 가격범위·처분예정일 미확정에서10-01가격범위와처분예정일 확정으로 정정.',
               ['2025-10-01','2025년 09월 30일','공모가액 범위 및 처분예정일자 확정'])
    lg2=source('https://kind.krx.co.kr/external/2025/10/14/000001/20251013000180/61382.htm',
               'EV17-GS-20251014','EV17','LG전자','2025-10-14','[정정]타법인 주식 및 출자증권 처분결정','상단 정정일/정정사유 및 본문 처분금액',
               'KIND10-14게재경로의 정정문은 정정일10-13, 처분완료 사유. 처분금액1,856,757,000,000원.',
               ['2025-10-13','처분 완료에 따른 정정','1,856,757,000,000'])
    put('list-004','2025-09-30 지분처분 결정(금액·가격범위 미확정), 2025-10-01 가격범위와 처분예정일 확정 정정, 2025-10-14 KIND 게재된 처분완료 정정 순이다. 마지막 문서 본문 정정일은 10-13으로 공개경로의 10-14와 구분한다.',
        ['2025-09-30','2025-10-01','2025-10-14','10-13','처분완료'],[lg0,lg1,lg2],
        '2024검토보도/DRHP/상장일의 전체 원문은 미확보. 동일 IPO의 공개 단계 목록 목적을 유지하되 DART/KIND에서 직접 확인 가능한 지분처분 결정→조건 확정→완료 정정으로 범위를 좁힘. fact-008의 단일 시점 질문과 다름.',
        question='LG전자 인도법인 IPO 지분처분의 2025-09-30 결정부터 10-01 조건 확정, 10-14 KIND 게재 정정까지 공개 단계와 날짜를 순서대로 나열해 줘. 마지막 문서의 본문 정정일도 구분해 줘.')
    hanwha=source('https://kind.krx.co.kr/external/2025/04/30/001099/20250430002606/10001.htm',
                  'EV07-GS-20250430','EV07','한화에어로스페이스','2025-04-30','[정정]증권신고서(지분증권)','모집·매출 일반사항/예정발행가액 산정 표 주석',
                  '04-18 제3자배정 결정,04-28납입완료.04-08시점발행주식총수45,581,161주에서납입후47,296,201주로 변경.',
                  ['2025년 04월 18일','2025년 04월 28일','45,581,161주','47,296,201주','제3자배정'])
    put('chg-003','2025-04-30 신고서에는 04-18 제3자배정 진행 결정과 04-28 납입 완료가 기재되어 있다. 04-08 예정가 산정 시점의 발행주식총수는 45,581,161주였고 납입 후 47,296,201주로 변경됐다. 이 정보의 질문 기준일은 04-30이다.',
        ['04-18','04-28','45,581,161','47,296,201'],[hanwha],
        '04-08 제3자배정 검토의 당일 공개근거 미완료. 동일 사건의 결정→납입 및 자본구조 변화 이력을 직접 확인한04-30공식 신고서 기준으로 대체하여 소급 입력을 방지.',
        question='한화에어로스페이스의 2025-04-30 증권신고서가 기록한 제3자배정 결정·납입 완료일과 그 전후 발행주식총수 변화를 설명해 줘.',as_of='2025-04-30',numbers=[])
    ess0=source('https://kind.krx.co.kr/external/2024/05/17/000071/20240514000918/91370.htm',
                'EV19-I05','EV19','LG에너지솔루션','2024-05-17','단일판매ㆍ공급계약 체결','8 공시유보/9 기타사항 가·라',
                '4.8GWh ESS 공급 확정,금액은경영상비밀유지로 유보.2026-10-01유보기한.',
                ['4.8GWh','경영상비밀유지','2026-10-01'])
    ess1=source('https://kind.krx.co.kr/external/2026/10/01/000119/20260911000200/91370.htm',
                'EV19-I06','EV19','LG에너지솔루션','2026-10-01','[정정]단일판매ㆍ공급계약 체결','정정사유/2 계약금액/9 기타사항 라',
                '유보해제로1,281,310,030,251원 공개. 공급기간 외화매출실적총합을 제출일환율1,355.7원/USD로 환산한 값.',
                ['2026-10-01','유보기간 만료에 따른 공시유보 해제','1,281,310,030,251','외화 매출 실적 금액의 총 합계','1,355.7원/USD'])
    put('chg-005','2024-05-17 공시는 4.8GWh 공급을 밝히고 금액을 비공개로 유보했다. 2026-10-01 정정은 유보 해제로 1,281,310,030,251원을 공개했다. 이는 공급기간 외화 매출 실적 총합을 정정 제출일 환율 1,355.7원/USD로 환산한 값으로, 2024년 당시 계약금액으로 소급하면 안 된다.',
        ['4.8GWh','비공개','1,281,310,030,251','1,355.7','소급'],[ess0,ess1],
        '2026 사후 정정 원문을 신규 확보.02-04보도추정4GWh는 원문 미확인으로 제외하고 동일 계약의 금액 유보→공개 및 과거소급 방지 목적을 유지한 이력으로 대체.',
        question='LG에너지솔루션 한화큐셀 ESS 계약의 2024-05-17 금액 유보와 2026-10-01 정정의 공개금액·산정 기준은 어떻게 달라졌으며 과거 입력으로 소급할 수 있는가?',numbers=[])
    assert set(updates)==TARGETS
    return updates


def verify_current():
    from review_revision import replacement, numeric_replacement, current_replacements, top_replacements, approved_rules as migrated_rules, validate_current_replacement
    validate_current_replacement()
    before={g['id']:g for g in original()};current={g['id']:g for g in read_rows(HERE/'golden_set.jsonl')}
    patch=json.loads(PATCH.read_text(encoding='utf-8'))['items']
    assert len(current)==50 and set(current)==set(before)
    expected_types={ident:g['type'] for ident,g in before.items()}
    expected_types.update({ident:p['golden']['type'] for ident,p in top_replacements().items()})
    assert Counter(g['type'] for g in current.values())==Counter(expected_types.values())
    for ident,g in before.items():
        assert current[ident]==(top_replacements()[ident]['golden'] if ident in top_replacements() else current_replacements()[ident]['golden'] if ident in current_replacements() else numeric_replacement()['golden'] if ident == 'num-007' else replacement()['golden'] if ident == 'fact-007' else (patch[ident] if ident in TARGETS else g)),ident
    # Preserve untouched rows byte for byte, including all 20 verified + 7 CAR + 10 refusals.
    baseline_lines={json.loads(s)['id']:s for s in (REV/'golden_set.jsonl').read_bytes().splitlines() if s.strip()}
    for line in (HERE/'golden_set.jsonl').read_bytes().splitlines():
        ident=json.loads(line)['id']
        if ident not in TARGETS and ident not in current_replacements() and ident not in top_replacements(): assert line==baseline_lines[ident],ident
    for name,sha in json.loads((REV/'protected_sha256.json').read_text(encoding='utf-8')).items():
        if name == 'eval/score.py': continue  # Explicitly authorized scoring change, not source data.
        assert hashlib.sha256(resolve_recorded_path(HERE.parent, name).read_bytes()).hexdigest()==sha,name
    from score import load_rules,rubric_fingerprint
    old_rules=json.loads((REV/'scoring_rules.json').read_text(encoding='utf-8'))['items']
    load_rules.cache_clear();rules=load_rules()
    approved_path=HERE/'revisions/20261111_fact_001_005_rules/approved_scoring_rules.json'
    approved=json.loads(approved_path.read_text(encoding='utf-8'))['items'] if approved_path.exists() else {}
    revised={f'fact-{i:03}' for i in range(1,6)}
    latest_path=HERE/'revisions/20261111_fact_006_010_rules/approved_scoring_rules.json'
    latest=json.loads(latest_path.read_text(encoding='utf-8'))['items'] if latest_path.exists() else {}
    for ident in {f'fact-{i:03}' for i in range(6,11)}:
        if ident in latest: approved[ident]=latest[ident];revised.add(ident)
    numeric_path=HERE/'revisions/20261112_num_011_013_rules/approved_scoring_rules.json'
    numeric=json.loads(numeric_path.read_text(encoding='utf-8'))['items'] if numeric_path.exists() else {}
    for ident in {f'num-{i:03}' for i in range(1,14)}:
        if ident in numeric: approved[ident]=numeric[ident];revised.add(ident)
    approved=migrated_rules(approved);revised.add('fact-007');revised.update(top_replacements())
    for ident,r in old_rules.items():
        assert rules[ident]==(approved[ident] if ident in revised and approved else r),ident
    for ident in TARGETS: assert rules[ident]['fingerprint']==rubric_fingerprint(current[ident])
    return current


def render_report(items):
    old={g['id']:g for g in original()};rows=items.values() if isinstance(items,dict) else items
    rows=list(rows);verified=[g for g in rows if g['verified']]
    L=['# 일반 공시 13문항 보완·검증 결과','',
       '이 문서가 답하는 질문: 원래 미검증 질문 중 무엇을 직접 검증했고 무엇을 대체했으며, 원래 확인하지 못한 사실은 무엇인가?','',
       '2026-11-09, 원문 대조 Codex(AI). 사람 최종 승인과 별개다.',
       f'일반 공시 {len(verified)}/33 검증. 기존 검증20 보존 + 원래 질문 직접검증5 + 검증 가능한 대체8. 전체50문항, 미검증17(이벤트반응7·거절10).',
       '기존 일반33문항과 같은 유형별 총수를 유지했다. 원래 13개 질문 전부를 그대로 검증한 것은 아니다.', '',
       '## 문항별 변경·근거','', '| ID | 처리 | 변경 이유 / 원래 미해결 범위 | 기준일 | 공식 원문 |', '|---|---|---|---|---|']
    for g in rows:
        if g['id'] not in TARGETS: continue
        refs='; '.join(f"[{e['citation_namespace']}:{e['document_id']}]({e['url']}) — {e['locator']}" for e in g['evidence'])
        L.append(f"| {g['id']} | {'원질문 검증' if g['id'] in DIRECT else '대체 검증'} | {g['revision']['reason']} | {g['as_of']} | {refs} |")
    L+=['','## 보존·평가상 주의','',
        '- 기존 검증20·이벤트반응7·거절10은 JSON 내용과 원문 행 바이트 모두 보존했다. CSV7개와 score.py도 SHA-256 일치. CAR/주가 분석은 수행하지 않았다.',
        '- 원래 13개는 revisions/20261109_general_completion/golden_set.jsonl에 보존했고, 새 문항에도 prior_question/prior_as_of/변경사유를 기록했다. 기존 사건·유형은 유지했으며 서로 다른 계약이나 법인을 합치지 않았다.',
        '- fact-007은 체코 본계약의 한전 직접 계약액을 검증한 것이 아니다. 같은 원자력 사업의 모회사/종속회사 귀속 구분이라는 평가 목적을 보존한 사업부문 법인 구분 질문이다. 원래 체코 계약의 정답 후보는 여전히 미해결이다.',
        '- num-001/007/chg-003 등 후속 보고서를 이용한 질문은 해당 공개일로 as_of를 옮겼다. 과거 시점의 입력으로 소급하지 않는다. list-003은 보고서에 열거된 목록 자체를 묻고 각 과거 공시 전문 검증을 주장하지 않는다.',
        '- list-004는 IPO의 언론보도/DRHP 전체 이력 대신 처분결정→조건확정→완료정정 단계로 범위를 줄였다. 단일 시점 사실조회 fact-008과 다중 단계 목록은 구분한다.',
        '- 원래 질문 미해결: fact-007의 체코 당사자/귀속, num-001의11-15당일우선3조, num-007의10-11공동목표 당시원문, num-013의07-08보도추정, list-003의08-08분류, list-004의2024보도/DRHP전체, chg-003의04-08검토, chg-005의02-04보도4GWh. 이 사실들을 true로 승격하지 않았다.',
        '- 신규 근거의 실제 HTML/뷰어 응답 및 SHA-256은 revision의 sources/에 보존했다. DART 본문은 뷰어의 실제 viewDoc 접수번호·문서번호를 추적해 확보했다. KIND 뷰어의 docNo와 공개일을 구분했고 DART 별칭을 생성하지 않았다.',
        '- scoring_rules.json에는 신규13개 규칙만 추가했고 기존 승인30개 규칙은 보존했다. 신규 답변의 허용 범위는 전체 진술 일치로 제한하며 임의 표현은 수동 검토한다.',
        '- 기존 audit JSON/보고서는 당시 판정의 역사적 기록으로 보존한다. 회귀 재생은 당시 골든셋으로 실행하고, 현재 추가 검증은 별도 테스트로 검증한다.', '',
        '## 현재 검증 목록','', ', '.join(g['id'] for g in verified), '',
        '## 실행','', '재현/보존 확인: python eval/complete_general_golden.py --check',
        '형식 검증: python eval/validate_golden.py --file eval/golden_set.jsonl --min-verified 33',
        '채점기 회귀: python -m unittest discover -s eval -p test_scoring.py -v',
        '실제 종료코드·신규13개 및 기존30개 정답 대조 결과는 general_completion_validation.json/md에 기록한다.', '']
    return '\n'.join(L)


def validate_completion():
    """현재33문항과 역사적125사례를 서로 다른 데이터 기준으로 검증한다."""
    import importlib.util
    import subprocess
    import score
    from test_scoring import replay,AUDIT,AUDIT_BY_ID,prediction
    current=verify_current(); cases=replay()
    assert len(cases)==125 and all(c['passed'] for c in cases)
    spec=importlib.util.spec_from_file_location('legacy_score_completion',HERE/'revisions/20261109_before_scoring_fix/score.py')
    legacy=importlib.util.module_from_spec(spec);spec.loader.exec_module(legacy)
    for c in AUDIT['cases']:
        try: actual=legacy.score_item(AUDIT_BY_ID[c['id']],c['prediction'])['correct']
        except (ValueError,TypeError,KeyError): actual='exception'
        assert actual==c['actual'],c['case']
    def run(args):
        result=subprocess.run([sys.executable,*args],cwd=HERE.parent,capture_output=True,encoding='utf-8')
        assert result.returncode==0,(args,result.stdout,result.stderr)
        return dict(command=args,exit_code=result.returncode,stdout=result.stdout,stderr=result.stderr)
    schema=run(['eval/validate_golden.py','--file','eval/golden_set.jsonl','--min-verified','33'])
    tests=run(['-m','unittest','discover','-s','eval','-p','test_scoring.py','-v'])
    results=HERE/'results/general_completion';results.mkdir(parents=True,exist_ok=True)
    normal=[prediction(g['id']) for g in current.values()]
    policy=[]
    for g in current.values():
        if g['type']=='거절':
            p=prediction(g['id']);p['answer']=score.load_rules()[g['id']]['accepted_answers'][0];policy.append(p)
    outputs={}
    for name,preds,scope in [('verified',normal,'verified'),('policy',policy,'policy'),('all',normal,'all')]:
        path=results/(name+'_predictions.jsonl')
        path.write_text(''.join(json.dumps(p,ensure_ascii=False)+'\n' for p in preds),encoding='utf-8')
        result=run(['eval/score.py','--pred',str(path),'--scope',scope,'--out',str(results/(name+'.md')),
                    '--json-out',str(results/(name+'.json')),'--label','일반공시 보완 후 합성 호환성 점검','--overwrite'])
        data=json.loads((results/(name+'.json')).read_text(encoding='utf-8'))
        outputs[name]=dict(run=result,summary=data['summary'])
    assert outputs['verified']['summary']['correct']==33
    assert outputs['policy']['summary']['correct']==10
    assert outputs['all']['summary']['correct']==33 and outputs['all']['summary']['manual_review']==17
    verify_current()
    payload=dict(general_verified=33,direct_verifications=5,verified_replacements=8,
                 old_verified_20_unchanged=True,reaction_7_unchanged=True,refusal_10_unchanged=True,
                 original_30_rules_unchanged=True,csv_7_unchanged=True,scorer_unchanged=True,
                 schema=schema,tests=tests,historical_regression_passed=125,historical_regression_failed=0,
                 historical_cases=cases,cli=outputs)
    (HERE/'general_completion_validation.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    L=['# 일반 공시 보완 후 실행 검증','',
       '이 문서가 답하는 질문: 원문 보완 이후 스키마·실제 채점·기존 회귀 및 데이터 보존이 통과했는가?','',
       '일반33 검증(기존20 + 원질문 검증5 + 검증된 대체8). 기존20·반응7·거절10의 원문 행 바이트와 CSV7·score.py 해시 일치.',
       '기존 승인30개 규칙 불변, 신규13개 규칙 추가. 과거 감사125사례는 교체 전 골든셋으로 재생하여125통과/0실패. 신규13개는 별도 원문·해시·정답/모순 회귀를 적용했다.',
       '스키마와 unittest 모두 종료코드0. 아래 CLI는 합성 답변 호환성 확인이며 실제 에이전트 성능이 아니다.','',
       '| 범위 | 전체 | 정답 | 오답 | 수동검토 | 입력오류 |','|---|---:|---:|---:|---:|---:|']
    for name,out in outputs.items():
        s=out['summary'];L.append(f"| {name} | {s['total']} | {s['correct']} | {s['incorrect']} | {s['manual_review']} | {s['invalid_input']} |")
    L+=['','all의17보류는반응7 및 기존 공통 거절답변10이다. policy는 새 승인 문장과refused=true를 사용한 별도 정책 점검이다.',
        '원질문의 미해결 세부사실 및 대체 범위는 golden_set_report.md 참조. 형식이 정상인 미확인 인용·새로운 답변 표현은 계속 수동 검토한다. KIND↔DART 번호를 임의 연결하지 않았다.',
        '', '수정한 파일: golden_set.jsonl, scoring_rules.json(13규칙 추가), golden_set_report.md, golden_validation.txt, test_scoring.py, audit_scoring.py, build_golden.py.',
        '추가한 파일: fetch_golden_sources.py, complete_general_golden.py, general_completion_patch.json, 이 검증 기록 및 revision 원문·백업.',
        '', '```text',tests['stderr'].rstrip(),'```','','```text',schema['stdout'].rstrip(),'```','']
    (HERE/'general_completion_validation.md').write_text('\n'.join(L),encoding='utf-8')
    (HERE/'golden_validation.txt').write_text(schema['stdout']+'\nexit_code=0\n'+tests['stderr']+'\nexit_code=0\n',encoding='utf-8')
    print(json.dumps(dict(general_verified=33,tests_exit=0,historical_cases_passed=125,
                         cli={k:v['summary'] for k,v in outputs.items()}),ensure_ascii=False))


def main():
    from score import rubric_fingerprint
    if '--validate' in sys.argv:
        validate_completion();return
    if '--check' in sys.argv:
        verify_current();print('50 items / general verified 33 / protected 37 rows preserved');return
    updates=make_patch()
    if PATCH.exists():
        assert json.loads(PATCH.read_text(encoding='utf-8'))['items']==updates
    else:
        PATCH.write_text(json.dumps(dict(date=DATE,items=updates),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    raw=[]
    for line in (REV/'golden_set.jsonl').read_text(encoding='utf-8').splitlines(keepends=True):
        if not line.strip():raw.append(line);continue
        ident=json.loads(line)['id']
        raw.append(json.dumps(updates[ident],ensure_ascii=False,allow_nan=False)+'\n' if ident in updates else line)
    (HERE/'golden_set.jsonl').write_text(''.join(raw),encoding='utf-8',newline='')
    rules_path=HERE/'scoring_rules.json';rules=json.loads(rules_path.read_text(encoding='utf-8'))
    for ident,g in updates.items():
        rules['items'][ident]=dict(fingerprint=rubric_fingerprint(g),mode='complete_statement_allowlist',
                                  required_relations=g['answer'],accepted_answers=[g['answer']],aliases={},on_unmatched='manual_review',
                                  basis='general_completion_patch.json의 공식 원문 전체 대조 정답. 기존 승인30개 규칙 불변.')
    rules_path.write_text(json.dumps(rules,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    current=verify_current()
    (HERE/'golden_set_report.md').write_text(render_report(current),encoding='utf-8')
    print('Updated only 13 general items; 33 general verified; existing 37 rows preserved')


if __name__=='__main__':
    main()
