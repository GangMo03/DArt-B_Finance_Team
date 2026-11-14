"""Resolve stored evidence with authenticated v1 sidecar links, no network."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def resolve(g,e):
    if e.get('source_snapshot'):
        path=(ROOT/'eval'/e['source_snapshot']).resolve();expected=e.get('source_sha256')
    else:
        manifest=(ROOT/'eval'/g['evidence_manifest']).resolve();raw=manifest.read_bytes()
        assert hashlib.sha256(raw).hexdigest()==g['evidence_manifest_sha256']
        rows=[r for r in json.loads(raw) if r['id']==g['id'] and r['document_id']==e.get('document_id') and r['url']==e['url']]
        assert len(rows)==1
        path=(ROOT/rows[0]['source_snapshot']).resolve();expected=rows[0]['sha256']
    assert ROOT in path.parents and expected
    assert hashlib.sha256(path.read_bytes()).hexdigest()==expected
    return path
