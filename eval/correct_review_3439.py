"""Narrow source investigation and reversible correction of six market reviews.

Never changes golden answers/rules, source CSVs, scorer or team code.
Network retrieval and application are explicit, separate operations.
"""
import ast, csv, hashlib, json, re, sys
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'research/disclosure_features/event_market_review/updates_20261113_resp001_006'
REV = ROOT/'eval/revisions/20261113_review_3439_correction'
AUDIT = OUT/'correction_20261113'
EVENTS = {f'EV{i}' for i in range(34,40)}
FILES = ['market_observations.csv','event_market_review.csv','publication_timeline.csv','review_report.md']

def digest(data): return hashlib.sha256(data).hexdigest()
def dump(path, value): path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def rows(path):
    with path.open(encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
def write(path, values):
    keys=list(dict.fromkeys(k for r in values for k in r))
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows(values)

def refresh_candidates():
    """Parse saved portal responses only; does not retry requests or adopt prices."""
    assert REV.exists()
    if (ROOT/'eval/revisions/20261113_ev39_regular_session/replacement.json').exists():
        raise RuntimeError('Historical six-event candidate refresh is frozen after EV39 regular-session adoption; do not overwrite it')
    provenance=json.loads((OUT/'market_input_provenance.json').read_text(encoding='utf-8'))
    for name,h in provenance.items():assert digest(Path(name).read_bytes())==h, name
    local_price=ROOT.parent/'주가.csv';local_index=ROOT.parent/'코스피_코스닥_지수.csv'
    index_rows={r['날짜']:r for r in rows(local_index)}
    portal={}
    for name in ['additional_access_attempts.json','benchmark_access_attempts.json']:
        for a in json.loads((AUDIT/name).read_text(encoding='utf-8')):
            if not a['name'].startswith('naver_') or a.get('http_status')!=200:continue
            code=a['name'].split('_')[1]
            for data in ast.literal_eval(a['text'].strip())[1:]:portal[(code,data[0])]=(data,a['url'])
    market=rows(OUT/'market_observations.csv')
    for r in market:
        if r['event_id'] not in EVENTS:continue
        r['local_price_path']=str(local_price);r['local_market_path']=str(local_index)
        r['stock_return_provenance']='CANDIDATE_ONLY: '+str(local_price) if r.get('local_stock_return_percent') else 'NO_COLUMN_IN_LOCAL_PRICE_CSV; SEE_PORTAL_CANDIDATE'
        r['market_return_provenance']='CANDIDATE_ONLY: '+str(local_index)
        index_column='코스닥지수' if r['benchmark']=='KOSDAQ' else '코스피지수'
        r['local_index_start']=index_rows[r['start_date']][index_column]
        r['local_index_end']=index_rows[r['end_date']][index_column]
        date=r['end_date'].replace('-','');start=r['start_date'].replace('-','')
        for code,prefix in [(r['stock_code'],'portal_stock'),(r['benchmark'],'portal_market')]:
            if (code,date) not in portal or (code,start) not in portal:continue
            enddata,url=portal[(code,date)];startdata,_=portal[(code,start)]
            value=(Decimal(str(enddata[4]))/Decimal(str(startdata[4]))-1)*100
            r[prefix+'_start_close']=str(startdata[4]);r[prefix+'_end_close']=str(enddata[4]);r[prefix+'_return_percent']=str(value);r[prefix+'_source_url']=url
        if r.get('portal_stock_return_percent') and r.get('portal_market_return_percent'):
            r['portal_market_adjusted_candidate_pp']=str(Decimal(r['portal_stock_return_percent'])-Decimal(r['portal_market_return_percent']))
        if r['event_id']=='EV39' and r['end_date']=='2026-09-15':
            r['competing_market_adjusted_return_pp']=str(Decimal(r['competing_return_percent'])-Decimal(r['portal_market_return_percent']))
    write(OUT/'market_observations.csv',market)
    ledger=json.loads((REV/'changes.json').read_text(encoding='utf-8'))
    ledger['market_observations.csv']['after_sha256']=digest((OUT/'market_observations.csv').read_bytes())
    dump(REV/'changes.json',ledger)
    print('Refreshed saved candidates; no official price adoption')

URLS={
 'shi_news':'https://www.samsungshi.com/Ko/Notice_news_view.aspx?no=250',
 'shi_ir':'https://www.samsungshi.com/Ko/Ir_data_view.aspx?keyfield=&keyword=&no=165&page=1',
 'shi_news_list':'https://www.samsungshi.com/Ko/Notice_news.aspx',
 'shi_daily_today':'https://todaystk.kr/stock/010140/price',
 'shi_daily_stockplus':'https://www.stockplus.com/m/stocks/KOREA-A010140/quotations/daily',
 'shi_dartbrief':'https://dartbrief.com/disclosures/20260914800075',
 'shi_yna':'https://www.yna.co.kr/amp/view/AKR20260914080700003',
 'shi_hankyung':'https://www.hankyung.com/article/202609142549i',
 'rotem_market':'https://www.mk.co.kr/news/stock/11384852',
 'alteogen_market':'https://www.hankyung.com/article/202402223086i',
 'kai_media':'https://www.newsis.com/view/NISX20240625_0002785857',
 'lgd_original_index':'https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20240926800606',
 'krx_screen':'https://data.krx.co.kr/contents/MDC/MDI/mdiLoader/index.cmd?menuId=MDC0201020103',
}

def fetch():
    import requests
    from bs4 import BeautifulSoup
    AUDIT.mkdir(parents=True,exist_ok=True); dest=AUDIT/'sources';dest.mkdir(exist_ok=True)
    assert not (AUDIT/'access_attempts.json').exists(), 'Preserve previous investigation'
    s=requests.Session();s.headers.update({'User-Agent':'Mozilla/5.0'})
    log=[]
    def get(name,url,data=None):
        item={'name':name,'url':url,'method':'POST' if data else 'GET','request_parameters':data,'retrieved_at':datetime.now(timezone.utc).isoformat()}
        try:
            r=s.post(url,data=data,timeout=18) if data else s.get(url,timeout=18)
            file=dest/(name+'.bin');file.write_bytes(r.content)
            enc='utf-8'
            try: text=r.content.decode(enc)
            except UnicodeDecodeError:
                enc='cp949';text=r.content.decode(enc,errors='replace')
            plain=BeautifulSoup(text,'html.parser').get_text(' ',strip=True)
            item.update(http_status=r.status_code,final_url=r.url,file=file.relative_to(ROOT).as_posix(),sha256=digest(r.content),encoding=enc,text=plain)
            if 'LOGOUT' in plain or '로그인 또는 회원가입' in text: item['access_status']='AUTHENTICATION_REQUIRED_NO_BYPASS'
            elif r.status_code!=200: item['access_status']='HTTP_ERROR'
            else: item['access_status']='RETRIEVED_CONTENT_REQUIRES_SEMANTIC_CHECK'
            log.append(item);return text
        except requests.RequestException as e:
            item.update(access_status='REQUEST_ERROR',error=str(e));log.append(item);return ''
    for n,u in URLS.items():
        text=get(n,u)
        if n=='lgd_original_index':
            match=re.search(r'node\d+\["dcmNo"\]\s*=\s*"(\d+)"',text)
            if not match:match=re.search(r'viewDoc\("20240926800606",\s*"(\d+)"',text)
            if match: get('lgd_original_body','https://dart.fss.or.kr/report/viewer.do?rcpNo=20240926800606&dcmNo='+match[1]+'&eleId=0&offset=0&length=0&dtd=HTML')
        if n=='shi_ir':
            soup=BeautifulSoup(text,'html.parser')
            for a in soup.find_all('a',href=True):
                if 'download.aspx' in a['href']:
                    from urllib.parse import urljoin
                    get('shi_ir_attachment',urljoin(u,a['href']));break
    s.headers.update({'Referer':'https://data.krx.co.kr/'})
    for date in ['20260911','20260914','20260915']:
        get('krx_'+date,'https://data.krx.co.kr/comm/bldAttendant/getJsonData.cmd',dict(bld='dbms/MDC/STAT/standard/MDCSTAT01501',locale='ko_KR',mktId='STK',trdDd=date,share='1',money='1',csvxls_isNo='false'))
    # For a future independent run, collect all narrow portal inputs required by
    # apply/refresh, without relying on an interactive one-off fetch command.
    for code,start,end in [('004020','20250324','20250326'),('064350','20250701','20250805'),('034220','20240925','20240927'),('034220','20250410','20250414'),('010140','20260910','20260915'),('KOSPI','20260910','20260915'),('047810','20240624','20240626'),('196170','20240221','20240223'),('KOSPI','20240624','20240626'),('KOSDAQ','20240221','20240223'),('KOSPI','20250324','20250326'),('KOSPI','20250701','20250805'),('KOSPI','20240925','20240927'),('KOSPI','20250410','20250414')]:
        get('naver_'+code+'_'+start,'https://api.finance.naver.com/siseJson.naver?symbol='+code+'&requestType=1&startTime='+start+'&endTime='+end+'&timeframe=day')
    dump(AUDIT/'access_attempts.json',log)
    dump(AUDIT/'additional_access_attempts.json',[a for a in log if a['name'].startswith('naver_') or a['name']=='lgd_original_body'])
    dump(AUDIT/'benchmark_access_attempts.json',[])
    print('Attempts',len(log))

def apply():
    assert (AUDIT/'access_attempts.json').exists()
    assert not REV.exists(), 'Correction already applied; do not overwrite revision'
    REV.mkdir(parents=True); (REV/'before').mkdir()
    preserved=[ROOT/'eval/golden_set.jsonl',ROOT/'eval/scoring_rules.json',ROOT/'eval/score.py']
    preserved += list((ROOT/'research/disclosure_features').glob('*.csv'))
    preserved += [p for p in (ROOT/'src').rglob('*') if p.is_file() and '__pycache__' not in str(p)]
    dump(REV/'protected_hashes.json',{p.relative_to(ROOT).as_posix():digest(p.read_bytes()) for p in preserved})
    for n in FILES: (REV/'before'/n).write_bytes((OUT/n).read_bytes())
    # Candidate calculations remain intact, but cannot masquerade as adopted prices.
    market=rows(OUT/'market_observations.csv')
    portal={}
    for attempt in json.loads((AUDIT/'additional_access_attempts.json').read_text(encoding='utf-8')):
        if not attempt['name'].startswith('naver_') or attempt.get('http_status')!=200:continue
        code=attempt['name'].split('_')[1]
        parsed=ast.literal_eval(attempt['text'])
        for data in parsed[1:]:portal[(code,data[0])]=(data,attempt['url'])
    for r in market:
        if r['event_id'] not in EVENTS: continue
        for k in ['stock_return','market_return','market_adjusted_return']: r[k]=''
        r['adoption_status']='WITHHELD_PENDING_OFFICIAL_PRICE_AND_BASIS'
        r['notes']=(r.get('notes','')+' Local calculations are candidates only; KRX daily endpoint requires authentication. See correction_20261113/report.md.').strip()
        r['stock_return_provenance']='CANDIDATE_ONLY: '+r.get('local_price_path','')
        r['market_return_provenance']='CANDIDATE_ONLY: local index CSV; official revalidation blocked'
        r['adjusted_return_provenance']='LOCAL_CANDIDATE_UNROUNDED_STOCK_MINUS_INDEX; NOT_CAR'
        code=r.get('stock_code','');date=r['end_date'].replace('-','');start=r['start_date'].replace('-','')
        if (code,date) in portal and (code,start) in portal:
            enddata,url=portal[(code,date)];startdata,_=portal[(code,start)]
            candidate=(Decimal(str(enddata[4]))/Decimal(str(startdata[4]))-1)*100
            r.update(portal_start_close_krw=str(startdata[4]),portal_end_close_krw=str(enddata[4]),portal_stock_return_percent=str(candidate),portal_source_url=url,portal_price_basis='NAVER_SISEJSON_ADJUSTMENT_AND_VENUE_NOT_CONFIRMED')
            if r.get('local_market_return_percent'):
                r['portal_market_adjusted_candidate_pp']=str(candidate-Decimal(r['local_market_return_percent']))
        if r['event_id']=='EV39':
            r['official_close_krw']=''
            r['competing_close_krw']='20700' if r['end_date']=='2026-09-15' else ''
            r['competing_return_percent']=str((Decimal(20700)/Decimal(22100)-1)*100) if r['end_date']=='2026-09-15' else ''
            r['competing_market_adjusted_return_pp']=str(Decimal(r['competing_return_percent'])-Decimal(r['local_market_return_percent'])) if r['competing_return_percent'] else ''
            r['reaction_timing_status']='PUBLIC_BY_2026-09-14_10:31_MEDIA; EXACT_DART_TIME_UNCONFIRMED'
    write(OUT/'market_observations.csv',market)
    source={n:json.loads((OUT/'sources'/(n+'.json')).read_text(encoding='utf-8')) for n in ['kai','alteogen','steel_initial','steel_final','rotem_final','lgd_panel','lgd_module','shi']}
    details={
      'EV34':('kai','2024-06-25','1961000000000','2024-06-25','2027-08-31','51.3'),
      'EV35':('alteogen','2024-02-22','','','',''),
      'EV36':('steel_initial','2025-03-25','8508000000000','','',''),
      'EV37':('rotem_final','2025-08-04','8981406673148','2025-08-01','2033-12-31','205.2'),
      'EV38':('lgd_panel','2025-04-11','2098242840668','','',''),
      'EV39':('shi','2026-09-14','1407800000000','2026-09-11','2029-09-28','13.2'),
    }
    reviews=rows(OUT/'event_market_review.csv')
    for r in reviews:
        if r['event_id'] not in EVENTS:continue
        n,date,amount,start,end,ratio=details[r['event_id']]
        r.update(formal_disclosure_date=date,amount_krw=amount,contract_start_date=start,contract_end_date=end,revenue_ratio_percent=ratio,market_verification_status='OFFICIAL_PRICE_REVALIDATION_BLOCKED_CANDIDATES_ONLY')
        r['amount_kind']={'EV36':'TOTAL_PROJECT_PLAN_NOT_OWN_EQUITY','EV38':'SETTLEMENT_AT_ORIGINAL_FX_NOT_ADDITIONAL_CONTRACT','EV35':'MULTIPLE_CONDITIONAL_USD_COMPONENTS_NO_SINGLE_FIXED_TOTAL'}.get(r['event_id'],'LISTED_COMPANY_CONTRACT_NOT_REALIZED_REVENUE')
        if r['event_id']=='EV36':
            r['amount_precision']='OFFICIAL_APPROXIMATE_KRW_DISPLAY_8조5080억원; USD5800000000_IS_PROJECT_PLAN'
        r['evidence_urls']=json.dumps([source[n]['url']],ensure_ascii=False)
        r['formal_disclosure_time_status']='EXACT_TIME_UNCONFIRMED_NO_TIME_IN_SAVED_BODY'
        r['unresolved_issues'] += ' Correction: official KRX authentication blocked; unverified candidate returns removed from adopted return fields, retained in local_* fields.'
        if r['event_id']=='EV39':
            r['dart_rcept_no']='20260914800075';r['formal_reaction_trading_date']='2026-09-14'
            r['earliest_publication_scope']='MEDIA_AVAILABLE_BY_10:31_NOT_PROVEN_EARLIEST'
        if r['event_id']=='EV38':r['unresolved_issues']+=' New-FX component sum exceeds published total by 1 KRW; simple conversion of already-rounded old KRW is not reproducible for CA51. Rounding hypothesis is compatible, publisher method remains unconfirmed.'
    write(OUT/'event_market_review.csv',reviews)
    timeline=rows(OUT/'publication_timeline.csv')
    for r in timeline:
        if r['event_id'] not in EVENTS:continue
        n=details[r['event_id']][0]
        if r.get('source_status')=='CONTEMPORARY_OFFICIAL_BODY_CHECKED':
            r['evidence_url']=source[n]['url']
        if r['event_id']=='EV39' and r['stage_type']=='CONTRACT_DISCLOSED':
            r['notes']='Media article published 2026-09-14 10:31 establishes same-day public availability, not exact DART receipt time. Six-ship statement is media attribution, not company-original verification.'
    write(OUT/'publication_timeline.csv',timeline)
    money=rows(OUT/'lgd_amount_reconciliation.csv'); calculations=[]
    for r in money:
        converted=Decimal(r['closing_187_56'])*Decimal('200.82')/Decimal('187.56')
        calculations.append(dict(scope=r['scope'],source_old_fx_krw=r['closing_187_56'],source_new_fx_krw=r['closing_200_82'],converted_from_rounded_old_krw=str(converted),half_up_from_rounded_old_krw=str(converted.quantize(Decimal(1),rounding=ROUND_HALF_UP)),status='ROUNDING_PATH_NOT_IDENTIFIED_DO_NOT_REPAIR_SOURCE'))
    dump(AUDIT/'lgd_rounding_analysis.json',dict(rows=calculations,component_sum=sum(int(r['closing_200_82']) for r in money[:3]),published_total=int(money[3]['closing_200_82']),difference_krw=1,interpretation='Different rounding paths can explain 1 KRW; source does not specify underlying CNY precision or rounding algorithm. Not a verified clerical error.'))
    # Existing report is kept as revision; visible report explicitly supersedes old numbers.
    with (OUT/'review_report.md').open('a',encoding='utf-8') as f:
        f.write('\n\n## 2026-11-13 재검증 정정 — 이전 시장값 확정 사용 금지\n\nEV34~EV39의 기존 stock_return/market_return/market_adjusted_return은 공식 재검증 전 로컬 후보값이었다. 해당 필드를 비우고 local_* 원자료·계산값과 사용자 주장을 보존했다. 삼성중공업 20,950원과 20,700원 중 어느 것도 KRX 확정값으로 채택하지 않았다. 정정 근거·조회 실패 응답·LG디스플레이 1원 분석·후속 검증은 [정정 기록](correction_20261113/report.md)을 따른다. 골든셋 질문·정답·verified 및 규칙은 변경하지 않았다.\n')
    dump(REV/'changes.json',{n:dict(before_sha256=digest((REV/'before'/n).read_bytes()),after_sha256=digest((OUT/n).read_bytes()),reason='Prevent unverified local prices being consumed as adopted market returns; fill official contract metadata and distinguish source types') for n in FILES})
    print('Applied only six-event rows; revision:',REV)

if __name__=='__main__':
    {'fetch':fetch,'apply':apply,'refresh-candidates':refresh_candidates}[sys.argv[1]]()
