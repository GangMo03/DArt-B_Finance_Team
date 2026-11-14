"""Explicit fact-007 migration and historical-preservation boundaries.

Historical hashes remain unchanged. Only entries in the reviewed migration
ledger may use their actual before-bytes when replaying historical assertions.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
REV=ROOT/'eval/revisions/20261112_review_update'
LATEST=ROOT/'eval/revisions/20261112_review_1117'
CURRENT=ROOT/'eval/revisions/20261113_review_1823'
TOP=ROOT/'eval/revisions/20261113_review_2432'
RESPONSE=ROOT/'eval/revisions/20261113_review_3439'


def response_replacements():
    result=json.loads((RESPONSE/'replacements.json').read_text(encoding='utf-8'))
    from ev39_revision import REV as EV39_REV,response_patch
    if (EV39_REV/'replacement.json').exists():result['resp-006']=response_patch()
    return result


def response_before(path):
    path=Path(path).resolve();key=path.relative_to(ROOT).as_posix()
    from ev39_revision import before as ev39_before
    current=ev39_before(path)
    ledger=json.loads((RESPONSE/'authorized_changes.json').read_text(encoding='utf-8'))
    if key in ledger:
        item=ledger[key]
        assert hashlib.sha256(current).hexdigest()==item['after_sha256'],('unreviewed 3439 drift',key)
        data=(RESPONSE/'before'/key).read_bytes()
        assert hashlib.sha256(data).hexdigest()==item['before_sha256']
        return data
    return current


def top_replacements():
    from review_41_revision import replacement as position41_patch
    from review_4345_revision import replacements as position4345_patches
    from review_4648_revision import replacements as position4648_patches
    from review_4950_revision import replacements as position4950_patches
    from review_4042_revision import replacements as position4042_patches
    from close_three_revision import replacements as closure_patches
    from close_four_revision import replacements as four_patches
    from hmm_final_revision import replacements as hmm_patches
    return {**json.loads((TOP/'replacements.json').read_text(encoding='utf-8')),**response_replacements(),'rej-001':position41_patch(),**position4345_patches(),**position4648_patches(),**position4950_patches(),**position4042_patches(),**closure_patches(),**four_patches(),**hmm_patches()}


def top_before(path):
    """Actual pre-24–32 bytes; never substitutes an invented expected hash."""
    path=Path(path).resolve(); key=path.relative_to(ROOT).as_posix()
    ledger=json.loads((TOP/'authorized_changes.json').read_text(encoding='utf-8'))
    if key in ledger:
        item=ledger[key]
        assert hashlib.sha256(response_before(path)).hexdigest()==item['after_sha256'],('unreviewed 2432 drift',key)
        raw=(TOP/'before'/key).read_bytes()
        assert hashlib.sha256(raw).hexdigest()==item['before_sha256']
        return raw
    return response_before(path)


def top_archived_item(ident):
    return next(g for g in map(json.loads,(TOP/'before/eval/golden_set.jsonl').read_text(encoding='utf-8').splitlines()) if g['id']==ident)


def top_archived_prediction(ident):
    g=top_archived_item(ident)
    return dict(id=ident,answer=g['answer'],citations=g['must_cite'].copy(),numbers={f"{n['metric']}|{n.get('stock_code') or n.get('corp_code')}|{n['period']}":n['value'] for n in g.get('numbers',[])},refused=g['type']=='거절')


def top_archived_scorer():
    import importlib.util
    spec=importlib.util.spec_from_file_location('archived_2432_scorer',ROOT/'eval/score.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.RULE_PATH=TOP/'before/eval/scoring_rules.json'
    return module


def current_replacements():
    return json.loads((CURRENT/'replacements.json').read_text(encoding='utf-8'))


def current_before(path):
    """One authorized revision back, with both actual hashes checked."""
    path=Path(path).resolve();key=path.relative_to(ROOT).as_posix()
    ledger=CURRENT/'authorized_changes.json'
    if ledger.exists():
        item=json.loads(ledger.read_text(encoding='utf-8')).get(key)
        if item:
            assert hashlib.sha256(top_before(path)).hexdigest()==item['after_sha256'],('unreviewed 1823 drift',key)
            data=(CURRENT/'before'/key).read_bytes()
            assert hashlib.sha256(data).hexdigest()==item['before_sha256']
            return data
    return top_before(path)


def archived_item(ident):
    return next(g for g in map(json.loads,(CURRENT/'before/eval/golden_set.jsonl').read_text(encoding='utf-8').splitlines()) if g['id']==ident)


def archived_prediction(ident):
    g=archived_item(ident)
    return dict(id=ident,answer=g['answer'],citations=g['must_cite'].copy(),numbers={f"{n['metric']}|{n.get('stock_code') or n.get('corp_code')}|{n['period']}":n['value'] for n in g.get('numbers',[])},refused=False)


def archived_scorer():
    import importlib.util
    spec=importlib.util.spec_from_file_location('archived_1823_scorer',ROOT/'eval/score.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.RULE_PATH=CURRENT/'before/eval/scoring_rules.json'
    return module


def current_verified_count():
    # A later revision may replace the SAME item again. Summing deltas after
    # dict overrides loses the first revision's prior state and double counts.
    # Replay reviewed replacements onto the actual saved baseline instead.
    rows={g['id']:g for g in map(json.loads,(CURRENT/'before/eval/golden_set.jsonl').read_text(encoding='utf-8').splitlines())}
    for ident,p in {**current_replacements(),**top_replacements()}.items():
        rows[ident]=p['golden']
    return sum(int(g['verified']) for g in rows.values())


def numeric_replacement():
    return json.loads((LATEST/'replacement.json').read_text(encoding='utf-8'))


def historical_num007():
    """Previous zinc question, retained for historical regression only."""
    return numeric_replacement()['prior_golden']


def latest_before(path):
    path=Path(path).resolve(); key=path.relative_to(ROOT).as_posix()
    ledger=LATEST/'authorized_changes.json'
    if ledger.exists():
        changes=json.loads(ledger.read_text(encoding='utf-8'))
        if key in changes:
            item=changes[key]
            assert hashlib.sha256(current_before(path)).hexdigest()==item['after_sha256'],('unreviewed latest drift',key)
            raw=(LATEST/'before'/key).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==item['before_sha256']
            return raw
    return current_before(path)

def replacement():
    return json.loads((REV/'fact007_replacement.json').read_text(encoding='utf-8'))

def approved_rules(data):
    result=deepcopy(data)
    items=result['items'] if 'items' in result else result
    items['fact-007']=replacement()['rule']
    items['num-007']=numeric_replacement()['rule']
    for ident, patch in current_replacements().items():items[ident]=patch['rule']
    for ident, patch in top_replacements().items():items[ident]=patch['rule']
    return result

def historical_bytes(path):
    path=Path(path).resolve()
    key=path.relative_to(ROOT).as_posix()
    current=latest_before(path)
    ledger_path=REV/'authorized_changes.json'
    if ledger_path.exists():
        changes=json.loads(ledger_path.read_text(encoding='utf-8'))
        if key in changes:
            record=changes[key]
            assert hashlib.sha256(current).hexdigest()==record['after_sha256'],('unreviewed drift',key)
            before=(REV/'before'/key).read_bytes()
            assert hashlib.sha256(before).hexdigest()==record['before_sha256']
            return before
    return current

def assert_historical_hash(path,expected):
    current=Path(path).read_bytes()
    if hashlib.sha256(current).hexdigest()==expected:return
    if hashlib.sha256(response_before(path)).hexdigest()==expected:return
    if hashlib.sha256(top_before(path)).hexdigest()==expected:return
    if hashlib.sha256(current_before(path)).hexdigest()==expected:return
    if hashlib.sha256(latest_before(path)).hexdigest()==expected:return
    assert hashlib.sha256(historical_bytes(path)).hexdigest()==expected,('historical hash mismatch',str(path))

def validate_current_replacement():
    import score
    rows=score.read_jsonl(ROOT/'eval/golden_set.jsonl')
    current={r['id']:r for r in rows}
    before={r['id']:r for r in score.read_jsonl(REV/'before/eval/golden_set.jsonl')}
    assert len(current)==50 and set(current)==set(before)
    patch=replacement()
    updates={**current_replacements(),**top_replacements()}
    for key,g in current.items():assert g==(updates[key]['golden'] if key in updates else numeric_replacement()['golden'] if key=='num-007' else patch['golden'] if key=='fact-007' else before[key]),key
    old_rules=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))
    now=json.loads((ROOT/'eval/scoring_rules.json').read_text(encoding='utf-8'))
    assert now==approved_rules(old_rules)
    assert patch['rule']['fingerprint']==score.rubric_fingerprint(current['fact-007'])
    assert numeric_replacement()['rule']['fingerprint']==score.rubric_fingerprint(current['num-007'])
    return current
