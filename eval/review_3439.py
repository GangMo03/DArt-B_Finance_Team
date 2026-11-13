"""Explicit six-question migration, no CAR computation and no scorer/src changes."""
import csv,hashlib,json,re,shutil,subprocess,sys
from copy import deepcopy
from decimal import Decimal,ROUND_HALF_UP
from html import unescape
from pathlib import Path
import requests
import score
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'research/disclosure_features/event_market_review'
OLD=BASE/'updates_20261113_list001_chg004'
OUT=BASE/'updates_20261113_resp001_006'
REV=ROOT/'eval/revisions/20261113_review_3439'
IDS=[f'resp-{i:03}' for i in range(1,7)]
URLS={
 'kai_index':'https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20240625800059',
 'alteogen_index':'https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20240222900249',
 'alteogen_company':'https://www.alteogen.com/en/sub/ir/news.php?bid=13&idx=163&mode=view',
 'steel_initial':'https://kind.krx.co.kr/external/2025/03/25/000001/20250324003805/92008.htm',
 'steel_final_index':'https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20251216802003',
 'rotem_final':'https://kind.krx.co.kr/external/2025/08/04/000039/20250804000014/91370.htm',
 'rotem_prior_viewer':'https://kind.krx.co.kr/common/disclsviewer.do?method=search&acptno=20250703000022&docno=&viewerhost=&viewerport=',
 'lgd_panel_index':'https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20250411800016',
 'lgd_module_index':'https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20250411800003',
 'shi_index':'https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260914800075',
 'kai_government':'https://dapa.go.kr/dapa/doc/selectDoc.do?bbsSeq=326&docSeq=19484&menuSeq=3069',
 'rotem_government':'https://www.dapa.go.kr/dapa/doc/selectDoc.do?bbsSeq=326&docSeq=21346&menuSeq=3069',
}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def read(p):
 with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def table(name,rows):
 keys=list(dict.fromkeys(k for row in rows for k in row))
 with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,keys);w.writeheader();w.writerows(rows)
def backup(name):
 p=REV/'before'/name
 if not p.exists():p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,p)
def prepare():
 assert not REV.exists() and not OUT.exists()
 REV.mkdir();OUT.mkdir();(OUT/'sources').mkdir()
 files=[p for d in ['eval','src','research/disclosure_features'] for p in (ROOT/d).rglob('*') if p.is_file() and '__pycache__' not in str(p) and REV not in p.parents and OUT not in p.parents]
 dump(REV/'before_hashes.json',{p.relative_to(ROOT).as_posix():sha(p) for p in files})
 for name in ['eval/golden_set.jsonl','eval/scoring_rules.json','eval/review_revision.py','eval/complete_general_golden.py','eval/validate_review_2432.py','eval/test_scoring.py','research/disclosure_features/event_market_review/current_review.json']:backup(name)
 (REV/'git_status_before.txt').write_text(subprocess.run(['git','-c','safe.directory='+ROOT.as_posix(),'status','--short'],cwd=ROOT,capture_output=True,encoding='utf-8').stdout,encoding='utf-8')
 print('Baseline',len(files))
def fetch_one(name,url):
 meta=OUT/'sources'/(name+'.json');target=meta.with_suffix('.html')
 if meta.exists():return json.loads(meta.read_text(encoding='utf-8'))
 try:
  r=requests.get(url,timeout=25);r.raise_for_status()
  for enc in ['utf-8','cp949']:
   try:text=r.content.decode(enc);break
   except UnicodeDecodeError:continue
  else:raise ValueError('encoding')
  target.write_bytes(r.content)
  clean=re.sub(r'<(script|style)\b[^>]*>.*?</\1>',' ',text,flags=re.S|re.I)
  m=dict(url=url,final_url=r.url,file=target.name,encoding=enc,sha256=sha(target),http_status=r.status_code,retrieved_date='2026-11-13',text=re.sub(r'\s+',' ',unescape(re.sub('<[^>]+>',' ',clean))))
  dump(meta,m);return m
 except Exception as e:return dict(url=url,error=type(e).__name__+': '+str(e))
