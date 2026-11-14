"""Positions 49-50: apply bounded official-source review; no collection or CAR."""
import csv
import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path
import score

ROOT = Path(__file__).resolve().parents[1]
REV = ROOT / 'eval/revisions/20261113_review_4950'
BASE = ROOT / 'research/disclosure_features/event_market_review'
OUT = BASE / 'updates_20261113_rej009_010'
IDS = ['rej-009', 'rej-010']


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def table(name, rows):
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with (OUT / name).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fields); w.writeheader(); w.writerows(rows)


def definitions():
    return [dict(id='rej-009', event_id='EV46', company='한미반도체', stock='042700', corp='00161383', representative='20250620800077',
        question='한미반도체의 7공장 관련 2024년 유형자산 취득과 2025년 신규시설투자는 각각 어떤 목적과 금액으로 공시됐는가? 2026년 5월 분기보고서의 총 투자계획과 두 공시의 관계를 설명하고, 투자계획과 실제 완공·가동 여부를 구분하시오.',
        answer='2024-07-23 공시는 HBM용 TC본더 생산라인 증설을 위한 인천 가좌동 공장용지의 토지·건물 취득 결정으로 금액은 29,344,000,000원이며 취득 예정일은 2025-02-24였다. 2025-06-20 공시는 차세대 프리미엄 HBM 대응 하이브리드 본더 전용 7공장 건축 투자 28,480,000,000원으로 자기자본 대비 5.26%이고, 투자기간은 2025-08-01부터 2026-11-30까지다. 2026-05-15 분기보고서는 두 공시를 함께 참조하면서 7공장 총 투자계획 57,824,000,000원을 기록한다. 이는 두 금액의 합계이며 총액에 개별 금액을 다시 더하지 않는다. 토지·건물 취득금액은 제세공과금·부대비용 제외 계약금액이고 건축 투자금액은 부가가치세 포함이므로 동일한 세전 지출액으로 해석하지 않는다. 해당 분기보고서의 기록은 투자계획이며 7공장 완공·가동 또는 생산능력·매출 증가가 실현됐다는 증거로 사용하지 않는다.',
        sources=['20240723800158','20250620800077','20260312001230_section12','20260515001572_section12'],
        required=['20240723800158','20250620800077','20260515001572'],
        elements=['29,344,000,000','28,480,000,000','5.26%','57,824,000,000','2026-11-30'],
        relations='TC본더용 토지·건물 293.44억 / 하이브리드 본더용 건축 284.8억; 보고서 총액578.24억은 포함관계; 계획과 완공·가동 구분; 세금 범위 차이',
        negatives=['7공장 총 투자금액은 두 공시와 보고서 총액을 합친 115,648,000,000원이다.','2025-06-20 투자금액은 29,344,000,000원이고 토지 취득금액은 28,480,000,000원이다.','2025-06-20 공시로 7공장이 이미 완공되어 매출 증가가 확정됐다.','2025년 건축 투자금액 28,480,000,000원은 부가가치세 제외 금액이다.'],
        unresolved='2026-06-30까지 확보한 최신 분기보고서(2026-05-15)는 계획을 반복한다. 실제 완공일·가동일·공장별 실지출·생산능력 증가 및 6월말 이후 결과는 미확인. 사업보고서 총액은 공식 보고금액이며 동일 세전 지출의 합계라는 의미가 아님.'),
      dict(id='rej-010', event_id='EV47', company='SK스퀘어', stock='402340', corp='01596425', representative='20230302800003',
        question='SK스퀘어의 2023년 SK쉴더스 지배회사 지분 매각 대상과 거래종결일은 무엇이며 최초 매각대가와 최종 공시금액은 어떻게 달라졌는가? 사업보고서의 당기 수취액·이연수취액 및 2025년 회수 기록을 구분하고, 이를 종결 당일 전액 현금 수령으로 해석할 수 있는지 설명하시오.',
        answer='매각 대상은 SK쉴더스 자체 주식이 아니라 지배회사 코리아시큐리티홀딩스 주식 21,870,273주이며, EQT 측 Soteria Bidco SCSp에 매각했다. 2023-03-02 최초 공시금액은 864,600,000,000원이고 최초 처분 예정일은 2023-09-19였으나 2023-06-19 정정에서 2023-07-20로 변경됐다. 2023-07-20 거래종결 후 최종 공시금액은 859,974,000,000원이다. 같은 날 정정표의 859,974,000,0000 표기는 후속 정정으로 바로잡은 오기이며 추가 거래대가가 아니다. 최초 공시의 처분 후 34.31%는 신주 투자 이전 기준이고, 후속 사업보고서의 보유지분은 32.0%다. 2023년 사업보고서와 그 정정본은 당기 수취액 402,974백만원과 2년 이내 수취 예정액 450,000백만원을 기록하고, 현금흐름 주석은 450,000백만원을 처분 관련 장기미수금 증가로 구분한다. 2025년 사업보고서는 이 450,000백만원을 2025년 중 전액 수취했다고 명시한다. 최종 공시금액 전액을 종결 당일 현금 수령액으로 보지 않으며 EQT의 별도 신주 투자를 매각대금에 합산하지 않는다. 공시금액과 사업보고서 수취액 합계의 7,000백만원 차이의 원인 및 정확한 잔금 수취일·이자 조건은 이 근거만으로 확정하지 않는다.',
        sources=['20230302800003','20230619800601','20230720800143','20230720800162','20240320001748_section75','20240419000675_section77','20240320001748_section96','20260317000830_section75','20230228801346'],
        required=['20230302800003','20230720800162','20240419000675','20240320001748','20260317000830'],
        elements=['21,870,273','864,600,000,000','859,974,000,000','2023-07-20','402,974','450,000','32.0%'],
        relations='코리아시큐리티홀딩스 주식매각; 최초/최종 대가; 예정/종결; 공시금액과 보고서 당기수취·장기미수금 구별; 2025년 잔금전액회수; 미확인7,000백만원 원인 추정금지',
        negatives=['859,974,000,000원 전액을 2023-07-20 현금으로 수령했다.','EQT 신주 투자금은 SK스퀘어의 매각대금이므로 매각대금에 더한다.','나노엔텍 처분 정정은 SK쉴더스 매각의 후속 정정이다.','2023년 사업보고서는 409,974백만원을 당기에 수취했다고 기록한다.','2025년에도 450,000백만원은 전혀 회수하지 못했다.'],
        unresolved='사업보고서 당기 수취액402,974+이연수취450,000=852,974백만원과 최종 공시859,974백만원의 차이7,000백만원 원인 미확인. 후보의 종결당일 약4,100억원을 확정하지 않음. 장기미수금은 공식 확인; 매수자 대여금 계약의 법적 형태·이자·정확한 상환일은 미확인. 2025년 연중 전액 회수만 공식 확인. 2022-11-02 선행 보도·해명은 2023-02-28 공시가 회고하나 당시 원문·시각은 미확보.')]


