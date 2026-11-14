"""Byte-verified EV39-only revision boundary; historical hashes unchanged."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
REV=ROOT/'eval/revisions/20261113_ev39_regular_session'

def before(path):
    path=Path(path).resolve();key=path.relative_to(ROOT).as_posix()
    from review_41_revision import before as position41_before
    current=position41_before(path)
    ledger=REV/'authorized_changes.json'
    if ledger.exists():
        data=json.loads(ledger.read_text(encoding='utf-8'))
        if key in data:
            item=data[key]
            assert hashlib.sha256(current).hexdigest()==item['after_sha256'],('unreviewed EV39 drift',key)
            raw=(REV/'before'/key).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==item['before_sha256']
            return raw
    return current

def response_patch():
    return json.loads((REV/'replacement.json').read_text(encoding='utf-8'))['response_patch']