def fetch():
 attempts={name:fetch_one(name,url) for name,url in URLS.items()}
 for name,m in list(attempts.items()):
  if not name.endswith('_index') or 'error' in m:continue
  text=(OUT/'sources'/m['file']).read_text(encoding=m['encoding']);rcp=re.search(r'rcpNo=(\d+)',m['url'])[1]
  pairs=re.findall(r"(?:viewDoc\(|openPdfDownload\()\s*['\"]("+rcp+r")[ '\"]*,\s*['\"](\d+)['\"]",text)
  if not pairs:pairs=re.findall(r"['\"]rcpNo['\"]\s*:\s*['\"]("+rcp+r")[ '\"]*.*?['\"]dcmNo['\"]\s*:\s*['\"](\d+)['\"]",text,re.S)
  if pairs:
   _,dcm=pairs[0];body=name.removesuffix('_index')
   attempts[body]=fetch_one(body,f'https://dart.fss.or.kr/report/viewer.do?rcpNo={rcp}&dcmNo={dcm}&eleId=0&offset=0&length=0&dtd=HTML')
 viewer=attempts.get('rotem_prior_viewer',{})
 if viewer.get('file'):
  text=(OUT/'sources'/viewer['file']).read_text(encoding=viewer['encoding'])
  selected=re.search(r"<option value='(\d+)\|Y'",text)
  if selected:
   path=fetch_one('rotem_prior_path','https://kind.krx.co.kr/common/disclsviewer.do?method=searchContents&docNo='+selected[1]);attempts['rotem_prior_path']=path
   if path.get('file'):
    raw=(OUT/'sources'/path['file']).read_text(encoding=path['encoding']);body=re.search(r"parent.setPath\('','([^']+)'",raw)
    if body:attempts['rotem_prior']=fetch_one('rotem_prior',body[1])
 dump(OUT/'fetch_attempts.json',attempts)
 print(json.dumps({k:len(v.get('text','')) or v.get('error') for k,v in attempts.items()},ensure_ascii=False))

