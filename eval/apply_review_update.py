"""One-time, source-backed fact007 replacement and additive active review view."""
import csv
from copy import deepcopy
from decimal import Decimal,ROUND_HALF_UP
import hashlib
from html import unescape
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import score

ROOT=Path(__file__).resolve().parent.parent
BASE=ROOT/'research/disclosure_features/event_market_review'
OUT=BASE/'updates_20261112'
REV=ROOT/'eval/revisions/20261112_review_update'
POLICY_URL='https://www.korea.kr/news/policyNewsView.do?newsId=148935391'

def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def dump(path,data):
    with path.open('x',encoding='utf-8') as f:json.dump(data,f,ensure_ascii=False,indent=2);f.write('\n')

def table(name,rows):
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with (OUT/name).open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fields);w.writeheader();w.writerows(rows)

def main():
    assert not REV.exists(),'Migration already initialized; do not overwrite snapshots'
    raw=(OUT/'policy_sources/kepco_148935391.html').read_bytes()
    body=unescape(re.sub('<[^>]+>',' ',raw.decode('utf-8')))
    body=re.sub(r'\s+',' ',body)
    assert all(s in body for s in ['9.7%','24일부터','2024.10.23','한국전력'])
    planned=['eval/golden_set.jsonl','eval/scoring_rules.json','eval/complete_general_golden.py','eval/test_scoring.py',
             'eval/test_fact_rules.py','eval/test_fact_006_010_rules.py','eval/test_num_rules.py','eval/test_num_003_010_rules.py',
             'eval/test_num_011_013_rules.py','research/disclosure_features/event_market_review/validate_review.py',
             'research/disclosure_features/event_market_review/README.md','eval/golden_set_report.md']
    existing=[*(ROOT/'eval').rglob('*'),*(ROOT/'src').rglob('*'),*(ROOT/'research/disclosure_features').rglob('*')]
    hashes={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in existing
            if p.is_file() and '__pycache__' not in str(p) and OUT not in p.parents}
    REV.mkdir(parents=True)
    dump(REV/'before_hashes.json',hashes)
    for name in planned:
        dst=REV/'before'/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,dst)
    status=subprocess.run(['git','-c','safe.directory='+ROOT.as_posix(),'status','--short'],cwd=ROOT,capture_output=True,encoding='utf-8').stdout
    (REV/'git_status_before.txt').write_text(status,encoding='utf-8')
    lines=(ROOT/'eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
    golden={g['id']:g for g in map(json.loads,lines)}
    old=golden['fact-007']
    policy=dict(information_id='EV21-I01',event_id='EV21',company='한국전력',published_date='2024-10-23',
        title='주택용·일반용 전기요금 동결…물가, 서민경제 부담 등 종합 고려',url=POLICY_URL,
        source_type='GOVERNMENT_POLICY_NEWS_KEPCO_RELEASE',citation_namespace='GOV_POLICY_URL',policy_news_id='148935391',
        dart_rcept_no=None,kind_document_id=None,original_checked=True,checked_date='2026-11-12',
        checked_by='Codex (공식 정책브리핑 원문 신규 대조)',locator='2024.10.23 한국전력 표기 및 산업용 고객 24일부터 평균 9.7% 인상 본문',
        checked_finding='산업용 전기요금 평균 9.7% 인상; 2024-10-24부터 적용. 정부·한국전력 요금 정책 발표이며 DART/KIND 접수번호 없음.',
        source_snapshot='../research/disclosure_features/event_market_review/updates_20261112/policy_sources/kepco_148935391.html',
        source_sha256=hashlib.sha256(raw).hexdigest(),source_status='이번 작업에서 공식 원문 전체 정답 확인')
    new=deepcopy(old)
    for key in ['recheck','supersedes_sample_ids']:new.pop(key,None)
    new.update(question='2024년 10월 23일 한국전력이 발표한 산업용 전기요금의 평균 인상률과 시행일은?',
        answer='산업용 전기요금을 평균 9.7% 인상하며, 2024년 10월 24일부터 적용한다.',
        answer_key=['9.7%','2024-10-24'],numbers=[],must_cite=[],verified=True,
        verified_by='Codex (정부 정책브리핑 원문 신규 대조; 과거 verified 승계 아님)',verified_date='2026-11-12',
        event_ids=['EV21'],group_ids=['EV21'],information_ids=['EV21-I01'],sample_ids=[],as_of='2024-10-23',evidence=[policy],
        source_verified=True,human_materiality_approved='YES',human_final_answer_review_status='PENDING',
        verification_reason=None,source_type='GOVERNMENT_POLICY_ANNOUNCEMENT',official_source_urls=[POLICY_URL],
        citation_evaluation_limit='현행 score.py는 DART/KIND 인용 전용. 정책 URL은 evidence로 보존하되 must_cite에 가짜 14자리 번호를 만들지 않음. 정책 URL을 prediction.citations에 제출하면 현재 incorrect이므로 별도 인용 검토 필요.',
        note='신규 산업용 요금 정책 사건 EV21. EV14 체코 원전 이력과 분리. 공식 발표 원문 검증과 사용자 중요성 승인을 별도 관리.',
        revision=dict(date='2026-11-12',kind='user_requested_event_replacement',original_id='fact-007',
            original_backup='revisions/20261112_review_update/before/eval/golden_set.jsonl',prior_question=old['question'],
            prior_event_ids=old['event_ids'],prior_information_ids=old['information_ids'],
            reason='사용자 요청으로 사업부문 구분 질문을 산업용 요금 인상 사건으로 교체. 51번째 문항을 추가하지 않음.'))
    rules=json.loads((ROOT/'eval/scoring_rules.json').read_text(encoding='utf-8'))
    rule=dict(fingerprint=score.rubric_fingerprint(new),mode='complete_statement_allowlist',
        required_relations='산업용 평균 9.7% 인상 AND 2024-10-24 적용. 두 요소 모두 필수. 발표일과 시행일 구분.',
        accepted_answers=[new['answer'],'평균 9.7% 인상하며 2024년 10월 24일부터 시행합니다.',
                          '평균 인상률은 9.7%이고 시행일은 2024-10-24입니다.'],aliases={},on_unmatched='manual_review',
        basis='2026-11-12 사용자 교체 지시 및 정책브리핑 공식 원문 신규 대조. 기존 법인 구분 답변 승인 제거.',
        statement_forms=[dict(pattern=r'(?:산업용전기요금을)?평균(?P<rate>\d+(?:\.\d+)?)(?P<unit>%|퍼센트|%p)(?P<direction>인상하며|인하하며)(?P<date>\d{4}-\d{2}-\d{2})부터(?P<action>적용한다|적용합니다|시행합니다)',
            expected_groups=dict(rate=['9.7'],unit=['%','퍼센트'],direction=['인상하며'],date=['2024-10-24'],action=['적용한다','적용합니다','시행합니다']),reason='평균 인상률·퍼센트 단위·방향·시행일'),
            dict(pattern=r'평균인상률은(?P<rate>\d+(?:\.\d+)?)%이고시행일은(?P<date>\d{4}-\d{2}-\d{2})입니다',expected_groups=dict(rate=['9.7'],date=['2024-10-24']),reason='두 필수 사실과 날짜 대응')])
    rule['statement_forms'] += [dict(pattern=re.escape(score.norm(answer)),reject=True,
        reason='교체 전 한국전력/한수원 사업부문 답변은 새 요금 인상 질문의 정답이 아님')
        for answer in rules['items']['fact-007']['accepted_answers']]
    dump(REV/'fact007_replacement.json',dict(golden=new,rule=rule))
    rules['items']['fact-007']=rule
    (ROOT/'eval/scoring_rules.json').write_text(json.dumps(rules,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    changed=[]
    for line in lines:
        if json.loads(line)['id']=='fact-007':
            ending=b'\r\n' if line.endswith(b'\r\n') else b'\n'
            changed.append(json.dumps(new,ensure_ascii=False).encode('utf-8')+ending)
        else:changed.append(line)
    (ROOT/'eval/golden_set.jsonl').write_bytes(b''.join(changed))
    dump(OUT/'policy_sources/source_check.json',dict(url=POLICY_URL,sha256=policy['source_sha256'],retrieved_date='2026-11-12',
         publication_date='2024-10-23',verified_answer_fields=['industry_average_increase=9.7%','effective_date=2024-10-24'],
         source_type=policy['source_type'],timestamp_1000_verified=False,forecast_4_7_trillion='USER_REPORTED_ESTIMATE_NOT_REALIZED_REVENUE'))
    build_views(golden,new,policy)
    print('Replaced fact-007 only; official policy verified afresh; original 49 rows preserved.')

def build_views(golden,new,policy):
    reviews=read(BASE/'event_market_review.csv');stages=read(BASE/'publication_timeline.csv')
    observations=read(BASE/'market_observations.csv');evidence=read(BASE/'evidence_registry.csv')
    source_by_event={g['event_ids'][0]:g['evidence'][0] for k,g in golden.items() if k in ['fact-001','fact-002','fact-003','fact-004','fact-005','fact-006']}
    source_by_event['EV21']=policy
    claims=[dict(event_id='EV09',fact_id='fact-004',company='NAVER',stock_code='035420',description='2023-05-08 자사주 소각·주주환원 정책',
        first_date='2023-05-08',first_time='2023-05-08T08:08+09:00',media_url='https://www.asiae.co.kr/realtime/sokbo_viewNew.htm?idxno=2023050808082128823',
        reason='향후 3년간 매년 발행주식수 1% 소각 계획으로 주주환원·유통주식에 중요',primary_date='2023-05-08',returns=[('2023-05-08','5.56','5.07','FIRST_MEDIA_DAY_MIXED_EARNINGS_AI')],
        simultaneous='동일일 실적 발표·AI 사업 계획 공개(사용자 검수; 개별 원문 추가 확인)',unresolved='기사 08:08 원문 접근 실패; 절대 최초 공개 여부; 거래량 2.26배 원자료; 소각 정책 독립 효과',volume_ratio='2.26'),
      dict(event_id='EV10',fact_id='fact-005',company='KT',stock_code='030200',description='2026-02-10 기존 환원계획의 2,500억원 신탁 집행 결정',first_date='2024-11-05',first_time='',media_url='',
        reason='기존 장기 환원계획의 2,500억원 취득 신탁 구체화로 중요; 신규 정책 발표와 구분',primary_date='2026-02-11',returns=[('2026-02-10','2.36','','DECISION_DAY_OTHER_ANNOUNCEMENTS'),('2026-02-11','3.29','','DAY_AFTER_DECISION_MIXED_EVENTS')],
        simultaneous='당일 실적·배당 등 발표 중복(개별 기사/공시 시각 미확인)',unresolved='2024-11 선행 계획과 현 신탁 연결 원문 추가 확인; 원문은 2025-11-11 계획도 참조; 개시일은 03-10으로 결정일과 구분; 실적·배당 인과 영향 미확정',volume_ratio=''),
      dict(event_id='EV11',fact_id='fact-006',company='SK이노베이션',stock_code='096770',description='SK이노베이션·SK E&S 합병 추진 및 결정',first_date='2024-06-20',first_time='',media_url='',
        reason='대규모 합병으로 존속·소멸 법인 및 사업구조에 중요',primary_date='2024-07-18',returns=[('2024-06-20','15.57','','EARLY_MEDIA_DAY'),('2024-07-17','5.65','','BEFORE_AFTER_HOURS_FORMAL_ANNOUNCEMENT'),('2024-07-18','-3.17','','FIRST_POST_FORMAL_REGULAR_SESSION')],
        simultaneous='SK온 관련 사업 재편 등 동시 이벤트(개별 영향 미확정)',unresolved='06-20 최초 보도 원문·시각; 07-17 장후 정확한 시각; SK온 동시 재편 독립 영향',volume_ratio=''),
      dict(event_id='EV21',fact_id='fact-007',company='한국전력',stock_code='015760',description='2024년 10월 산업용 전기요금 평균 9.7% 인상',first_date='2024-10-23',first_time='2024-10-23T10:00+09:00',media_url='',
        reason='산업용 전기 판매단가 조정으로 매출·재무에 중요; 연간 약 4.7조원 증수는 추정이며 실현 수익 아님',primary_date='2024-10-24',returns=[('2024-10-23','0.69','','ANNOUNCEMENT_DAY'),('2024-10-24','5.01','5.73','EFFECTIVE_DAY_AFTER_ANNOUNCEMENT')],
        simultaneous='다른 동시 사건 영향 미확인',unresolved='최초 보도 10시 원문·절대 최초 여부; 4.7조원 추정의 원자료와 가정; 인과관계; 정책 URL 인용은 현 채점기에서 수동 검토',volume_ratio='')]
    dump(OUT/'user_review_claims.json',dict(date='2026-11-12',approval_scope='MATERIALITY_ONLY',events=claims,
        prior_events='EV01/EV02/EV05 existing review IDs and observations reused; no duplicate creation'))
    p={r['날짜']:r for r in read(ROOT.parent/'주가.csv')};ix={r['날짜']:r for r in read(ROOT.parent/'코스피_코스닥_지수.csv')};dates=sorted(p)
    template=reviews[0];stage_template=stages[0];obs_template=observations[0];ev_template=evidence[0]
    def add_stage(c,suffix,stage_type,day,text,time='',relation='SAME_RESEARCH_EVENT',info='',source=None,occurrence=''):
        r={k:'' for k in stage_template};r.update(stage_id=c['event_id']+'-MR-20261112-U'+str(suffix),review_id=c['event_id']+'-MR-20261112',event_id=c['event_id'],stage_type=stage_type,
          occurrence_date=occurrence,publication_date=day,publication_datetime=time,datetime_precision='MINUTE' if time else 'DATE',content=text,
          source_status='USER_REVIEW_OR_PRIOR_RECORD_ONLY' if source is None else ('SAVED_ORIGINAL_READ' if source.get('source_snapshot') else 'PRIOR_VERIFICATION_RECORD_ONLY'),
          legacy_information_id=info,relationship=relation,evidence_url=(source or {}).get('url',''),citation_namespace=(source or {}).get('citation_namespace',''),document_id=(source or {}).get('document_id',''),
          notes='분 단위 시각은 사용자 검수값; 공식 본문 시각 재검증과 구분',
          publication_datetime_verification_status='USER_REVIEW_PENDING_SOURCE_TIME' if time else 'DATE_ONLY_TIME_UNKNOWN')
        stages.append(r)
    for c in claims:
        eid=c['event_id'];s=source_by_event[eid];rid=eid+'-MR-20261112'
        for n,(day,user_sr,user_ar,phase) in enumerate(c['returns'],1):
            start=dates[dates.index(day)-1];sr=(Decimal(p[day][c['company']])/Decimal(p[start][c['company']])-1)*100
            mr=(Decimal(ix[day]['코스피지수'])/Decimal(ix[start]['코스피지수'])-1)*100;ar=sr-mr
            assert abs(sr-Decimal(user_sr))<Decimal('.005')
            if user_ar:assert abs(ar-Decimal(user_ar))<Decimal('.005')
            o={k:'' for k in obs_template};o.update(event_id=eid,review_id=rid,company=c['company'],observation_id=rid+'-O'+str(n),window=phase,start_date=start,end_date=day,
              stock_return=user_sr,market_return=str(mr.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)),market_adjusted_return=user_ar or str(ar.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)),
              local_start_close_krw=p[start][c['company']],local_end_close_krw=p[day][c['company']],local_index_start=ix[start]['코스피지수'],local_index_end=ix[day]['코스피지수'],
              local_stock_return_percent=str(sr),local_market_return_percent=str(mr),local_market_adjusted_return_pp=str(ar),benchmark='KOSPI',return_unit='PERCENT',market_adjusted_return_unit='PERCENTAGE_POINT',
              method='SIMPLE_ENDPOINT_RETURN_MINUS_SAME_WINDOW_KOSPI_RETURN',stock_return_provenance='USER_REVIEW; LOCAL_CSV_ROUNDING_MATCH',market_return_provenance='LOCAL_CSV_RATIO',adjusted_return_provenance='USER_REVIEW_AND_LOCAL_CSV' if user_ar else 'LOCAL_CSV_RATIO_DIFFERENCE',
              local_price_path='../주가.csv',local_market_path='../코스피_코스닥_지수.csv',verification_status='USER_OBSERVATION_CORROBORATED_BY_LOCAL_CSV_ROUNDING',car_status='NOT_CALCULATED',causal_attribution='NOT_ESTABLISHED',
              volume_ratio_user_reported=c['volume_ratio'],volume_verification_status='NO_HISTORICAL_VOLUME_SOURCE' if c['volume_ratio'] else 'NOT_APPLICABLE',price_basis_status='LOCAL_CLOSE_SERIES_BASIS_NOT_INDEPENDENTLY_VERIFIED',
              evidence_urls=json.dumps([s['url']],ensure_ascii=False),reaction_phase=phase)
            observations.append(o)
        primary=next(o for o in observations if o['event_id']==eid and o['end_date']==c['primary_date'])
        r={k:'' for k in template};r.update(review_id=rid,review_date='2026-11-12',event_id=eid,company=c['company'],stock_code=c['stock_code'],event_description=c['description'],materiality_label='YES',
           materiality_reason=c['reason'],materiality_basis='USER_REVIEW_JUDGMENT_NOT_PRICE_DIRECTION',earliest_confirmed_publication_datetime=c['first_time'],earliest_publication_date=c['first_date'],
           earliest_publication_source='사용자 첫 확인 보도; 미확보 시각·기사 원문은 검증 대기',earliest_publication_scope='해당 정책/추진의 최초 확인 공개; 절대 최초 확인 미완료',
           earliest_publication_verification_status='USER_REVIEW_PENDING_TIMESTAMP_CHECK',earlier_disclosure_status='UNCONFIRMED_ADDITIONAL_REVIEW_REQUIRED',formal_disclosure_date=s['published_date'],formal_disclosure_datetime='',formal_disclosure_time_verification='UNKNOWN',
           first_reaction_trading_date=c['returns'][0][0],reaction_session='KRX_REGULAR',primary_observation_id=primary['observation_id'],observation_window=primary['window'],observation_start_date=primary['start_date'],observation_end_date=primary['end_date'],
           stock_return=primary['stock_return'],market_return=primary['market_return'],market_adjusted_return=primary['market_adjusted_return'],return_unit='PERCENT',market_adjusted_return_unit='PERCENTAGE_POINT',return_method=primary['method'],car_status='NOT_CALCULATED',
           simultaneous_events=c['simultaneous'],attribution_status='INDEPENDENT_EFFECT_UNCONFIRMED_MIXED_EVENTS',fact_verification_status='SAVED_OFFICIAL_ORIGINAL_READ' if s.get('source_snapshot') else 'PRIOR_VERIFICATION_RECORD_ONLY',
           market_verification_status=primary['verification_status'],kind_document_id=s.get('document_id','') if s['citation_namespace']=='KIND_document' else '',dart_rcept_no='',dart_kind_mapping_status='NOT_ASSERTED',evidence_urls=json.dumps([s['url']],ensure_ascii=False),
           evidence_ids=json.dumps([eid+'-OFFICIAL',eid+'-USER'],ensure_ascii=False),review_status='USER_REVIEW_RECORDED_PARTIALLY_CORROBORATED',unresolved_issues=c['unresolved'])
        if eid=='EV09':r.update(policy_horizon_years='3',annual_retirement_percent_of_issued_shares='1',policy_status='PLAN_NOT_COMPLETED',first_media_timestamp_verified='NO')
        if eid=='EV10':r.update(amount_krw='250000000000',amount_kind='BUYBACK_TRUST_PLANNED_EXECUTION',contract_start_date='2026-03-10',contract_end_date='2026-09-09',policy_role='EXECUTION_OF_EXISTING_PLAN',first_publication_status='2024-11 사용자/기존 조사; 이번 신탁 원문은 2025-11-11 계획도 참조하므로 연결 추가 확인')
        if eid=='EV11':r.update(surviving_company='SK이노베이션',absorbed_company='SK E&S',formal_disclosure_session='AFTER_KRX_CLOSE_USER_REVIEW',formal_reaction_trading_date='2024-07-18')
        if eid=='EV21':r.update(amount_krw='',amount_kind='TARIFF_POLICY_NOT_CONTRACT',effective_date='2024-10-24',average_increase_percent='9.7',annual_revenue_increase_estimate_krw='4700000000000',revenue_estimate_status='USER_REPORTED_FORECAST_NOT_REALIZED',source_type='GOVERNMENT_POLICY_ANNOUNCEMENT')
        reviews.append(r)
        evidence.append(dict(ev_template, evidence_id=eid+'-OFFICIAL',event_id=eid,source_type=s.get('source_type','OFFICIAL_DOCUMENT'),url=s['url'],namespace=s['citation_namespace'],document_id=s.get('document_id',''),
           local_path=s.get('source_snapshot',''),source_sha256=s.get('source_sha256',''),verification_status='SAVED_ORIGINAL_READ' if s.get('source_snapshot') else 'PRIOR_VERIFICATION_RECORD_ONLY',supports='정책/공시 본문 사실; 시각·인과효과·사용자 승인과 구분'))
        evidence.append(dict(ev_template,evidence_id=eid+'-USER',event_id=eid,source_type='USER_REVIEW',url=c['media_url'],namespace='',document_id='',local_path='updates_20261112/user_review_claims.json',source_sha256='',verification_status='USER_PROVIDED_PARTIALLY_CORROBORATED',supports='중요성 승인과 시각·거래량·동시 사건 주장; 객관 검증 완료 의미 아님'))
        if eid=='EV09':
            add_stage(c,1,'FIRST_MEDIA_AS_REVIEWED','2023-05-08','08:08 기사; 접근 실패로 시각 미검증',c['first_time']);add_stage(c,2,'POLICY_DISCLOSURE','2023-05-08','향후 3년 매년 발행주식수 1% 소각 계획',info='EV09-I01',source=s)
            add_stage(c,3,'SIMULTANEOUS_EARNINGS_AI','2023-05-08',c['simultaneous'],relation='CONFOUNDING_OTHER_ANNOUNCEMENTS')
        elif eid=='EV10':
            add_stage(c,1,'LEGACY_LONG_TERM_POLICY','2024-11-05','기존 장기 환원계획(과거 조사); 당시 원문과 현 계약 참조 연결 추가 확인',info='EV10-I01')
            add_stage(c,2,'SPECIFIC_TRUST_EXECUTION_DECISION','2026-02-10','2,500억원; 신규 정책 발표가 아닌 기존 계획의 집행 구체화',info='EV10-I02',source=s)
            add_stage(c,3,'TRUST_START','', '2026-03-10 계약 시작; 공개일과 구분',occurrence='2026-03-10');add_stage(c,4,'TRUST_END','', '2026-09-09 계약 종료',occurrence='2026-09-09')
        elif eid=='EV11':
            add_stage(c,1,'EARLY_MERGER_MEDIA','2024-06-20','합병 추진 선행 보도',info='EV11-I01')
            add_stage(c,2,'AFTER_CLOSE_MERGER_DECISION','2024-07-17','장 마감 후 결정공시(사용자 검수); 존속 SK이노베이션·소멸 SK E&S',info='EV11-I03',source=s)
            add_stage(c,3,'SIMULTANEOUS_SKON_RESTRUCTURING','2024-07-17',c['simultaneous'],relation='CONFOUNDING_OTHER_ANNOUNCEMENTS')
        else:
            add_stage(c,1,'GOVERNMENT_KEPCO_TARIFF_ANNOUNCEMENT','2024-10-23','산업용 평균 9.7% 인상; 10시 주장 검증 대기',c['first_time'],source=s)
            stages[-1]['legacy_information_id']='';stages[-1]['information_id']='EV21-I01'
            add_stage(c,2,'TARIFF_EFFECTIVE','', '2024-10-24 시행; 발표일 아님',occurrence='2024-10-24');stages[-1]['information_id']='EV21-I02'
    fact_ids={'EV01':'fact-001','EV02':'fact-002','EV05':'fact-003','EV09':'fact-004','EV10':'fact-005','EV11':'fact-006','EV21':'fact-007'}
    for r in reviews:
        r.update(fact_id=fact_ids[r['event_id']],human_materiality_approved='YES',human_final_answer_review_status='PENDING',human_approval_scope='MATERIALITY_ONLY')
        if r['event_id']=='EV05':r['counterparty_disclosure']='유럽 소재 제약사; 실명 비공개. 7.70% 규모 자체가 중요성 근거. 기존 가격 기준 차이 미해결.'
    table('event_market_review.csv',reviews);table('publication_timeline.csv',stages);table('market_observations.csv',observations);table('evidence_registry.csv',evidence)
    master=read(ROOT/'research/disclosure_features/event_master.csv');mapping=[];active=[]
    reviewed_descriptions={r['event_id']:r['event_description'] for r in reviews}
    for r in master:
        eid=r['사건 ID'];mapping.append(dict(event_id=eid,company=r['기업'],stock_code=r['종목코드'],active='NO' if eid=='EV14' else 'YES',superseded_by='EV21' if eid=='EV14' else '',
            human_materiality_approved='YES' if eid in fact_ids else 'PENDING',reason='기존 체코 사건은 보존하되 분석 활성 표본에서 제외' if eid=='EV14' else '기존 사건 유지'))
        if eid!='EV14':active.append(dict(event_id=eid,company=r['기업'],stock_code=r['종목코드'],event_description=reviewed_descriptions.get(eid,r['사건명']),source_registry='original_event_master; current review description if approved'))
    mapping.append(dict(event_id='EV21',company='한국전력',stock_code='015760',active='YES',superseded_by='',human_materiality_approved='YES',reason='한국전력 산업용 요금 인상 정책으로 활성 사례 교체; EV14 ID 불변'))
    active.append(dict(event_id='EV21',company='한국전력',stock_code='015760',event_description=reviewed_descriptions['EV21'],source_registry='event_registry_additions.csv'))
    table('active_event_mapping.csv',mapping);table('active_events.csv',active)
    table('event_registry_additions.csv',[dict(event_id='EV21',company='한국전력',stock_code='015760',event_type='GOVERNMENT_UTILITY_TARIFF_POLICY',event_description='2024-10 산업용 요금 인상',source_type='GOVERNMENT_POLICY_ANNOUNCEMENT')])
    table('information_registry_additions.csv',[dict(information_id='EV21-I01',event_id='EV21',publication_date='2024-10-23',occurrence_date='2024-10-23',stage='POLICY_ANNOUNCEMENT',url=POLICY_URL),
        dict(information_id='EV21-I02',event_id='EV21',publication_date='',occurrence_date='2024-10-24',stage='EFFECTIVE_DATE_NOT_PUBLICATION',url=POLICY_URL)])
    dump(BASE/'current_review.json',dict(version='20261112_fact001_007',directory='updates_20261112',event_count=7,active_event_count=20,
        original_three_event_package='historical baseline retained; no overwrites',human_approval_scope='MATERIALITY_ONLY'))

if __name__=='__main__':main()
