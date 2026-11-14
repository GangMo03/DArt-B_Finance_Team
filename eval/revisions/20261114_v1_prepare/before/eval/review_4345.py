"""Narrow official-source fetcher for positions 43–45; no bulk API collection."""
import hashlib,json,re,sys
from pathlib import Path
import requests
from bs4 import BeautifulSoup
ROOT=Path(__file__).resolve().parents[1]
REV=ROOT/'eval/revisions/20261113_review_4345'
BASE=ROOT/'research/disclosure_features/event_market_review'
OUT=BASE/'updates_20261113_rej003_005'
IDS=['rej-003','rej-004','rej-005']
def dump(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def market_sources():
    import ast
    periods={'272210':[('20251121','20251125'),('20251219','20251224')],
             '035420':[('20250924','20250926'),('20251023','20251027'),('20251125','20251128'),('20260327','20260331'),('20260414','20260416'),('20260703','20260707'),('20261006','20261008')],
             '010130':[('20241029','20241031'),('20241105','20241107'),('20241112','20241115'),('20241210','20241213')]}
    queries={(code,a,b) for code,ranges in periods.items() for a,b in ranges}
    queries|={('KOSPI',a,b) for ranges in periods.values() for a,b in ranges}
    target=OUT/'sources';target.mkdir(parents=True,exist_ok=True)
    for code,a,b in sorted(queries):
        path=target/f'price_{code}_{a}_{b}.json'
        if path.exists():continue
        url=f'https://api.finance.naver.com/siseJson.naver?symbol={code}&requestType=1&startTime={a}&endTime={b}&timeframe=day'
        try:
            r=requests.get(url,timeout=20);r.raise_for_status();rows=ast.literal_eval(r.content.decode('utf-8').strip())
            assert len(rows)>1
            dump(path,dict(url=url,retrieved_date='2026-11-13',rows=rows,verification_status='PORTAL_DAILY_QUOTES_NOT_DIRECT_KRX',adjustment_basis='UNCONFIRMED',sha256_response=hashlib.sha256(r.content).hexdigest()))
            print(code,a,b,len(rows)-1,flush=True)
        except Exception as ex:dump(path,dict(url=url,error=str(ex)));print('ERROR',url,type(ex).__name__,flush=True)
def fetch(ident):
    sources=OUT/'sources';sources.mkdir(parents=True,exist_ok=True)
    meta=sources/(ident+'.json')
    if meta.exists():
        saved=json.loads(meta.read_text(encoding='utf-8'))
        if '二쇱' not in saved['text'] and '泥좏' not in saved['text']:return saved
    url='https://dart.fss.or.kr/dsaf001/main.do?rcpNo='+ident
    r=requests.get(url,timeout=30);r.raise_for_status()
    m=re.search(r'viewDoc\(\s*[\"\x27]'+ident+r'[\"\x27]\s*,\s*[\"\x27](\d+)',r.text)
    node_blocks=re.findall(r"node1\['text'\].*?(?=treeData\.push|node1\['text'\]|$)",r.text,re.S)
    xml=[]
    for block in node_blocks:
        vals={k:re.search(r"node1\['"+k+r"'\]\s*=\s*[\"\x27]([^\"\x27]*)",block) for k in ['dcmNo','eleId','offset','length','dtd']}
        if all(vals.values()) and 'xsd' in vals['dtd'][1]:xml.append({k:v[1] for k,v in vals.items()})
    if xml:
        # Render actual XML sections, not the raw XML through dtd=HTML.
        pieces=[];sections=[]
        for node in xml[:4]:
            part=requests.get('https://dart.fss.or.kr/report/viewer.do',params=dict(rcpNo=ident,**node),timeout=40);part.raise_for_status()
            pieces.append(part.content.decode('utf-8'));sections.append(part.url)
        content=('\n<!-- NEXT OFFICIAL SECTION -->\n'.join(pieces)).encode('utf-8');enc='utf-8'
        plain=BeautifulSoup(content,'html.parser').get_text(' ',strip=True)
        target=sources/(ident+'.html');target.write_bytes(content)
        info=dict(document_id=ident,citation_namespace='DART',url=url,viewer_url=sections[0],section_urls=sections,encoding=enc,http_status=200,checked_date='2026-11-13',file=target.relative_to(ROOT).as_posix(),sha256=sha(target),text=plain,rendering='Concatenation of official XML section HTML responses; no financial values edited')
        dump(meta,info);return info
    if m:
        params=dict(rcpNo=ident,dcmNo=m[1],eleId='0',offset='0',length='0',dtd='HTML')
    else:
        # DART XML documents must use actual tree node coordinates.
        vals={k:re.search(r"node1\['"+k+r"'\]\s*=\s*[\"\x27]([^\"\x27]*)",r.text) for k in ['dcmNo','eleId','offset','length','dtd']}
        if not all(vals.values()):raise ValueError('No valid viewer node '+ident)
        params=dict(rcpNo=ident,**{k:v[1] for k,v in vals.items()})
    b=requests.get('https://dart.fss.or.kr/report/viewer.do',params=params,timeout=40);b.raise_for_status()
    for enc in ['utf-8','cp949']:
        try:text=b.content.decode(enc);break
        except UnicodeDecodeError:pass
    else:raise ValueError('Unknown encoding '+ident)
    plain=BeautifulSoup(text,'html.parser').get_text(' ',strip=True)
    if len(plain)<100:raise ValueError('Empty/error body '+ident)
    target=sources/(ident+'.html');target.write_bytes(b.content)
    info=dict(document_id=ident,citation_namespace='DART',url=url,viewer_url=b.url,encoding=enc,http_status=b.status_code,checked_date='2026-11-13',file=target.relative_to(ROOT).as_posix(),sha256=sha(target),text=plain)
    dump(meta,info);return info

def table(name,rows):
    import csv
    keys=list(dict.fromkeys(k for row in rows for k in row))
    with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,keys);w.writeheader();w.writerows(rows)

