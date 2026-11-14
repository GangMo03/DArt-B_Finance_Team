"""Exact byte boundary for EV43's bounded official-evidence correction."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REV = ROOT / 'eval/revisions/20261113_ev43_official_completion'


def replacement():
    return json.loads((REV / 'replacement.json').read_text(encoding='utf-8'))


def before(path):
    path = Path(path).resolve()
    key = path.relative_to(ROOT).as_posix()
    ledger = json.loads((REV / 'authorized_changes.json').read_text(encoding='utf-8'))
    from review_4648_revision import before as before4648
    raw = before4648(path)
    if key not in ledger:
        return raw
    item = ledger[key]
    assert hashlib.sha256(raw).hexdigest() == item['after_sha256'], ('unreviewed EV43 drift', key)
    raw = (REV / 'before' / key).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == item['before_sha256']
    return raw
