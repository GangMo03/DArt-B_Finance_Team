"""Read-only validation of the additive ten-event snapshot."""
import csv, hashlib, json
from review_revision import assert_historical_hash
from review_revision import current_before
from decimal import Decimal
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'research/disclosure_features/event_market_review'
OUT=BASE/'updates_20261112_fact008_010'
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def check():
    for name,expected in json.loads((OUT/'protected_before_sha256.json').read_text(encoding='utf-8')).items():
        assert_historical_hash(ROOT/name,expected)
    groups={n:read(OUT/(n+'.csv')) for n in ['event_market_review','publication_timeline','market_observations','evidence_registry']}
    for name,key in [('event_market_review','review_id'),('publication_timeline','stage_id'),('market_observations','observation_id'),('evidence_registry','evidence_id')]:
        rows=groups[name]; assert len({r[key] for r in rows})==len(rows),(name,'duplicate')
        now={r[key]:r for r in rows}
        for old in read(BASE/'updates_20261112'/(name+'.csv')):
            assert all(now[old[key]][k]==v for k,v in old.items()),old[key]
    ev={r['event_id']:r for r in groups['event_market_review']}
    assert len(ev)==10
    for eid,code in [('EV17','066570'),('EV18','034730'),('EV19','373220')]:
        assert ev[eid]['stock_code']==code
        assert ev[eid]['human_materiality_approved']=='YES'
        assert ev[eid]['human_final_answer_review_status']=='PENDING'
    for r in groups['market_observations']:
        assert r['car_status']=='NOT_CALCULATED'
        if r['event_id'] not in ['EV17','EV18','EV19']:continue
        assert r['volume_verification_status']=='UNAVAILABLE_NOT_INFERRED'
        if r['observation_type']=='INTRADAY_SNAPSHOT':
            assert not any(r[k] for k in ['stock_return','market_return','market_adjusted_return'])
            assert r['verification_status']=='USER_REPORTED_SOURCE_UNAVAILABLE'
        else:
            s=Decimal(r['local_stock_return_percent']);m=Decimal(r['local_market_return_percent'])
            assert abs(s-m-Decimal(r['local_market_adjusted_return_pp']))<Decimal('1e-20')
    stages=groups['publication_timeline']
    assert all(r['event_id'] in ev for r in stages)
    assert len([r for r in stages if r['event_id']=='EV19' and r['stage_type']=='POST_CONTRACT_AMOUNT_DISCLOSURE'])==1
    active=read(OUT/'active_events.csv');mapping=read(OUT/'active_event_mapping.csv')
    assert len(active)==20 and 'EV14' not in {r['event_id'] for r in active} and 'EV21' in {r['event_id'] for r in active}
    assert all(next(r for r in mapping if r['event_id']==eid)['human_materiality_approved']=='YES' for eid in ['EV17','EV18','EV19'])
    golden=list(map(json.loads,current_before(ROOT/'eval/golden_set.jsonl').decode('utf-8').splitlines()))
    assert len(golden)==50 and sum(r['verified'] for r in golden)==33
    return dict(status='PASS',events=10,new_events=3,stages=len(stages),observations=len(groups['market_observations']),prior_7_preserved=True,golden_50_verified_33_preserved=True,official_price_reverification=False,car_calculated=False)
if __name__=='__main__':print(json.dumps(check(),ensure_ascii=False,indent=2))