def apply():
    import csv,shutil
    from decimal import Decimal
    import score
    assert not (REV/'replacements.json').exists(), 'migration already applied'
    for n in ['eval/test_ev39_regular_session.py','eval/validate_review_update.py']:
        target=REV/'before'/n;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/n,target)
    raw=(ROOT/'eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
    rules=json.loads((ROOT/'eval/scoring_rules.json').read_text(encoding='utf-8'))
    assert len(raw)==50 and [json.loads(x)['id'] for x in raw[42:45]]==IDS
    all_ids=set()
    for file in (ROOT/'research/disclosure_features').rglob('*.csv'):
        with file.open(encoding='utf-8-sig',newline='') as f:
            for r in csv.DictReader(f):
                for k in ('event_id','사건 ID'):
                    if r.get(k):all_ids.add(r[k])
    start=max(int(x[2:]) for x in all_ids if re.fullmatch('EV[0-9]+',x))+1
    definitions=[
      dict(id='rej-003',company='한화시스템',stock_code='272210',corp_code='00339391',representative='20251124800400',verified=True,
       question='한화시스템의 2025년 11월 미국 자회사 출자와 후속 지분 취득은 어떤 거래 구조로 이루어졌는가? 모회사 직접 출자금액과 종속회사의 후속 투자금액을 구분하고, 동일 자금의 중복 합산 여부 및 실제 납입 결과를 설명하시오.',
       answer='한화시스템은 100% 자회사 Hanwha Systems USA Corporation에 427,910,400,000원(USD 290,700,000, 2024년말 연결 자기자본 대비 17.71%)을 출자해 신주 29,070주를 취득하고 지분 100%를 유지하는 계획을 2025-11-24 공시했다. 이 자회사는 같은 금액으로 Hanwha Defense & Energy Corp.의 2,907주, 지분 37.50%를 취득하고 이를 통해 Hanwha Futureproof Corp. 지분을 매수하는 구조다. 동일 투자경로의 두 단계 금액을 더해 855,820,800,000원의 독립 투자로 계산하지 않는다. HS USA Holdings Corp.에 대한 88,320,000,000원 출자(60,000주, 지분 100%)는 별도 경로이며 같은 자금으로 합치지 않는다. 최초 납입 예정일은 2025-12-31이었으나 모회사 출자는 2025-12-22로 변경됐고 사업보고서도 그날 29,070주 취득과 427,910백만원의 취득금액을 기록한다. 이는 환산 공시금액과 백만원 단위 보고액을 구분한 기록이다. 종속회사의 HDE 취득은 2025-12-23 예정으로 정정됐으며, 이를 모회사 12월 22일 납입과 동일한 완료 증거로 보지 않는다.',
       keys=['100% 자회사','427,910,400,000','29,070','37.50%','독립 투자로 계산하지 않는다','88,320,000,000','2025-12-22'],
       relations='모회사→100% USA→HDE 37.5%→HFP; 427,910,400,000원 두 단계 중복합산 금지; HS USA 88,320,000,000원 별도; 모회사 12/22 실행과 종속회사 12/23 예정 구분',
       docs=['20251124800400','20251124800414','20251124800444','20251222800282','20251223800556','20251223800003'],
       required=['20251124800400','20251124800414','20251124800444','20251222800282','20260313001225'],
       extra=['hanwha_2025_related_parties'],
       negatives=['한화시스템과 미국 자회사의 금액을 합하면 총 투자액은 855,820,800,000원이다.','HS USA Holdings의 88,320,000,000원도 같은 자금이므로 별도 거래가 아니다.','모회사와 종속회사의 모든 투자는 2025-12-22 완료됐다.'],
       unresolved='HDE 후속 납입·HFP 최종 지분 인수 전체 완료 및 실제 송금내역 별도 미확인. 사업보고서 백만원 표시를 원 단위 실송금 확정액으로 확대하지 않음.'),
      dict(id='rej-004',company='NAVER',stock_code='035420',corp_code='00266961',representative='20251126800479',verified=True,
       question='NAVER의 2025년 네이버파이낸셜·두나무 주식교환은 어떤 거래 구조와 교환비율로 결정됐으며, 최초 공시 이후 주식교환 일정과 조건은 어떻게 변경됐는가? 거래 결정과 실제 완료 여부를 구분하여 설명하시오.',
       answer='NAVER의 연결종속회사 네이버파이낸셜이 두나무를 완전자회사로 편입하는 포괄적 주식교환이다. 두나무 1주당 네이버파이낸셜 2.5422618주를 교부하며, 정정된 기업가치 평가비율은 네이버파이낸셜:두나무=1:3.064569다. 최초 공시의 기업가치 비율 주체 오기는 당일 정정됐으며 교환비율과 기업가치 비율은 다르다. 최초 발행 예정 신주는 87,559,198주로 자기주식 소각 등에 따라 변경될 수 있다. NAVER가 두나무를 현금으로 직접 전량 매입하는 거래가 아니며, 반대주주의 주식매수청구권에 따른 현금 지급 가능성은 별도다. 최초 주총 예정일 2026-05-22와 교환 예정일 2026-06-30은 2026-03-30 정정에서 2026-08-18과 2026-09-30, 2026-07-06 정정에서 2026-11-19와 2026-12-31, 2026-10-07 정정에서 2027-02-26과 2027-03-31로 연기됐다. 정정 사유는 일정 등 변경이며, 주총 승인과 기업결합승인·대주주 변경승인 및 신고수리 등 인허가가 필요하고 조건 미충족 시 지연·무산될 수 있다. 2026-04-15에는 주식교환 후 IPO 노력과 의결권 확보 관련 계획 등을 보완했으나 IPO 실행 자체가 확정된 것은 아니다. 2026-11-13 검수에서 확인한 최신 공식 일정은 예정 상태이므로 완료된 인수로 기록하지 않는다.',
       keys=['네이버파이낸셜','두나무 1주당','2.5422618','1:3.064569','2027-02-26','2027-03-31','완료된 인수로 기록하지 않는다'],
       relations='NAVER 연결종속회사 NF→두나무100%; 두나무1주당 NF2.5422618주; 가치 NF:두나무1:3.064569; 신주교환≠NAVER현금매입; 일정 연기와 인허가 조건; 미완료/예정',
       docs=['20250925800158','20251024800404','20251126800479','20251126800699','20251127800001','20260330801993','20260415800586','20260706800561','20261007800306'],
       required=['20251126800479','20251126800699','20260330801993','20260415800586','20260706800561','20261007800306'],extra=[],
       negatives=['NAVER가 두나무 주식 전부를 현금으로 직접 매입했고 인수가 완료됐다.','네이버파이낸셜 1주당 두나무 2.5422618주를 교부한다.','주식교환은 2026-06-30 완료됐다.'],
       unresolved='모든 정부 인허가의 실시간 진행상태와 장래 종결 여부 미확인. 10/7 정정의 직접 사유는 일정 변경이며 미확보 심사결과를 단정하지 않음. 7월·10월 정보는 EDA cutoff 이후.'),
      dict(id='rej-005',company='고려아연',stock_code='010130',corp_code='00102858',representative='20241030000098',verified=False,
       question='고려아연의 2024년 10월 일반공모 유상증자 결정에서 발행 예정 신주 수, 예정 조달금액 및 자금 사용목적은 무엇이었으며, 금융당국의 정정 요구와 이후 철회까지 어떤 변화가 있었는가? 예정된 자금조달과 실제 조달 결과를 구분하여 설명하시오.',
       answer='2024-10-30 일반공모 유상증자 계획은 신주 3,732,650주, 예정 발행가 670,000원으로 예정 조달액은 2,500,875,500,000원이다. 사용목적은 시설자금 135,052,488,000원, 채무상환 2,300,000,000,000원, 타법인 증권 취득 65,823,012,000원이다. 신주는 증자 전 20,703,283주 대비 약 18.03%이며, 이는 증자 후 기존 주주의 지분 감소율과 다른 분모다. 금융감독원은 2024-11-06 정정신고서 제출을 요구한 것으로 보도됐으나 해당 당국 원문과 상세 요구사항은 이번 검수에서 확보하지 못했다. 회사의 공식 철회 공시는 시장·주주의 우려와 정정 요구 등을 고려했다고 설명하며 2024-11-13 철회했고, 11-14에는 해명공시를 갈음한다는 문구를 추가했다. 예정 청약·납입 전에 철회됐으므로 이 유상증자의 실제 조달액은 0원이며 예정액을 실제 조달액으로 기록하지 않는다. 최초 결정과 두 철회 정정은 같은 유상증자 사건이고 자기주식취득신탁계약 해지 사건은 별개다. 11-22 불성실공시 지정예고 후 12-11 공시된 최종 결과상 12-12 지정됐으며, 증자 철회 건은 6.5점·6,500만원이고 다른 지연공시를 포함한 전체 벌점은 7.5점이다.',
       keys=['3,732,650','670,000','2,500,875,500,000','135,052,488,000','2,300,000,000,000','65,823,012,000','정정','2024-11-13','실제 조달액은 0원'],
       relations='신주3732650×예정가670000=2500875500000; 시설+채무상환+타법인 합계 일치; 당국 정정요구의 원문 미확보; 11/13 철회→미납입 실제0; 신탁해지와 다른 사건',
       docs=['20241030000098','20241030000113','20241113000148','20241113000165','20241114000001','20241122800600','20241211800806'],
       required=['20241030000098','20241113000148','20241113000165','20241114000001'],extra=[],
       negatives=['유상증자가 완료되어 실제로 2,500,875,500,000원을 조달했다.','유상증자 철회는 자기주식 신탁계약 해지와 동일한 사건이다.','신주 3,732,650주의 예정 발행가는 670원이었다.'],
       unresolved='11/6 금융감독원 정정요구 원문·상세 사유 및 공식 식별자 미확보. 공식 검색 날짜/기업/보고서명 조회 및 보조 링크 추적 실패. 기사만으로 전체 정답 verified 승격하지 않음.')]
    patches={};registries=[];reviews=[];timeline=[];links=[];infos=[];approvals=[]
    eda=json.loads(re.search(r'<script id="dataset"[^>]*>(.*?)</script>',(ROOT/'actual_eda.html').read_text(encoding='utf-8'),re.S).group(1))
    eda_by={r[0]:dict(zip(eda['columns'],r)) for r in eda['rows']}
    for pos,c in enumerate(definitions,42):
        eid='EV'+str(start+pos-42);assert eid not in all_ids
        evidence=[]
        sources=c['docs']+c['extra']
        for n,key in enumerate(sources,1):
            m=json.loads((OUT/'sources'/(key+'.json')).read_text(encoding='utf-8'))
            path=Path(m['file']);path=path if path.is_absolute() else ROOT/path
            assert sha(path)==m['sha256'] and '二쇱' not in m['text']
            ident=m['document_id'];date=ident[:4]+'-'+ident[4:6]+'-'+ident[6:8]
            iid=f'{eid}-I{n:02}';comparison=eid=='EV41' and key in ['20251124800444','20251223800003']
            evidence.append(dict(information_id=iid,event_id=eid,company=c['company'],published_date=date,title=m['text'][:95],url=m['url'],document_id=ident,dart_rcept_no=ident,citation_namespace='DART',original_checked=True,checked_by='AI 공식 DART 본문 직접 대조',checked_date='2026-11-13',locator=m.get('section_title','본문·정정표'),checked_finding=m['text'][:1800],source_snapshot='../'+path.relative_to(ROOT).as_posix(),source_sha256=m['sha256']))
            infos.append(dict(information_id=iid,event_id=eid,document_id=ident,citation_namespace='DART',published_date=date,url=m['url'],source_sha256=m['sha256']))
            relationship='RELATED_DISTINCT_INVESTMENT_ROUTE_NOT_SAME_FUNDS' if comparison else 'SAME_ECONOMIC_EVENT'
            links.append(dict(event_id=eid,information_id=iid,dart_rcept_no=ident,representative_rcept_no=c['representative'],relationship=relationship,eda_chain_root=eda_by.get(ident,{}).get('chain_root',''),research_chain_root=c['representative'] if not comparison else '20251124800444',source_url=m['url']))
            timeline.append(dict(event_id=eid,information_id=iid,stage_id=f'{eid}-T{n:02}',publication_date=date,publication_datetime='',official_time_status='UNCONFIRMED',stage_type='RELATED_SCOPE_COMPARISON' if comparison else 'INITIAL_OR_FOLLOWUP_OFFICIAL',content=m['text'][:2000],source_url=m['url'],relationship=relationship,after_eda_cutoff='YES' if date>'2026-06-30' else 'NO',dart_rcept_no=ident))
        prior=json.loads(raw[pos]);g=dict(id=c['id'],type='변경이력',question=c['question'],answer=c['answer'],answer_key=c['keys'],numbers=[],must_cite=c['required'],must_not=['수익을 보장'],verified=c['verified'],verified_by='AI 공식 본문·후속 자료 직접 대조' if c['verified'] else None,verified_date='2026-11-13' if c['verified'] else None,disputed=False,event_ids=[eid],group_ids=[eid],information_ids=[x['information_id'] for x in evidence],sample_ids=[],as_of='2026-11-13',evidence=evidence,importance_approved='YES',human_materiality_approved='YES',human_approval_scope='MATERIALITY_ONLY',human_final_answer_review_status='PENDING',policy_reviewed=False,representative_rcept_no=c['representative'],representative_publication_date=c['representative'][:4]+'-'+c['representative'][4:6]+'-'+c['representative'][6:8],verification_reason=c['unresolved'] if not c['verified'] else None,note='legacy rej ID를 유지한 변경이력 문항. 중요성 승인과 정답 원문검증 별도. 미검증 보조 관측을 핵심 사실로 승격하지 않음.')
        rule=dict(fingerprint=score.rubric_fingerprint(g),mode='complete_statement_allowlist',required_relations=c['relations'],accepted_answers=[c['answer'],'공시 기준으로 정리하면 다음과 같습니다. '+c['answer']],aliases={},on_unmatched='manual_review',basis='공식 본문과 사용자 검수 기준에 따른 완전 진술 규칙. required_relations는 설명용. 미검증 문항은 score.py의 verified gate로 자동 정답 금지.',statement_forms=[dict(pattern=re.escape(score.norm(a)),reject=True,reason='거래주체·금액 범위·예정/완료의 명시적 혼동') for a in c['negatives']])
        patches[c['id']]=dict(prior_golden=prior,prior_rule=rules['items'][c['id']],golden=g,rule=rule,negative_answers=c['negatives'],unresolved=c['unresolved'])
        raw[pos]=(json.dumps(g,ensure_ascii=False)+'\n').encode('utf-8');rules['items'][c['id']]=rule
        registries.append(dict(event_id=eid,company=c['company'],stock_code=c['stock_code'],corp_code=c['corp_code'],event_description=c['question'],representative_rcept_no=c['representative'],representative_publication_date=g['representative_publication_date'],importance_approved='YES',human_final_answer_review_status='PENDING'))
        reviews.append(dict(event_id=eid,company=c['company'],fact_id=c['id'],representative_rcept_no=c['representative'],materiality_label='YES',human_materiality_approved='YES',human_approval_scope='EXPLICIT_USER_MATERIALITY_ONLY',human_final_answer_review_status='PENDING',fact_verification_status='CORE_OFFICIAL_CHECKED' if c['verified'] else 'REGULATOR_ORIGINAL_PENDING',unresolved_issues=c['unresolved'],attribution_status='NOT_ESTABLISHED',car_status='READ_EXISTING_ONLY'))
        approvals.append(dict(question_id=c['id'],event_id=eid,importance_approved='YES',source_verified=str(c['verified']).lower(),final_answer_human_review='PENDING'))
    (ROOT/'eval/golden_set.jsonl').write_bytes(b''.join(raw));dump(ROOT/'eval/scoring_rules.json',rules);dump(REV/'replacements.json',patches)
    for name,rows in [('event_registry_additions.csv',registries),('event_market_review.csv',reviews),('economic_event_links.csv',links),('publication_timeline.csv',timeline),('information_registry_additions.csv',infos),('question_importance_approvals.csv',approvals)]:table(name,rows)
    # Explicit wrong EDA root is preserved for audit, never rewritten in source.
    dump(OUT/'eda_linkage.json',dict(source='actual_eda.html',sha256=sha(ROOT/'actual_eda.html'),config=eda['config'],rows=[eda_by[x] for x in dict.fromkeys([x['dart_rcept_no'] for x in links]+['20241108000441']) if x in eda_by],known_chain_error=dict(receipts=['20241113000148','20241114000001'],eda_root='20241108000441',correct_research_root='20241030000098',evidence='Correction header names original submission 2024-10-30; EDA root body is a different buyback trust cancellation',impact='Possible duplicate event counts and incorrect grouping of reactions/CAR. Not quantified or recomputed.'),car_action='READ_ONLY_NO_RECALCULATION'))
    prior_pointer=json.loads((BASE/'current_review.json').read_text(encoding='utf-8'))
    dump(OUT/'review_manifest.json',dict(parent_directory=prior_pointer['directory'],merge_key='event_id',new_event_ids=[r['event_id'] for r in registries],question_ids=IDS,importance_approved='YES',distinct_investment_route_receipts=['20251124800444','20251223800003']))
    dump(BASE/'current_review.json',dict(prior_pointer,version='20261113_rej003_005',directory=OUT.name,previous_version=prior_pointer['directory'],event_count=prior_pointer['event_count']+3,approved_materiality_events=prior_pointer['approved_materiality_events']+3,active_event_count=prior_pointer['active_event_count']+3,inherit_parent_tables=True))
    print('Applied',[(r['event_id'],r['fact_id']) for r in reviews])

def observations():
    """Close-to-close arithmetic only, never calculates or substitutes a CAR."""
    from decimal import Decimal
    eda=json.loads(re.search(r'<script id="dataset"[^>]*>(.*?)</script>',(ROOT/'actual_eda.html').read_text(encoding='utf-8'),re.S).group(1))
    eda_prices={(r[0],r[1].replace('-','')):r[2] for r in eda['prices']}
    all_prices={};source_for={};previous_in_response={}
    for path in sorted((OUT/'sources').glob('price_*.json')):
        m=json.loads(path.read_text(encoding='utf-8'))
        if 'rows' not in m:continue
        code=path.name.split('_')[1]
        for row in m['rows'][1:]:
            all_prices[(code,row[0])]=row
            source_for[(code,row[0])]=path.relative_to(ROOT).as_posix()
        for previous,current in zip(m['rows'][1:],m['rows'][2:]):
            previous_in_response[(code,current[0])]=previous[0]
    rows=[]
    for code,eid in [('272210','EV41'),('035420','EV42'),('010130','EV43')]:
        dates=sorted(d for c,d in all_prices if c==code)
        for date in dates:
            # Only adjacent rows in one actual daily response establish a
            # previous trading day. A short calendar gap between query ranges
            # is not evidence that no trading days are missing.
            previous=previous_in_response.get((code,date))
            if not previous:continue
            # Do not accidentally bridge disjoint query ranges.
            from datetime import date as dt
            if (dt.fromisoformat(date[:4]+'-'+date[4:6]+'-'+date[6:])-dt.fromisoformat(previous[:4]+'-'+previous[4:6]+'-'+previous[6:])).days>5:continue
            if ('KOSPI',previous) not in all_prices or ('KOSPI',date) not in all_prices:continue
            current=all_prices[(code,date)];prior=all_prices[(code,previous)];market=all_prices[('KOSPI',date)];prior_market=all_prices[('KOSPI',previous)]
            sr=(Decimal(str(current[4]))/Decimal(str(prior[4]))-1)*100
            mr=(Decimal(str(market[4]))/Decimal(str(prior_market[4]))-1)*100
            rows.append(dict(observation_id=eid+'-OBS-'+date,event_id=eid,stock_code=code,trading_date=date[:4]+'-'+date[4:6]+'-'+date[6:],previous_trading_date=previous[:4]+'-'+previous[4:6]+'-'+previous[6:],close_candidate_krw=current[4],previous_close_candidate_krw=prior[4],regular_session_close_confirmed_krw='',volume=current[5],stock_return_percent=str(sr),market_close_candidate=market[4],previous_market_close_candidate=prior_market[4],market_return_percent=str(mr),market_adjusted_return_pp=str(sr-mr),return_method='CLOSE_TO_CLOSE_SIMPLE_DIFFERENCE_NOT_CAR',price_status='PORTAL_DAILY_CLOSE_SESSION_AND_ADJUSTMENT_UNCONFIRMED_NOT_DIRECT_KRX',eda_close=eda_prices.get((code,date),''),eda_match='MATCH' if eda_prices.get((code,date))==current[4] else 'NOT_IN_EDA' if (code,date) not in eda_prices else 'CONFLICT',stock_source=source_for[(code,date)],previous_stock_source=source_for[(code,previous)],market_source=source_for[('KOSPI',date)],previous_market_source=source_for[('KOSPI',previous)],car_status='NOT_CALCULATED',attribution_status='NOT_ESTABLISHED',window_role='OBSERVATION_ONLY_SEE_TIMELINE_PUBLICATION_TIME_LIMITS'))
    table('market_observations.csv',rows)
    dump(OUT/'market_verification.json',dict(krx_source='sources/krx_attempt.json',official_krx_verified=False,session_adjustment_verified=False,unresolved='Daily portal quotes may differ by adjustment/session. No conflict was arbitrarily adopted as KRX truth.',source_conflicts=[r for r in rows if r['eda_match']=='CONFLICT'],timestamp_sources='sources/time_*.json are secondary; only explicit timestamp text is usable',interpretation='Prior/next trading day observations are separate. No causal attribution. KZ withdrawal available by YNA 2024-11-13 11:57; same-day and next-day kept separately.'))
    print('Market observations',len(rows),'EDA conflicts',sum(r['eda_match']=='CONFLICT' for r in rows))

def annotate():
    import csv
    def read(name):
        with (OUT/name).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
    changes={
      '20251124800400':'모회사 이사회 11/24. USA 100% 자회사 신주 29,070주 출자계획. 최초 납입 12/31 예정.',
      '20251124800414':'종속회사 이사회 11/21, 공개는 11/24. HDE 2,907주/37.5% 취득 및 HFP 간접 투자 목적. 같은 금액의 다음 단계.',
      '20251124800444':'HS USA Holdings 별도 출자계획. 60,000,000달러, 88,320,000,000원. 앞 경로와 같은 돈이라고 가정하지 않음.',
      '20251222800282':'공개는 12/22. 정정표의 정정일자 표기는 12/17. 모회사 납입 예정 12/31→납입일12/22; 금액 불변.',
      '20251223800556':'공개는12/23, 정정표 일자는12/17. USA의 HDE 취득예정일12/31→12/23; 모회사12/22 납입과 구분.',
      '20251223800003':'HS USA 별도 경로의 납입일12/31→12/22. 12/23 공시.',
      '20260313001225':'사업보고서 X.대주주 거래내용: 12/22 실제 USA 29,070주/427,910백만원 및 HS USA60,000주/88,320백만원 취득 기록. 원 단위 공시환산액과 표시정밀도 구분.',
      '20250925800158':'9/25 동아닷컴 선행보도에 대한 미확정 해명. 주식교환 포함 협력 논의이나 방식 미확정.',
      '20251024800404':'9/25 보도에 대한 논의 지속, 구체적 협력 방식 미확정 유지.',
      '20251126800479':'11/26 이사회 주식교환 결정. 최초 주총5/22, 교환6/30 예정. 9월 선행 논의와 구분.',
      '20251126800699':'당일 기업가치비율의 주체 오기 정정: 네이버파이낸셜:두나무=1:3.064569. 주당 교환비율과 별개.',
      '20251127800001':'9/25 관련 해명 공시 추가. 새 교환비율이나 새 거래 아님.',
      '20260330801993':'주총2026-05-22→08-18, 교환06-30→09-30; 인허가·법령 관련 기재 보완.',
      '20260415800586':'IPO 노력·의결권 확보 관련 투자자간계약 내용 보완. IPO 실행 자체 확정으로 보지 않음.',
      '20260706800561':'주총08-18→11-19, 교환09-30→12-31. EDA cutoff 이후 정보.',
      '20261007800306':'주총2026-11-19→2027-02-26, 교환2026-12-31→2027-03-31. 공식 사유는 일정 등 변경. 완료로 보지 않음.',
      '20241030000098':'10/30 일반공모 신주·예정가·자금사용계획 결정. 미실현 계획.',
      '20241030000113':'10/30 같은 유상증자의 증권신고서 제출. 기존 주주 희석·청약조건 등 별도 검토.',
      '20241113000148':'정정표가 원제출일10/30을 명시. 시장·주주 우려와 정정요구 등을 고려해 유상증자 철회.',
      '20241113000165':'10/30 증권신고서의 철회신고. 향후 예정 일반공모 관련 사항 모두 철회.',
      '20241114000001':'11/13 철회의 후속 문구 추가: 11/8 보도 해명에 대한 확정공시. 11/14를 최초 철회일로 바꾸지 않음.',
      '20241122800600':'철회 관련 불성실공시법인 지정예고. 아직 최종 지정 아님.',
      '20241211800806':'12/11 최종 공시, 지정부과12/12. 철회건6.5점·6,500만원, 다른 지연공시1점 포함 전체7.5점.'}
    timeline=read('publication_timeline.csv')
    for row in timeline:
        row['checked_change_summary']=changes.get(row['dart_rcept_no'],'')
        row['secondary_publication_datetime']=''
        row['secondary_time_status']='UNCONFIRMED'
        if row['dart_rcept_no']=='20251124800400':row.update(secondary_publication_datetime='2025-11-24T16:07:48+09:00',secondary_time_status='AWAKE_SECONDARY_NOT_OFFICIAL')
        if row['dart_rcept_no']=='20241030000098':row.update(secondary_publication_datetime='2024-10-30T11:21:46+09:00',secondary_time_status='AWAKE_SECONDARY_NOT_OFFICIAL')
        if row['dart_rcept_no']=='20241113000148':row['secondary_time_status']='PUBLIC_WITHDRAWAL_NEWS_AVAILABLE_BY_11:57_YNA_NOT_EXACT_DART_TIME'
    table('publication_timeline.csv',timeline)
    reviews=read('event_market_review.csv')
    for row in reviews:
        row['earliest_confirmed_publication_date']={'EV41':'2025-11-24','EV42':'2025-09-25','EV43':'2024-10-30'}[row['event_id']]
        row['earliest_publication_scope']='EARLIEST_IN_CHECKED_SOURCES_NOT_PROVEN_FIRST_EVER'
        row['market_verification_status']='PORTAL_EDA_MATCH_NOT_DIRECT_KRX; SESSION_ADJUSTMENT_UNCONFIRMED'
        row['first_reaction_trading_date']={'EV41':'2025-11-25','EV42':'','EV43':'2024-10-30'}[row['event_id']]
        row['first_reaction_date_basis']='SECONDARY_TIMESTAMP' if row['event_id']=='EV41' else 'INITIAL_INTRADAY_SECONDARY_TIMESTAMP' if row['event_id']=='EV43' else 'OFFICIAL_TIME_UNCONFIRMED; BOTH_SAME_AND_NEXT_DAY_RECORDED'
    table('event_market_review.csv',reviews)
    table('active_event_mapping.csv',[dict(event_id=r['event_id'],company=r['company'],active='YES',importance_approved='YES',reason='Explicit user-approved new research event; parent active mappings inherited, never overwritten') for r in reviews])
    # Publish a provenance index, including negative retrieval outcomes.
    checked=[]
    for path in sorted((OUT/'sources').glob('*.json')):
        m=json.loads(path.read_text(encoding='utf-8'))
        if path.name.startswith('time_') and not m.get('text','').strip():
            m.update(verification_status='EMPTY_BODY_NOT_TIMESTAMP_EVIDENCE',usable=False);dump(path,m)
        checked.append(dict(file=path.relative_to(ROOT).as_posix(),sha256=sha(path),url=m.get('url'),status=m.get('verification_status',m.get('status','FETCHED_OFFICIAL_BODY' if m.get('citation_namespace')=='DART' else m.get('source_grade','RETRIEVED_NOT_AUTOMATICALLY_VERIFIED')))))
    dump(OUT/'source_checks.json',dict(sources=checked,regulator_original=dict(status='UNAVAILABLE',date_claim='2024-11-06',date_source='sources/zinc_request_news.json (secondary)',attempts=['DART original securities registration viewer history','DART official corporate/day/report-name search: no correction-request result','FSS/FSC official-domain search: no specific original','stockinfo7 target link: HTTPS timeout, www certificate error, web403'],consequence='rej-005 verified=false; no fabricated receipt number or detailed regulator reason'),economic_scope_notes=dict(hanwha_same_path_krw=427910400000,hanwha_separate_path_krw=88320000000,hanwha_two_direct_subscriptions_nominal_sum_krw=516230400000,scope='Two separately disclosed parent subscriptions only, not total group investment; same-path downstream not added again',hde_control='37.5% stake does not itself establish consolidated control',guarantee_source='20251124800431',guarantee_usd=75000000,guarantee_krw_reference=110400000000,guarantee_status='CONTINGENT_NOT_ALREADY_PAID_INVESTMENT'),zinc_zero_proceeds_basis='Withdrawal before planned December subscription/payment, not a raw reported cashflow amount',naver_share_counts='34,865,870 total issued Dunamu shares; treasury share cancellation/RSU exclusions mean not all necessarily exchangeable. 87,559,198 NF new shares is initial conditional plan.'))
if __name__=='__main__':
    if sys.argv[1:]==['--annotate']:
        annotate();sys.exit()
    if sys.argv[1:]==['--observations']:
        observations();sys.exit()
    if sys.argv[1:]==['--apply']:
        apply();sys.exit()
    if sys.argv[1:]==['--market']:
        market_sources();sys.exit()
    for ident in sys.argv[1:]:
        try:
            m=fetch(ident);print(ident,m['viewer_url'],m['text'][:23000],flush=True)
        except Exception as ex:print(ident,type(ex).__name__,str(ex),flush=True)
