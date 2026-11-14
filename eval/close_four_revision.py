"""Four-item closure boundary; actual archived bytes, no expected hash rewrite."""
import hashlib
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
REV=ROOT/'eval/revisions/20261114_close_four'


def replacements():
    return json.loads((REV/'replacements.json').read_text(encoding='utf-8'))


def before(path):
    from hmm_final_revision import before as hmm_before
    path=Path(path).resolve(); key=path.relative_to(ROOT).as_posix(); raw=hmm_before(path)
    ledger=REV/'authorized_changes.json'
    if ledger.exists():
        item=json.loads(ledger.read_text(encoding='utf-8')).get(key)
        if item:
            assert hashlib.sha256(raw).hexdigest()==item['after_sha256'],('unreviewed four-item drift',key)
            raw=(REV/'before'/key).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==item['before_sha256']
    return raw
