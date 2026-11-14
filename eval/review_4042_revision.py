"""Current authorized boundary for positions 40 and 42; original hashes kept."""
import hashlib
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
REV=ROOT/'eval/revisions/20261113_review_4042'


def replacements():
    return json.loads((REV/'replacements.json').read_text(encoding='utf-8'))


def before(path):
    from close_three_revision import before as closure_before
    path=Path(path).resolve();key=path.relative_to(ROOT).as_posix();raw=closure_before(path)
    if (REV/'authorized_changes.json').exists():
        item=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8')).get(key)
        if item:
            assert hashlib.sha256(raw).hexdigest()==item['after_sha256'],('unreviewed 4042 drift',key)
            raw=(REV/'before'/key).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==item['before_sha256']
    return raw
