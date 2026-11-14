"""Authorized position-41 boundary. Historical expected hashes are not rewritten."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
REV=ROOT/'eval/revisions/20261113_review_41'
def replacement():
    return json.loads((REV/'replacement.json').read_text(encoding='utf-8'))
def before(path):
    path=Path(path).resolve();key=path.relative_to(ROOT).as_posix()
    from review_4345_revision import before as position4345_before
    current=position4345_before(path)
    ledger=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
    if key not in ledger:return current
    item=ledger[key]
    assert hashlib.sha256(current).hexdigest()==item['after_sha256'],('unreviewed position41 drift',key)
    raw=(REV/'before'/key).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==item['before_sha256']
    return raw
