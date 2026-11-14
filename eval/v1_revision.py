"""Actual pre-v1 bytes for archived review replays, never invented expected hashes."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
REV=ROOT/'eval/revisions/20261114_v1_prepare'
def before(path):
    from portable_revision import before as portability_before
    path=Path(path).resolve();raw=portability_before(path);key=path.relative_to(ROOT).as_posix()
    ledger=REV/'authorized_changes.json'
    if ledger.exists() and key in (d:=json.loads(ledger.read_text(encoding='utf-8'))):
        assert hashlib.sha256(raw).hexdigest()==d[key]['after_sha256'],key
        raw=(REV/'before'/key).read_bytes()
        assert hashlib.sha256(raw).hexdigest()==d[key]['before_sha256'],key
    return raw
