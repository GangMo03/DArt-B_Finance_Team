"""Exact pre-review bytes for authorized position 49-50 changes."""
import hashlib
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
REV=ROOT/'eval/revisions/20261113_review_4950'


def replacements():
    return json.loads((REV/'replacements.json').read_text(encoding='utf-8'))


def before(path):
    from review_4042_revision import before as before4042
    path=Path(path).resolve();key=path.relative_to(ROOT).as_posix();raw=before4042(path)
    ledger_path=REV/'authorized_changes.json'
    if ledger_path.exists():
        item=json.loads(ledger_path.read_text(encoding='utf-8')).get(key)
        if item:
            assert hashlib.sha256(raw).hexdigest()==item['after_sha256'],('unreviewed 4950 drift',key)
            raw=(REV/'before'/key).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==item['before_sha256']
    return raw
