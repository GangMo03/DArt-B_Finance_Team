"""Verified HMM closure boundary, replaying actual archived bytes."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REV = ROOT / 'eval/revisions/20261114_hmm_final'
OUT = ROOT / 'research/disclosure_features/event_market_review/closing_20261114_hmm'


def replacements():
    return json.loads((REV / 'replacements.json').read_text(encoding='utf-8'))


def before(path):
    path = Path(path).resolve()
    key = path.relative_to(ROOT).as_posix()
    from v1_revision import before as v1_before
    raw = v1_before(path)
    ledger = REV / 'authorized_changes.json'
    if ledger.exists():
        entry = json.loads(ledger.read_text(encoding='utf-8')).get(key)
        if entry:
            assert hashlib.sha256(raw).hexdigest() == entry['after_sha256'], ('unreviewed HMM drift', key)
            raw = (REV / 'before' / key).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == entry['before_sha256']
    return raw
