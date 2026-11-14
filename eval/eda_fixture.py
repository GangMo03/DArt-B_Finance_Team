"""Portable, fixed EDA selection. Does not read original HTML at runtime."""
import hashlib,json
from pathlib import Path
BASE=Path(__file__).with_name('fixtures')/'eda_v1'
def original_sha256():
    """Provenance hash checked at extraction, not a fresh check of an absent HTML."""
    return json.loads((BASE/'manifest.json').read_text(encoding='utf-8'))['original_html_sha256']
def load():
    raw=(BASE/'selection.json').read_bytes()
    m=json.loads((BASE/'manifest.json').read_text(encoding='utf-8'))
    assert hashlib.sha256(raw).hexdigest()==m['selection_sha256']
    return json.loads(raw)
def verify_reference(d):
    m=json.loads((BASE/'manifest.json').read_text(encoding='utf-8'));data=load()
    assert d['sha256']==m['original_html_sha256']
    by={r[0]:dict(zip(data['columns'],r)) for r in data['rows']}
    for row in d.get('rows',[]):assert by[row['rcept_no']]==row,row['rcept_no']
