"""24–32 review migration; source checks and human materiality are separate."""
import csv, hashlib, json, re, shutil, subprocess, sys
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
from html import unescape
from pathlib import Path
import requests
import score
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'research/disclosure_features/event_market_review'
OLD=BASE/'updates_20261113_num008_013'
OUT=BASE/'updates_20261113_list001_chg004'
REV=ROOT/'eval/revisions/20261113_review_2432'
IDS=['list-001','list-002','list-004','list-005','chg-001','chg-002','chg-003','chg-004']
ALL_IDS=['list-001','list-002','list-003','list-004','list-005','chg-001','chg-002','chg-003','chg-004']
URLS={
 'kakao_initial':'https://www.kakaocorp.com/page/detail/9883',
 'kakao_offer':'https://kind.krx.co.kr/external/2023/03/07/000007/20230307000009/00650.htm',
 'fire':'https://kind.krx.co.kr/external/2025/01/31/000220/20250124002762/68961.htm',
 'doosan_final':'https://kind.krx.co.kr/external/2024/12/10/000321/20241210001072/11346.htm',
 'shinhan_plan':'https://kind.krx.co.kr/external/2025/07/25/000225/20250725000569/11334.htm',
 'shinhan_final':'https://kind.krx.co.kr/external/2026/01/30/001379/20260130003317/61131.htm',
 'lg2022':'https://www.lg.co.kr/media/release/25114',
 'lg2024':'https://www.lg.co.kr/media/release/27323',
 'skt_initial':'https://news.sktelecom.com/211423',
 'skt_plan':'https://news.sktelecom.com/211563',
 'skt_execution':'https://news.sktelecom.com/211792',
 'kia2025':'https://www.hyundaimotorgroup.com/ko/amp/CONT0000000000174068',
 'kia2026':'https://www.hyundaimotorgroup.com/ko/news/kia-2026-ceo-investor-day-ev-future-growth',
 'lg_clock_media':'https://m.etnews.com/20240207000320',
 'cnt2024':'https://news.samsungcnt.com/en/features/corporate-sustainability/2024-01-samsung-ct-to-invest-in-future-growth-and-enhance-shareholder-value-on-foundation-of-steady-performance/',
 'cnt2026':'https://news.samsungcnt.com/en/features/corporate-sustainability/2026-01-samsung-ct-2025-annual-and-q4-earnings/',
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
def fetch():
 attempts={}
 for name,url in URLS.items():
  meta=OUT/'sources'/(name+'.json');target=meta.with_suffix('.html')
  if meta.exists():attempts[name]=json.loads(meta.read_text(encoding='utf-8'));continue
  try:
   r=requests.get(url,timeout=25);r.raise_for_status()
   for enc in ['utf-8','cp949']:
    try:text=r.content.decode(enc);break
    except UnicodeDecodeError:continue
   else:raise ValueError('unknown encoding')
   target.write_bytes(r.content)
   # Preserve HTML, but ignore scripts/styles in the human-readable evidence.
   clean=re.sub(r'<(script|style)\b[^>]*>.*?</\1>',' ',text,flags=re.S|re.I)
   plain=re.sub(r'\s+',' ',unescape(re.sub('<[^>]+>',' ',clean)))
   item=dict(url=url,final_url=r.url,file=target.name,sha256=sha(target),encoding=enc,text=plain,retrieved_date='2026-11-13',http_status=r.status_code)
   dump(meta,item);attempts[name]=item
  except Exception as e:attempts[name]=dict(url=url,error=type(e).__name__+': '+str(e))
 dump(OUT/'fetch_attempts.json',attempts)
 print(json.dumps({k:len(v.get('text','')) or v.get('error') for k,v in attempts.items()},ensure_ascii=False))

def source(name,terms):
 m=json.loads((OUT/'sources'/(name+'.json')).read_text(encoding='utf-8'))
 assert sha(OUT/'sources'/m['file'])==m['sha256']
 compact=re.sub(r'\s+','',m['text'])
 assert all(re.sub(r'\s+','',t) in compact for t in terms),(name,terms)
 return m

def specs():
 # Values not yet supported by a complete official answer remain candidate answers.
 return {
 'list-001':dict(eid='EV26',company='카카오',stock='035720',date='2023-03-28',question='카카오의 2023년 SM엔터테인먼트 인수 과정에서 최초 지분 취득 계획, 법원 결정, 공개매수 발표, 최종 취득 결과가 어떻게 변화했는지 날짜순으로 설명하시오.',answer='2023-02-07 신주와 전환사채를 통한 지분 9.05% 확보 계획 → 2023-03-03 신주·전환사채 발행금지 가처분 인용 → 2023-03-07 카카오와 카카오엔터테인먼트가 주당 150,000원에 최대 35% 공개매수 발표 → 2023-03-12 하이브의 경영권 인수 경쟁 중단 발표 → 2023-03-28 카카오 측 합산 지분 39.87% 확보다. 최초 계획과 최종 취득을 구분한다.',key=['2023-02-07','9.05%','2023-03-03','2023-03-07','150,000','35%','2023-03-12','2023-03-28','39.87%'],verified=False,issues='03-03 가처분과03-07 공개매수는공식신고서 확인.03-12 하이브발표 및03-28결과·합산39.87%의공식본문추가확보필요. 최초9.05%계획을취득완료로해석하지않음.',sources=[('kakao_initial','2023-02-07',['9.05%','1,230,000']),('kakao_offer','2023-03-07',['2023.03.03','150,000','35.0%'])],stages=[('2023-02-07','INITIAL_PLAN','신주·CB로9.05%확보계획'),('2023-03-03','INJUNCTION','신주·CB발행금지인용;03-07신고서회고'),('2023-03-07','TENDER_PLAN','카카오·카카오엔터150000원/최대35%'),('2023-03-12','RIVAL_WITHDRAWAL','하이브경쟁중단;공식본문대기'),('2023-03-28','RESULT','카카오측합산39.87%;공식결과본문대기')],markets=[('2023-02-07',None,None),('2023-03-03',None,None),('2023-03-07',None,None),('2023-03-13',None,None),('2023-03-28',None,None)],sim='SM과카카오는서로다른상장사.인수경쟁·법원결정·하이브동시사건'),
 'list-002':dict(eid='EV27',company='삼성물산',stock='028260',date='2026-01-28',question='삼성물산의 2023년 자기주식 소각 정책 발표부터 2024년 구체적인 소각 결정까지 정보가 어떻게 변화했으며, 이후 소각 계획과 당시 확정된 소각은 어떻게 구분되는가?',answer='2023년 2월 기존 보유 자기주식 약 2,472만 주의 분할 소각 정책을 발표했다. 2024-01-31 보통주 7,807,563주와 우선주 159,835주의 소각을 결정했다. 2025-01-22와 2026-01-28에 후속 소각 결정이 이어졌다. 보통주·우선주와 소각 방식을 구분하며 각 결정일을 실제 소각 완료일로 간주하지 않는다. 기존 보유분 소각은 신규 현금 매입이 아니다.',key=['2023','7,807,563','159,835','2025-01-22','2026-01-28','기존','결정'],verified=False,issues='2024회사발표에서보통주7807563·우선주159835 확인.2023최초2472만주기준과정책수정이력,2025결정원문,연도별자본감소/이익소각방식및완료일추가확보필요.후속2026발표에수량이있어도과거일자로소급하지않음.',sources=[('cnt2024','2024-01-31',['7,807,563','159,835']),('cnt2026','2026-01-28',['2026'])],stages=[('2023-02','POLICY','기보유약2472만주분할소각정책;정확기준미검증'),('2024-01-31','DECISION','보통주7807563/우선주159835결정'),('2025-01-22','FOLLOWUP_DECISION','후속결정일사용자기록;원문대기'),('2026-01-28','FOLLOWUP_DECISION','후속정책·결정;소각완료와구분')],markets=[('2024-01-31',None,None),('2024-02-01',None,None)],sim='2024-01-31연간실적·배당동시발표;소각만의영향미확정'),
 'list-004':dict(eid='EV28',company='SK텔레콤',stock='017670',date='2025-04-29',question='SK텔레콤의 2025년 유심 정보유출 사고에서 최초 사고 공개, 전 고객 유심 무료 교체 발표, 실제 교체 서비스 개시는 각각 언제이며, 공개 단계별로 어떤 대책과 부담이 추가되었는가?',answer='2025-04-19 회사가 유심 관련 정보 유출 의심 정황을 인지했고, 2025-04-22 이를 외부에 공개하며 악성코드 삭제·장비 격리·비정상 인증 차단과 무료 유심보호서비스를 안내했다. 2025-04-25 희망 고객에 대한 유심 무료 교체를 발표했고, 2025-04-28 교체 서비스를 시작했다. 대상은 4월 18일 24시 기준 가입자 등 공지 조건을 따르며 일부 기기는 제외된다. 무료 교체 운영 부담과 재고·처리 용량 제약이 추가됐으며, 고객 이탈·향후 보안비용은 당시 확정 손실액과 구분한다.',key=['2025-04-19','2025-04-22','2025-04-25','2025-04-28','무료','재고'],verified=True,issues='회사공식04-22/25/29원문을브라우저로확인.04-28실행확인은04-29회고자료이므로as_of04-29.정확최초대외시각미확인;고객이탈비용은추정위험이지확정손실아님.',sources=[],stages=[('2025-04-19','INTERNAL_RECOGNITION','23시경의심정황인지;공개일아님'),('2025-04-22','PUBLIC_DISCLOSURE','악성코드삭제·장비격리·인증차단·보호서비스'),('2025-04-25','REPLACEMENT_PLAN','무료유심교체발표;가입기준·일부기기제외'),('2025-04-28','EXECUTION','무료교체개시;04-29회사자료로사후확인'),('2025-04-29','RETROSPECTIVE_CONFIRMATION','재고·처리용량제약및전일시행확인')],markets=[('2025-04-22','1.38',None),('2025-04-23','-2.04',None),('2025-04-28','-6.75',None)],sim='유출조사·고객이탈우려·유심물량·규제및보안비용추정동시영향'),
 'list-005':dict(eid='EV29',company='삼성화재',stock='000810',date='2025-01-31',question='삼성화재가 2025년 1월 발표한 기업가치 제고 계획에서 자본건전성, 수익성, 주주환원, 자기주식 관리 목표를 각각 어떻게 설정했는지 나열하시오.',answer='K-ICS 비율은 중장기 220% 이상, 지속가능한 ROE는 11~13%, 주주환원율은 2028년 50%를 목표로 한다. 자기주식 비중은 약 15.9%에서 5% 미만으로 축소하는 목표다. 이들은 계획이며 이미 달성한 환원율이나 소각 완료를 뜻하지 않는다.',key=['220%','11~13%','2028','50%','15.9%','5%','목표'],verified=False,issues='KIND본문은K-ICS중장기220%↑·지속가능ROE11~13·2028환원50및보유자사주소각만명시.15.9→5미만의정확목표·기한은첨부계획서미확보로정답전체미검증.',sources=[('fire','2025-01-31',['220%','11~13%','2028','50%'])],stages=[('2025-01-31','POLICY','K-ICS/ROE/2028환원목표한계획;자사주비중첨부대기')],markets=[('2025-01-31',None,None),('2025-02-03',None,None)],sim='금융업업종동향·실적과정책동시영향미확인'),
 'chg-001':dict(eid='EV30',company='기아',stock='000270',date='2026-04-09',question='기아의 2025년과 2026년 중장기 경영계획에서 5개년 투자계획, 2030년 전체 판매목표, EV 판매목표, 영업이익 목표는 어떻게 달라졌으며 두 투자계획의 대상기간은 어떻게 다른가?',answer='2025-04-09 계획은 2025~2029년 투자 42조원, 2030년 판매 419만 대, EV 약 126만 대(정확히 125.9만 대), 영업이익 18조원 목표다. 2026-04-09 계획은 2026~2030년 투자 49조원, 2030년 판매 413만 대, EV 100만 대, 영업이익 17조원 목표다. 투자 대상기간이 달라 동일 기간 투자액이 7조원 증가했다고 단정할 수 없고, 모두 계획으로 실제 실적이 아니다.',key=['2025~2029','42조','419만','125.9만','18조','2026~2030','49조','413만','100만','17조','계획'],verified=False,issues='공식2025/2026본문에서기간·42/49조·419/413만·EV125.9/100만및2026영업이익17조확인.2025영업이익18조는확보본문에없어IR자료추가확보필요.126만은반올림표현.동일기간7조증액아님.',sources=[('kia2025','2025-04-09',['2025~2029','42조','419만','125.9만']),('kia2026','2026-04-09',['49조','413만','100만','17조'])],stages=[('2025-04-09','ROLLING_PLAN','2025~29투자42조;2030판매419만EV125.9만;영업이익18조대기'),('2026-04-09','ROLLING_PLAN','2026~30투자49조;2030판매413만EV100만영업이익17조')],markets=[('2025-04-09',None,None),('2025-04-10',None,None),('2026-04-09',None,None),('2026-04-10',None,None)],sim='관세·자동차업종·환율·시장변동동시영향;정확발표시각미확인'),
 'chg-002':dict(eid='EV31',company='두산에너빌리티',stock='034020',date='2024-12-10',question='두산에너빌리티의 2024년 지배구조 개편에서 최초 분할합병 결정, 포괄적 주식교환 철회, 분할합병 조건 변경, 최종 계약 해제는 각각 언제이며 각 단계에서 무엇이 달라졌는가?',answer='2024-07-11 분할합병을 추진하기로 했다. 2024-08-29 두산밥캣 관련 포괄적 주식교환은 철회했지만 분할합병 추진은 유지했다. 2024-10-21 분할합병 조건·비율을 변경했고, 2024-12-10 남아 있던 분할합병계약을 최종 해제했다. 8월의 일부 철회를 전체 개편 취소로 해석하면 안 된다.',key=['2024-07-11','2024-08-29','주식교환','유지','2024-10-21','2024-12-10','해제'],verified=False,issues='최종공식정정본문에서07-11최초계약·10-21변경및12-10해제확인.08-29포괄적주식교환철회당시원문및정확비율변경·공시시각추가확보필요.12-10조회요구10:37을회사공시시각으로사용하지않음.',sources=[('doosan_final','2024-12-10',['2024년 7월 11일','2024년 10월 21일','2024년 12월 10일'])],stages=[('2024-07-11','INITIAL_DECISION','분할합병계약최초체결;최종정정회고'),('2024-08-29','PARTIAL_WITHDRAWAL','밥캣주식교환철회·분할합병유지;당시공식본문대기'),('2024-10-21','AMENDED_CONTRACT','분할합병변경계약;비율원문추가대기'),('2024-12-10','FINAL_TERMINATION','분할합병계약합의해제;후속절차중단')],markets=[('2024-07-12','-4.35','-1.19'),('2024-12-10','-1.15','2.43')],sim='그룹재편·밥캣·로보틱스별도법인및정치시장변동'),
 'chg-003':dict(eid='EV32',company='신한지주',stock='055550',date='2026-01-30',question='신한지주의 2025년 7월 25일 자기주식 취득계획과 2026년 1월 30일 실제 취득 결과에서 예정 주식 수, 실제 취득 주식 수, 취득금액은 어떻게 달라졌는가?',answer='최초 신탁계약금액은 800,000,000,000원이고 예정 취득수량은 11,544,011주였다. 후속 공시의 실제 취득수량은 10,840,573주, 금액은 799,999,984,300원이다. 수량 감소만으로 계획금액 축소라고 단정할 수 없다. 2026-02-06은 소각 예정일이지 1월 30일 현재 완료일이 아니다.',key=['800,000,000,000','11,544,011','10,840,573','799,999,984,300','예정'],verified=False,issues='최초8000억·11544011주와후속10840573주확인.후속소각공시의799999984300원은소각주식장부가액으로설명되므로실제매입대금동일여부는신탁해지결과보고서대조전미검증.02-06소각예정이지완료아님.',sources=[('shinhan_plan','2025-07-25',['800,000,000,000','11,544,011']),('shinhan_final','2026-01-30',['10,840,573','799,999,984,300','장부가액'])],stages=[('2025-07-25','TRUST_PLAN','8000억신탁·예정11544011주;전일종가기준추정'),('2026-01-30','PURCHASE_RESULT_AND_RETIREMENT_PLAN','취득10840573주;소각대상장부가액799999984300;실제매입대금대조대기'),('2026-02-06','PLANNED_RETIREMENT','01-30현재미래계획일;완료증거없음')],markets=[('2025-07-28','-5.62','.42'),('2026-02-02','-2.14','-5.26')],sim='은행업종동반하락및시장변동;독립효과미확정'),
 'chg-004':dict(eid='EV33',company='LG화학',stock='051910',date='2024-02-07',question='LG화학과 GM의 2022년 포괄적 양극재 공급합의와 2024년 본계약에서 공급물량, 계약기간, 계약금액의 확정 상태는 어떻게 달라졌는가?',answer='2022-07-27에는 2022년 하반기부터 2030년까지 양극재 95만톤 이상을 공급하는 포괄적 합의였으며 확정 본계약금액과 구분한다. 2024-02-07 본계약은 2035년까지 50만톤 이상, 최소 24조 7,500억원 규모이며 2026년부터 공급할 예정이다. 기존 합의 물량 일부를 구체화한 것이므로 95만톤에서 50만톤으로 단순 축소됐다고 할 수 없다. 장기 계약금액은 당기 매출이나 확정 이익이 아니다.',key=['2022-07-27','2030','95만톤','포괄','2024-02-07','2035','50만톤','24조','2026','일부'],verified=True,issues='양연도LG그룹공식LG화학발표전문확인.최초공개정확시각은공식본문미기재.동시대전자신문16:02기사확인으로장후보도존재확인하나그보다이른공개부재는입증못함.따라서02-08을확정최초반응일로단정안함.2022주가는로컬범위밖.',sources=[('lg2022','2022-07-27',['2030','95만톤']),('lg2024','2024-02-07',['2035','50만톤','24조 7,500억원','2026','합의 물량 일부'])],stages=[('2022-07-27','FRAMEWORK_AGREEMENT','2022하반기~2030년95만톤이상포괄합의;본계약금액미확정'),('2024-02-07','DEFINITIVE_CONTRACT','2035년까지50만톤이상최소24조7500억;일부구체화;공급2026시작'),('2026','PLANNED_DELIVERY_START','2024공개시점미래공급계획;현재실적확정아님')],markets=[('2022-07-27','-.35',None),('2024-02-07',None,None),('2024-02-08','1.51','.41')],sim='GM방한·배터리업종·실적및시장변동;계약독립효과미확정'),
 }

def build():
 assert not (REV/'replacements.json').exists(),'Migration already applied'
 raw=(ROOT/'eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
 gold={r['id']:r for r in map(json.loads,raw)}
 rules=json.loads((ROOT/'eval/scoring_rules.json').read_text(encoding='utf-8'))
 configs=specs();replacements={};checks=[]
 existing={r['event_id'] for r in read(OLD/'active_events.csv')}|{r['event_id'] for r in read(OLD/'event_registry_additions.csv')}
 assert not existing & {s['eid'] for s in configs.values()}
 for ident,s in configs.items():
  evidence=[]
  for n,(name,date,terms) in enumerate(s['sources'],1):
   m=source(name,terms);iid=s['eid']+'-I'+str(n).zfill(2)
   match=re.search(r'/external/\d+/\d+/\d+/\d+/(\d{14})/',m['url'])
   doc=match[1] if match else None
   e=dict(event_id=s['eid'],information_id=iid,company=s['company'],published_date=date,title=name,url=m['url'],citation_namespace='KIND_document' if doc else 'COMPANY_PRESS_RELEASE',document_id=doc,dart_rcept_no=None,dart_mapping_status='NOT_ASSERTED',original_checked=True,checked_date='2026-11-13',checked_by='Codex: saved official body directly checked',locator='본문: '+', '.join(terms),checked_finding='; '.join(terms),source_snapshot='../'+(OUT/'sources'/m['file']).relative_to(ROOT).as_posix(),source_sha256=m['sha256'],verification_scope='ONLY_LISTED_FACTS_NOT_COMPLETE_ANSWER_UNLESS_VERIFIED')
   evidence.append(e);checks.append(dict(question_id=ident,**e))
  if ident=='list-004':
   p=OUT/'sources/skt_browser_extract.txt';text=p.read_text(encoding='utf-8')
   assert all(t in text for t in ['2025.04.22','2025.04.25','2025.04.29','4월 19일 오후 11시','28일부터 전면 시행','일부 워치'])
   for n,(name,date) in enumerate([('skt_initial','2025-04-22'),('skt_plan','2025-04-25'),('skt_execution','2025-04-29')],1):
    e=dict(event_id=s['eid'],information_id=s['eid']+'-I'+str(n).zfill(2),company=s['company'],published_date=date,title=name,url=URLS[name],citation_namespace='COMPANY_PRESS_RELEASE',document_id=None,dart_rcept_no=None,dart_mapping_status='NOT_ASSERTED',original_checked=True,checked_date='2026-11-13',checked_by='Codex: browser extracted official page, HTTP download 403 retained',locator='브라우저 원문 발췌의 해당 URL/날짜/행 번호',checked_finding='인지/공개/무료교체예고/실행·재고제약을구분',source_snapshot='../'+p.relative_to(ROOT).as_posix(),source_sha256=sha(p),verification_scope='OFFICIAL_BROWSER_EXTRACT_NOT_RAW_HTML')
    evidence.append(e);checks.append(dict(question_id=ident,**e))
  prior=gold[ident]
  g=dict(id=ident,type=prior['type'],question=s['question'],answer=s['answer'],answer_key=s['key'],numbers=[],must_cite=[e['document_id'] for e in evidence if e['document_id']],must_not=prior['must_not'],verified=s['verified'],verified_by='Codex: complete answer checked against official saved sources' if s['verified'] else None,verified_date='2026-11-13' if s['verified'] else None,source_verified=s['verified'],importance_approved='YES',human_materiality_approved='YES',human_final_answer_review_status='PENDING',human_approval_scope='MATERIALITY_ONLY',disputed=False,event_ids=[s['eid']],group_ids=[s['eid']],information_ids=[e['information_id'] for e in evidence],sample_ids=[],as_of=s['date'],evidence=evidence,verification_reason=None if s['verified'] else s['issues'],unresolved_issues=s['issues'],source_urls=[e['url'] for e in evidence],revision=dict(date='2026-11-13',original_backup='revisions/20261113_review_2432/before/eval/golden_set.jsonl',reason='Explicit user replacement; original event/history retained; verification not inherited'),note='User materiality YES is independent of source verification. Unverified answers are candidates and cannot auto-pass. No inferred KIND/DART aliases.')
  rule=dict(fingerprint=score.rubric_fingerprint(g),mode='complete_statement_allowlist',required_relations=s['answer'],accepted_answers=[s['answer'],'공개 내용을 정리하면 다음과 같습니다. '+s['answer']],aliases={},on_unmatched='manual_review',basis='2026-11-13 explicit 24–32 user revision; verified guard remains authoritative',statement_forms=[])
  # Whole-answer negative exemplars explicitly fail after the verification guard.
  wrong=s['answer']+' 위 내용은 계획이 아니라 모두 이미 완료된 실적이다.'
  rule['statement_forms'].append(dict(pattern=re.escape(score.norm(wrong)),reject=True,reason='계획/포괄합의/예정일을모두실행완료로바꾼모순'))
  rule['statement_forms'].append(dict(pattern=re.escape(score.norm(prior['answer'])),reject=True,reason='Previous company/event answer is not the replacement answer'))
  replacements[ident]=dict(golden=g,rule=rule,prior_golden=prior,prior_rule=rules['items'][ident],wrong_state_answer=wrong)
  gold[ident]=g;rules['items'][ident]=rule
 dump(REV/'replacements.json',replacements)
 (ROOT/'eval/golden_set.jsonl').write_bytes(b''.join((json.dumps(gold[json.loads(line)['id']],ensure_ascii=False)+'\n').encode('utf-8') if json.loads(line)['id'] in configs else line for line in raw))
 dump(ROOT/'eval/scoring_rules.json',rules);dump(OUT/'source_checks.json',checks)
 build_view(gold,configs,checks)

def build_view(gold,configs,checks):
 reviews=read(OLD/'event_market_review.csv');stages=read(OLD/'publication_timeline.csv');obs=read(OLD/'market_observations.csv');evid=read(OLD/'evidence_registry.csv')
 kt=gold['list-003'];configs=dict(configs)
 configs['list-003']=dict(eid='EV15',company='KT&G',stock='033780',date='2025-09-23',question=kt['question'],answer=kt['answer'],verified=True,issues='기존보고서표및09-23KIND본문재열람.과거각공시의전문재검증이라고해석하지않음.시장가격은로컬자료대조이며거래소원천신규확인아님.',stages=[('2023-01-26','HISTORICAL_POLICY','InvestorDay2023;2025보고서표기준'),('2023-11-13','HISTORICAL_POLICY','ValueDay2023;2025보고서표기준'),('2024-11-07','HISTORICAL_POLICY','가치제고계획2024;2025보고서표기준'),('2025-09-23','IMPLEMENTATION_REPORT','주주환원배분원칙Upgrade')],markets=[('2024-11-08','8.05',None),('2025-09-24','-1.33','-.40')],sim='실적·가치제고계획동시발표및시장변동')
 for e in kt['evidence']:
  p=ROOT/'eval'/e['source_snapshot'];assert sha(p)==e['source_sha256']
  text=unescape(re.sub('<[^>]+>',' ',p.read_bytes().decode('utf-8',errors='replace')))
  expected=['2023-01-26','2023-11-13','2024-11-07'] if '20250530' in e['document_id'] else ['2025-09-23']
  assert all(term in re.sub(r'\s+','',text) for term in expected)
  checks.append(dict(question_id='list-003',**e))
 dump(OUT/'source_checks.json',checks)
 approvals=[];additions=read(OLD/'event_registry_additions.csv');infos=read(OLD/'information_registry_additions.csv')
 for ident in ALL_IDS:
  s=configs[ident];eid=s['eid'];g=gold[ident];rid=eid+'-MR-2432'
  assert eid not in {r['event_id'] for r in reviews}
  ee=g['evidence']
  approvals.append(dict(question_id=ident,event_id=eid,company=s['company'],importance_approved='YES',approval_basis='EXPLICIT_USER_ATTACHMENT_20261113',source_verified=str(g['verified']).lower(),final_answer_human_review='PENDING'))
  reviews.append(dict(review_id=rid,review_date='2026-11-13',event_id=eid,company=s['company'],stock_code=s['stock'],event_description=s['question'],materiality_label='YES',materiality_reason='사용자가경제적으로중요한정보포함YES승인;질문정답원문검증과별개',materiality_basis='USER_REVIEW',human_materiality_approved='YES',importance_approved='YES',human_approval_scope='MATERIALITY_ONLY',human_final_answer_review_status='PENDING',fact_id=ident,fact_verification_status='OFFICIAL_ANSWER_CHECKED' if g['verified'] else 'PARTIAL_ANSWER_PENDING',market_verification_status='LOCAL_DATA_ONLY_OR_UNAVAILABLE',review_status='MATERIALITY_APPROVED_SOURCE_STATUS_SEPARATE',unresolved_issues=s['issues'],simultaneous_events=s['sim'],car_status='NOT_CALCULATED',attribution_status='NOT_ESTABLISHED',evidence_urls=json.dumps([e['url'] for e in ee],ensure_ascii=False),dart_kind_mapping_status='NOT_ASSERTED'))
  first=min(e['published_date'] for e in ee)
  reviews[-1].update(earliest_confirmed_publication_date=first,earliest_confirmed_publication_datetime='',publication_datetime_precision='DATE_ONLY_NO_TIME_INFERRED',earliest_confirmed_publication_scope='EARLIEST_SAVED_SOURCE_DATE_NOT_PROOF_OF_FIRST_EVENT_PUBLICATION',earliest_publication_source=next(e['url'] for e in ee if e['published_date']==first),earlier_disclosure_status='EARLIER_PUBLICATION_NOT_RULED_OUT',formal_disclosure_datetime='',formal_disclosure_time_status='NOT_VERIFIED_EXACT_TIME')
  for n,(date,typ,content) in enumerate(s['stages'],1):
   stage_id=eid+'-2432-T'+str(n);e=next((e for e in ee if e['published_date']==date),None)
   # Claim date is not silently promoted to confirmed public date; future execution is not publication.
   stages.append(dict(stage_id=stage_id,review_id=rid,event_id=eid,stage_type=typ,occurrence_date=date if len(date)==10 else '',publication_date=e['published_date'] if e else '',date_claim=date,content=content,information_id=e['information_id'] if e else '',source_status='SAVED_OFFICIAL_SOURCE_AT_THIS_DATE' if e else 'USER_CLAIM_OR_RETROSPECTIVE_SOURCE_SEE_ISSUES',publication_datetime_verification_status='EXACT_TIME_UNVERIFIED',notes=s['issues'],source_urls=json.dumps([e['url']] if e else [],ensure_ascii=False)))
  for n,e in enumerate(ee,1):
   evid.append(dict(evidence_id=eid+'-2432-E'+str(n),event_id=eid,source_type=e['citation_namespace'],url=e['url'],namespace=e['citation_namespace'],document_id=e.get('document_id') or '',local_path=e['source_snapshot'],source_sha256=e['source_sha256'],verification_status='SAVED_BODY_REOPENED',supports=e['checked_finding']))
  if ident!='list-003':additions.append(dict(event_id=eid,company=s['company'],stock_code=s['stock'],event_type=g['type'],event_description=s['question'],source_type='OFFICIAL_SOURCE_OR_PARTIAL_PENDING',importance_approved='YES'))
  existing={r['information_id'] for r in infos}|{r['information_id'] for r in read(BASE.parent/'information_history.csv')}
  for e in ee:
   if e['information_id'] not in existing:infos.append(dict(information_id=e['information_id'],event_id=eid,publication_date=e['published_date'],stage='SOURCE_EVIDENCE',url=e['url'],source_status='CHECKED_FACTS_ONLY'));existing.add(e['information_id'])
 prices=read(ROOT.parent/'주가.csv');indices=read(ROOT.parent/'코스피_코스닥_지수.csv');pm={r['날짜'][:10]:r for r in prices};im={r['날짜'][:10]:r for r in indices};dates=sorted(pm)
 dump(OUT/'market_input_provenance.json',{str(p):sha(p) for p in [ROOT.parent/'주가.csv',ROOT.parent/'코스피_코스닥_지수.csv']})
 for ident in ALL_IDS:
  s=configs[ident];eid=s['eid']
  for date,user_s,user_m in s['markets']:
   o=dict(observation_id=eid+'-2432-'+date,review_id=eid+'-MR-2432',event_id=eid,company=s['company'],stock_code=s['stock'],end_date=date,user_stock_return=user_s or '',user_market_return=user_m or '',verification_status='NO_LOCAL_SERIES_PENDING',volume_verification_status='UNAVAILABLE_NOT_INFERRED',car_status='NOT_CALCULATED',causal_attribution='NOT_ESTABLISHED',reaction_timing_status='OBSERVATION_ONLY_NOT_CONFIRMED_FIRST_REACTION',notes=s['issues'])
   if date in pm and s['company'] in pm[date] and dates.index(date)>0:
    prev=dates[dates.index(date)-1];a=Decimal(pm[prev][s['company']]);b=Decimal(pm[date][s['company']]);i0=Decimal(im[prev]['코스피지수']);i1=Decimal(im[date]['코스피지수']);sr=(b/a-1)*100;mr=(i1/i0-1)*100;ex=sr-mr;rd=lambda x:str(x.quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
    match=all(u is None or Decimal(u)==Decimal(rd(v)) for u,v in [(user_s,sr),(user_m,mr)])
    o.update(start_date=prev,observation_type='DAILY_CLOSE_TO_CLOSE',stock_return=rd(sr),market_return=rd(mr),market_adjusted_return=rd(ex),local_start_close_krw=str(a),local_end_close_krw=str(b),local_index_start=str(i0),local_index_end=str(i1),local_stock_return_percent=str(sr),local_market_return_percent=str(mr),local_market_adjusted_return_pp=str(ex),return_unit='PERCENT',market_adjusted_return_unit='PERCENTAGE_POINT',user_display_match=str(match),verification_status='LOCAL_DISPLAY_MATCH_OFFICIAL_PRICE_PENDING' if match else 'USER_LOCAL_DISAGREEMENT_PENDING')
   elif date in im and dates and date in dates and dates.index(date)>0:
    prev=dates[dates.index(date)-1];mr=(Decimal(im[date]['코스피지수'])/Decimal(im[prev]['코스피지수'])-1)*100;o['market_return']=str(mr.quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
   obs.append(o)
 for name,rows in [('event_market_review.csv',reviews),('publication_timeline.csv',stages),('market_observations.csv',obs),('evidence_registry.csv',evid),('event_registry_additions.csv',additions),('information_registry_additions.csv',infos),('question_importance_approvals.csv',approvals)]:table(name,rows)
 for name in ['active_events.csv','active_event_mapping.csv']:
  rows=read(OLD/name)
  for ident,s in configs.items():
   if ident=='list-003':continue
   rows.append(dict(event_id=s['eid'],company=s['company'],stock_code=s['stock'],active='YES',importance_approved='YES',human_materiality_approved='YES',event_description=s['question'],reason='New independent event; previous events retained',source_registry='event_registry_additions.csv'))
  table(name,rows)
 dump(OUT/'review_claims.json',configs)
 dump(BASE/'current_review.json',dict(version='20261113_list001_chg004',directory=OUT.name,event_count=len(reviews),approved_materiality_events=sum(r['human_materiality_approved']=='YES' for r in reviews),pending_materiality_events=sum(r['human_materiality_approved']=='PENDING' for r in reviews),active_event_count=len(read(OUT/'active_events.csv')),previous_version=OLD.name,human_approval_scope='SOURCE_CHECKS_SEPARATE_FROM_HUMAN_MATERIALITY'))

if __name__=='__main__':{'--fetch':fetch,'--build':build}[sys.argv[-1]]()
