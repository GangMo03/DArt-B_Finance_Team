"""Exact before-byte boundary for the user-authorized 43–45 migration."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
REV=ROOT/'eval/revisions/20261113_review_4345'
def replacements():return json.loads((REV/'replacements.json').read_text(encoding='utf-8'))
def before(path):
    path=Path(path).resolve();key=path.relative_to(ROOT).as_posix()
    ledger=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
    if key not in ledger:return path.read_bytes()
    item=ledger[key]
    assert hashlib.sha256(path.read_bytes()).hexdigest()==item['after_sha256'],('unreviewed 4345 drift',key)
    raw=(REV/'before'/key).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==item['before_sha256']
    return raw