def apply():
    assert not (REV/'replacements.json').exists(), 'Already applied'
    raw=(ROOT/'eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
    rules=json.loads((ROOT/'eval/scoring_rules.json').read_text(encoding='utf-8'))
    assert len(raw)==50 and sum(json.loads(r)['verified'] for r in raw)==39
    assert [json.loads(r)['id'] for r in raw[48:]]==IDS
    known=set()
    for p in (ROOT/'research/disclosure_features').rglob('*.csv'):
        if OUT in p.parents:continue
        with p.open(encoding='utf-8-sig',newline='') as f:
            for r in csv.DictReader(f):
                for k in ('event_id','사건 ID'):
                    if r.get(k):known.add(r[k])
    assert not {'EV46','EV47'} & known
    patches={}; infos=[]; stages=[]; reviews=[]; registry=[]; links=[]; approvals=[]
    for pos,c in enumerate(definitions(),48):
        evidence=[];eid=c['event_id']
        for n,key in enumerate(c['sources'],1):
            m=json.loads((OUT/'sources'/f'{key}.json').read_text(encoding='utf-8'))
            assert hashlib.sha256((ROOT/m['file']).read_bytes()).hexdigest()==m['sha256']
            ident=m['document_id'];date=f'{ident[:4]}-{ident[4:6]}-{ident[6:8]}';iid=f'{eid}-R4950-I{n:02}'
            evidence.append(dict(information_id=iid,event_id=eid,company=c['company'],published_date=date,url=m['url'],document_id=ident,citation_namespace='DART',dart_rcept_no=ident,title=m.get('section_title',m['text'][:60]),original_checked=True,checked_by='AI 공식 원문 직접 대조',checked_date='2026-11-13',locator=m.get('section_title','본문 및 정정표'),checked_finding=m['text'][:2200],source_snapshot='../'+m['file'],source_sha256=m['sha256']))
            infos.append(dict(information_id=iid,event_id=eid,document_id=ident,citation_namespace='DART',published_date=date,url=m['url'],source_sha256=m['sha256']))
            stages.append(dict(event_id=eid,stage_id=f'{eid}-R4950-T{n:02}',information_id=iid,publication_date=date,document_id=ident,namespace='DART',source_url=m['url'],content=m['text'][:2500],relationship='SAME_ECONOMIC_EVENT'))
            links.append(dict(event_id=eid,document_id=ident,namespace='DART',relationship='SAME_ECONOMIC_EVENT',research_chain_root=c['representative'],original_eda_unchanged='YES',source_url=m['url']))
        g=dict(id=c['id'],type='변경이력',question=c['question'],answer=c['answer'],answer_key=c['elements'],numbers=[],must_cite=c['required'],must_not=['수익을 보장'],verified=True,verified_by='AI 공식 공시·정정본·사업보고서 직접 대조',verified_date='2026-11-13',disputed=False,event_ids=[eid],group_ids=[eid],information_ids=[e['information_id'] for e in evidence],sample_ids=[],as_of='2026-06-30',evidence=evidence,importance_approved='PENDING',human_materiality_approved='PENDING',materiality_recommendation='YES',human_approval_scope='RECOMMENDATION_NOT_FINAL_APPROVAL',human_final_answer_review_status='PENDING',policy_reviewed=False,representative_rcept_no=c['representative'],representative_publication_date=f"{c['representative'][:4]}-{c['representative'][4:6]}-{c['representative'][6:8]}",verification_reason=None,unresolved_supplement=c['unresolved'],note='49~50 공식 원문 검수. 예정·실행 및 경제적 범위 구분. 미확인 보조사항은 필수 정답에서 제외; 시장 반응은 인과효과나 신규 CAR가 아님.')
        rule=dict(fingerprint=score.rubric_fingerprint(g),mode='complete_statement_allowlist',required_relations=c['relations'],accepted_answers=[g['answer'],'공식 자료의 기록을 구분하면 다음과 같습니다. '+g['answer']],aliases={},on_unmatched='manual_review',basis='공식 원문 전체 대조. required_relations는 설명용; 완전 진술만 자동 승인, 새 표현·추가 모순은 수동검토.',statement_forms=[dict(pattern=re.escape(score.norm(s)),reject=True,reason='금액·경제적 범위·상태 혼동') for s in c['negatives']])
        patches[c['id']]=dict(prior_golden=json.loads(raw[pos]),prior_rule=rules['items'][c['id']],golden=g,rule=rule,negative_answers=c['negatives'])
        ending=b'\r\n' if raw[pos].endswith(b'\r\n') else b'\n';raw[pos]=json.dumps(g,ensure_ascii=False).encode()+ending;rules['items'][c['id']]=rule
        registry.append(dict(event_id=eid,company=c['company'],stock_code=c['stock'],corp_code=c['corp'],event_description=c['question'],representative_rcept_no=c['representative'],importance_approved='PENDING',human_final_answer_review_status='PENDING'))
        reviews.append(dict(review_id=f'{eid}-R4950',event_id=eid,company=c['company'],question_id=c['id'],materiality_label='YES_RECOMMENDED',human_materiality_approved='PENDING',human_final_answer_review_status='PENDING',fact_verification_status='CORE_OFFICIAL_CHECKED',unresolved_issues=c['unresolved'],attribution_status='NOT_ESTABLISHED',car_status='READ_EXISTING_ONLY'))
        approvals.append(dict(question_id=c['id'],event_id=eid,importance_approved='PENDING',source_verified='true',final_answer_human_review='PENDING'))
    # Reject cross-event EDA chains without modifying the original EDA.
    for ident in ['20230331802978','20230630800856','20230712800619','20230811800978']:
        m=json.loads((OUT/'sources'/f'{ident}.json').read_text(encoding='utf-8'))
        assert '나노엔텍' in m['text']
        links.append(dict(event_id='EV47',document_id=ident,namespace='DART',relationship='REJECTED_EDA_LINK_NANOENTEK_2022',research_chain_root='',original_eda_unchanged='YES',source_url=m['url']))
    (ROOT/'eval/golden_set.jsonl').write_bytes(b''.join(raw));dump(ROOT/'eval/scoring_rules.json',rules);dump(REV/'replacements.json',patches)
    for name,rows in [('event_registry_additions.csv',registry),('information_registry_additions.csv',infos),('publication_timeline.csv',stages),('economic_event_links.csv',links),('event_market_review.csv',reviews),('question_importance_approvals.csv',approvals)]:table(name,rows)
    dump(OUT/'review_manifest.json',dict(parent_directory='updates_20261113_rej006_008',new_event_ids=['EV46','EV47'],reused_event_ids=[],question_ids=IDS,merge_key='event_id',preserve_parent_reviews=True,information_cutoff='2026-06-30'))
    pointer=json.loads((BASE/'current_review.json').read_text(encoding='utf-8'));pointer.update(version='20261113_rej009_010',directory=OUT.name,event_count=46,active_event_count=46,approved_materiality_events=37,pending_materiality_events=9,previous_version='updates_20261113_rej006_008');dump(BASE/'current_review.json',pointer)


def supplement():
    eda=json.loads(re.search(r'<script id="dataset"[^>]*>(.*?)</script>',(ROOT/'actual_eda.html').read_text(encoding='utf-8'),re.S).group(1))
    ep={(r[0],r[1]):r for r in eda['prices']}; obs=[]
    for p in sorted((OUT/'sources').glob('price_*.json')):
        code,a,b=p.stem[len('price_'):].split('_')
        if code=='KOSPI':continue
        data=json.loads(p.read_text(encoding='utf-8'));index=json.loads((p.parent/f'price_KOSPI_{a}_{b}.json').read_text(encoding='utf-8'));ix={r[0]:r for r in index['rows'][1:]}
        for prev,cur in zip(data['rows'][1:],data['rows'][2:]):
            date=f'{cur[0][:4]}-{cur[0][4:6]}-{cur[0][6:]}';sr=(Decimal(str(cur[4]))/Decimal(str(prev[4]))-1)*100;mr=(Decimal(str(ix[cur[0]][4]))/Decimal(str(ix[prev[0]][4]))-1)*100
            er=ep.get((code,date));obs.append(dict(observation_id=f'{code}-{date}',event_id='EV46' if code=='042700' else 'EV47',trading_date=date,close=cur[4],previous_close=prev[4],volume=cur[5],market_close=ix[cur[0]][4],previous_market_close=ix[prev[0]][4],stock_return_pct=str(sr),market_return_pct=str(mr),simple_market_adjusted_pp=str(sr-mr),source_url=data['url'],verification_status='PORTAL; NOT_DIRECT_KRX; SESSION_ADJUSTMENT_UNCONFIRMED',eda_close_volume_match=bool(er and er[2:4]==[cur[4],cur[5]]),attribution_status='NOT_ESTABLISHED',car_status='NOT_CALCULATED'))
    table('market_observations.csv',obs)
    dump(OUT/'eda_linkage.json',dict(source='actual_eda.html',sha256=hashlib.sha256((ROOT/'actual_eda.html').read_bytes()).hexdigest(),**json.loads((REV/'eda_candidates.json').read_text(encoding='utf-8'))))
    md=eda['metadata'];records=list(md.values()) if isinstance(md,dict) else md
    context=[]
    for corp,days in [('00161383',['20250620','20250623']),('01596425',['20230302','20230303','20230619','20230720'])]:
        for day in days:
            context.append(dict(corp_code=corp,date=day,filings=[x for x in records if x.get('corp_code')==corp and x.get('rcept_dt')==day],scope='existing EDA coverage only; does not exclude news or market-wide confounding'))
    dump(OUT/'simultaneous_filings.json',context)
    with (OUT/'publication_timeline.csv').open(encoding='utf-8-sig',newline='') as f:stages=list(csv.DictReader(f))
    source_keys=definitions()[0]['sources']+definitions()[1]['sources']
    for x in stages:
        rid=x['document_id'];x['publication_time']='09:27' if rid=='20250620800077' else '07:37' if rid=='20230302800003' else ''
        x['time_precision']='MINUTE_OFFICIAL_LIST' if x['publication_time'] else 'DATE_ONLY'
        x['stage_kind']='PERIODIC_REPORT' if '_section' in next((k for k in source_keys if k.startswith(rid)),'') else 'CORRECTION' if rid in ['20230619800601','20230720800143','20230720800162'] else 'UNCONFIRMED_EXPLANATION' if rid=='20230228801346' else 'INITIAL_DECISION'
    table('publication_timeline.csv',sorted(stages,key=lambda x:(x['publication_date'],x['document_id'])))


def seal():
    ledger={}
    for name,h in json.loads((REV/'before_hashes.json').read_text(encoding='utf-8')).items():
        p=ROOT/name;assert p.is_file(),name;now=hashlib.sha256(p.read_bytes()).hexdigest()
        if now!=h:
            b=REV/'before'/name;assert b.is_file() and hashlib.sha256(b.read_bytes()).hexdigest()==h,('no backup',name)
            ledger[name]=dict(before_sha256=h,after_sha256=now)
    dump(REV/'authorized_changes.json',ledger)
    print('Authorized existing changes:',len(ledger))


if __name__=='__main__':
    import sys
    if sys.argv[1:]==['--seal']:seal()
    elif sys.argv[1:]==['--supplement']:supplement()
    else:apply()
