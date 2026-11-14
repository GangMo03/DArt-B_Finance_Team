"""Current review and fact007 migration checks. Never edits original data."""
import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path

import score
from portable_review_inputs import workspace_rows
from review_revision import ROOT,REV,replacement,validate_current_replacement,assert_historical_hash
from review_revision import current_before,current_verified_count

BASE=ROOT/'research/disclosure_features/event_market_review'
OUT=BASE/'updates_20261112'

def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

def check():
    golden=validate_current_replacement()
    before_lines=(REV/'before/eval/golden_set.jsonl').read_bytes().splitlines(keepends=True)
    now_lines=current_before(ROOT/'eval/golden_set.jsonl').splitlines(keepends=True)
    for old,new in zip(before_lines,now_lines):
        if json.loads(old)['id'] not in {'fact-007','num-007'}:assert old==new,'unchanged golden row bytes differ'
    assert len(golden)==50 and sum(g['verified'] for g in golden.values())==current_verified_count()
    new=golden['fact-007'];assert new['event_ids']==['EV21'] and new['information_ids']==['EV21-I01'] and not new['sample_ids']
    assert new['source_verified'] and new['verified_date']=='2026-11-12'
    assert new['human_final_answer_review_status']=='PENDING' and new['human_materiality_approved']=='YES'
    assert not new['must_cite'] and new['evidence'][0]['dart_rcept_no'] is None and new['evidence'][0]['kind_document_id'] is None
    p=ROOT/'eval'/new['evidence'][0]['source_snapshot'];assert hashlib.sha256(p.read_bytes()).hexdigest()==new['evidence'][0]['source_sha256']
    groups={name:read(OUT/(name+'.csv')) for name in ['event_market_review','publication_timeline','market_observations','evidence_registry']}
    for name,key in [('event_market_review','review_id'),('publication_timeline','stage_id'),('market_observations','observation_id'),('evidence_registry','evidence_id')]:
        values=[r[key] for r in groups[name]];assert all(values) and len(values)==len(set(values))
        old={r[key]:r for r in read(BASE/(name+'.csv'))};current={r[key]:r for r in groups[name]}
        for ident,row in old.items():
            assert ident in current
            for field,value in row.items():assert current[ident][field]==value,(name,ident,field,'original three-event value overwritten')
    reviews={r['event_id']:r for r in groups['event_market_review']}
    assert set(reviews)=={'EV01','EV02','EV05','EV09','EV10','EV11','EV21'}
    assert len({r['fact_id'] for r in reviews.values()})==7
    obs={r['observation_id']:r for r in groups['market_observations']}
    for r in reviews.values():
        assert r['human_materiality_approved']=='YES' and r['human_final_answer_review_status']=='PENDING'
        assert r['materiality_label']=='YES' and r['materiality_basis']=='USER_REVIEW_JUDGMENT_NOT_PRICE_DIRECTION'
        o=obs[r['primary_observation_id']];assert r['event_id']==o['event_id']
        for field in ['stock_return','market_return','market_adjusted_return']:assert r[field]==o[field]
        assert r['car_status']=='NOT_CALCULATED' and r['unresolved_issues']
    p={r['날짜']:r for r in workspace_rows('주가.csv')};ix={r['날짜']:r for r in workspace_rows('코스피_코스닥_지수.csv')}
    for o in obs.values():
        a,b=o['start_date'],o['end_date'];assert a<b
        sr=(Decimal(p[b][o['company']])/Decimal(p[a][o['company']])-1)*100
        mr=(Decimal(ix[b]['코스피지수'])/Decimal(ix[a]['코스피지수'])-1)*100
        for field,value in [('stock_return',sr),('market_return',mr),('market_adjusted_return',sr-mr)]:assert abs(Decimal(o[field])-value)<Decimal('.0050000001')
        assert o['car_status']=='NOT_CALCULATED' and o['causal_attribution']=='NOT_ESTABLISHED'
    sk=reviews['EV11'];assert sk['formal_disclosure_session']=='AFTER_KRX_CLOSE_USER_REVIEW' and sk['formal_reaction_trading_date']=='2024-07-18'
    sk17=next(o for o in obs.values() if o['event_id']=='EV11' and o['end_date']=='2024-07-17')
    assert sk17['reaction_phase']=='BEFORE_AFTER_HOURS_FORMAL_ANNOUNCEMENT'
    assert reviews['EV10']['contract_start_date']=='2026-03-10' and reviews['EV10']['contract_end_date']=='2026-09-09'
    assert reviews['EV10']['policy_role']=='EXECUTION_OF_EXISTING_PLAN'
    assert reviews['EV21']['revenue_estimate_status']=='USER_REPORTED_FORECAST_NOT_REALIZED'
    mapping=read(OUT/'active_event_mapping.csv');active=read(OUT/'active_events.csv')
    assert len(mapping)==21 and len(active)==20 and len({r['event_id'] for r in mapping})==21
    assert len({r['company'] for r in active})==20
    original=read(BASE.parent/'event_master.csv')
    assert {r['기업'] for r in original}=={r['company'] for r in active}
    assert next(r for r in mapping if r['event_id']=='EV14')['active']=='NO'
    assert next(r for r in mapping if r['event_id']=='EV21')['active']=='YES'
    for eid in ['EV17','EV18','EV19']:assert next(r for r in mapping if r['event_id']==eid)['human_materiality_approved']=='PENDING'
    assert 'EV14' not in {r['event_id'] for r in active}
    for row in active:
        if row['event_id'] in reviews:assert row['event_description']==reviews[row['event_id']]['event_description']
    for row in groups['publication_timeline']:
        if '-U' in row['stage_id'] and row['publication_datetime']:
            assert row['publication_datetime_verification_status']=='USER_REVIEW_PENDING_SOURCE_TIME'
    history={r['information_id']:r for r in read(BASE.parent/'information_history.csv')}
    assert any(r['사건 ID']=='EV14' for r in history.values())
    all_events={r['사건 ID'] for r in original}|{'EV21'}
    # Historical seven-event view stays fixed; current questions may reference
    # later explicitly registered events. Validate their registry, not old counts.
    current_directory=json.loads((BASE/'current_review.json').read_text(encoding='utf-8'))['directory']
    # Incremental reviews explicitly inherit their parent's registry tables.
    directories=[];cursor=current_directory
    while cursor:
        assert cursor not in directories, 'review inheritance cycle'
        directories.append(cursor)
        extension=BASE/cursor/'event_registry_additions.csv'
        if extension.exists():all_events|={r['event_id'] for r in read(extension)}
        manifest=BASE/cursor/'review_manifest.json'
        cursor=json.loads(manifest.read_text(encoding='utf-8')).get('parent_directory') if manifest.exists() else None
    new_infos=read(OUT/'information_registry_additions.csv');assert len(new_infos)==2
    assert {r['information_id'] for r in new_infos}=={'EV21-I01','EV21-I02'}
    assert not ({r['information_id'] for r in new_infos}&set(history))
    new_info_by_id={r['information_id']:r for r in new_infos}
    for directory in directories:
        current_infos=BASE/directory/'information_registry_additions.csv'
        if current_infos.exists():
            for r in read(current_infos):new_info_by_id.setdefault(r['information_id'],r)
    samples={r['sample_id']:r for r in read(BASE.parent/'golden_samples.csv')}
    # Research-derived and supplementary GS IDs stay separate; do not invent CSV rows.
    supplemental={e['information_id']:e for g in golden.values() for e in g.get('evidence',[]) if e.get('information_id')}
    for g in golden.values():
        assert set(g.get('event_ids',[]))<=all_events
        for ident in g.get('information_ids',[]):assert ident in history or ident in new_info_by_id or ident in supplemental
        for ident in g.get('sample_ids',[]):assert ident in samples
    changes=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
    for name,sha in json.loads((REV/'before_hashes.json').read_text(encoding='utf-8')).items():
        file=ROOT/name
        assert file.is_file(),name
        if name in changes:
            assert_historical_hash(file,changes[name]['after_sha256'])
            assert hashlib.sha256((REV/'before'/name).read_bytes()).hexdigest()==sha,name
        else:assert_historical_hash(file,sha)
    assert hashlib.sha256((ROOT/'eval/score.py').read_bytes()).hexdigest()==json.loads((REV/'before_hashes.json').read_text(encoding='utf-8'))['eval/score.py']
    return dict(status='PASS',golden_count=50,verified_count=current_verified_count(),reviewed_materiality_events=len(reviews),active_events=len(active),
                observations=len(obs),timeline_stages=len(groups['publication_timeline']),old_49_rows_preserved=True,old_42_rules_preserved=True,
                original_csvs_and_team_code_preserved=True,car_generated=False,policy_receipt_number_invented=False,
                unresolved=['NAVER article timestamp/volume','KT prior policy linkage and mixed announcements','SK after-hours exact timestamp and SKon attribution',
                            'KEPCO first-report 10:00 and revenue forecast assumptions','EV05 source price discrepancy',
                            'policy URL citations are unsupported/incorrect in the unchanged DART/KIND-only scorer; separate review needed'])

if __name__=='__main__':print(json.dumps(check(),ensure_ascii=False,indent=2))
