"""Current seventeen-event view and explicitly authorized num007 replacement."""
import csv,hashlib,json
from pathlib import Path
import score
from review_revision import assert_historical_hash,current_before
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'research/disclosure_features/event_market_review'
OUT=BASE/'updates_20261112_num001_007'
REV=ROOT/'eval/revisions/20261112_review_1117'
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check():
    before=json.loads((REV/'before_hashes.json').read_text(encoding='utf-8'))
    ledger=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
    for name,digest in before.items():
        assert_historical_hash(ROOT/name,ledger[name]['after_sha256'] if name in ledger else digest)
        if name in ledger:assert sha(REV/'before'/name)==digest
    oldlines={json.loads(x)['id']:x for x in (REV/'before/eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)}
    lines=current_before(ROOT/'eval/golden_set.jsonl').splitlines(keepends=True)
    assert len(lines)==50
    for line in lines:
        ident=json.loads(line)['id']
        if ident!='num-007':assert line==oldlines[ident],ident
    golden={g['id']:g for g in map(json.loads,lines)}
    oldrules=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))
    now=json.loads(current_before(ROOT/'eval/scoring_rules.json'))
    for ident,rule in oldrules['items'].items():
        if ident!='num-007':assert now['items'][ident]==rule,ident
    patch=json.loads((REV/'replacement.json').read_text(encoding='utf-8'))
    assert golden['num-007']==patch['golden'] and now['items']['num-007']==patch['rule']
    assert patch['rule']['fingerprint']==score.rubric_fingerprint(golden['num-007'])
    assert golden['num-007']['verified_date']=='2026-11-12' and golden['num-007']['human_final_answer_review_status']=='PENDING'
    assert golden['num-006']==json.loads(oldlines['num-006'])
    reviews=read(OUT/'event_market_review.csv'); stages=read(OUT/'publication_timeline.csv');obs=read(OUT/'market_observations.csv');evidence=read(OUT/'evidence_registry.csv')
    for rows,key in [(reviews,'event_id'),(stages,'stage_id'),(obs,'observation_id'),(evidence,'evidence_id')]:assert len({r[key] for r in rows})==len(rows),key
    assert len(reviews)==17 and sum(r['event_id']=='EV12' for r in reviews)==1
    for name,key in [('event_market_review','event_id'),('publication_timeline','stage_id'),('market_observations','observation_id'),('evidence_registry','evidence_id')]:
        old=read(BASE/'updates_20261112_fact008_010'/(name+'.csv'));current={r[key]:r for r in read(OUT/(name+'.csv'))}
        for r in old:assert all(current[r[key]][k]==v for k,v in r.items()),r[key]
    for r in reviews:
        assert r['human_materiality_approved']=='YES' and r['car_status']=='NOT_CALCULATED'
    for r in obs:
        if r['event_id'] in {'EV03','EV04','EV06','EV07','EV08','EV12','EV22'}:
            assert r['volume_verification_status']=='UNAVAILABLE_NOT_INFERRED' and r['causal_attribution']=='NOT_ESTABLISHED'
            assert r['car_status']=='NOT_CALCULATED'
            if r['event_id']=='EV03':assert r['end_date']=='2024-11-18'
    active=read(OUT/'active_events.csv');mapping=read(OUT/'active_event_mapping.csv')
    assert len(active)==21 and len({r['event_id'] for r in active})==21
    assert {'EV12','EV21','EV22'}<={r['event_id'] for r in active}
    assert 'EV14' not in {r['event_id'] for r in active}
    assert next(r for r in mapping if r['event_id']=='EV14')['active']=='NO'
    ids={r['information_id'] for r in read(OUT/'information_registry_additions.csv')}
    assert set(golden['num-007']['information_ids'])<=ids
    assert golden['num-007']['event_ids']==golden['num-007']['group_ids']==['EV22']
    for e in golden['num-007']['evidence']:assert sha(ROOT/'eval'/e['source_snapshot'])==e['source_sha256']
    assert golden['num-007']['sample_ids']==[]
    assert sha(ROOT/'eval/score.py')==before['eval/score.py']
    return dict(status='PASS',golden_count=50,verified_count=sum(g['verified'] for g in golden.values()),reviewed_events=17,active_events=21,prior_10_preserved=True,zinc_independent_events=1,new_event='EV22',scorer_and_original_csvs_preserved=True,stages=len(stages),observations=len(obs),official_market_reverification=False)
if __name__=='__main__':print(json.dumps(check(),ensure_ascii=False,indent=2))
