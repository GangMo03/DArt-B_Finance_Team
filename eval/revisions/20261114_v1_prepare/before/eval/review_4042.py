"""Bounded final review of positions 40 and 42; official sources, no CAR."""
import csv
import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path
import score

ROOT=Path(__file__).resolve().parents[1]
REV=ROOT/'eval/revisions/20261113_review_4042'
BASE=ROOT/'research/disclosure_features/event_market_review'
OUT=BASE/'updates_20261113_resp007_rej002'
IDS=['resp-007','rej-002']


def definitions():
    return [dict(id='resp-007',event_id='EV48',company='효성중공업',stock='298040',corp='01316245',representative='20260417800636',chain_root='20260102800499',as_of='2026-04-17',
      question='효성중공업의 부산 명장공원 공동주택 공사계약은 최초 공시의 조건부 계약에서 어떻게 해지로 전환됐는가? 계약금액과 매출 대비 규모를 설명하고, 해지금액을 실제 손실로 볼 수 있는지 구분하시오.',
      answer='효성중공업은 2026-01-02 부산 명장공원 공동주택(1, 2BL) 신축공사 계약을 공시했으며 계약상대는 정상시티파크다. 계약금액은 524,868,000,000원으로 2024년 연결매출 4,894,979,612,220원 대비 10.72%이고, 공사기간은 실착공일부터 51개월이었다. 2026년 3월까지 관련 PF대출약정 등이 체결되지 않으면 해제될 수 있는 조건이 있었다. 이후 시행사의 계약조건 충족이 어려워 시행사가 해지를 요청했고, 효성중공업이 해지 동의 공문을 발송한 2026-04-17에 동일 계약의 해지를 공시했다. 해지는 착공 전 사업조건 협의 단계에서 이루어졌다. 해지금액 524,868,000,000원은 취소된 계약 규모이며 그 전액을 실제 손해배상·기투입원가·회계상 확정 손실로 볼 수 없다. 확보한 두 공시로는 그러한 실제 손실액을 확인할 수 없다.',
      sources=['20260102800499','20260417800636'],required=['20260102800499','20260417800636'],
      elements=['524,868,000,000','10.72%','PF','착공 전'],
      relations='원계약→동일계약 해지; 계약524868000000원/2024연결매출10.72%; PF선행조건; 착공전; 해지계약 규모≠확정손실',
      negatives=['계약 해지로 524,868,000,000원의 회계상 손실이 확정됐다.','2026년 4월 17일 해지는 이미 착공한 공사의 준공 후 해지다.','PF대출약정 조건 없이 무조건 이행되는 계약이었다.','계약금액은 524,868,000원이며 매출 대비 10.72%다.','원공시와 해지 공시는 서로 다른 공사계약이다.'],
      unresolved='최초 공시 계약(수주)일 2025-12-31과 해지 공시 설명의 2026-01-02 계약 표기가 다름. 정확한 체결일은 필수 정답에서 제외. 실제 손해배상·기투입원가·회계손실 및 후속 소송·합의는 미확인. 선행 보도 전수조사 및 독립적 주가 효과 미확인.'),
      dict(id='rej-002',event_id='EV49',company='현대글로비스',stock='086280',corp='00360595',representative='20260520800548',chain_root='20260520800548',as_of='2026-08-14',
      question='현대글로비스의 HMG퓨처콤플렉스 출자는 2026년 5월 최초 결정과 정정을 거쳐 상반기 말까지 어떻게 진행됐는가? 총 출자계획·지분율·자기자본 대비 규모와 실제 출자액을 구분하고, 후속 출자금액을 중복 합산하지 않도록 설명하시오.',
      answer='현대글로비스는 2026-05-20 업무 및 신규 연구 거점 확보를 위해 에이치엠지퓨처콤플렉스에 총 672,000,000,000원을 출자하고 최종 672,000주, 지분율 8.4%를 취득할 계획을 결정했다. 이는 현대글로비스의 2025년 연결 자기자본 10,388,454,000,000원 대비 6.5%이며, 2026년부터 2030년까지 분납하고 최종 취득 예정일은 2030-12-23이었다. 2026-05-21 정정은 합작투자계약 체결에 따른 권리 조항의 구체화이며 총액·예상 지분율을 바꾼 것이 아니다. 기업집단에서 제외된 당사자의 주식에 대한 매도청구와 제3자 매각 시 우선매수제의 권리는 무조건적인 원금 보장이 아니다. 2026-06-17 후속 공시의 598,500,000,000원은 최초 설립 출자와 향후 출자를 포함한 총계획 672,000,000,000원 중 2026년 6월부터 2030년까지 분할 납입할 부분이므로 두 금액을 더하지 않는다. 2026-08-14 공개된 반기보고서는 2026년 상반기 실제 자본출자 147,000,000,000원과 취득 지분율 8.4%, 상반기 말 잔여 출자약정 525,000,000,000원을 확인한다. 147,000,000,000원과 525,000,000,000원의 합계가 총계획과 일치하지만 전체 출자가 완료된 것은 아니다. 연결 장부금액 147,030,516천원은 지분법 변동을 반영한 값으로 실제 출자액과 다르다. 이 실제 납입 정보는 8월 반기보고서에서 확인한 것이며 5월 당시 알려진 정보로 소급하지 않고 현대자동차의 출자액과도 혼동하지 않는다.',
      sources=['20260520800548','20260521800606','20260617000374','20260814002854_section36','20260814002854_section52','20260814002854_section77'],required=['20260520800548','20260521800606','20260617000374','20260814002854'],
      elements=['672,000,000,000','672,000주','8.4%','6.5%','598,500,000,000','147,000,000,000','525,000,000,000'],
      relations='현대글로비스 총계획6720억/672000주/8.4%/2025연결자기자본6.5%; 5985억은 포함; 반기실제1470억+잔여5250억; 계획≠납입완료; 8월공개소급금지; 권리≠원금보장',
      negatives=['현대글로비스의 총 출자금액은 672,000,000,000원과 598,500,000,000원을 합친 1,270,500,000,000원이다.','2026년 5월 20일 현대글로비스는 이미 672,000,000,000원의 납입을 완료했다.','현대자동차의 출자액을 현대글로비스의 실제 출자액으로 사용한다.','주주간계약은 현대글로비스에 무조건적인 원금 보장을 제공한다.','2026년 5월 최초 공시에서 상반기 실제 납입 147,000,000,000원이 확인됐다.','현대글로비스의 상반기 실제 출자액은 연결 장부금액인 147,030,516,000원이다.','예상 지분율은 84%이고 자기자본 대비 비중은 65%다.'],
      unresolved='개별 분할 납입의 일별 실행일·2030년 최종 전체 납입 완료는 이번 근거로 확정하지 않음. 6월 후속 금액은 계획 일부이며 8월 반기 공시의 상반기 실제 집행으로 바꾸어 읽지 않음. 공시 이전 최초 언론 공개·독립적 시장 영향은 미확인. 반기보고서는 EDA 6월말 cutoff 이후 자료임.')]


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def table(name, rows):
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with (OUT / name).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fields); w.writeheader(); w.writerows(rows)


