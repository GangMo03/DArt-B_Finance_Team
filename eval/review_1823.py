"""Additive, explicit 18–23 review migration. Never changes scorer/source CSVs/src."""
import csv,hashlib,json,re,shutil,subprocess,sys
from copy import deepcopy
from decimal import Decimal,ROUND_HALF_UP
from html import unescape
from pathlib import Path
import requests
import score
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'research/disclosure_features/event_market_review'
OLD=BASE/'updates_20261112_num001_007'
OUT=BASE/'updates_20261113_num008_013'
REV=ROOT/'eval/revisions/20261113_review_1823'
IDS={'num-010','num-011','num-012','num-013'}
URLS={
 'kb_kind':'https://kind.krx.co.kr/external/2024/10/24/000258/20241017001270/68961.htm',
 'kb_ir':'https://www.kbfg.com/IR_new/2024_3/player/vod_kor.html',
 'posco_new':'https://kind.krx.co.kr/external/2024/07/12/000148/20240711000067/61131.htm',
 'posco_existing_index':'https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20240712800145',
 'celltrion':'https://www.celltrion.com/ko-kr/company/media-center/press-release/4169',
 'hmm_news':'https://v.daum.net/v/20260708174802533',
 'korean_air':'https://kind.krx.co.kr/external/2025/03/26/002043/20250326004522/61361.htm'}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def read(p):
 with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def table(name,rows):
 keys=list(dict.fromkeys(k for r in rows for k in r))
 with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,keys);w.writeheader();w.writerows(rows)
def prepare():
 assert not REV.exists() and not OUT.exists()
 REV.mkdir();OUT.mkdir();(OUT/'sources').mkdir()
 files=[p for d in ['eval','src','research/disclosure_features'] for p in (ROOT/d).rglob('*') if p.is_file() and '__pycache__' not in str(p) and REV not in p.parents and OUT not in p.parents]
 dump(REV/'before_hashes.json',{p.relative_to(ROOT).as_posix():sha(p) for p in files})
 status=subprocess.run(['git','-c','safe.directory='+ROOT.as_posix(),'status','--short'],cwd=ROOT,capture_output=True,encoding='utf-8').stdout
 (REV/'git_status_before.txt').write_text(status,encoding='utf-8')
 backup('eval/golden_set.jsonl');backup('eval/scoring_rules.json');backup('research/disclosure_features/event_market_review/current_review.json')
def backup(name):
 p=REV/'before'/name
 if not p.exists():p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,p)
def fetch_one(name,url):
 target=OUT/'sources'/(name+'.html');meta=target.with_suffix('.json')
 if meta.exists():return json.loads(meta.read_text(encoding='utf-8'))
 try:
  r=requests.get(url,timeout=35);r.raise_for_status();raw=r.content
  for encoding in ['utf-8','cp949']:
   try:text=raw.decode(encoding);break
   except UnicodeDecodeError:continue
  else:raise ValueError('unknown encoding')
  target.write_bytes(raw);plain=re.sub(r'\s+',' ',unescape(re.sub('<[^>]+>',' ',text)))
  record=dict(url=url,final_url=r.url,file=target.name,sha256=sha(target),encoding=encoding,text=plain,retrieved_date='2026-11-13',http_status=r.status_code)
  dump(meta,record);return record
 except Exception as exc:return dict(url=url,error=type(exc).__name__+': '+str(exc))