def specs():
 return {
 'resp-001':dict(eid='EV34',company='한국항공우주',stock='047810',kind='변경이력',as_of='2024-07-10',question='KF-21 최초 양산계약의 금액과 계약기간은 얼마이며, 개발계획 승인 단계와 실제 양산계약 체결 단계에서 새롭게 확정된 사항은 무엇인가?',answer='2024-03-22 승인된 것은 KF-21 최초 양산계획이며 실제 계약 체결과 다르다. 2024-06-25 한국항공우주와 방위사업청은 KF-21 최초양산 항공기 납품 및 후속군수지원 계약을 체결했다. 금액은 1,961,000,000,000원이고 계약기간은 2024-06-25부터 2027-08-31까지다. 이 금액에는 개발단계 업체투자금 약 4,081억원이 포함되어 있어 별도로 더하지 않는다.',key=['2024-03-22','2024-06-25','1,961,000,000,000','2027-08-31','포함'],verified=True,why='원문은최초양산계획승인으로표현:질문의개발계획승인은답변에서정확한계획명으로구분.20대는확보KAI공시본문에명시되지않아정답필수요소로추가하지않음.07-10정부회고자료로03-22승인확인하여as_of07-10.당시기사·최초시각및조정종가기준미확인.',sources=[('kai','2024-06-25',['1,961,000,000,000','2027-08-31','4,081'],'DART','20240625800059'),('kai_government','2024-07-10',['2024년 3월 22일','6월 25일'],'GOVERNMENT_PRESS_RELEASE',None)],stages=[('2024-03-22','PRODUCTION_PLAN_APPROVAL','최초양산계획승인;07-10정부자료회고확인'),('2024-06-25','CONTRACT_SIGNED_AND_DISCLOSED','계약금액·기간·납품후속지원·업체투자금포함확인'),('2024-07-10','RETROSPECTIVE_CONFIRMATION','정부최초양산착수회의및승인/계약회고')],market='KOSPI',markets=[('2024-06-25','-.19',None),('2024-06-26',None,None)],sim='한화엔진·AESA레이다별도계약동시발표.정부전체사업금액을KAI계약금액에합산금지.',bad='KF-21 계약금액 1조9,610억원에 개발단계 업체투자금 4,081억원을 추가 합산한다.'),
 'resp-002':dict(eid='EV35',company='알테오젠',stock='196170',kind='변경이력',as_of='2024-02-22',question='알테오젠의 2024년 MSD 기술수출 변경계약에서 사용권의 범위, 추가 계약금, 마일스톤 및 로열티 조건은 기존 계약과 어떻게 달라졌는가?',answer='2020-06-24 MSD와 체결한 비독점 ALT-B4 계약을 2024-02-22 변경해 Pembrolizumab(키트루다) 제품군에 한정된 독점 사용권을 부여하고 다른 개발품목은 원계약 조건을 유지했다. 원계약과 별도의 변경계약 signing fee 2,000만 달러를 수취하기로 했으며, 품목허가·특허연장·누적순매출 조건에 따른 추가 마일스톤은 최대 4억3,200만 달러다. 최종 누적순매출 마일스톤 대금 수취 종료 후 특허유효기간 동안 매년 순매출의 일정 비율을 로열티로 받는 조건이 추가됐다. 로열티율은 공개되지 않았고 마일스톤·로열티는 확정 수취금액이 아니다.',key=['비독점','제품군','독점','2,000만','최대','4억3,200만','종료 후','공개되지'],verified=True,why='DART본문으로전체정답직접대조.계약금은인보이스발행30일이내수취예정이지02-22입금완료아님.정확공시시각미확인.코스피가아닌코스닥대비;기존주가조정여부미확인.',sources=[('alteogen','2024-02-22',['2020년 6월 24일','20,000,000','432,000,000','최종 누적순매출','특허유효기간'],'DART','20240222900249'),('alteogen_company','2024-02-22',['$20 million','$432 million','royalties'],'COMPANY_PRESS_RELEASE',None)],stages=[('2020-06-24','ORIGINAL_NONEXCLUSIVE_LICENSE','2024변경공시가원계약날짜·조건·관련공시연결'),('2024-02-22','AMENDED_LICENSE','제품군한정독점·변경계약대가·조건부마일스톤·후기판매로열티추가')],market='KOSDAQ',markets=[('2024-02-22','11.82','.70'),('2024-02-23',None,None)],sim='임상·허가·특허·매출조건불확실성및바이오업종시장동향;주가상승전체의독립인과효과미입증.',bad='MSD의 모든 제품에 독점권을 부여했고 추가 마일스톤 4억3,200만 달러도 이미 확정 지급되었다.'),
 'resp-003':dict(eid='EV36',company='현대제철',stock='004020',kind='변경이력',as_of='2025-12-16',question='현대제철이 2025년 3월 미국 제철소 투자계획을 발표할 당시 확정된 총 사업비와 미확정이었던 자체 출자금액은 무엇이며, 이후 출자 결정에서 어떤 정보가 구체화됐는가?',answer='2025-03-24 이사회 결정 후 03-25 공개한 미국 루이지애나 제철소 건설 추진 계획의 총 사업비는 58억 달러였으며, 현대제철 자체 투자금액·지분율·일정은 검토 중이었다. 2025-12-16에는 Hyundai Steel USA에 14억6,000만 달러를 출자할 계획을 구체화했고, 원화 공시금액은 2,152,186,000,000원이다. 해당 미국 법인이 제철소 운영법인에 재출자하며 건설기간 중 분할 집행할 예정이다. 전체 프로젝트 총액과 현대제철 출자액은 다른 범위이고, 후속 출자계획을 3월 당시 확정 정보로 소급하거나 집행 완료로 취급하지 않는다.',key=['58억','검토 중','2025-12-16','14억6,000만','2,152,186,000,000','분할','소급'],verified=True,why='03-25KIND와12-16DART가동일미국제철소및01-08해명관련공시연결.후속현지SPC지분100%와운영법인지분50%혼동금지.자체출자금전체를이미납입한것아님.현대제철주가시계열로컬미확보.',sources=[('steel_initial','2025-03-25',['58억','270만톤','투자금액, 지분율, 일정','검토 중'],'KIND_document','20250324003805'),('steel_final','2025-12-16',['14.6억','2,152,186,000,000','분할','2025-03-25'],'DART','20251216802003')],stages=[('2025-01-08','UNCONFIRMED_REPLY','한국경제선행보도와미확정해명:12-16본문관련공시확인,당시본문미재열람'),('2025-03-24','BOARD_DECISION','이사회결정;외부공개일03-25와구분'),('2025-03-25','PROJECT_PLAN','총58억달러·연산270만톤·자체출자세부미확정'),('2025-12-16','EQUITY_PLAN','SPC출자14.6억달러·운영법인재출자·분할납입예정')],market='KOSPI',markets=[('2025-03-25','-7',None),('2025-03-26',None,None),('2025-12-16',None,None),('2025-12-17',None,None)],sim='미국관세·현대차그룹공동투자·철강업종변동;1월기사원문·최초공개시각미확인.',bad='현대제철 자체 출자금은 2025년 3월 이미 58억 달러로 확정되어 전액 집행되었다.'),
 'resp-004':dict(eid='EV37',company='현대로템',stock='064350',kind='변경이력',as_of='2025-08-04',question='현대로템의 폴란드 K2 전차 2차 이행계약은 2025년 7월 협상 완료와 8월 본계약 체결 사이에 어떤 정보가 확정됐으며, 계약금액과 기간은 얼마인가?',answer='2025-07-02 방위사업청 발표와 07-03 회사 해명공시 단계에서는 협상 완료 및 약 65억 달러 규모와 향후 계약 체결 예정이 공개됐다. 2025-08-01 폴란드 군비청과 본계약을 체결했고 08-04 공급계약 공시에서 8,981,406,673,148원(USD 6,459,584,776.43), 계약기간 2025-08-01~2033-12-31이 구체화됐다. 원화금액은 계약일 환율 1달러=1,390.40원 환산값이다. 기존 수주 기대를 8월 최초 정보로 보거나 장기 계약총액을 즉시 실현 매출로 해석하면 안 된다.',key=['협상 완료','65억','2025-08-01','08-04','8,981,406,673,148','2033-12-31','환율'],verified=True,why='07-02정부·07-03해명·08-04KIND원문모두대조.65억은당시반올림규모이며최종64.5958억과차이를곧바로동일조건감액정정으로단정못함.정확공시시각·주가원천미확보.',sources=[('rotem_government','2025-07-02',['7월 2일','협상','예정'],'GOVERNMENT_PRESS_RELEASE',None),('rotem_prior','2025-07-03',['USD 65억','최종계약 체결시'],'KIND_document','20250703000029'),('rotem_final','2025-08-04',['8,981,406,673,148','205.2','2033-12-31','6,459,584,776.43'],'KIND_document','20250804000014')],stages=[('2025-07-02','NEGOTIATIONS_COMPLETED','정부협상종결발표;현지시간7월2일·한국게시일구분필요'),('2025-07-03','COMPANY_EXPLANATION','약65억달러협상완료;계약은예정'),('2025-08-01','CONTRACT_SIGNED','본계약체결;08-04공개와구분'),('2025-08-04','CONTRACT_DISCLOSED','원화/달러정확금액·205.2%·기간확정조건공개')],market='KOSPI',markets=[('2025-07-02',None,None),('2025-07-03',None,None),('2025-07-04',None,None),('2025-08-04','3.09','.91'),('2025-08-05',None,None)],sim='7월선행협상기대·방산업종·시장변동.계약금액이커도독립적긍정주가충격단정금지.',bad='7월에는 계약 정보가 전혀 없었고 8월 4일에 계약을 처음 체결해 8조9814억원이 즉시 매출로 실현됐다.'),
 'resp-005':dict(eid='EV38',company='LG디스플레이',stock='034220',kind='변경이력',as_of='2025-04-11',question='LG디스플레이의 광저우 LCD 공장 매각은 2024년 최초 계약부터 2025년 최종 정산까지 어떤 과정을 거쳤으며, 최초 매각대금과 최종 매각대금은 왜 달라졌는가?',answer='2024-09-26 처분 결정의 최초 총액은 2,025,648,000,000원이었다. 2025-04-10 종결 매각대금에 합의하고 04-11 정정공시에서 기존 환율 1위안=187.56원 기준 총액을 2,098,242,840,668원으로 변경했다. 같은 종결대금을 합의일 환율 200.82원으로 환산한 총액은 2,246,583,105,475원이다. 종결대금 합의에 따른 금액 변경과 환율 환산 차이를 구분하며 두 정산금액을 별도 추가 계약으로 더하지 않는다. 본사 보유 CA 지분 51%, GT 보유 CA 지분 8.5%, 본사 보유 GZ 지분 100%를 구분하고 GZ에 포함된 CA 지분 가치를 중복 합산하지 않는다. 공시는 후속 매수인 정산 절차에 따라 일부 변동 가능성을 남겼으므로 완전히 불변인 최종 실현액으로 단정하지 않는다.',key=['2024-09-26','2,025,648,000,000','2,098,242,840,668','187.56','200.82','2,246,583,105,475','중복','변동'],verified=True,why='04-11두DART정정표가09-26최초제출일·전후금액·범위·환율을직접표시.최초당시본문전문을새로열었다고주장하지않음.2024사업실적반영분의정량분해는공시본문만으로미확인.환산법인별표합계와기재총액1원차이원인미확인;원문숫자그대로보존.가격시계열미확보.',sources=[('lgd_panel','2025-04-11',['2024-09-26','2,025,648,000,000','2,098,242,840,668','2,246,583,105,475','187.56','200.82'],'DART','20250411800016'),('lgd_module','2025-04-11',['644,484,574,590','690,047,943,427','20.5%','일부 변동'],'DART','20250411800003')],stages=[('2024-02-21','UNCONFIRMED_REPLY','선행보도/해명:04-11공시관련이력확인;기사미재열람'),('2024-08-01','UNCONFIRMED_REPLY','관련미확정해명존재확인;우선협상자선정본문미확보'),('2024-09-26','INITIAL_DISPOSAL_DECISION','최초결정·공시일04-11정정표로직접확인'),('2025-03-31','OPERATIONS_END_DATE','처분예정일필드는사업운영종료일'),('2025-04-01','FINANCIAL_SEPARATION','재무제표분리;대금전액수령일과동일시금지'),('2025-04-10','CLOSING_PRICE_AGREEMENT','종결대금양사합의및환산환율기준일'),('2025-04-11','CORRECTION_DISCLOSED','가격정산·환율대안기재;계약대상확대신규계약아님')],market='KOSPI',markets=[('2024-09-26',None,None),('2024-09-27','-2.39','-.82'),('2025-04-11',None,None),('2025-04-14','1.75','.95')],sim='OLED구조전환·환율·사업실적·전반시장변동.최초매각의의와후속정정의신규정보구분.',bad='약 2조982억원과 2조2466억원은 서로 다른 신규 매각계약이므로 합산해 총매각대금으로 처리한다.'),
 'resp-006':{'eid': 'EV39', 'company': '삼성중공업', 'stock': '010140', 'kind': '사실조회', 'as_of': '2026-09-14', 'question': '삼성중공업의 2026년 9월 14일 LNG운반선 4척 공급계약에서 확정된 계약금액, 최근 매출액 대비 비중, 계약기간 및 대금 지급조건은 무엇이며, 계약 체결일과 공시일은 어떻게 다른가?', 'answer': 'LNG운반선 4척의 계약금액은 1,407,800,000,000원이며 2025년 연결매출액 대비 13.2%다. 계약기간은 2026-09-11부터 2029-09-28까지이고, 계약 체결일은 2026-09-11, 공시일은 2026-09-14다. 계약금·선급금이 있으며 공사진척에 따라 대금을 수금한다.', 'key': ['4척', '1,407,800,000,000', '13.2%', '2026-09-11', '2026-09-14', '2029-09-28', '계약금', '선급금', '공사진척'], 'verified': True, 'why': 'Supplement only: six-ship company original and exact DART receipt time remain unconfirmed; these are outside the narrowed core question.', 'sources': [('shi', '2026-09-14', ['LNG운반선 4척', '1,407,800,000,000', '13.2', '2029-09-28', '공사진척', '계약금', '선급금'], 'DART', '20260914800075')], 'stages': [('2026-09-11', 'CONTRACT_SIGNED', '오세아니아선주LNG4척체결;공개일아님'), ('2026-09-14', 'CONTRACT_DISCLOSED', 'LNG4 contract conditions checked; six-ship context supplementary')], 'market': 'KOSPI', 'markets': [('2026-09-14', '3.27', '-3.26'), ('2026-09-15', '-5.20', '-.85')], 'sim': '원유선2척·가스텍행사·조선업종·시장변동;주가변동전체를공시인과효과로단정금지.', 'bad': 'LNG운반선 4척의 계약금액은 1,407,800,000,000원이며 2025년 연결매출액 대비 13.2%다. 계약기간은 2026-09-11부터 2029-09-28까지이고, 계약 체결일은 2026-09-11, 공시일은 2026-09-14다. 계약금·선급금이 없으며 공사진척에 따라 대금을 수금한다.'},
 }

