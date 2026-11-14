"""Exact byte and item boundary for the authorized positions 46-48 review."""
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
REV=ROOT/'eval/revisions/20261113_review_4648'


def replacements():
    return json.loads((REV/'replacements.json').read_text(encoding='utf-8'))


def before(path):
    from review_4950_revision import before as before4950
    path=Path(path).resolve();key=path.relative_to(ROOT).as_posix();raw=before4950(path)
    ledger=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
    if key not in ledger:return raw
    item=ledger[key]
    assert hashlib.sha256(raw).hexdigest()==item['after_sha256'],('unreviewed 4648 drift',key)
    raw=(REV/'before'/key).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==item['before_sha256']
    return raw
