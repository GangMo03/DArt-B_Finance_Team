"""One-shot additive review migration. Does not edit scorer, source CSVs or src."""
from copy import deepcopy
import csv, hashlib, json, re, shutil, subprocess, sys
from decimal import Decimal, ROUND_HALF_UP
from html import unescape
from pathlib import Path
import requests
import score

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'research/disclosure_features/event_market_review'
OLD=BASE/'updates_20261112_fact008_010'
OUT=BASE/'updates_20261112_num001_007'
REV=ROOT/'eval/revisions/20261112_review_1117'
KIND='https://kind.krx.co.kr/external/2024/04/24/000613/20240424001620/61361.htm'
PRESS='https://news.skhynix.com/en/sk-hynix-to-produce-dram-from-m15x-in-cheongju/'
CHANGES=['eval/golden_set.jsonl','eval/scoring_rules.json','eval/review_revision.py','eval/test_num_rules.py','eval/test_num_003_010_rules.py','eval/test_num_011_013_rules.py','eval/validate_review_update.py','eval/validate_market_review_008_010.py','eval/complete_general_golden.py','research/disclosure_features/event_market_review/current_review.json']
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def dump(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def table(name,rows):
    keys=list(dict.fromkeys(k for r in rows for k in r))
    with (OUT/name).open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,keys);w.writeheader();w.writerows(rows)
def replace(path,old,new):
    p=ROOT/path;t=p.read_text(encoding='utf-8');assert old in t,(path,old);p.write_text(t.replace(old,new),encoding='utf-8')
def prepare():
    assert not REV.exists() and not OUT.exists()
    REV.mkdir();OUT.mkdir();(OUT/'sources').mkdir()
    # Capture existing files only; immutable baselines are never regenerated.
    files=[p for d in ['eval','src','research/disclosure_features'] for p in (ROOT/d).rglob('*') if p.is_file() and '__pycache__' not in str(p) and REV not in p.parents and OUT not in p.parents]
    dump(REV/'before_hashes.json',{p.relative_to(ROOT).as_posix():sha(p) for p in files})
    for n in CHANGES:
        p=REV/'before'/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/n,p)
    (REV/'git_status_before.txt').write_text(subprocess.run(['git','-c','safe.directory='+ROOT.as_posix(),'status','--short'],cwd=ROOT,capture_output=True,encoding='utf-8').stdout,encoding='utf-8')
    for name,url in [('m15x_kind.html',KIND),('m15x_press.html',PRESS)]:
        r=requests.get(url,timeout=40);r.raise_for_status();p=OUT/'sources'/name;p.write_bytes(r.content)
        text=r.content.decode('utf-8',errors='replace');plain=unescape(re.sub('<[^>]+>',' ',text));plain=re.sub(r'\s+',' ',plain)
        assert ('5,296,200,000,000' in plain and 'M15X' in plain) if 'kind' in name else ('20 trillion' in plain and 'equipment investment' in plain)
        dump(p.with_suffix('.json'),dict(url=url,final_url=r.url,sha256=sha(p),encoding='utf-8',retrieved_date='2026-11-12',text=plain))
    print('PREPARED')