def build():
 assert not (REV/'replacements.json').exists()
 raw=(ROOT/'eval/golden_set.jsonl').read_bytes().splitlines(keepends=True);gold={g['id']:g for g in map(json.loads,raw)};rules=json.loads((ROOT/'eval/scoring_rules.json').read_text(encoding='utf-8'));cfg=specs();patch={};checks=[]
 assert [json.loads(x)['id'] for x in raw[33:39]]==IDS
 existing={r['event_id'] for r in read(OLD/'active_events.csv')};assert not existing & {s['eid'] for s in cfg.values()}
 for ident,s in cfg.items():
  ee=[]
  for n,(name,date,terms,namespace,doc) in enumerate(s['sources'],1):
   m=json.loads((OUT/'sources'/(name+'.json')).read_text(encoding='utf-8'));assert sha(OUT/'sources'/m['file'])==m['sha256']
   assert all(re.sub(r'\s+','',t) in re.sub(r'\s+','',m['text']) for t in terms),(name,terms)
   e=dict(event_id=s['eid'],information_id=s['eid']+'-I'+str(n).zfill(2),company=s['company'],published_date=date,title=name,url=m['url'],document_id=doc,citation_namespace=namespace,dart_rcept_no=doc if namespace=='DART' else None,dart_mapping_status='NATIVE_DART' if namespace=='DART' else 'NOT_ASSERTED',original_checked=True,checked_date='2026-11-13',checked_by='Codex: saved official body directly compared',locator='본문·정정표: '+','.join(terms),checked_finding='; '.join(terms),source_snapshot='../'+(OUT/'sources'/m['file']).relative_to(ROOT).as_posix(),source_sha256=m['sha256'])
   ee.append(e);checks.append(dict(question_id=ident,**e))
  prior=gold[ident];g=dict(id=ident,type=s['kind'],question=s['question'],answer=s['answer'],answer_key=s['key'],numbers=[],must_cite=[e['document_id'] for e in ee if e['citation_namespace'] in ['DART','KIND_document']],must_not=prior['must_not'],verified=s['verified'],verified_by='Codex: complete answer checked against saved official documents' if s['verified'] else None,verified_date='2026-11-13' if s['verified'] else None,source_verified=s['verified'],importance_approved='YES',human_materiality_approved='YES',human_approval_scope='MATERIALITY_ONLY',human_final_answer_review_status='PENDING',disputed=False,event_ids=[s['eid']],group_ids=[s['eid']],information_ids=[e['information_id'] for e in ee],sample_ids=[],as_of=s['as_of'],evidence=ee,source_urls=[e['url'] for e in ee],verification_reason=None if s['verified'] else s['why'],unresolved_issues=s['why'],revision=dict(date='2026-11-13',original_backup='revisions/20261113_review_3439/before/eval/golden_set.jsonl',reason='User-authorized CAR-question replacement; type changed to match actual factual/change-history question'),note='Importance approval is independent of source verification. Market observations are not CAR; original CAR question and dependencies remain in revision, not current scoring.')
  invalid=[s['bad'],prior['answer'],g['answer']+' 주가 변동은 이 공시만의 인과효과로 입증됐다.','CAR와 반응 방향을 확인할 수 없다.']
  rule=dict(fingerprint=score.rubric_fingerprint(g),mode='complete_statement_allowlist',required_relations=s['answer'],accepted_answers=[g['answer'],'공개 내용을 정리하면 다음과 같습니다. '+g['answer']],aliases={},on_unmatched='manual_review',basis='2026-11-13 six explicit replacements; full statement binding, not keyword matching',statement_forms=[dict(pattern=re.escape(score.norm(a)),reject=True,reason='새 질문의 범위/상태/포함관계 오류 또는 구 CAR 답변') for a in invalid])
  patch[ident]=dict(golden=g,rule=rule,prior_golden=prior,prior_rule=rules['items'].get(ident),negative_answers=invalid);gold[ident]=g;rules['items'][ident]=rule
 dump(REV/'replacements.json',patch)
 (ROOT/'eval/golden_set.jsonl').write_bytes(b''.join((json.dumps(gold[json.loads(line)['id']],ensure_ascii=False)+'\n').encode('utf-8') if json.loads(line)['id'] in cfg else line for line in raw));dump(ROOT/'eval/scoring_rules.json',rules);dump(OUT/'source_checks.json',checks)
 view(gold,cfg)

