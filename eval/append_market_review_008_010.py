"""Additive review snapshot; never edits legacy CSVs or scoring inputs."""
import csv, hashlib, json, re
from decimal import Decimal, ROUND_HALF_UP
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT/'research/disclosure_features/event_market_review'
OLD = BASE/'updates_20261112'
OUT = BASE/'updates_20261112_fact008_010'
SOURCES = ROOT/'eval/revisions/20261109_general_completion/sources'

def read(p):
    with p.open(encoding='utf-8-sig', newline='') as f: return list(csv.DictReader(f))
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p, obj): p.write_text(json.dumps(obj, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
def table(name, rows):
    keys=list(dict.fromkeys(k for row in rows for k in row))
    with (OUT/name).open('x', encoding='utf-8-sig', newline='') as f:
        w=csv.DictWriter(f,keys); w.writeheader(); w.writerows(rows)
def rounded(v): return str(v.quantize(Decimal('.01'),rounding=ROUND_HALF_UP))

def main():
    assert not OUT.exists(), 'One-shot snapshot already exists'
    protected=[p for d in ['eval','src','research/disclosure_features'] for p in (ROOT/d).rglob('*') if p.is_file() and '__pycache__' not in str(p) and '.venv' not in str(p)]
    hashes={p.relative_to(ROOT).as_posix():sha(p) for p in protected if p!=BASE/'current_review.json'}
    OUT.mkdir()
    dump(OUT/'protected_before_sha256.json',hashes)
    dump(OUT/'previous_current_review.json',json.loads((BASE/'current_review.json').read_text(encoding='utf-8')))
    golden={g['id']:g for g in map(json.loads,(ROOT/'eval/golden_set.jsonl').read_text(encoding='utf-8').splitlines())}
    master=read(ROOT/'research/disclosure_features/event_master.csv')
    for eid,company in [('EV17','LG전자'),('EV18','SK'),('EV19','LG에너지솔루션')]:
        assert any(eid in r.values() and company in r.values() for r in master)
    evidence=read(OLD/'evidence_registry.csv'); checks=[]
    for eid,stem,terms in [('EV17','7db03fa65a4bbddf',['101,815,859','85.0']),('EV18','9811be646b116dcf',['기취득','14,694,388']),('EV19','33e3f7d8fd37d9cd',['4.8','경영상']),('EV19','6e51d362c0840ee9',['1,281,310,030,251','1,355.7'])]:
        meta=json.loads((SOURCES/(stem+'.json')).read_text(encoding='utf-8'))
        path=SOURCES/meta['file']; assert sha(path)==meta['sha256']
        text=unescape(re.sub('<[^>]+>',' ',path.read_text(encoding=meta['encoding'])))
        text=re.sub(r'\s+',' ',text)
        assert all(t in text for t in terms), (stem,terms)
        checks.append(dict(event_id=eid,local_path=path.relative_to(ROOT).as_posix(),sha256=sha(path),url=meta['url'],checked_terms=terms,body_text=text))
        evidence.append(dict(evidence_id=eid+'-SOURCE-'+stem,event_id=eid,source_type='SAVED_OFFICIAL_BODY',url=meta['url'],namespace='DART' if eid=='EV18' else 'KIND_document',document_id='20260310801475' if eid=='EV18' else meta['url'].split('/')[-2],local_path=path.relative_to(ROOT).as_posix(),source_sha256=sha(path),verification_status='SAVED_BODY_REOPENED_HASH_MATCH',supports='本文内容のみ。配信時刻・市場データの証明ではない。'))
    dump(OUT/'source_checks.json',checks)
    prices=read(ROOT.parent/'주가.csv'); indices=read(ROOT.parent/'코스피_코스닥_지수.csv')
    price={r['날짜'][:10]:r for r in prices}; index={r['날짜'][:10]:r for r in indices}; dates=sorted(price)
    dump(OUT/'market_input_provenance.json',{str(p):sha(p) for p in [ROOT.parent/'주가.csv',ROOT.parent/'코스피_코스닥_지수.csv']})
    observations=read(OLD/'market_observations.csv'); claims=[]
    specs=[('EV17','LG전자','2025-09-30',None),('EV17','LG전자','2025-10-01',None),('EV18','SK','2026-03-11',['359500','2.42','1.40','1.02']),('EV19','LG에너지솔루션','2024-02-05',['389000','.39','-.92','1.31']),('EV19','LG에너지솔루션','2024-02-06',['377000','-3.08','-.58','-2.50']),('EV19','LG에너지솔루션','2024-05-17',['376500','-1.31','-1.03','-.28']),('EV19','LG에너지솔루션','2024-05-20',['372000','-1.20','.64','-1.84'])]
    for eid,company,end,claim in specs:
        start=dates[dates.index(end)-1]; a=Decimal(price[start][company]); b=Decimal(price[end][company]); m0=Decimal(index[start]['코스피지수']);m1=Decimal(index[end]['코스피지수'])
        sr=(b/a-1)*100; mr=(m1/m0-1)*100; ex=sr-mr
        values=[str(b),rounded(sr),rounded(mr),rounded(ex)]
        match=claim is None or all(abs(Decimal(x)-Decimal(y))<=Decimal('.01') for x,y in zip(values,claim))
        if claim: claims.append(dict(event_id=eid,date=end,user_values=claim,local_values=values,match_within_001=match))
        observations.append(dict(event_id=eid,review_id=eid+'-MR-20261112',observation_id=eid+'-MR-20261112-D'+end.replace('-',''),company=company,observation_type='DAILY_CLOSE_TO_CLOSE',window='PREVIOUS_TRADING_CLOSE_TO_CLOSE',start_date=start,end_date=end,stock_return=rounded(sr),market_return=rounded(mr),market_adjusted_return=rounded(ex),return_unit='PERCENT',market_adjusted_return_unit='PERCENTAGE_POINT',method='SIMPLE_ENDPOINT_RETURN_MINUS_SAME_WINDOW_KOSPI_RETURN',benchmark='KOSPI',local_start_close_krw=str(a),local_end_close_krw=str(b),local_index_start=str(m0),local_index_end=str(m1),local_stock_return_percent=str(sr),local_market_return_percent=str(mr),local_market_adjusted_return_pp=str(ex),local_price_path='../주가.csv',local_market_path='../코스피_코스닥_지수.csv',user_end_close_krw=claim[0] if claim else '',user_stock_return=claim[1] if claim else '',user_market_return=claim[2] if claim else '',user_market_adjusted_return=claim[3] if claim else '',verification_status='LOCAL_CSV_ONLY_NOT_OFFICIAL_PRICE_REVERIFIED' if match else 'USER_LOCAL_CONFLICT_UNRESOLVED',price_basis_status='LOCAL_SERIES_ADJUSTMENT_BASIS_UNCONFIRMED',volume_verification_status='UNAVAILABLE_NOT_INFERRED',car_status='NOT_CALCULATED',causal_attribution='NOT_ESTABLISHED',reaction_phase='EARLY_REPORT' if end.startswith('2024-02') else 'CONFIRMED_DISCLOSURE'))
    observations.append(dict(event_id='EV17',review_id='EV17-MR-20261112',observation_id='EV17-MR-20261112-INTRADAY',company='LG전자',observation_type='INTRADAY_SNAPSHOT',observed_datetime='2025-09-30T10:37:00+09:00',intraday_price_krw='75500',intraday_return_percent='-1.56',stock_return='',market_return='',market_adjusted_return='',verification_status='USER_REPORTED_SOURCE_UNAVAILABLE',volume_verification_status='UNAVAILABLE_NOT_INFERRED',car_status='NOT_CALCULATED',causal_attribution='NOT_ESTABLISHED'))
    dump(OUT/'market_claim_comparison.json',claims)
    timeline=read(OLD/'publication_timeline.csv')
    stages={
      'EV17':[('2024-05-28','','IPO_CONSIDERATION_REPORT','IPO 검토 보도, 최종 결정 아님','EV17-I01',''),('2025-09-30','09:50','DISPOSAL_DECISION','15%, 101,815,859주 처분 결정; 당시 금액·처분일 미확정','EV17-I04',golden['fact-008']['evidence'][0]['url']),('2025-10-01','','PRICE_RANGE_CORRECTION','약 1조 7,384억~1조 8,350억원 범위; 단일 확정 매각대금 아님','',checks[0]['url']),('2025-10-14','','LISTING_COMPLETED','상장 완료: 기존 기록·사용자 진술, 당시 공식 문서 미확보','EV17-I05','https://www.lg.com/in/investorrelations/offer-documents/')],
      'EV18':[('2026-03-10','16:56','EXISTING_TREASURY_RETIREMENT','기취득 자기주식 14,694,388주 소각; 약20.1%; 약4.83조원은 신규 지출 아님','EV18-I01',checks[1]['url'])],
      'EV19':[('2024-02-05','','EARLY_REPORT_CLAIM','공급 추진 약1.4조원·예상4GWh; 원본 이력 EV19-I02는 02-04로 기록되어 날짜 미해결','EV19-I02',''),('2024-02-05','15:50','UNCONFIRMED_RESPONSE','미확정 답변','EV19-I03',''),('2024-03-04','','UNCONFIRMED_RESPONSE','미확정 유지','EV19-I04',''),('2024-05-17','09:28:55','CONFIRMED_CONTRACT','Hanwha Q CELLS USA Corp. 4.8GWh, 계약금액 비공개','EV19-I05',checks[2]['url']),('2026-10-01','','POST_CONTRACT_AMOUNT_DISCLOSURE','1,281,310,030,251원: 인도기간 외화 매출 누계의 정정일 환율 환산. 2024 금액으로 소급 금지','EV19-I06',checks[3]['url'])]}
    for eid,rows in stages.items():
        for n,(date,clock,kind,content,legacy,url) in enumerate(rows,1):
            timeline.append(dict(stage_id=eid+'-MR-20261112-N'+str(n),review_id=eid+'-MR-20261112',event_id=eid,stage_type=kind,occurrence_date=date,publication_date=date,publication_datetime=date+'T'+clock+(':00' if len(clock)==5 else '')+'+09:00' if clock else '',datetime_precision='SECOND' if len(clock)==8 else 'MINUTE' if clock else 'DATE',content=content,source_status='SAVED_OFFICIAL_BODY_RECHECKED' if url in [c['url'] for c in checks] else 'PRIOR_RECORD_OR_USER_CLAIM_PENDING_SOURCE',legacy_information_id=legacy,evidence_url=url,publication_datetime_verification_status='USER_TIME_NOT_VERIFIED' if clock else 'DATE_ONLY',notes='시각은 본문 내용 검증과 별도. EV19 02-04/02-05 보도일 충돌 미해결' if eid=='EV19' else ''))
    events=read(OLD/'event_market_review.csv')
    details=[('EV17','LG전자','066570','fact-008','인도법인 IPO·15% 구주 처분','상장 자회사 지분 매각과 자금 회수의 중요성; 사용자 승인','2025-09-30','IPO 검토와 처분결정 분리; 장중 관측 출처 미확보; 09-30 최초 본문은 기존 검증 기록만 확인; 상장 완료 공식 문서 미확보; 가격범위 환산·시각 추가 확인'),('EV18','SK','034730','fact-009','기존 보유 자기주식 소각','발행주식 약20.1%의 기존 자사주 소각; 신규 현금 매입과 구분','2026-03-10','16:56 공식 시각 미검증; 약20.1% 분모와 4.83조 평가기준 재확인; 주가 원천 조정기준 확인; 상법 개정·타사 소각 동시 영향'),('EV19','LG에너지솔루션','373220','fact-010','한화큐셀 ESS 공급계약','대형 ESS 공급계약의 수주·매출 영향; 주가 방향과 별개 사용자 승인','2024-05-17','보도일 원본02-04/사용자02-05 충돌; 미확정 답변 원문·시각 미확보; 거래량 미검증; 시장 값의 공식 원천 재확인; 사후금액 과거 소급 금지')]
    for eid,company,stock,fact,description,reason,date,issues in details:
        src=[c for c in checks if c['event_id']==eid]
        events.append(dict(review_id=eid+'-MR-20261112',review_date='2026-11-12',event_id=eid,company=company,stock_code=stock,event_description=description,materiality_label='YES',materiality_reason=reason,materiality_basis='USER_REVIEW_JUDGMENT_NOT_PRICE_DIRECTION',human_materiality_approved='YES',human_approval_scope='MATERIALITY_ONLY',human_final_answer_review_status='PENDING',formal_disclosure_date=date,formal_disclosure_time_verification='USER_RECORDED_NOT_VERIFIED',fact_id=fact,fact_verification_status='SAVED_OFFICIAL_BODY_PARTIALLY_RECHECKED',market_verification_status='LOCAL_CSV_COMPARISON_ONLY_SEE_OBSERVATIONS',review_status='USER_APPROVED_MATERIALITY_PARTIAL_SOURCE_VERIFICATION',unresolved_issues=issues,attribution_status='OBSERVED_ASSOCIATION_CAUSALITY_NOT_ESTABLISHED',simultaneous_events='상법 개정·타사 소각 발표' if eid=='EV18' else '다른 기업·시장 뉴스 및 동시 사건 영향 미분리',car_status='NOT_CALCULATED',dart_kind_mapping_status='NOT_ASSERTED',dart_rcept_no='20260310801475' if eid=='EV18' else '',kind_document_id='20250915000653' if eid=='EV17' else '20240514000918' if eid=='EV19' else '',evidence_urls=json.dumps([s['url'] for s in src],ensure_ascii=False),evidence_ids=json.dumps([eid+'-SOURCE-'+Path(s['local_path']).stem for s in src])))
    for name,rows in [('event_market_review.csv',events),('publication_timeline.csv',timeline),('market_observations.csv',observations),('evidence_registry.csv',evidence)]: table(name,rows)
    for name in ['active_event_mapping.csv','active_events.csv']:
        rows=read(OLD/name)
        for row in rows:
            if row.get('event_id') in ['EV17','EV18','EV19']:
                row['human_materiality_approved']='YES'
        table(name,rows)
    dump(BASE/'current_review.json',dict(version='20261112_fact008_010',directory=OUT.name,event_count=10,active_event_count=20,previous_version='updates_20261112',human_approval_scope='MATERIALITY_ONLY'))

if __name__=='__main__': main()
