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
            assert hashlib.sha256(path.read_bytes()).hexdigest()==item['after_sha256'],('unreviewed latest drift',key)
            raw=(LATEST/'before'/key).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==item['before_sha256']
            return raw
    return path.read_bytes()

def replacement():
    return json.loads((REV/'fact007_replacement.json').read_text(encoding='utf-8'))

def approved_rules(data):
    result=deepcopy(data)
    items=result['items'] if 'items' in result else result
    items['fact-007']=replacement()['rule']
    items['num-007']=numeric_replacement()['rule']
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
    if hashlib.sha256(latest_before(path)).hexdigest()==expected:return
    assert hashlib.sha256(historical_bytes(path)).hexdigest()==expected,('historical hash mismatch',str(path))

def validate_current_replacement():
    import score
    rows=score.read_jsonl(ROOT/'eval/golden_set.jsonl')
    current={r['id']:r for r in rows}
    before={r['id']:r for r in score.read_jsonl(REV/'before/eval/golden_set.jsonl')}
    assert len(current)==50 and set(current)==set(before)
    patch=replacement()
    for key,g in current.items():assert g==(numeric_replacement()['golden'] if key=='num-007' else patch['golden'] if key=='fact-007' else before[key]),key
    old_rules=json.loads((REV/'before/eval/scoring_rules.json').read_text(encoding='utf-8'))
    now=json.loads((ROOT/'eval/scoring_rules.json').read_text(encoding='utf-8'))
    assert now==approved_rules(old_rules)
    assert patch['rule']['fingerprint']==score.rubric_fingerprint(current['fact-007'])
    assert numeric_replacement()['rule']['fingerprint']==score.rubric_fingerprint(current['num-007'])
    return current
