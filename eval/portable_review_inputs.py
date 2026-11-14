"""Authenticated local review inputs; never falls back to developer files."""
import copy,hashlib,json,os
from pathlib import Path,PurePosixPath
from portable_revision import before
ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'eval/fixtures/review_workspace_v1'
def digest(raw):return hashlib.sha256(raw).hexdigest()
def load():
    meta=json.loads((FIX/'manifest.json').read_text(encoding='utf-8'))
    raw=(FIX/'selection.json').read_bytes()
    assert digest(raw)==meta['selection_sha256'],'workspace fixture changed'
    data=json.loads(raw)
    assert [r['날짜'] for r in data['주가.csv']]==meta['original_price_calendar']
    assert len({r['날짜'] for r in data['주가.csv']})==len(data['주가.csv'])
    return data,meta
def workspace_rows(name):
    data,_=load()
    if name not in data:raise KeyError('No functional fixture for '+name)
    return copy.deepcopy(data[name])
def repository_path(entry):
    parts=PurePosixPath(entry['repository_path']).parts
    assert parts and '..' not in parts and not PurePosixPath(entry['repository_path']).is_absolute()
    path=(ROOT/Path(*parts)).resolve()
    assert ROOT in path.parents
    assert digest(before(path))==entry['current_pre_portable_sha256'],('binding identity mismatch',entry['original_key'])
    return path
def verify_manifest(manifest,assert_historical_hash):
    data,meta=load();raw=Path(manifest).read_bytes()
    assert digest(raw)==meta['original_manifest_sha256'],'original historical manifest changed'
    original=json.loads(raw)
    binding=json.loads((FIX/'path_bindings.json').read_text(encoding='utf-8'))
    assert binding['original_manifest_sha256']==meta['original_manifest_sha256']
    entries={e['original_key']:e for e in binding['entries']}
    assert len(entries)==len(binding['entries'])
    assert set(original)==set(entries)|set(meta['sources'])
    for key,e in entries.items():
        assert e['expected_historical_sha256']==original[key]
        # Both current authorized identity and recorded historical identity must hold.
        assert_historical_hash(repository_path(e),original[key])
    for key,source in meta['sources'].items():
        assert original[key]==source['original_sha256']
    full=os.environ.get('DARTB_RUN_HISTORICAL')=='1'
    if full:verify_external_originals(ROOT.parent)
    return dict(repository_bindings_verified=len(entries),fixture_provenance_verified=True,
                full_external_originals_checked=full,external_source_count=len(meta['sources']))
def verify_external_originals(directory):
    _,meta=load();directory=Path(directory)
    for name,source in meta['sources'].items():
        assert digest((directory/name).read_bytes())==source['original_sha256'],('historical external original changed',name)
    return len(meta['sources'])