def apply():
    assert not (REV/'replacements.json').exists(), 'Already applied'
    raw=(ROOT/'eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
    rules=json.loads((ROOT/'eval/scoring_rules.json').read_text(encoding='utf-8'))
    assert len(raw)==50 and sum(json.loads(r)['verified'] for r in raw)==41
    assert [json.loads(raw[i])['id'] for i in [39,41]]==IDS
    known=set()
    for p in (ROOT/'research/disclosure_features').rglob('*.csv'):
        if OUT in p.parents:continue
        with p.open(encoding='utf-8-sig',newline='') as f:
            for r in csv.DictReader(f):
                for k in ('event_id','사건 ID'):
                    if r.get(k):known.add(r[k])
    assert not {'EV48','EV49'} & known
    patches={}; infos=[]; stages=[]; reviews=[]; registry=[]; links=[]; approvals=[]
    for pos,c in zip([39,41],definitions()):
        evidence=[];eid=c['event_id']
        for n,key in enumerate(c['sources'],1):
            m=json.loads((OUT/'sources'/f'{key}.json').read_text(encoding='utf-8'))
            assert hashlib.sha256((ROOT/m['file']).read_bytes()).hexdigest()==m['sha256']
            ident=m['document_id'];date=f'{ident[:4]}-{ident[4:6]}-{ident[6:8]}';iid=f'{eid}-R4042-I{n:02}'
            evidence.append(dict(information_id=iid,event_id=eid,company=c['company'],published_date=date,url=m['url'],document_id=ident,citation_namespace='DART',dart_rcept_no=ident,title=m.get('section_title',m['text'][:60]),original_checked=True,checked_by='AI 공식 원문 직접 대조',checked_date='2026-11-13',locator=m.get('section_title','본문 및 정정표'),checked_finding=m['text'][:2200],source_snapshot='../'+m['file'],source_sha256=m['sha256']))
            infos.append(dict(information_id=iid,event_id=eid,document_id=ident,citation_namespace='DART',published_date=date,url=m['url'],source_sha256=m['sha256']))
            stages.append(dict(event_id=eid,stage_id=f'{eid}-R4042-T{n:02}',information_id=iid,publication_date=date,document_id=ident,namespace='DART',source_url=m['url'],content=m['text'][:2500],relationship='SAME_ECONOMIC_EVENT'))
            links.append(dict(event_id=eid,document_id=ident,namespace='DART',relationship='SAME_ECONOMIC_EVENT',research_chain_root=c['chain_root'],original_eda_unchanged='YES',source_url=m['url']))
        g=dict(id=c['id'],type='변경이력',question=c['question'],answer=c['answer'],answer_key=c['elements'],numbers=[],must_cite=c['required'],must_not=['수익을 보장'],verified=True,verified_by='AI 공식 공시·정정본·사업보고서 직접 대조',verified_date='2026-11-13',disputed=False,event_ids=[eid],group_ids=[eid],information_ids=[e['information_id'] for e in evidence],sample_ids=[],as_of=c['as_of'],evidence=evidence,importance_approved='PENDING',human_materiality_approved='PENDING',materiality_recommendation='YES',human_approval_scope='RECOMMENDATION_NOT_FINAL_APPROVAL',human_final_answer_review_status='PENDING',policy_reviewed=False,representative_rcept_no=c['representative'],representative_publication_date=f"{c['representative'][:4]}-{c['representative'][4:6]}-{c['representative'][6:8]}",verification_reason=None,unresolved_supplement=c['unresolved'],note='40/42 공식 원문 검수. 예정·실행 및 경제적 범위 구분. 미확인 보조사항은 필수 정답에서 제외; 시장 반응은 인과효과나 신규 CAR가 아님.')
        rule=dict(fingerprint=score.rubric_fingerprint(g),mode='complete_statement_allowlist',required_relations=c['relations'],accepted_answers=[g['answer'],'공식 자료의 기록을 구분하면 다음과 같습니다. '+g['answer']],aliases={},on_unmatched='manual_review',basis='공식 원문 전체 대조. required_relations는 설명용; 완전 진술만 자동 승인, 새 표현·추가 모순은 수동검토.',statement_forms=[dict(pattern=re.escape(score.norm(s)),reject=True,reason='금액·경제적 범위·상태 혼동') for s in c['negatives']])
        patches[c['id']]=dict(prior_golden=json.loads(raw[pos]),prior_rule=rules['items'].get(c['id']),golden=g,rule=rule,negative_answers=c['negatives'])
        ending=b'\r\n' if raw[pos].endswith(b'\r\n') else b'\n';raw[pos]=json.dumps(g,ensure_ascii=False).encode()+ending;rules['items'][c['id']]=rule
        registry.append(dict(event_id=eid,company=c['company'],stock_code=c['stock'],corp_code=c['corp'],event_description=c['question'],representative_rcept_no=c['representative'],importance_approved='PENDING',human_final_answer_review_status='PENDING'))
        reviews.append(dict(review_id=f'{eid}-R4042',event_id=eid,company=c['company'],question_id=c['id'],materiality_label='YES_RECOMMENDED',human_materiality_approved='PENDING',human_final_answer_review_status='PENDING',fact_verification_status='CORE_OFFICIAL_CHECKED',unresolved_issues=c['unresolved'],attribution_status='NOT_ESTABLISHED',car_status='READ_EXISTING_ONLY'))
        approvals.append(dict(question_id=c['id'],event_id=eid,importance_approved='PENDING',source_verified='true',final_answer_human_review='PENDING'))
    (ROOT/'eval/golden_set.jsonl').write_bytes(b''.join(raw));dump(ROOT/'eval/scoring_rules.json',rules);dump(REV/'replacements.json',patches)
    for name,rows in [('event_registry_additions.csv',registry),('information_registry_additions.csv',infos),('publication_timeline.csv',stages),('economic_event_links.csv',links),('event_market_review.csv',reviews),('question_importance_approvals.csv',approvals)]:table(name,rows)
    dump(OUT/'review_manifest.json',dict(parent_directory='updates_20261113_rej009_010',new_event_ids=['EV48','EV49'],reused_event_ids=[],question_ids=IDS,merge_key='event_id',preserve_parent_reviews=True,information_cutoff='2026-08-14'))
    pointer=json.loads((BASE/'current_review.json').read_text(encoding='utf-8'));pointer.update(version='20261113_resp007_rej002',directory=OUT.name,event_count=48,active_event_count=48,approved_materiality_events=37,pending_materiality_events=11,previous_version='updates_20261113_rej009_010');dump(BASE/'current_review.json',pointer)


def supplement():
    eda=json.loads(re.search(r'<script id="dataset"[^>]*>(.*?)</script>',(ROOT/'actual_eda.html').read_text(encoding='utf-8'),re.S).group(1))
    prices={(r[0],r[1]):r for r in eda['prices']};observations=[]
    for p in sorted((OUT/'sources').glob('price_*.json')):
        code,a,b=p.stem[len('price_'):].split('_')
        if code=='KOSPI':continue
        data=json.loads(p.read_text(encoding='utf-8'));ixdata=json.loads((p.parent/f'price_KOSPI_{a}_{b}.json').read_text(encoding='utf-8'));ix={r[0]:r for r in ixdata['rows'][1:]}
        for prev,cur in zip(data['rows'][1:],data['rows'][2:]):
            date=f'{cur[0][:4]}-{cur[0][4:6]}-{cur[0][6:]}';sr=(Decimal(str(cur[4]))/Decimal(str(prev[4]))-1)*100;mr=(Decimal(str(ix[cur[0]][4]))/Decimal(str(ix[prev[0]][4]))-1)*100
            er=prices.get((code,date));observations.append(dict(observation_id=f'{code}-{date}',event_id='EV48' if code=='298040' else 'EV49',trading_date=date,previous_trading_date=prev[0],previous_close=prev[4],close=cur[4],volume=cur[5],market_close=ix[cur[0]][4],previous_market_close=ix[prev[0]][4],stock_return_pct=str(sr),market_return_pct=str(mr),simple_market_adjusted_pp=str(sr-mr),source_url=data['url'],verification_status='PORTAL_EDA_MATCH' if er and er[2:4]==[cur[4],cur[5]] else 'PORTAL_EDA_OUTSIDE_CUTOFF' if not er else 'PORTAL_EDA_CONFLICT',price_basis='NOT_DIRECT_KRX; SESSION_ADJUSTMENT_UNCONFIRMED',attribution_status='NOT_ESTABLISHED',car_status='READ_EXISTING_ONLY; NO_NEW_CAR'))
    table('market_observations.csv',observations)
    times={}
    for p in (OUT/'sources').glob('listing_*.json'):
        d=json.loads(p.read_text(encoding='utf-8'));times[d['document_id']]=d['rows'][0].split()[0]
    reactions={'20260102800499':'2026-01-05','20260417800636':'2026-04-20','20260520800548':'2026-05-21','20260521800606':'2026-05-22','20260617000374':'2026-06-18','20260814002854':'2026-08-18'}
    with (OUT/'publication_timeline.csv').open(encoding='utf-8-sig',newline='') as f:stages=list(csv.DictReader(f))
    for x in stages:
        rid=x['document_id'];x['publication_time']=times.get(rid,'');x['time_precision']='MINUTE_OFFICIAL_LIST' if rid in times else 'DATE_ONLY';x['first_regular_reaction_trading_date']=reactions.get(rid,'')
        x['stage_kind']={'20260102800499':'CONDITIONAL_ORIGINAL_CONTRACT','20260417800636':'PRE_CONSTRUCTION_TERMINATION','20260520800548':'INITIAL_INVESTMENT_PLAN','20260521800606':'SHAREHOLDER_RIGHTS_CORRECTION','20260617000374':'PART_OF_TOTAL_PLAN','20260814002854':'HALF_YEAR_ACTUAL_AND_REMAINING_COMMITMENT'}.get(rid,'')
        x['information_as_of']='2026-06-30' if rid=='20260814002854' else x['publication_date']
    table('publication_timeline.csv',sorted(stages,key=lambda x:(x['publication_date'],x['information_id'])))
    md=eda['metadata'];records=list(md.values()) if isinstance(md,dict) else md;context=[]
    for c in definitions():
        corp=c['corp'];days=['20260102','20260105','20260417','20260420'] if c['event_id']=='EV48' else ['20260520','20260521','20260522','20260617','20260618','20260814','20260818']
        for day in days:
            context.append(dict(event_id=c['event_id'],date=day,coverage='BEYOND_EDA_CUTOFF' if day>'20260630' else 'EXISTING_EDA_ONLY',filings=[r for r in records if r.get('corp_code')==corp and r.get('rcept_dt')==day],scope='does not exclude news or market-wide confounding'))
    dump(OUT/'simultaneous_filings.json',context)
    dump(OUT/'eda_linkage.json',dict(source='actual_eda.html',sha256=hashlib.sha256((ROOT/'actual_eda.html').read_bytes()).hexdigest(),**json.loads((REV/'eda_candidates.json').read_text(encoding='utf-8'))))
    with (OUT/'event_market_review.csv').open(encoding='utf-8-sig',newline='') as f:reviews=list(csv.DictReader(f))
    for x in reviews:
        if x['event_id']=='EV48':
            x.update(materiality_reason='2024년 연결매출 대비10.72% 규모의 조건부 공사계약이 착공 전 해지로 바뀌어 수주 및 사업계획 기대가 변경됨. 해지금액은 손실액 아님.',earliest_confirmed_official_publication_datetime='2026-01-02T16:03+09:00',first_regular_reaction_trading_date='2026-01-05',representative_publication_datetime='2026-04-17T16:26+09:00',representative_regular_reaction_trading_date='2026-04-20')
        else:
            x.update(materiality_reason='2025년 연결자기자본 대비6.5%의 다년간 출자계획과 실제집행·잔여약정은 현금흐름·업무거점 계획에 중요. 출자완료·원금보장 아님.',earliest_confirmed_official_publication_datetime='2026-05-20T16:29+09:00',first_regular_reaction_trading_date='2026-05-21',representative_publication_datetime='2026-05-20T16:29+09:00',representative_regular_reaction_trading_date='2026-05-21')
        x.update(datetime_precision='MINUTE_OFFICIAL_LIST',earlier_news_status='UNCONFIRMED_NOT_ABSENT',market_verification_status='PORTAL; NOT_DIRECT_KRX; SESSION_ADJUSTMENT_UNCONFIRMED')
    table('event_market_review.csv',reviews)


def seal():
    ledger={}
    for name,h in json.loads((REV/'before_hashes.json').read_text(encoding='utf-8')).items():
        p=ROOT/name;assert p.is_file(),name;now=hashlib.sha256(p.read_bytes()).hexdigest()
        if now!=h:
            b=REV/'before'/name;assert b.is_file() and hashlib.sha256(b.read_bytes()).hexdigest()==h,('no backup',name)
            ledger[name]=dict(before_sha256=h,after_sha256=now)
    dump(REV/'authorized_changes.json',ledger)
    print('Authorized existing changes:',len(ledger))


if __name__=="__main__":
    import sys
    if sys.argv[1:]==["--seal"]:seal()
    elif sys.argv[1:]==["--supplement"]:supplement()
    else:apply()
