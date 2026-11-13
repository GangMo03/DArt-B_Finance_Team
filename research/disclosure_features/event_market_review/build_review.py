"""Create the three user-reviewed events once; never rewrite source tables."""
from __future__ import annotations
import csv
from decimal import Decimal, ROUND_HALF_UP
import hashlib
from html import unescape
import json
from pathlib import Path
import re
import subprocess

BASE=Path(__file__).resolve().parent
ROOT=BASE.parents[2]
WORKSPACE=ROOT.parent
REVIEW_DATE='2026-11-12'

def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as stream:return list(csv.DictReader(stream))

def write_csv(name,rows):
    fields=list(dict.fromkeys(key for row in rows for key in row))
    with (BASE/name).open('x',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fields);writer.writeheader();writer.writerows(rows)

def write_json(name,data):
    with (BASE/name).open('x',encoding='utf-8') as stream:
        json.dump(data,stream,ensure_ascii=False,indent=2);stream.write('\n')

def packed(value):return json.dumps(value,ensure_ascii=False,separators=(',',':'))

def main():
    if (BASE/'event_market_review.csv').exists():raise SystemExit('Existing review: append a new version; do not overwrite')
    tracked=[*(ROOT/'eval').rglob('*'),*(ROOT/'src').rglob('*'),
             *(ROOT/'research/disclosure_features').glob('*'),*WORKSPACE.glob('*.csv')]
    protected={p.relative_to(WORKSPACE).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
               for p in tracked if p.is_file() and '__pycache__' not in str(p)}
    write_json('protected_inputs_sha256.json',protected)
    command=['git','-c','safe.directory='+ROOT.as_posix(),'status','--short']
    result=subprocess.run(command,cwd=ROOT,capture_output=True,encoding='utf-8',errors='replace')
    (BASE/'git_status_before.txt').write_text(result.stdout,encoding='utf-8')
    golden={r['id']:r for r in map(json.loads,(ROOT/'eval/golden_set.jsonl').read_text(encoding='utf-8').splitlines())}
    history=read_csv(ROOT/'research/disclosure_features/information_history.csv')
    listed=read_csv(ROOT/'eval/classification_review/collection_data/meta/filings_all.csv')
    prices=read_csv(WORKSPACE/'주가.csv');indices=read_csv(WORKSPACE/'코스피_코스닥_지수.csv')
    price_by_date={r['날짜']:r for r in prices};index_by_date={r['날짜']:r for r in indices}
    user=[
      dict(event_id='EV01',company='HD현대중공업',stock_code='329180',
           event_description='2024-01-31 해상플랫폼 상부 구조물 공급계약',amount_krw='1533700000000',
           amount_kind='COMPANY_CONTRACT_AMOUNT',revenue_ratio_percent='16.96',materiality_label='YES',
           materiality_reason='매출액 대비 상당한 규모의 수주로 향후 수주잔고·매출에 영향을 줄 수 있음',
           conditional_notice_date='2023-10-31',earliest_confirmed_publication_datetime='2024-01-31T15:09:38+09:00',
           earliest_publication_source='공식 공시; 정확한 초 단위 시각은 사용자 검수 기록',
           first_media_datetime='2024-01-31T15:17:07+09:00',first_media_source='헤럴드경제',first_media_url='',
           formal_disclosure_datetime='2024-01-31T15:09:38+09:00',kind_document_id='20240131001352',dart_rcept_no='',
           first_reaction_trading_date='2024-01-31',prior_publication_status='UNCONFIRMED_SAME_CONTRACT',
           primary_observation_id='EV01-MR-20261112-O3'),
      dict(event_id='EV02',company='한화오션',stock_code='042660',event_description='2023년 대규모 유상증자',
           amount_krw='2000000000000',amount_kind='APPROXIMATE_CAPITAL_RAISE_PLAN_IN_FIRST_MEDIA_REPORT',
           revenue_ratio_percent='',materiality_label='YES',materiality_reason='대규모 자금조달 및 신주 발행에 따른 주식 희석·투자계획 영향',
           earliest_confirmed_publication_datetime='2023-08-21T17:36+09:00',earliest_publication_source='한국경제 마켓인사이트 보도',
           first_media_datetime='2023-08-21T17:36+09:00',first_media_source='한국경제 마켓인사이트',
           first_media_url='https://www.hankyung.com/article/2023082172701',formal_disclosure_datetime='',formal_disclosure_date='2023-08-23',
           kind_document_id='20230823000965',dart_rcept_no='',first_reaction_trading_date='2023-08-22',
           prior_publication_status='UNCONFIRMED_BEFORE_REPORTED_MEDIA',primary_observation_id='EV02-MR-20261112-O1',
           planned_issue_shares='89485500',planned_issue_price_krw='22350',unconfirmed_response_date='2023-08-22'),
      dict(event_id='EV05',company='삼성바이오로직스',stock_code='207940',event_description='2026-09-10 유럽 소재 제약사 CMO 공급계약',
           amount_krw='350773297800',amount_kind='COMPANY_CONTRACT_AMOUNT',revenue_ratio_percent='7.70',
           materiality_label='YES',materiality_reason='전년도 연 매출의 7.70% 규모인 대형 장기 CMO 계약으로 향후 수주잔고·매출에 영향을 줄 수 있음; 계약기간이 길다는 이유만으로 중요도를 낮추지 않음',
           earliest_confirmed_publication_datetime='2026-09-10T16:11:25+09:00',earliest_publication_source='증권사 공시 시각 기록 기준(사용자 제공; 정확한 기록 URL 미확보)',
           first_media_datetime='2026-09-10T16:16+09:00',first_media_source='한국경제 보도자료',
           first_media_url='https://www.hankyung.com/article/202609107066P',
           formal_disclosure_datetime='2026-09-10T16:11:25+09:00',kind_document_id='',dart_rcept_no='20260910800388',
           first_reaction_trading_date='2026-09-11',prior_publication_status='UNCONFIRMED_SAME_CONTRACT',
           simultaneous_event_datetime='2026-09-10T16:12:12+09:00',simultaneous_event_description='기존 스위스 고객사 별도 계약 정정',
           primary_observation_id='EV05-MR-20261112-O1',user_pre_disclosure_close_krw='1423000',
           user_reaction_open_krw='1406000',user_reaction_close_krw='1415000')]
    # These are user-supplied observations, not formal abnormal returns/CAR.
    observations=[
      dict(event_id='EV01',observation_id='EV01-MR-20261112-O1',window='DISCLOSURE_DAY_CLOSE_TO_CLOSE',start_date='2024-01-30',end_date='2024-01-31',stock_return='-0.95',market_return='',market_adjusted_return=''),
      dict(event_id='EV01',observation_id='EV01-MR-20261112-O2',window='NEXT_TRADING_DAY_CLOSE_TO_CLOSE',start_date='2024-01-31',end_date='2024-02-01',stock_return='-1.14',market_return='',market_adjusted_return=''),
      dict(event_id='EV01',observation_id='EV01-MR-20261112-O3',window='PRE_DISCLOSURE_CLOSE_TO_NEXT_TRADING_CLOSE',start_date='2024-01-30',end_date='2024-02-01',stock_return='-2.08',market_return='',market_adjusted_return='-3.83'),
      dict(event_id='EV02',observation_id='EV02-MR-20261112-O1',window='FIRST_MEDIA_NEXT_TRADING_DAY_CLOSE_TO_CLOSE',start_date='2023-08-21',end_date='2023-08-22',stock_return='-5.03',market_return='0.28',market_adjusted_return='-5.31',volume_ratio_user_reported='2.65'),
      dict(event_id='EV05',observation_id='EV05-MR-20261112-O1',window='AFTER_HOURS_DISCLOSURE_NEXT_REGULAR_SESSION_CLOSE_TO_CLOSE',start_date='2026-09-10',end_date='2026-09-11',stock_return='-0.56',market_return='-1.76',market_adjusted_return='1.20')]
    write_json('user_review_input.json',dict(review_date=REVIEW_DATE,source='User instruction in this session; no independent market-causality approval',
        events=user,market_observations=[dict(r) for r in observations]))
    lookup={r['event_id']:r for r in user}
    evidence=[];official={}
    for ident,gid in [('EV01','fact-001'),('EV02','fact-002'),('EV05','fact-003')]:
        e=golden[gid]['evidence'][0];official[ident]=e
        evidence.append(dict(evidence_id=ident+'-OFFICIAL',event_id=ident,source_type='OFFICIAL_DOCUMENT',url=e['url'],
            namespace=e['citation_namespace'],document_id=e['document_id'],local_path=e.get('source_snapshot',''),
            source_sha256=e.get('source_sha256',''),verification_status='SAVED_ORIGINAL_READ' if e.get('source_snapshot') else 'PRIOR_VERIFICATION_RECORD_ONLY',
            supports='공시 사실·날짜·계약 금액 등; 초 단위 게시 시각·주가 인과관계를 입증하지 않음'))
        evidence.append(dict(evidence_id=ident+'-USER',event_id=ident,source_type='USER_REVIEW',url='',namespace='',document_id='',
            local_path='user_review_input.json',source_sha256='',verification_status='USER_PROVIDED',supports='중요성 판단, 최초 확인 시각·기사 순서, 지정 관측값 및 미확인 사항'))
        if lookup[ident]['first_media_url']:
            evidence.append(dict(evidence_id=ident+'-MEDIA',event_id=ident,source_type='MEDIA_REFERENCE',url=lookup[ident]['first_media_url'],
                namespace='',document_id='',local_path='',source_sha256='',verification_status='USER_REFERENCE_NOT_REOPENED',supports='최초 보도·보도자료 URL 및 시각은 사용자 검수값; 이번 전문 재열람 없음'))
    e=official['EV05'];raw=(ROOT/'eval'/e['source_snapshot']).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==e['source_sha256']
    text=re.sub(r'\s+',' ',unescape(re.sub('<[^>]+>',' ',raw.decode('cp949'))))
    assert all(x in text for x in ['350,773,297,800','7.70','2025년 연결재무제표','유럽 소재 제약사'])
    write_json('saved_original_check.json',dict(event_id='EV05',path='eval/'+e['source_snapshot'],sha256=e['source_sha256'],
        checked_fields=['contract_amount_krw','revenue_ratio_percent','2025 consolidated revenue basis','European pharmaceutical counterparty'],
        text_excerpt=text,other_events='EV01/EV02 original pages not found locally; previous verification records only'))
    for row in observations:
        u=lookup[row['event_id']];a,b=row['start_date'],row['end_date']
        pa,pb=Decimal(price_by_date[a][u['company']]),Decimal(price_by_date[b][u['company']])
        ma,mb=Decimal(index_by_date[a]['코스피지수']),Decimal(index_by_date[b]['코스피지수'])
        sr=(pb/pa-1)*100;mr=(mb/ma-1)*100;ar=sr-mr
        row.update(review_id=u['event_id']+'-MR-20261112',company=u['company'],benchmark='KOSPI',return_unit='PERCENT',
            market_adjusted_return_unit='PERCENTAGE_POINT',method='SIMPLE_ENDPOINT_RETURN_MINUS_SAME_WINDOW_KOSPI_RETURN',
            stock_return_provenance='USER_REVIEW; LOCAL_CSV_ROUNDING_MATCH',
            market_return_provenance='USER_REVIEW; LOCAL_CSV_ROUNDING_MATCH' if row['market_return'] else 'LOCAL_CSV_RATIO',
            adjusted_return_provenance='USER_REVIEW; LOCAL_CSV_ROUNDING_MATCH' if row['market_adjusted_return'] else 'LOCAL_CSV_RATIO_DIFFERENCE',
            local_start_close_krw=str(pa),local_end_close_krw=str(pb),local_index_start=str(ma),local_index_end=str(mb),
            local_stock_return_percent=str(sr),local_market_return_percent=str(mr),local_market_adjusted_return_pp=str(ar),
            local_price_path='../주가.csv',local_market_path='../코스피_코스닥_지수.csv',
            volume_ratio_user_reported=row.get('volume_ratio_user_reported',''),volume_verification_status='NO_HISTORICAL_VOLUME_SOURCE' if row['event_id']=='EV02' else 'NOT_APPLICABLE',
            verification_status='USER_OBSERVATION_CORROBORATED_BY_LOCAL_CSV_ROUNDING',car_status='NOT_CALCULATED',causal_attribution='NOT_ESTABLISHED')
        if not row['market_return']:row['market_return']=str(mr.quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
        if not row['market_adjusted_return']:row['market_adjusted_return']=str(ar.quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
        row['user_start_close_krw']=u.get('user_pre_disclosure_close_krw','')
        row['user_end_open_krw']=u.get('user_reaction_open_krw','')
        row['user_end_close_krw']=u.get('user_reaction_close_krw','')
        row['price_basis_status']='PRICE_VALUES_DIFFER_BASIS_UNCONFIRMED' if row['event_id']=='EV05' else 'LOCAL_CLOSE_SERIES_BASIS_NOT_INDEPENDENTLY_VERIFIED'
        row['user_price_implied_stock_return_percent']=str((Decimal(u['user_reaction_close_krw'])/Decimal(u['user_pre_disclosure_close_krw'])-1)*100) if row['event_id']=='EV05' else ''
        row['evidence_urls']=packed([official[row['event_id']]['url']]+([u['first_media_url']] if u['first_media_url'] else []))
    write_csv('market_observations.csv',observations)
    timeline=[]
    def stage(event,suffix,kind,date,clock='',precision='DATE',content='',status='USER_REVIEW_ONLY',information_id='',relation='SAME_RESEARCH_EVENT',url='',doc_namespace='',doc_id='',occurrence='',notes=''):
        timeline.append(dict(stage_id=f'{event}-MR-20261112-T{suffix}',review_id=event+'-MR-20261112',event_id=event,
            stage_type=kind,occurrence_date=occurrence,publication_date=date,publication_datetime=clock,datetime_precision=precision,
            content=content,source_status=status,legacy_information_id=information_id,relationship=relation,
            citation_namespace=doc_namespace,document_id=doc_id,evidence_url=url,notes=notes))
    for r in history:
        if r['information_id'] in ['EV01-I01','EV01-I02']:
            stage('EV01',r['information_id'][-1],'LEGACY_EARLIER_BACKGROUND_REPORT',r['공개일'],content=r['이번 공개에서 새로 알게 된 내용'],
                status='LEGACY_RECORD_ONLY_SAME_CONTRACT_UNCONFIRMED',information_id=r['information_id'],relation='EARLIER_RESEARCH_CONTEXT_NOT_PROVEN_SAME_CONTRACT',url=r['해당 공개의 직접 출처 URL'])
    stage('EV01','3','CONDITIONAL_AWARD_NOTICE','',content='2023-10-31 조건부 수주통지서 체결; 당시 외부 공개 여부 미확인',occurrence='2023-10-31',notes='체결일을 공개일로 쓰지 않음')
    stage('EV01','4','FORMAL_CONTRACT_DISCLOSURE','2024-01-31',user[0]['formal_disclosure_datetime'],'SECOND',
        '상부 구조물 회사 계약금액 1,533,700,000,000원; 최근매출액 대비 16.96%',status='PRIOR_DOCUMENT_VERIFICATION_TIME_USER_ONLY',information_id='EV01-I03',url=official['EV01']['url'],doc_namespace='KIND_document',doc_id='20240131001352')
    stage('EV01','5','FIRST_CONFIRMED_MEDIA_AS_REVIEWED','2024-01-31',user[0]['first_media_datetime'],'SECOND','헤럴드경제 보도',notes='사용자 검수 기준 첫 확인 기사; URL 미확보, 절대 최초 보도라는 주장 아님')
    stage('EV02','1','FIRST_MEDIA_CAPITAL_RAISE_PLAN','2023-08-21',user[1]['first_media_datetime'],'MINUTE','약 2조원 유상증자 추진 보도; 신주 수·확정 조건으로 소급하지 않음',information_id='EV02-I01',url=user[1]['first_media_url'])
    stage('EV02','2','UNCONFIRMED_COMPANY_RESPONSE','2023-08-22',content='회사 미확정 해명공시',information_id='EV02-I02',status='USER_AND_LEGACY_RECORD_ONLY',notes='접수번호·정확한 시각·본문 미확보')
    stage('EV02','3','FORMAL_CAPITAL_RAISE_FILING','2023-08-23',content='신주 89,485,500주; 예정발행가 22,350원; 확정 발행가·실제 납입 아님',status='PRIOR_DOCUMENT_VERIFICATION_ONLY',information_id='EV02-I03',url=official['EV02']['url'],doc_namespace='KIND_document',doc_id='20230823000965')
    for n,(gid,date,price,term) in enumerate([('EV02-I04','2023-09-21','21,850','1차 발행가액'),('EV02-I05','2023-11-06','16,730','최종 확정발행가')],4):
        g=next(e for e in golden['chg-001']['evidence'] if e['information_id']==gid)
        stage('EV02',str(n),'ISSUE_PRICE_AMENDMENT',date,content=term+' '+price+'원; 최초 보도 당시 정보로 소급 금지',status='PRIOR_VERIFICATION_RECORD_ONLY',information_id=gid,url=g['url'],doc_namespace=g['citation_namespace'],doc_id=g['document_id'])
    stage('EV05','1','NEW_CMO_CONTRACT_DISCLOSURE','2026-09-10',user[2]['formal_disclosure_datetime'],'SECOND','유럽 제약사 신규 CMO 계약; 350,773,297,800원; 2025 연결 매출 대비 7.70%',status='SAVED_ORIGINAL_READ_TIME_USER_BROKER_RECORD_ONLY',information_id='EV05-I01',url=official['EV05']['url'],doc_namespace='DART',doc_id='20260910800388')
    stage('EV05','2','NEARBY_DIFFERENT_CONTRACT_AMENDMENT','2026-09-10',user[2]['simultaneous_event_datetime'],'SECOND',user[2]['simultaneous_event_description'],information_id='EV05-I02',relation='DIFFERENT_CONTRACT_CONFOUNDING_EVENT',
          notes='목록에 같은 날 기재정정 후보 20260910800393 존재. 스위스 고객사 연결과 시각은 원문 미확인; 잘못 재사용된 신규공시 번호를 이 정정의 번호로 승계하지 않음')
    stage('EV05','3','FIRST_PRESS_RELEASE_AS_REVIEWED','2026-09-10',user[2]['first_media_datetime'],'MINUTE','한국경제 보도자료',url=user[2]['first_media_url'])
    write_csv('publication_timeline.csv',timeline)
    # A candidate is not a verified document mapping.
    candidates=[r for r in listed if r['rcept_no'] in ['20260910800388','20260910800393']]
    write_json('document_candidates.json',dict(rows=candidates,
        verified_mapping=False,note='388은 신규 공시 본문과 목록이 일치. 393은 날짜·회사·정정 제목만 확인한 후보이며 스위스 고객사/정확한 시각은 확인하지 않음.'))
    conflicts=[dict(event_id='EV01',issue='EARLIEST_PUBLICATION_SCOPE',detail='기존 EV01-I01(2023-04-21)·I02(2023-11-01) 선행 보도 존재. 2024-01-31은 사용자 검수의 회사별 확정 계약조건 첫 확인 공개; 사건 전체 절대 최초로 확정하지 않음.'),
               dict(event_id='EV05',issue='SHARED_LEGACY_URL',detail='EV05-I01/I02가 같은 비공식 URL을 공유함. I02의 다른 계약 정정에 신규 공시 DART 번호를 복사하지 않음.'),
               dict(event_id='EV05',issue='PRICE_VALUES_DIFFER',detail='사용자 1,423,000→1,415,000원, 로컬 CSV 1,412,046→1,404,107원. 가격 기준·조정 여부 미확인. 각각 보존하며 수익률 반올림만 -0.56%로 일치.')]
    write_json('linkage_and_provenance_issues.json',conflicts)
    reviews=[]
    for u in user:
        ident=u['event_id'];e=official[ident];o=next(r for r in observations if r['observation_id']==u['primary_observation_id'])
        unresolved={'EV01':'조건부 수주통지서 당시 공개 여부; 기존 2023 보도와 동일 계약 여부; 절대 최초 보도; 초 단위 시각과 헤럴드 기사 URL; 동시 사건 영향; 원문 사본 재확보',
                    'EV02':'기사 전문·정확한 게시시각 재대조; 08-22 해명 접수번호·시각·원문; 거래량 2.65배 원자료; 첫 보도 이전 공개; 동시 사건·인과관계; 08-23 본문 사본 재확보',
                    'EV05':'증권사 초 단위 기록 URL; 선행 동일 계약 보도; 스위스 계약 정정 본문·시각·접수번호 매핑; NXT 직후 체결가격; 시가 원자료; 로컬/사용자 가격 기준 차이; 독립 주가 영향'}[ident]
        reviews.append(dict(review_id=ident+'-MR-20261112',review_date=REVIEW_DATE,event_id=ident,company=u['company'],stock_code=u['stock_code'],
            event_description=u['event_description'],materiality_label=u['materiality_label'],materiality_reason=u['materiality_reason'],
            materiality_basis='USER_REVIEW_JUDGMENT_NOT_PRICE_DIRECTION',amount_krw=u['amount_krw'],amount_kind=u['amount_kind'],
            revenue_ratio_percent=u['revenue_ratio_percent'],revenue_basis='2022 연결 매출(기존 검증 기록)' if ident=='EV01' else ('2025 연결 매출(저장 원문)' if ident=='EV05' else 'NOT_APPLICABLE'),
            earliest_confirmed_publication_datetime=u['earliest_confirmed_publication_datetime'],earliest_publication_source=u['earliest_publication_source'],
            earliest_publication_scope='회사별 확정 계약조건 공개; 기존 프로젝트 배경·컨소시엄 보도와 구분' if ident=='EV01' else ('약 2조원 증자 추진 최초 확인 보도' if ident=='EV02' else '해당 유럽 고객 신규 계약 첫 확인 공식 공개'),
            earliest_publication_verification_status='USER_REVIEW_RECORDED_EARLIER_COVERAGE_NOT_EXHAUSTIVELY_CHECKED',
            earlier_disclosure_status=u['prior_publication_status'],formal_disclosure_datetime=u['formal_disclosure_datetime'],
            formal_disclosure_date=u.get('formal_disclosure_date',u['formal_disclosure_datetime'][:10]),
            formal_disclosure_time_verification='UNKNOWN' if ident=='EV02' else 'USER_RECORD_ONLY_NOT_OFFICIAL_TIMESTAMP_RECHECK',
            first_reaction_trading_date=u['first_reaction_trading_date'],reaction_session='KRX_REGULAR',primary_observation_id=u['primary_observation_id'],
            observation_window=o['window'],observation_start_date=o['start_date'],observation_end_date=o['end_date'],
            stock_return=o['stock_return'],market_return=o['market_return'],market_adjusted_return=o['market_adjusted_return'],return_unit='PERCENT',market_adjusted_return_unit='PERCENTAGE_POINT',
            return_method=o['method'],car_status='NOT_CALCULATED',
            simultaneous_events='2026-09-10 16:12:12 기존 스위스 고객 별도 계약 정정(사용자 검수; 원문 연결 미확인)' if ident=='EV05' else 'UNCONFIRMED_ADDITIONAL_REVIEW_REQUIRED',
            attribution_status='INDEPENDENT_EFFECT_UNCONFIRMED_NEARBY_DIFFERENT_CONTRACT' if ident=='EV05' else 'OBSERVED_ASSOCIATION_CAUSALITY_NOT_ESTABLISHED',
            fact_verification_status='SAVED_OFFICIAL_ORIGINAL_READ' if ident=='EV05' else 'PRIOR_VERIFICATION_RECORD_ONLY',
            market_verification_status=o['verification_status'],kind_document_id=u['kind_document_id'],dart_rcept_no=u['dart_rcept_no'],
            dart_kind_mapping_status='NOT_ASSERTED',evidence_urls=o['evidence_urls'],evidence_ids=packed([ident+'-OFFICIAL',ident+'-USER']+([ident+'-MEDIA'] if u['first_media_url'] else [])),
            review_status='USER_REVIEW_RECORDED_PARTIALLY_CORROBORATED',unresolved_issues=unresolved))
    write_csv('event_market_review.csv',reviews)
    write_csv('evidence_registry.csv',evidence)
    print(f'Created {len(reviews)} event reviews, {len(timeline)} stages, {len(observations)} observations; no CAR.')

if __name__=='__main__':main()
