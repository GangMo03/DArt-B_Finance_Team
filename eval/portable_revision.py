"""Replay only the actual authorized portability delta for older byte audits."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
REV=ROOT/'eval/revisions/20261114_portable_inputs'
def before(path):
    path=Path(path).resolve();key=path.relative_to(ROOT).as_posix();raw=path.read_bytes()
    ledger=REV/'authorized_changes.json'
    changes=json.loads(ledger.read_text(encoding='utf-8')) if ledger.exists() else {}
    if key in changes:
        item=changes[key]
        assert hashlib.sha256(raw).hexdigest()==item['after_sha256'],('unauthorized portable delta',key)
        raw=(REV/'before'/key).read_bytes()
        assert hashlib.sha256(raw).hexdigest()==item['before_sha256'],key
    return raw
