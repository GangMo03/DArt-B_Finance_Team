"""Rebuild a byte-reproducible candidate without changing HEAD or the real index.

Only a root attributes policy and this audit directory are written in the original
worktree. No commit/ref operation is implemented. Existing revisions are inputs.
"""
import collections,csv,hashlib,json,os,re,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(__file__).resolve().parent
OLD=ROOT/'eval/local_commit_v1_20261114'
ENV=dict(os.environ,GIT_OPTIONAL_LOCKS='0',PYTHONIOENCODING='utf-8',PYTHONDONTWRITEBYTECODE='1')
def git(*args,env=ENV):return subprocess.check_output(['git',*args],cwd=ROOT,env=env)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(name,value):
    (OUT/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def snapshot():
    result={}
    for directory,dirs,files in os.walk(ROOT):
        dirs[:]=[d for d in dirs if d not in ('.git','.venv','__pycache__') and Path(directory)/d!=OUT]
        for name in files:
            p=Path(directory)/name;result[p.relative_to(ROOT).as_posix()]=sha(p)
    return result
def execute(args,cwd,log):
    with (OUT/log).open('wb') as f:
        return subprocess.run(args,cwd=cwd,env=ENV,stdout=f,stderr=subprocess.STDOUT).returncode

head=git('rev-parse','HEAD').decode().strip()
assert head=='38ce7796be52543b39ad8c6dc14c9c0438977e11'
baseline=dict(head=head,index_sha256=sha(ROOT/'.git/index'),cached_sha256=hashlib.sha256(git('diff','--cached','--binary')).hexdigest(),
              staged=len(git('diff','--cached','--name-only','-z').split(b'\0'))-1,files=snapshot())
assert baseline['staged']==324
assert not (ROOT/'.gitattributes').exists()
dump('baseline.json',baseline)
for label,args in [('status_before.txt',['status','--short']),('diff_before.txt',['diff','--stat']),('cached_before.txt',['diff','--cached','--stat'])]:
    (OUT/label).write_bytes(git(*args))
old=json.loads((OLD/'candidate.json').read_text(encoding='utf-8'))
selected=list(csv.DictReader((OLD/'selected_files.csv').open(encoding='utf-8')))
for r in selected:assert sha(ROOT/r['path'])==r['sha256'],r['path']
original_selected={r['path'] for r in selected}
tree_paths=set(git('ls-tree','-r','--name-only','-z',old['tree']).decode().strip('\0').split('\0'))
missing=sorted(p for p in baseline['files'] if p.startswith('eval/revisions/') and p not in tree_paths)
assert len(missing)==16
with (OUT/'missing_revision_dependencies.csv').open('w',encoding='utf-8',newline='') as f:
    w=csv.writer(f);w.writerow(['path','sha256','bytes','reason'])
    for p in missing:
        assert p.endswith('.csv') and '/before/' in p
        w.writerow([p,sha(ROOT/p),(ROOT/p).stat().st_size,'Ignored CSV omitted by previous Git-based candidate inventory; archived replay input'])

impact=json.loads((OUT/'policy_impact_before.json').read_text(encoding='utf-8'))
inherited=set(impact['inherited_crlf_paths'])
# Mixed line endings and binary snapshots must never go through text conversion.
raw_extra=set(impact['mixed'])|{p for p in inherited if Path(p).suffix=='.bin'}
assert not any(p.startswith('src/') for p in raw_extra)
crlf=inherited-raw_extra
for name in crlf:
    raw=(ROOT/name).read_bytes()
    assert b'\r\n' in raw and b'\n' not in raw.replace(b'\r\n',b'')
raw_paths=original_selected|set(missing)|raw_extra|{'.gitattributes','eval/repro_recovery_v1_20261114/prepare_recovery.py',
    'eval/repro_recovery_v1_20261114/policy_manifest.json','eval/repro_recovery_v1_20261114/missing_revision_dependencies.csv',
    'eval/repro_recovery_v1_20261114/failure_causes.csv'}

def quoted_pattern(name):
    name='/'+''.join('\\'+c if c in '*?[]\\' else c for c in name)
    return json.dumps(name,ensure_ascii=False)
lines=['# Scoped v1 reproducibility policy; no global renormalization.',
       '# Exact-byte evidence, mixed-EOL documents, and archived snapshots: no filters.',
       '# Inherited pure-CRLF hash inputs: explicit checkout EOL, independent of OS config.',
       '# Unlisted files retain their existing Git policy. See eval/repro_recovery_v1_20261114/policy_manifest.json.']
lines.extend(quoted_pattern(p)+' -text' for p in sorted(raw_paths))
lines.extend(quoted_pattern(p)+' text eol=crlf' for p in sorted(crlf))
(ROOT/'.gitattributes').write_text('\n'.join(lines)+'\n',encoding='utf-8')
dump('policy_manifest.json',dict(basis='Observed ordinary-test read dependencies intersect previous checkout byte differences',
    original_tree=old['tree'],raw_paths=sorted(raw_paths),inherited_crlf_paths=sorted(crlf),raw_extra_paths=sorted(raw_extra),
    original_953_extensions=dict(collections.Counter(Path(r['path']).suffix for r in json.loads((OLD/'checkout_byte_differences.json').read_text(encoding='utf-8')))),
    current_worktree_transformed=False,expected_hashes_changed=False,
    conversions=[dict(path=p,blob_expected_sha256=hashlib.sha256((ROOT/p).read_bytes().replace(b'\r\n',b'\n')).hexdigest(),
                      checkout_expected_sha256=sha(ROOT/p)) for p in sorted(crlf)]))

# Classify every prior failing method, using its actual traceback and matching byte evidence.
differences=json.loads((OLD/'checkout_byte_differences.json').read_text(encoding='utf-8'))
log=(OLD/'isolated_tests.txt').read_text(encoding='utf-8')
blocks=re.split(r'={30,}\n',log)
causes=[]
for block in blocks:
    m=re.match(r'(FAIL|ERROR): (\S+) \(([^\n]+)\)',block)
    if not m:continue
    hashes=set(re.findall(r'\b[a-f0-9]{64}\b',block))
    matched=[d for d in differences if d['tree_sha256'] in hashes or d['local_sha256'] in hashes]
    if m[1]=='ERROR':
        evidence=[p for p in missing if Path(p).name in block and ('3439_correction' in p)==('3439_correction' in block)]
        category='MISSING_REVISION';fix='Include actual archived CSV; preserve its raw SHA-256'
    else:
        evidence=[d['path'] for d in matched]
        if 'eval/build_golden.py' in block:evidence=['eval/build_golden.py']
        if 'unreviewed EV39 drift' in block:evidence=['research/disclosure_features/event_market_review/updates_20261113_resp001_006/market_observations.csv']
        category='CHECKOUT_RAW_HASH_MISMATCH';fix='Explicit CRLF checkout for pure-CRLF inputs; raw blobs and -text for mixed-EOL inputs'
        if not evidence:
            evidence=['See traceback and all-source byte audit; specific source resolved in source_byte_audit.json']
    causes.append(dict(kind=m[1],test=m[3],method=m[2],category=category,evidence='; '.join(evidence),fix=fix,
                       independently_revalidated='Pending repaired isolated run; no expectation/hash edits'))
assert len(causes)==16
with (OUT/'failure_causes.csv').open('w',encoding='utf-8',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(causes[0]));w.writeheader();w.writerows(causes)

temp_index=OUT/'recovered.index';assert not temp_index.exists()
env=dict(ENV,GIT_INDEX_FILE=str(temp_index))
git('read-tree',old['tree'],env=env)
entries=[]
for p in sorted(raw_paths-original_selected):
    blob=git('hash-object','-w','--no-filters','--',p).decode().strip()
    entries.append(f'100644 {blob}\t{p}\0')
subprocess.run(['git','update-index','-z','--index-info'],input=''.join(entries).encode(),cwd=ROOT,env=env,check=True)
tree=git('write-tree',env=env).decode().strip()
actual=set(git('diff-tree','--no-commit-id','--name-only','-r','-z',head,tree).decode().strip('\0').split('\0'))
assert actual==raw_paths
assert not any(p.startswith('src/') for p in actual)
with (OUT/'selected_files.csv').open('w',encoding='utf-8',newline='') as f:
    w=csv.writer(f);w.writerow(['path','bytes','sha256','reason'])
    for p in sorted(actual):w.writerow([p,(ROOT/p).stat().st_size,sha(ROOT/p),'Original candidate' if p in original_selected else 'Required revision / byte-preservation dependency / reproduction policy'])
dump('candidate.json',dict(tree=tree,parent_head=head,files=len(actual),bytes=sum((ROOT/p).stat().st_size for p in actual),
                           actual_changed_paths=sorted(actual),crlf_policy_paths=len(crlf),raw_extra_paths=len(raw_extra)))
(OUT/'candidate.diff').write_bytes(git('diff',head,tree,'--stat'))

results=[]
for label,config in [('windows',['-c','core.autocrlf=true']),('lf',['-c','core.autocrlf=false','-c','core.eol=lf'])]:
    checkout=ROOT.parent/('golden_v1_recovery_'+label+'_20261114');assert not checkout.exists();checkout.mkdir()
    git(*config,'checkout-index','--all','--prefix='+checkout.as_posix()+'/',env=env)
    assert not (checkout/'actual_eda.html').exists()
    gold=[json.loads(x) for x in (checkout/'eval/golden_set.jsonl').read_text(encoding='utf-8').splitlines()]
    assert len(gold)==50 and all(x['verified'] for x in gold)
    source_audit=[]
    # Check all ordinary-read inputs that exist in both trees, not merely the first failed hash.
    for p in json.loads((OUT/'test_read_dependencies.json').read_text(encoding='utf-8')):
        a=ROOT/p;b=checkout/p
        if a.is_file() and b.is_file() and not p.startswith('eval/repro_recovery_v1_20261114/'):
            source_audit.append(dict(path=p,identical=sha(a)==sha(b)))
    dump(label+'_source_byte_audit.json',source_audit)
    code=execute([sys.executable,'-B','eval/run_tests.py','--without-eda'],checkout,label+'_tests.txt')
    results.append(dict(environment=label,checkout=str(checkout),exit_code=code,byte_mismatches=[r['path'] for r in source_audit if not r['identical']]))
    print(label,code,flush=True)
dump('environment_results.json',results)
# Historical tests are run separately in the actual worktree, where old session/index inputs live.
historical=execute([sys.executable,'-B','eval/run_tests.py','--historical'],ROOT,'historical_separate.txt')
now=snapshot();original=baseline['files'];allowed={'.gitattributes'}
unexpected=[p for p,h in original.items() if now.get(p)!=h]
unexpected_new=sorted(set(now)-set(original)-allowed)
preserved=dict(head=git('rev-parse','HEAD').decode().strip()==head,index=sha(ROOT/'.git/index')==baseline['index_sha256'],
    cached=hashlib.sha256(git('diff','--cached','--binary')).hexdigest()==baseline['cached_sha256'],
    staged=len(git('diff','--cached','--name-only','-z').split(b'\0'))-1,unexpected_changed=unexpected,unexpected_new=unexpected_new)
dump('preservation.json',preserved)
dump('result.json',dict(status='READY_TO_COMMIT' if all(r['exit_code']==0 and not r['byte_mismatches'] for r in results) and all(preserved[k] for k in ('head','index','cached')) and not unexpected and not unexpected_new else 'BLOCKED',
    environments=results,historical_exit_code=historical,preservation=preserved))
(OUT/'status_final.txt').write_bytes(git('status','--short'))
print((OUT/'result.json').read_text(encoding='utf-8'))