def view(gold,cfg):
 groups={n:read(OLD/(n+'.csv')) for n in ['event_market_review','publication_timeline','market_observations','evidence_registry','event_registry_additions','information_registry_additions','active_events','active_event_mapping']};approvals=[]
 for ident,s in cfg.items():
  eid=s['eid'];g=gold[ident];rid=eid+'-MR-3439';ee=g['evidence']
  groups['event_market_review'].append(dict(review_id=rid,event_id=eid,review_date='2026-11-13',company=s['company'],stock_code=s['stock'],event_description=s['question'],fact_id=ident,materiality_label='YES',importance_approved='YES',human_materiality_approved='YES',human_approval_scope='MATERIALITY_ONLY',human_final_answer_review_status='PENDING',materiality_basis='EXPLICIT_USER_APPROVAL_20261113',materiality_reason={'resp-001':'국산전투기양산·수주잔고및개발투자금회수포함계약','resp-002':'제품군한정독점전환·추가현금대가및조건부미래수익구조변화','resp-003':'대규모미국투자·자체자금부담구체화','resp-004':'2024연결매출205.2%규모장기수주;선행협상기대와조건확정구분','resp-005':'대형LCD철수·OLED전환및종결대금합의·환산변화','resp-006':'2025연결매출13.2%규모장기LNG수주;전체선박수주에포함'}[ident],fact_verification_status='OFFICIAL_ANSWER_CHECKED' if g['verified'] else 'PARTIAL_ANSWER_PENDING',market_verification_status='LOCAL_PRICE_ONLY_OR_UNAVAILABLE',earlier_disclosure_status='SEE_TIMELINE_NOT_PROVEN_ABSENT',formal_disclosure_datetime='',publication_datetime_verification_status='EXACT_TIME_UNCONFIRMED',review_status='IMPORTANCE_APPROVED_SOURCE_STATUS_SEPARATE',unresolved_issues=s['why'],simultaneous_events=s['sim'],attribution_status='NOT_ESTABLISHED',car_status='NOT_CALCULATED',evidence_urls=json.dumps(g['source_urls'],ensure_ascii=False),dart_kind_mapping_status='NOT_ASSERTED'))
  approvals.append(dict(question_id=ident,event_id=eid,company=s['company'],importance_approved='YES',source_verified=str(g['verified']).lower(),final_answer_human_review='PENDING'))
  for n,(date,typ,content) in enumerate(s['stages'],1):
   es=[e for e in ee if e['published_date']==date]
   if typ in ['BOARD_DECISION','CONTRACT_SIGNED']:es=[]
   groups['publication_timeline'].append(dict(stage_id=eid+'-3439-T'+str(n),review_id=rid,event_id=eid,stage_type=typ,occurrence_date=date,date_claim=date,publication_date=date if es else '',content=content,information_id=es[0]['information_id'] if es else '',source_urls=json.dumps([e['url'] for e in es],ensure_ascii=False),source_status='CONTEMPORARY_OFFICIAL_BODY_CHECKED' if es else 'RETROSPECTIVE_OFFICIAL_REFERENCE_OR_UNVERIFIED_SEE_ISSUES',publication_datetime_verification_status='EXACT_TIME_UNCONFIRMED'))
  for n,e in enumerate(ee,1):
   groups['evidence_registry'].append(dict(evidence_id=eid+'-3439-E'+str(n),event_id=eid,source_type=e['citation_namespace'],namespace=e['citation_namespace'],document_id=e['document_id'] or '',url=e['url'],local_path=e['source_snapshot'],source_sha256=e['source_sha256'],verification_status='SAVED_OFFICIAL_BODY_REOPENED',supports=e['checked_finding']))
   groups['information_registry_additions'].append(dict(information_id=e['information_id'],event_id=eid,publication_date=e['published_date'],stage='SOURCE_EVIDENCE',url=e['url'],source_status='BODY_CHECKED'))
  groups['event_registry_additions'].append(dict(event_id=eid,company=s['company'],stock_code=s['stock'],event_type=s['kind'],event_description=s['question'],source_type='OFFICIAL_SOURCE_OR_PARTIAL_PENDING',importance_approved='YES'))
  for name in ['active_events','active_event_mapping']:groups[name].append(dict(event_id=eid,company=s['company'],stock_code=s['stock'],active='YES',importance_approved='YES',human_materiality_approved='YES',event_description=s['question'],reason='Explicit independent replacement event; old CAR-linked event retained',source_registry='event_registry_additions.csv'))
 prices=read(ROOT.parent/'주가.csv');indices=read(ROOT.parent/'코스피_코스닥_지수.csv');pm={r['날짜'][:10]:r for r in prices};im={r['날짜'][:10]:r for r in indices};dates=sorted(pm)
 dump(OUT/'market_input_provenance.json',{str(p):sha(p) for p in [ROOT.parent/'주가.csv',ROOT.parent/'코스피_코스닥_지수.csv']})
 for ident,s in cfg.items():
  for date,claim,claim_m in s['markets']:
   row=dict(observation_id=s['eid']+'-3439-'+date,review_id=s['eid']+'-MR-3439',event_id=s['eid'],company=s['company'],stock_code=s['stock'],end_date=date,benchmark=s['market'],user_stock_return=claim or '',user_market_return=claim_m or '',verification_status='NO_LOCAL_STOCK_SERIES_PENDING',price_basis_status='LOCAL_CSV_CLOSE_ADJUSTMENT_BASIS_UNCONFIRMED',volume_verification_status='NOT_AVAILABLE_NOT_INFERRED',reaction_timing_status='OBSERVATION_ONLY_EXACT_PUBLICATION_TIME_PENDING',car_status='NOT_CALCULATED',causal_attribution='NOT_ESTABLISHED')
   if date in pm and dates.index(date)>0:
    prev=dates[dates.index(date)-1];col='코스닥지수' if s['market']=='KOSDAQ' else '코스피지수';mr=(Decimal(im[date][col])/Decimal(im[prev][col])-1)*100;rd=lambda v:str(v.quantize(Decimal('.01'),rounding=ROUND_HALF_UP));row.update(start_date=prev,market_return=rd(mr),local_market_return_percent=str(mr),return_unit='PERCENT',market_adjusted_return_unit='PERCENTAGE_POINT')
    if s['company'] in pm[date]:
     a=Decimal(pm[prev][s['company']]);b=Decimal(pm[date][s['company']]);sr=(b/a-1)*100;ex=sr-mr;match=all(c is None or Decimal(c)==Decimal(rd(v)) for c,v in [(claim,sr),(claim_m,mr)])
     row.update(stock_return=rd(sr),market_adjusted_return=rd(ex),local_start_close_krw=str(a),local_end_close_krw=str(b),local_stock_return_percent=str(sr),local_market_adjusted_return_pp=str(ex),user_display_match=str(match),verification_status='LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING' if match else 'USER_LOCAL_DISAGREEMENT_PENDING')
   groups['market_observations'].append(row)
 for name,rows in groups.items():table(name+'.csv',rows)
 table('question_importance_approvals.csv',approvals);dump(OUT/'review_claims.json',cfg)
 # Keep the exact three amounts and the reported total; do not silently repair a source discrepancy.
 table('lgd_amount_reconciliation.csv',[dict(scope='CA_51_PARENT',original_187_56=1184937612862,closing_187_56=1246078513754,closing_200_82=1334172996013),dict(scope='CA_8_5_GT_SUBSIDIARY',original_187_56=197489602144,closing_187_56=207679752324,closing_200_82=222362166036),dict(scope='GZ_100_PARENT_INCLUDES_CA_20_5',original_187_56=643220784994,closing_187_56=644484574590,closing_200_82=690047943427),dict(scope='REPORTED_TOTAL_NOT_ADDITIONAL_CONTRACT',original_187_56=2025648000000,closing_187_56=2098242840668,closing_200_82=2246583105475)])
 dump(BASE/'current_review.json',dict(version='20261113_resp001_006',directory=OUT.name,event_count=len(groups['event_market_review']),approved_materiality_events=sum(r['human_materiality_approved']=='YES' for r in groups['event_market_review']),pending_materiality_events=sum(r['human_materiality_approved']=='PENDING' for r in groups['event_market_review']),active_event_count=len(groups['active_events']),previous_version=OLD.name,human_approval_scope='SOURCE_CHECKS_SEPARATE_FROM_HUMAN_MATERIALITY'))

if __name__=='__main__':{'--prepare':prepare,'--fetch':fetch,'--build':build}[sys.argv[-1]]()