def build():
    assert not (REV/'replacement.json').exists()
    lines=(ROOT/'eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
    gs={g['id']:g for g in map(json.loads,lines)};old=gs['num-007']
    # Four original research tables and all existing extension registries checked.
    for name in ['event_master.csv','golden_events_20.csv','information_history.csv','golden_samples.csv']:
        rows=read(ROOT/'research/disclosure_features'/name)
        assert not any('하이닉스' in str(v) for row in rows for v in row.values())
    assert not any('EV22' in p.read_text(encoding='utf-8-sig',errors='ignore') for p in BASE.rglob('*.csv'))
    evidence=[]
    for iid,name,url,namespace,doc,locator in [('EV22-I01','m15x_kind.html',KIND,'KIND_document','20240424001620','투자내역2: 5,296,200,000,000원, 투자대상 M15X, 결정일04-24. SK스퀘어 자회사 주요경영사항 신고'),('EV22-I02','m15x_press.html',PRESS,'COMPANY_NEWSROOM',None,'April 24 2024; board approval, fab construction about5.3trillion; long-term total more than20trillion including equipment')]:
        p=OUT/'sources'/name
        evidence.append(dict(information_id=iid,event_id='EV22',company='SK하이닉스',reporting_company='SK스퀘어' if doc else 'SK하이닉스',published_date='2024-04-24',title='청주 M15X 투자 결정' if doc else 'SK hynix to Produce DRAM From M15X in Cheongju',url=url,document_id=doc,citation_namespace=namespace,dart_rcept_no=None,dart_mapping_status='미확인; KIND와 DART 매핑하지 않음',original_checked=True,checked_date='2026-11-12',checked_by='Codex 공식 원문 직접 대조',source_snapshot='../'+p.relative_to(ROOT).as_posix(),source_sha256=sha(p),locator=locator))
    g=dict(id='num-007',type=old['type'],question='2024년 4월 24일 SK하이닉스의 청주 M15X 투자 계획에서 확정된 팹 건설 투자액과 장기 총투자 계획액 중 어느 쪽이 더 큰가?',answer='장기 총투자 계획액인 20조 원 이상이 확정된 팹 건설 투자액 5조 2,962억 원보다 크다. 장기 총투자액에는 건설비와 향후 장비투자가 포함되므로 두 금액을 합산해서는 안 된다.',answer_key=['20조','이상','5조 2,962억','장기 총투자'],numbers=[dict(metric='fab_construction_investment',stock_code='000660',period='2024-04-24',value=5296200000000,unit='원',information_id='EV22-I01'),dict(metric='long_term_total_lower_bound',stock_code='000660',period='2024-04-24',value=20000000000000,unit='원(이상; 장기 계획 하한)',information_id='EV22-I02')],must_cite=['20240424001620'],must_not=old['must_not'],verified=True,verified_by='Codex: KIND와 회사 공식 발표의 전체 정답 신규 대조',verified_date='2026-11-12',source_verified=True,human_materiality_approved='YES',human_final_answer_review_status='PENDING',human_approval_scope='MATERIALITY_ONLY',disputed=False,event_ids=['EV22'],group_ids=['EV22'],information_ids=['EV22-I01','EV22-I02'],sample_ids=[],as_of='2024-04-24',evidence=evidence,revision=dict(date='2026-11-12',reason='사용자 지정 SK하이닉스 M15X 교체; 이전 고려아연 문항은 EV12 검수 이력 보존',original_backup='revisions/20261112_review_1117/before/eval/golden_set.jsonl'),verification_reason=None,note='확정은 이사회 결정금액이며 불변 집행완료액이 아님. 장기20조 이상은 하한. 건설비 포함이므로 합산 금지. 공식 보도자료 URL은 증빙에 보존하되 현행 인용기는 KIND/DART만 지원; 필수 인용은 KIND, 보도자료 URL을 예측 인용에 추가하면 현행 채점기에서 오답. 확장 필요 사항 별도 보고.')
    canonical=g['answer'];natural='확정된 팹 건설 투자액 5조 2,962억원보다 장기 총투자 계획액 20조원 이상이 더 큽니다. 건설비와 향후 장비투자를 포함하므로 합산하지 않습니다.'
    rule=dict(fingerprint=score.rubric_fingerprint(g),mode='complete_statement_allowlist',required_relations='건설 결정액=5,296,200,000,000원 < 장기총투자 하한20,000,000,000,000원; 장비 포함; 합산 금지; 집행 완료와 구분',accepted_answers=[canonical,natural],aliases={},on_unmatched='manual_review',basis='사용자 교체 승인 및 공식 두 자료 신규 전체 대조; 중요성 승인과 사람 최종 정답검수 분리',statement_forms=[dict(pattern=r'확정된팹건설투자액(?P<fab>\d+(?:\.\d+)?)(?P<fu>원|조원)보다장기총투자계획액(?P<total>\d+(?:\.\d+)?)(?P<tu>원|조원)(?P<bound>이상|이하|확정)이더(?P<direction>큽니다|작습니다)\.건설비와향후장비투자를포함하므로(?P<sum>합산하지않습니다|합산합니다)',expected_groups=dict(fab=['5296200000000','5.2962'],fu=['원','조원'],total=['20000000000000','20'],tu=['원','조원'],bound=['이상'],direction=['큽니다'],sum=['합산하지않습니다']),reason='금액·하한·대소관계·합산 여부. 금액과 단위 쌍은 별도 승인 문장으로 제한')])
    # Avoid accepting cross-products of independently allowed numbers and units.
    rule['statement_forms'][0]['expected_groups'].update(fab=['5296200000000'],fu=['원'],total=['20000000000000'],tu=['원'])
    dump(REV/'replacement.json',dict(golden=g,rule=rule,prior_golden=old,prior_rule=json.loads((ROOT/'eval/scoring_rules.json').read_text(encoding='utf-8'))['items']['num-007']))
    with (ROOT/'eval/golden_set.jsonl').open('wb') as f:
        for line in lines:f.write((json.dumps(g,ensure_ascii=False)+'\n').encode('utf-8') if json.loads(line)['id']=='num-007' else line)
    rules=json.loads((ROOT/'eval/scoring_rules.json').read_text(encoding='utf-8'));rules['items']['num-007']=rule;dump(ROOT/'eval/scoring_rules.json',rules)
    reviews=read(OLD/'event_market_review.csv');timeline=read(OLD/'publication_timeline.csv');obs=read(OLD/'market_observations.csv');registry=read(OLD/'evidence_registry.csv')
    claims={
      'EV03':dict(company='삼성전자',code='005930',fact='num-001',description='2024-11 자사주 매입 계획',reason='총10조원 매입 및 우선3조원 매입·소각 계획',issues='11-15 장후 정확 시각·우선3조 당시 원문은 미확보. 골든셋은2025-03 사업보고서 회고 문항으로 유지',stages=[('2024-11-15','AFTER_CLOSE_PLAN','총10조원 계획과 우선3조원 계획. 당일 장중 상승은 사후반응 아님'),('2025-02','INITIAL_RETIREMENT','최초3조 매입·소각: 후속 사업보고서 회고')],markets=[('2024-11-18','5.98',None,'3.82')]),
      'EV04':dict(company='삼성SDI',code='006400',fact='num-002',description='유상증자 발행가 확정 단계',reason='대규모 증자의 자금조달 조건 변경',issues='05-16 장후 보도 원문과 시각 미확보; 최종 확정 전후 시장반응 미검증; 가격산식과 인과 구별',stages=[('2025-03-14','INITIAL_RIGHTS_PLAN','최초 증자 계획'),('2025-04-09','FIRST_ISSUE_PRICE','1차146,200원'),('2025-05-16','EARLY_FINAL_PRICE_REPORT','장후 최종가 선행 보도: 사용자 기록, 원문 미확보'),('2025-05-19','FINAL_PRICE_CORRECTION','146,200원→최종140,000원')],markets=[]),
      'EV06':dict(company='현대차',code='005380',fact='num-003',description='2024-11 자기주식 취득 집행 결정',reason='약1조원 취득 계획; 주주환원약7000억·보상약3000억',issues='08월 정책 선행 공개 정확일·11-27 시각 미확보;11-28 종가·거래량은 추가검증',stages=[('2024-08','EARLIER_POLICY','중장기 주주환원 정책; 날짜 미확정'),('2024-11-27','EXECUTION_DECISION','기존정책의 구체적 취득결정; 완료액 아님')],markets=[('2024-11-27','-1.12','-.69','-.43')]),
      'EV07':dict(company='한화에어로스페이스',code='012450',fact='num-004',description='주주배정 유상증자 규모 변경',reason='주주배정3.6조→2.3조와 별도제3자1.3조 추진의 대규모 조달 구조 변경',issues='04-08 기사별 수익률·분할/가격조정 기준 미해결; 주주배정 감소와 전체 목표 감소 다름; 제3자 추진 당시 원문 별도확인 필요',stages=[('2025-03-20','RIGHTS_PLAN','주주배정3,600,052,500,000원'),('2025-04-08','RIGHTS_REVISED','주주배정2,300,020,800,000원. 별도제3자배정약1.3조 추진 사용자기록; 전체목표축소 단정 금지')],markets=[('2025-03-21','-13.02',None,'-13.25'),('2025-04-08','8.72',None,'8.46')]),
      'EV08':dict(company='LS ELECTRIC',code='010120',fact='num-005',description='북미 데이터센터·신재생 별도 공급계약 비교',reason='132,910,198,720원과459,802,988,265원의 대형 별도수주',issues='계약상대 동일해도 별개 프로젝트. 자회사 계약액을 연결매출 증가로 해석 금지; 시장 가격조정기준 미확인',stages=[('2025-11-10','DATA_CENTER_ADDITIONAL_ORDER','데이터센터2차132,910,198,720원; 기존프로젝트 추가발주'),('2025-11-26','RENEWABLE_SEPARATE_CONTRACT','신재생459,802,988,265원; LS ELECTRIC AMERICA 상대지만 별개 계약'),('2025-12-01','DATA_CENTER_CORRECTION','11-10 데이터센터 계약의 후속 정정.11-26 신재생과 합산 금지')],markets=[('2025-11-11',None,None,'2.01'),('2025-11-27',None,None,'3.46')]),
      'EV12':dict(company='고려아연',code='010130',fact='num-006',description='경영권 분쟁의 공개매수 조건·결과 이력',reason='공개매수 가격 인상과 매입범위·자기주식 변동',issues='시장 관측은 단순 연관; 경영권 분쟁 동시정보 영향 미분리',stages=[('2024-10-02','OFFER_PRICE','공개매수가830,000원'),('2024-10-11','OFFER_PRICE_RAISED','890,000원으로 인상'),('2024-10-28','OFFER_RESULT','회사최대예정3,623,075주/공동최대4,140,657주; 실제회사2,040,030주/공동2,331,302주. 동일 사건의 결과단계')],markets=[('2024-10-02','3.63',None,'4.85'),('2024-10-11','.63',None,'.72')]),
      'EV22':dict(company='SK하이닉스',code='000660',fact='num-007',description='2024-04 청주 M15X D램 생산시설 투자 결정',reason='건설5.2962조 결정 및 장비포함 장기20조 이상 계획',issues='프로젝트2022년 선행계획과2024새결정 분리; 장후 정확시각·SK스퀘어 공시/회사발표 선후 미확정;04-25실적·미국반도체주 약세 동시영향',stages=[('2022-09-06','EARLIER_PROJECT_PLAN','M15X 선행 계획: 2024 KIND 관련공시로 존재 확인, 당시 본문 미재열람'),('2024-04-24','CONSTRUCTION_DECISION','SK스퀘어 자회사 주요경영사항: SK하이닉스 건설결정5,296,200,000,000원'),('2024-04-24','COMPANY_LONG_TERM_PLAN','SK하이닉스 자체 발표: 향후장비포함 장기20조원 이상. 최초시각 선후 미확정')],markets=[('2024-04-25','-5.12','-1.76','-3.36'),('2024-04-26','4.22',None,None)])}
    dump(OUT/'user_review_claims.json',claims);dump(OUT/'retired_num007_zinc_history.json',dict(golden=old,rule=json.loads((REV/'replacement.json').read_text(encoding='utf-8'))['prior_rule'],event_id='EV12',reason='별도사건 삭제 아님; 동일EV12 내 수량·결과단계 보존'))
    prices=read(ROOT.parent/'주가.csv');indices=read(ROOT.parent/'코스피_코스닥_지수.csv');pm={r['날짜'][:10]:r for r in prices};im={r['날짜'][:10]:r for r in indices};dates=sorted(pm)
    dump(OUT/'market_input_provenance.json',{str(p):sha(p) for p in [ROOT.parent/'주가.csv',ROOT.parent/'코스피_코스닥_지수.csv']})
    sourcechecks=[]
    for eid,c in claims.items():
        assert eid not in {r['event_id'] for r in reviews}
        ge=[gs[c['fact']]] if eid!='EV22' else [g]
        if eid=='EV12':ge.append(old)
        evid=[]
        for item in ge:
            for e in item['evidence']:
                url=e.get('url');snapshot=e.get('source_snapshot');verified=False
                if snapshot:
                    p=ROOT/'eval'/snapshot
                    verified=p.exists() and sha(p)==e.get('source_sha256');assert verified
                    raw=p.read_bytes();text=''
                    for encoding in ['utf-8','cp949']:
                        try:text=unescape(re.sub('<[^>]+>',' ',raw.decode(encoding)));break
                        except UnicodeDecodeError:pass
                    sourcechecks.append(dict(event_id=eid,url=url,snapshot=snapshot,sha256=sha(p),body_text=re.sub(r'\s+',' ',text),status='SAVED_ORIGINAL_REOPENED'))
                key=eid+'-E'+str(len(evid)+1)
                if url in [x['url'] for x in evid]:continue
                evid.append(dict(evidence_id=key,event_id=eid,source_type='OFFICIAL_DOCUMENT',url=url,namespace=e.get('citation_namespace',''),document_id=e.get('document_id',''),local_path=snapshot or '',source_sha256=e.get('source_sha256',''),verification_status='SAVED_ORIGINAL_REOPENED' if verified else 'PRIOR_VERIFICATION_RECORD_ONLY',supports=e.get('checked_finding',e.get('locator',''))))
        registry+=evid
        reviews.append(dict(review_id=eid+'-MR-20261112',review_date='2026-11-12',event_id=eid,company=c['company'],stock_code=c['code'],event_description=c['description'],materiality_label='YES',materiality_reason=c['reason'],materiality_basis='USER_REVIEW_JUDGMENT_NOT_PRICE_DIRECTION',human_materiality_approved='YES',human_approval_scope='MATERIALITY_ONLY',human_final_answer_review_status='PENDING',fact_id=c['fact'],fact_verification_status='SOURCE_CHECKS_PER_DOCUMENT_SEPARATE_FROM_APPROVAL',market_verification_status='LOCAL_CSV_ONLY_NOT_OFFICIAL_PRICE_REVERIFIED',review_status='MATERIALITY_APPROVED_PARTIALLY_CORROBORATED',unresolved_issues=c['issues'],car_status='NOT_CALCULATED',attribution_status='OBSERVED_ASSOCIATION_CAUSALITY_NOT_ESTABLISHED',simultaneous_events='04-25 1Q실적·미국 반도체주 약세' if eid=='EV22' else '다른 공시·시장 정보의 영향 미분리',evidence_urls=json.dumps([x['url'] for x in evid],ensure_ascii=False),evidence_ids=json.dumps([x['evidence_id'] for x in evid]),dart_kind_mapping_status='NOT_ASSERTED'))
        for i,(date,stage,content) in enumerate(c['stages'],1):
            timeline.append(dict(stage_id=eid+'-MR-20261112-S'+str(i),review_id=eid+'-MR-20261112',event_id=eid,stage_type=stage,publication_date=date if len(date)==10 else '',date_claim=date,datetime_precision='DATE' if len(date)==10 else 'MONTH',content=content,source_status='SEE_DOCUMENT_LEVEL_SOURCE_CHECKS_NOT_ALL_STAGES_VERIFIED',publication_datetime_verification_status='EXACT_TIME_UNVERIFIED',legacy_information_id='',information_id=('EV22-I01' if stage=='CONSTRUCTION_DECISION' else 'EV22-I02' if stage=='COMPANY_LONG_TERM_PLAN' else '') if eid=='EV22' else '',evidence_url=KIND if stage=='CONSTRUCTION_DECISION' else PRESS if stage=='COMPANY_LONG_TERM_PLAN' else '',notes='장후 공개 후보/정확 시각과 출처 선후는 미검증. 월 단위 입력을 임의 날짜로 변환하지 않음'))
        for date,s,m,x in c['markets']:
            prev=dates[dates.index(date)-1];a=Decimal(pm[prev][c['company']]);b=Decimal(pm[date][c['company']]);i0=Decimal(im[prev]['코스피지수']);i1=Decimal(im[date]['코스피지수']);sr=(b/a-1)*100;mr=(i1/i0-1)*100;ex=sr-mr
            rd=lambda z:str(z.quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
            given=[s,m,x];actual=[rd(sr),rd(mr),rd(ex)];match=all(v is None or Decimal(v)==Decimal(y) for v,y in zip(given,actual))
            obs.append(dict(observation_id=eid+'-MR-20261112-D'+date.replace('-',''),review_id=eid+'-MR-20261112',event_id=eid,company=c['company'],stock_code=c['code'],observation_type='DAILY_CLOSE_TO_CLOSE',window='PREVIOUS_TRADING_CLOSE_TO_CLOSE',start_date=prev,end_date=date,stock_return=rd(sr),market_return=rd(mr),market_adjusted_return=rd(ex),return_unit='PERCENT',market_adjusted_return_unit='PERCENTAGE_POINT',method='SIMPLE_ENDPOINT_RETURN_MINUS_SAME_WINDOW_KOSPI_RETURN',local_start_close_krw=str(a),local_end_close_krw=str(b),local_index_start=str(i0),local_index_end=str(i1),user_stock_return=s or '',user_market_return=m or '',user_market_adjusted_return=x or '',user_display_match=str(match),verification_status='LOCAL_CSV_DISPLAY_MATCH_SOURCE_BASIS_UNVERIFIED' if match else 'USER_LOCAL_CONFLICT_PENDING',price_basis_status='PRICE_ADJUSTMENT_BASIS_UNRESOLVED' if eid=='EV07' else 'LOCAL_SERIES_BASIS_NOT_OFFICIALLY_REVERIFIED',volume_verification_status='UNAVAILABLE_NOT_INFERRED',car_status='NOT_CALCULATED',causal_attribution='NOT_ESTABLISHED',reaction_phase='FIRST_REGULAR_SESSION_AFTER_USER_REPORTED_AFTER_HOURS_RELEASE' if eid in ['EV03','EV22'] else 'DATE_ASSOCIATION_NOT_CAUSAL'))
    dump(OUT/'source_checks.json',sourcechecks)
    for name,rows in [('event_market_review.csv',reviews),('publication_timeline.csv',timeline),('market_observations.csv',obs),('evidence_registry.csv',registry)]:table(name,rows)
    active=read(OLD/'active_events.csv');mapping=read(OLD/'active_event_mapping.csv')
    for rows in [active,mapping]:
        for r in rows:
            if r['event_id'] in claims:r['human_materiality_approved']='YES'
        rows.append(dict(event_id='EV22',company='SK하이닉스',stock_code='000660',event_description=claims['EV22']['description'],source_registry='event_registry_additions.csv',human_materiality_approved='YES',active='YES'))
    table('active_events.csv',active);table('active_event_mapping.csv',mapping)
    additions=read(BASE/'updates_20261112/event_registry_additions.csv');additions.append(dict(event_id='EV22',company='SK하이닉스',stock_code='000660',event_type='시설투자',event_description=claims['EV22']['description'],source_type='KIND_PARENT_SUBSIDIARY_NOTICE_AND_COMPANY_PRESS_RELEASE'));table('event_registry_additions.csv',additions)
    infos=read(BASE/'updates_20261112/information_registry_additions.csv')
    for e in evidence:infos.append(dict(information_id=e['information_id'],event_id='EV22',company='SK하이닉스',published_date='2024-04-24',source_url=e['url'],source_status='OFFICIAL_ORIGINAL_CHECKED'))
    table('information_registry_additions.csv',infos)
    dump(BASE/'current_review.json',dict(version='20261112_num001_007',directory=OUT.name,event_count=17,active_event_count=21,previous_version=OLD.name,human_approval_scope='MATERIALITY_ONLY'))
    print('BUILT: 17 reviewed events,21 active; EV12 retained,EV22 added')

if __name__=='__main__':prepare() if sys.argv[-1]=='--prepare' else build()