def fetch():
 attempts={name:fetch_one(name,url) for name,url in URLS.items()}
 # Document identifiers come only from the official viewer response.
 item=attempts['posco_existing_index']
 if 'error' not in item:
  text=(OUT/'sources'/item['file']).read_text(encoding=item['encoding'])
  pairs=re.findall(r"(?:viewDoc\(|openPdfDownload\()\s*['\"](20240712800145)['\"]\s*,\s*['\"](\d+)['\"]",text)
  if not pairs:pairs=re.findall(r"['\"]rcpNo['\"]\s*:\s*['\"](20240712800145)['\"].*?['\"]dcmNo['\"]\s*:\s*['\"](\d+)['\"]",text,re.S)
  if pairs:
   rcp,dcm=pairs[0];url=f'https://dart.fss.or.kr/report/viewer.do?rcpNo={rcp}&dcmNo={dcm}&eleId=0&offset=0&length=0&dtd=HTML'
   attempts['posco_existing']=fetch_one('posco_existing',url)
 dump(OUT/'fetch_attempts.json',attempts)
 print(json.dumps({k:('ERROR' if 'error' in v else len(v['text'])) for k,v in attempts.items()}))
def source(name,terms):
 p=OUT/'sources'/(name+'.json');m=json.loads(p.read_text(encoding='utf-8'))
 assert sha(p.with_suffix('.html'))==m['sha256']
 compact=re.sub(r'\s+','',m['text'])
 assert all(re.sub(r'\s+','',t) in compact for t in terms),(name,terms)
 return m
def evidence(eid,iid,name,terms,doc=None,namespace=None,pub='',locator=''):
 m=source(name,terms)
 return dict(event_id=eid,information_id=iid,company={'EV23':'KB금융','EV24':'POSCO홀딩스','EV25':'셀트리온','EV20':'대한항공','EV13':'HMM'}[eid],published_date=pub,title=locator,url=m['url'],document_id=doc,citation_namespace=namespace,dart_rcept_no=doc if namespace=='DART' else None,dart_mapping_status='NOT_ASSERTED' if namespace!='DART' else 'NATIVE_DART',original_checked=True,checked_date='2026-11-13',checked_by='Codex: stored official body directly checked',locator=locator,checked_finding='; '.join(terms),source_snapshot='../'+(OUT/'sources'/m['file']).relative_to(ROOT).as_posix(),source_sha256=m['sha256'])

