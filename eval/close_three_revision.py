"""Authorized three-item source closure; historical expectations are not rewritten."""
import hashlib
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
REV = ROOT / 'eval/revisions/20261113_close_num013_list001_002'


def replacements():
    return json.loads((REV / 'replacements.json').read_text(encoding='utf-8'))


def before(path):
    path = Path(path).resolve()
    key = path.relative_to(ROOT).as_posix()
    from close_four_revision import before as four_before
    raw = four_before(path)
    ledger = REV / 'authorized_changes.json'
    if ledger.exists():
        item = json.loads(ledger.read_text(encoding='utf-8')).get(key)
        if item:
            assert hashlib.sha256(raw).hexdigest() == item['after_sha256'], ('unreviewed closure drift', key)
            raw = (REV / 'before' / key).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == item['before_sha256']
    return raw