def build():
 assert not (REV/'replacements.json').exists()
 raw=(ROOT/'eval/golden_set.jsonl').read_bytes().splitlines(keepends=True);gold={r['id']:r for r in map(json.loads,raw)}
 rules=json.loads((ROOT/'eval/scoring_rules.json').read_text(encoding='utf-8'))
 for name in ['event_master.csv','golden_events_20.csv','information_history.csv','golden_samples.csv']:
  assert not any(any(company in str(v) for v in r.values()) for r in read(BASE.parent/name) for company in ['KB금융','POSCO홀딩스','셀트리온'])
 for eid in ['EV23','EV24','EV25']:assert not any(eid in p.read_text(encoding='utf-8-sig',errors='ignore') for p in BASE.rglob('*.csv'))
 kb=[evidence('EV23','EV23-I01','kb_kind',['연말 CET1비율 13%','다음 연도','하반기 CET1비율 13.5%','2024-10-24'],'20241017001270','KIND_document','2024-10-24','주주환원1차/2차: 초과자본·시점 구분'),evidence('EV23','EV23-I02','kb_ir',['다음해의 배당과 상반기','13.5%','추가 자사주'],pub='2024-10-24',namespace='COMPANY_IR',locator='2024Q3 CEO Value-up 설명')]
 po=[evidence('EV24','EV24-I01','posco_existing',['1,691,425','기취득','2024-07-12'],'20240712800145','DART','2024-07-12','기보유 자기주식 소각 결정'),evidence('EV24','EV24-I02','posco_new',['255,428','신규 취득 예정','2024-07-12'],'20240711000067','KIND_document','2024-07-12','신규매입 예정분 소각 결정')]
 ce=[evidence('EV25','EV25-I01','celltrion',['2025.09.23','4,600','인수 대금을 포함한 초기 운영비','7','미국법인'],pub='2025-09-23',namespace='COMPANY_PRESS_RELEASE',locator='인수가격/초기총투입 포함관계·인수주체')]
 hmm=deepcopy(gold['num-013']['evidence'])
 # A contemporary syndicated article is evidence of what was reported, not an official contract confirmation.
 ne=evidence('EV13','EV13-R1823-NEWS','hmm_news',['2026. 7. 8.','발레','25년','8척','약 4조원'],pub='2026-07-08',namespace='MEDIA_SYNDICATION',locator='매일경제 기사 다음 전재: 예정 계약·매출 전망')
 ne['source_type']='MEDIA_SYNDICATION_NOT_OFFICIAL_DISCLOSURE';hmm.append(ne)
 specs={
 'num-010':dict(event='EV23',question='KB금융이 2024년 10월 24일 발표한 기업가치 제고 계획에서 연말 CET1 비율과 하반기 추가 주주환원에 적용하는 기준은 각각 무엇인가?',answer='연말 CET1 비율 13%를 초과하는 자본을 다음 연도 주주환원 재원으로 활용한다. 하반기 추가 주주환원은 13.5% 기준을 적용한다.',key=['연말','13%','초과','다음 연도','하반기','13.5%'],date='2024-10-24',evidence=kb,verified=True,numbers=[dict(metric='year_end_cet1_threshold',stock_code='105560',period='2024-10-24',value=13,unit='CET1 비율(정확 % 기준)',information_id='EV23-I01'),dict(metric='second_return_cet1_threshold',stock_code='105560',period='2024-10-24',value=13.5,unit='CET1 비율(정확 % 기준)',information_id='EV23-I01')]),
 'num-011':dict(event='EV24',question='POSCO홀딩스가 2024년 7월 12일 결정한 기존 보유 자기주식 소각과 신규 자기주식 취득 후 소각 계획은 각각 몇 주이며, 두 방식의 차이는 무엇인가?',answer='기존 보유 자기주식 1,691,425주를 소각하고, 신규로 255,428주를 취득해 소각할 계획이다. 기존 보유분 소각과 신규 매입 후 소각은 현금 지출 여부가 다르며, 신규 취득 예정분을 이미 취득한 주식으로 취급해서는 안 된다.',key=['1,691,425','255,428','계획','현금'],date='2024-07-12',evidence=po,verified=True,numbers=[dict(metric='existing_shares_to_retire',stock_code='005490',period='2024-07-12',value=1691425,unit='주',information_id='EV24-I01'),dict(metric='new_shares_planned_purchase_retire',stock_code='005490',period='2024-07-12',value=255428,unit='주',information_id='EV24-I02')]),
 'num-012':dict(event='EV25',question='셀트리온이 2025년 9월 발표한 미국 생산공장 인수에서 공장 인수가액과 초기 총투입 계획액은 각각 얼마이며, 두 금액을 합산하면 안 되는 이유는 무엇인가?',answer='공장 인수가액은 약 4,600억 원이며, 인수가액과 초기 비용 등을 포함한 총투입 계획액은 약 7,000억 원이다. 7,000억 원에 인수가액이 포함되므로 두 금액을 더하면 중복 계산이다.',key=['4,600억','7,000억','포함','중복'],date='2025-09-23',evidence=ce,verified=True,numbers=[dict(metric='acquisition_price_approx',stock_code='068270',period='2025-09-23',value=460000000000,unit='원(약)',information_id='EV25-I01'),dict(metric='initial_total_including_price_approx',stock_code='068270',period='2025-09-23',value=700000000000,unit='원(약)',information_id='EV25-I01')]),
 'num-013':dict(event='EV13',question='2026년 7월 HMM의 Vale 장기운송계약 관련 보도에서 예상된 계약규모와 9월 8일 확정 공시금액은 각각 얼마인가? 또한 확정 공시에서 새롭게 확인된 계약 조건과 수익 발생 시점을 설명하시오.',answer='7월 8일 보도상 약 4조원은 미확정 추정치이며, 9월 8일 확정 공시금액은 4,697,159,508,000원이다. 신규 벌크선 8척을 투입하고 선박별 운송계약기간은 25년이며, 2030년부터 선박별로 순차적인 운송 수행과 수익 발생이 예정되어 있다. 전체 계약금액은 장기 운송수익 총액이며 당해연도 매출이나 이익이 아니다.',key=['미확정','4조','4,697,159,508,000','8척','25년','2030','순차','총액'],date='2026-09-08',evidence=hmm,verified=False,numbers=[dict(metric='reported_estimate_approx',stock_code='011200',period='2026-07-08',value=4000000000000,unit='원(보도 추정)',information_id='EV13-R1823-NEWS'),dict(metric='contract_amount',stock_code='011200',period='2026-09-08',value=4697159508000,unit='원',information_id='EV13-I05'),dict(metric='planned_vessels',stock_code='011200',period='2026-09-08',value=8,unit='척',information_id='EV13-R1823-CONDITIONS'),dict(metric='years_per_vessel',stock_code='011200',period='2026-09-08',value=25,unit='년/척',information_id='EV13-R1823-CONDITIONS')])}
 replacements={}
 for ident,s in specs.items():
  prior=gold[ident];g=dict(id=ident,type=prior['type'],question=s['question'],answer=s['answer'],answer_key=s['key'],numbers=s['numbers'],must_cite=[e['document_id'] for e in s['evidence'] if e['citation_namespace'] in ['DART','KIND_document']],must_not=prior['must_not'],verified=s['verified'],verified_by='Codex: full answer directly checked against saved official sources' if s['verified'] else None,verified_date='2026-11-13' if s['verified'] else None,source_verified=s['verified'],human_materiality_approved='PENDING',human_final_answer_review_status='PENDING',human_approval_scope='NOT_YET_APPROVED',disputed=False,event_ids=[s['event']],group_ids=[s['event']],information_ids=list(dict.fromkeys([e['information_id'] for e in s['evidence']]+[n['information_id'] for n in s['numbers']])),sample_ids=[],as_of=s['date'],evidence=s['evidence'],verification_reason=None if s['verified'] else '7월8일 기사(발레·25년·8척·4조 추정) 및7월9일해명→9월8일확정 연결은 확인. 9월8일 공식 본문에는 선박별25년·8척이 직접 기재되지 않아 전체 정답 검증 대기.2030-04-01 시작·총매출금액은 공식 본문 확인. 공식 보도자료 추가 확보 필요.',revision=dict(date='2026-11-13',original_backup='revisions/20261113_review_1823/before/eval/golden_set.jsonl',reason='User requested replacement or question refinement; no inherited verification'),note='KIND/DART aliases not inferred. Company/media source URLs are stored as evidence but unsupported by unchanged citation scorer. Materiality approval is PENDING; verified measures answer source checking only.')
  accepted=[g['answer']]
  if ident=='num-010':accepted.append('연말 CET1 비율 13% 초과 자본은 다음 연도 배당과 상반기 자사주 매입·소각의 재원입니다. 하반기에는 CET1 비율 13.5% 초과 자본을 추가 자사주 매입·소각 재원으로 활용합니다.')
  if ident=='num-011':accepted.append('기보유분 1,691,425주는 신규 매입 없이 소각하고, 255,428주는 새로 매입한 후 소각할 계획입니다. 후자는 신규 현금 지출이 필요하며 아직 취득 완료한 수량이 아닙니다.')
  if ident=='num-012':accepted.append('공장 인수가액 약 0.46조원은 초기 운영비 등을 포함한 총투입 계획 약 0.7조원 안에 들어 있습니다. 따라서 합산하면 인수가액이 중복 계산됩니다.')
  forms=[dict(pattern='(?:'+'|'.join(re.escape(score.norm(a)) for a in rules['items'][ident]['accepted_answers'])+')',reject=True,reason='Previous question answer is not the replacement answer')]
  # Match entire, explicitly bound statements; no keyword-only fallbacks.
  if ident=='num-010':forms.insert(0,dict(pattern=r'연말cet1비율(?P<year>\d+(?:\.\d+)?)%를(?P<bound>초과하는|이하인)자본을(?P<when>다음연도|당해연도)주주환원재원으로활용한다\.하반기추가주주환원은(?P<half>\d+(?:\.\d+)?)%기준을적용한다',expected_groups=dict(year=['13'],bound=['초과하는'],when=['다음연도'],half=['13.5']),reason='CET1 thresholds, excess capital and year binding'))
  if ident=='num-012':forms.insert(0,dict(pattern=r'공장인수가액은약(?P<price>\d+)억원이며초기총투입계획액은약(?P<total>\d+)억원이다\.총투입액에인수가액이(?P<included>포함되므로|포함되지않으므로)두금액을(?P<sum>합산하면안된다|합산한다)',expected_groups=dict(price=['4600'],total=['7000'],included=['포함되므로'],sum=['합산하면안된다']),reason='Acquisition price included in initial total, no double counting'))
  rule=dict(fingerprint=score.rubric_fingerprint(g),mode='complete_statement_allowlist',required_relations=s['key'],accepted_answers=accepted,aliases={},on_unmatched='manual_review',statement_forms=forms,basis='User-requested scope; source_checked and human materiality approval stored separately; unverified items never auto-pass')
  replacements[ident]=dict(golden=g,rule=rule,prior_golden=prior,prior_rule=rules['items'][ident]);gold[ident]=g;rules['items'][ident]=rule
 dump(REV/'replacements.json',replacements)
 with (ROOT/'eval/golden_set.jsonl').open('wb') as f:
  for line in raw:
   ident=json.loads(line)['id'];f.write((json.dumps(gold[ident],ensure_ascii=False)+'\n').encode('utf-8') if ident in IDS else line)
 dump(ROOT/'eval/scoring_rules.json',rules)
 build_view(gold,replacements)
 print('BUILT: replaced num010–013; new EV23,EV24,EV25; pending materiality; HMM unverified')

def build_view(gold,replacements):
 reviews=read(OLD/'event_market_review.csv');stages=read(OLD/'publication_timeline.csv');obs=read(OLD/'market_observations.csv');evid=read(OLD/'evidence_registry.csv')
 configs={
 'EV16':dict(company='삼성E&A',stock='028050',fact='num-008',desc='SAN-7 본사 및 사우디법인 포함 전체 계약',issues='9월11일 장전 최초시각은 사용자기록;09-14시세 미검증; 본사금액은 전체에 포함. 합산금지',sim='다른 시장·회사 정보 영향 미분리',stage=[('2026-09-09','CONTRACT_SIGNED_NOT_PUBLICATION','계약체결; 외부 공개일 아님'),('2026-09-11','FORMAL_DISCLOSURE','본사2,486,579,757,834원,매출비27.54%,현지법인포함약4.7조')],markets=[('2026-09-11','1.19','-1.76','2.95')]),
 'EV20':dict(company='대한항공',stock='003490',fact='num-009',desc='보잉 확정40대·옵션10대 구매 결정',issues='2024MOU·03-21~24선행 공개 원문 재열람 미완료. 확정20+20/옵션10,29,785,272,479,000원은 Boeing2024목록가격 환산,실지급 확정액 아님. 시장반응 미검증',sim='항공기 도입 관련 단계별 발표',stage=[('2024-07','MOU_NOT_PURCHASE','MOU와 확정구매 결정 분리'),('2025-03-21/2025-03-24','EARLY_REPORT_RANGE','선행보도·공정공시 후보: 정확 단계별 출처 미확보'),('2025-03-26','BOARD_INVESTMENT_DECISION','B777-9 20대+B787-10 20대 확정, B787-10옵션10대 별도')],markets=[]),
 'EV23':dict(company='KB금융',stock='105560',fact='num-010',desc='CET1 초과자본 연계 주주환원 계획',issues='중요성 사용자최종승인 PENDING. 시각 미검증.13%연말→다음해;13.5%하반기추가 재원. 현행 금융업범위 제외정책과 새 금융업사실문항의 정책충돌 검토 필요',sim='2024년3분기실적 발표 동시',stage=[('2024-10-24','VALUE_UP_PLAN','연말13%초과자본 다음해배당·상반기매입/소각,하반기13.5%초과자본 추가매입/소각')],markets=[('2024-10-25','8.37',None,'8.28')]),
 'EV24':dict(company='POSCO홀딩스',stock='005490',fact='num-011',desc='기보유 소각과 신규 매입 후 소각 결정',issues='중요성 사용자최종승인 PENDING.장중정확시각 미검증;실제매입·소각완료는후속단계이며07-12예정과구분',sim='동일일 경영전략 발표',stage=[('2024-07-12','EXISTING_AND_NEW_RETIREMENT_PLAN','기보유1,691,425주 신규현금없이소각; 신규255,428주 현금매입후소각예정')],markets=[('2024-07-12','.13','-1.19','1.32')]),
 'EV25':dict(company='셀트리온',stock='068270',fact='num-012',desc='미국 생산공장 인수 및 초기 운영투자',issues='중요성 사용자최종승인 PENDING. 인수주체미국법인.4,600억은초기7,000억에포함. 별도최소7,000억증설계획과 초기총투입혼동금지.07-29우선협상원문 미재열람',sim='위탁생산CMO계약 동시발표',stage=[('2025-07-29','PREFERRED_BIDDER','우선협상 단계 사용자기록;본계약 아님'),('2025-09-23','ACQUISITION_AGREEMENT','약4600억인수가액 포함 초기약7000억 계획,인수주체미국법인')],markets=[('2025-09-23','8.93','.51','8.42')]),
 'EV13':dict(company='HMM',stock='011200',fact='num-013',desc='Vale 장기운송계약 추정·확정 및 장기 수익 인식',issues='중요성 사용자최종승인 PENDING.7월8일온라인기사/해명상7월9일지면날짜구분.25년/척·8척·순차조건공식자료추가확보 전 전체정답 verified=false',sim='6월선박투자·운송계약협상·시장변동 동시',stage=[('2026-06-24','SHIP_INVESTMENT','벌크선8척포함 선박투자 발표:09-08공시참조 확인,당시원문미재열람'),('2026-06-29','NEGOTIATION_REPORT','Vale협상 선행보도 사용자기록 미재열람'),('2026-07-08','MEDIA_ESTIMATE','매일경제온라인17:48:발레25년협상,8척,성사시약4조매출추정'),('2026-07-09','UNCONFIRMED_REPLY','매일경제07-09지면기사에대한미확정해명'),('2026-09-08','CONTRACT_CONFIRMED','4,697,159,508,000원은장기총매출금액;시작1호선2030-04-01예정;계약체결09-07')],markets=[('2026-06-29','4.97',None,'5.17'),('2026-06-30','-3.17',None,'-4.14'),('2026-07-09','-3.64',None,'-4.26'),('2026-09-08','-1.40',None,'-.82'),('2026-09-09','-1.42',None,'-2.82')])}
 dump(OUT/'review_claims.json',configs)
 source_checks=[]
 for eid,c in configs.items():
  assert eid not in {r['event_id'] for r in reviews}
  g=gold[c['fact']];ee=deepcopy(g['evidence'])
  if eid=='EV20':ee=[evidence(eid,'EV20-I06','korean_air',['20','40','10','29,785,272,479,000','2024년 List'],doc='20250326004522',namespace='KIND_document',pub='2025-03-26',locator='기타사항: 항공기종별확정·옵션 및목록가격')]
  for n,e in enumerate(ee,1):
   checked=False
   if e.get('source_snapshot'):
    p=ROOT/'eval'/e['source_snapshot'];assert sha(p)==e['source_sha256']
    meta=json.loads(p.with_suffix('.json').read_text(encoding='utf-8'));text=unescape(re.sub('<[^>]+>',' ',p.read_text(encoding=meta['encoding'])));text=re.sub(r'\s+',' ',text)
    source_checks.append(dict(event_id=eid,information_id=e['information_id'],url=e['url'],snapshot=e['source_snapshot'],sha256=sha(p),text=text));checked=True
   evid.append(dict(evidence_id=eid+'-1823-E'+str(n),event_id=eid,source_type=e.get('source_type',e.get('citation_namespace','')),url=e['url'],namespace=e.get('citation_namespace',''),document_id=e.get('document_id') or '',local_path=e.get('source_snapshot',''),source_sha256=e.get('source_sha256',''),verification_status='SAVED_BODY_REOPENED' if checked else 'PRIOR_RECORD_ONLY',supports=e.get('checked_finding',e.get('locator',''))))
  reviews.append(dict(review_id=eid+'-MR-20261113',review_date='2026-11-13',event_id=eid,company=c['company'],stock_code=c['stock'],event_description=c['desc'],materiality_label='PENDING',materiality_reason='사용자 최종 중요성 승인 확인 전',materiality_basis='NOT_APPROVED_YET',human_materiality_approved='PENDING',human_approval_scope='NOT_YET_APPROVED',human_final_answer_review_status='PENDING',fact_id=c['fact'],fact_verification_status='OFFICIAL_ANSWER_CHECKED' if g['verified'] else 'PARTIAL_ANSWER_PENDING',market_verification_status='LOCAL_DATA_ONLY_NOT_OFFICIAL_PRICE_REOPENED',review_status='PENDING_MATERIALITY_REVIEW',unresolved_issues=c['issues'],simultaneous_events=c['sim'],car_status='NOT_CALCULATED',attribution_status='NOT_ESTABLISHED',evidence_urls=json.dumps([e['url'] for e in ee],ensure_ascii=False),dart_kind_mapping_status='NOT_ASSERTED'))
  for n,(date,typ,content) in enumerate(c['stage'],1):
   info=next((e['information_id'] for e in ee if e.get('published_date')==date),'')
   stages.append(dict(stage_id=eid+'-MR-20261113-T'+str(n),review_id=eid+'-MR-20261113',event_id=eid,stage_type=typ,occurrence_date=date if re.fullmatch(r'\d{4}-\d{2}-\d{2}',date) else '',publication_date='' if typ=='CONTRACT_SIGNED_NOT_PUBLICATION' or len(date)!=10 else date,date_claim=date,content=content,information_id=info,source_status='SEE_PER_DOCUMENT_SOURCE_CHECKS_STAGE_MAY_BE_USER_ONLY',publication_datetime_verification_status='EXACT_TIME_UNVERIFIED',notes=c['issues']))
 dump(OUT/'source_checks.json',source_checks)
 prices=read(ROOT.parent/'주가.csv');indices=read(ROOT.parent/'코스피_코스닥_지수.csv');pm={r['날짜'][:10]:r for r in prices};im={r['날짜'][:10]:r for r in indices};dates=sorted(pm)
 dump(OUT/'market_input_provenance.json',{str(p):sha(p) for p in [ROOT.parent/'주가.csv',ROOT.parent/'코스피_코스닥_지수.csv']})
 for eid,c in configs.items():
  for date,s,m,x in c['markets']:
   if date not in pm or c['company'] not in pm[date]:
    obs.append(dict(event_id=eid,observation_id=eid+'-1823-'+date,review_id=eid+'-MR-20261113',end_date=date,user_stock_return=s,user_market_return=m or '',user_market_adjusted_return=x,verification_status='NO_LOCAL_SERIES_PENDING',car_status='NOT_CALCULATED',causal_attribution='NOT_ESTABLISHED'));continue
   prev=dates[dates.index(date)-1];a=Decimal(pm[prev][c['company']]);b=Decimal(pm[date][c['company']]);i0=Decimal(im[prev]['코스피지수']);i1=Decimal(im[date]['코스피지수']);sr=(b/a-1)*100;mr=(i1/i0-1)*100;ex=sr-mr;rd=lambda z:str(z.quantize(Decimal('.01'),rounding=ROUND_HALF_UP));actual=[rd(sr),rd(mr),rd(ex)];match=all(v is None or Decimal(v)==Decimal(y) for v,y in zip([s,m,x],actual))
   obs.append(dict(event_id=eid,observation_id=eid+'-1823-'+date,review_id=eid+'-MR-20261113',company=c['company'],stock_code=c['stock'],observation_type='DAILY_CLOSE_TO_CLOSE',start_date=prev,end_date=date,stock_return=actual[0],market_return=actual[1],market_adjusted_return=actual[2],local_start_close_krw=str(a),local_end_close_krw=str(b),local_index_start=str(i0),local_index_end=str(i1),local_stock_return_percent=str(sr),local_market_return_percent=str(mr),local_market_adjusted_return_pp=str(ex),user_stock_return=s,user_market_return=m or '',user_market_adjusted_return=x,user_display_match=str(match),return_unit='PERCENT',market_adjusted_return_unit='PERCENTAGE_POINT',verification_status='LOCAL_DISPLAY_MATCH_OFFICIAL_SOURCE_PENDING' if match else 'USER_LOCAL_DISAGREEMENT_PENDING',volume_verification_status='UNAVAILABLE_NOT_INFERRED',car_status='NOT_CALCULATED',causal_attribution='NOT_ESTABLISHED'))
 for name,rows in [('event_market_review.csv',reviews),('publication_timeline.csv',stages),('market_observations.csv',obs),('evidence_registry.csv',evid)]:table(name,rows)
 for name in ['active_events.csv','active_event_mapping.csv']:
  rows=read(OLD/name)
  for eid in ['EV23','EV24','EV25']:
   c=configs[eid];rows.append(dict(event_id=eid,company=c['company'],stock_code=c['stock'],active='YES',human_materiality_approved='PENDING',event_description=c['desc'],reason='Independent user-requested replacement event; old events retained',source_registry='event_registry_additions.csv'))
  table(name,rows)
 additions=read(OLD/'event_registry_additions.csv');infos=read(OLD/'information_registry_additions.csv')
 for eid in ['EV23','EV24','EV25']:
  c=configs[eid];additions.append(dict(event_id=eid,company=c['company'],stock_code=c['stock'],event_type='SOURCE_SPECIFIC_REVIEW',event_description=c['desc'],source_type='OFFICIAL_KIND_DART_OR_COMPANY_RELEASE'))
 existing={r['information_id'] for r in infos}|{r['information_id'] for r in read(BASE.parent/'information_history.csv')}
 for ident,repl in replacements.items():
  for iid in repl['golden']['information_ids']:
   if iid in existing:continue
   e=next((e for e in repl['golden']['evidence'] if e['information_id']==iid),None)
   infos.append(dict(information_id=iid,event_id=repl['golden']['event_ids'][0],publication_date=e['published_date'] if e else '',stage='SOURCE_EVIDENCE' if e else 'UNVERIFIED_CONDITION_CLAIM',url=e['url'] if e else '',source_status='CHECKED' if e else 'PENDING_OFFICIAL_SOURCE'));existing.add(iid)
 table('event_registry_additions.csv',additions);table('information_registry_additions.csv',infos)
 dump(BASE/'current_review.json',dict(version='20261113_num008_013',directory=OUT.name,event_count=23,approved_materiality_events=17,pending_materiality_events=6,active_event_count=24,previous_version=OLD.name,human_approval_scope='SOURCE_CHECKS_SEPARATE_FROM_HUMAN_MATERIALITY'))

if __name__=='__main__':{'--prepare':prepare,'--fetch':fetch,'--build':build}[sys.argv[-1]]()
