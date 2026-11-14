"""Validate the current portable candidate without altering HEAD, refs, or index."""
import csv,hashlib,json,os,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
REV=ROOT/'eval/revisions/20261114_portable_inputs';FIX=ROOT/'eval/fixtures/review_workspace_v1'
ENV=dict(os.environ,GIT_OPTIONAL_LOCKS='0',PYTHONIOENCODING='utf-8',PYTHONDONTWRITEBYTECODE='1')
ENV.pop('GIT_ATTR_SOURCE',None)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(n,d):(OUT/n).write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def git(*a,env=ENV):return subprocess.check_output(['git',*a],cwd=ROOT,env=env)
before=json.loads((OUT/'baseline.json').read_text(encoding='utf-8'))
old=json.loads((ROOT/'eval/repro_recovery_v1_20261114/candidate_latest.json').read_text(encoding='utf-8'))
changes=json.loads((REV/'authorized_changes.json').read_text(encoding='utf-8'))
added={'eval/portable_review_inputs.py','eval/portable_revision.py','eval/portable_access_guard.py','eval/portable_runner.py',
       'eval/portable_bootstrap/sitecustomize.py','eval/test_portable_review_inputs.py',
       'eval/portable_inputs_v1_20261114/build_inputs.py','eval/portable_inputs_v1_20261114/validate_candidate.py',
       'eval/portable_inputs_v1_20261114/extraction_result.json'}
added|={p.relative_to(ROOT).as_posix() for directory in [REV,FIX] for p in directory.rglob('*') if p.is_file()}
selected=set(old['paths'])|set(changes)|added|{'.gitattributes'}
assert all((ROOT/p).is_file() for p in selected)
(OUT/'attributes_before.txt').write_bytes((ROOT/'.gitattributes').read_bytes())
attrs=(ROOT/'.gitattributes').read_text(encoding='utf-8')+'\n# Portable resolver / fixed inputs: preserve actual authorized bytes on every OS.\n'
for p in sorted(added|set(changes)):
    pattern=json.dumps('/'+''.join('\\'+c if c in '*?[]\\' else c for c in p),ensure_ascii=False)
    attrs+=pattern+' -text !eol\n'
(ROOT/'.gitattributes').write_text(attrs,encoding='utf-8')
index=OUT/'portable.index';assert not index.exists();env=dict(ENV,GIT_INDEX_FILE=str(index))
git('read-tree',old['tree'],env=env)
entries=[]
for p in sorted(added|set(changes)|{'.gitattributes'}):
    obj=git('hash-object','-w','--no-filters','--',p).decode().strip();entries.append(f'100644 {obj}\t{p}\0')
subprocess.run(['git','update-index','-z','--index-info'],cwd=ROOT,env=env,input=''.join(entries).encode(),check=True)
tree=git('write-tree',env=env).decode().strip()
actual=set(git('diff-tree','--no-commit-id','--name-only','-r','-z',before['head'],tree).decode().strip('\0').split('\0'))
assert actual==selected
assert not any(p.startswith('src/') for p in actual)
with (OUT/'commit_candidates.csv').open('w',encoding='utf-8',newline='') as f:
    w=csv.writer(f);w.writerow(['path','bytes','sha256']);w.writerows((p,(ROOT/p).stat().st_size,sha(ROOT/p)) for p in sorted(selected))
dump('candidate.json',dict(tree=tree,files=len(selected),bytes=sum((ROOT/p).stat().st_size for p in selected),paths=sorted(selected)))
validation=ROOT.parent/'v1_portable_isolation_20261114';assert not validation.exists();validation.mkdir()
cwd=validation/'unrelated_cwd';cwd.mkdir()
results=[]
for label,config in [('windows',['-c','core.autocrlf=true']),('lf',['-c','core.autocrlf=false','-c','core.eol=lf'])]:
    checkout=validation/label;checkout.mkdir()
    git(*config,'checkout-index','--all','--prefix='+checkout.as_posix()+'/',env=env)
    assert not (checkout/'actual_eda.html').exists()
    assert not list(validation.glob('*.csv'))
    for p in ['eval/golden_set.jsonl','eval/scoring_rules.json']:
        assert sha(checkout/p)==before['files'][p]
    gold=[json.loads(x) for x in (checkout/'eval/golden_set.jsonl').read_text(encoding='utf-8').splitlines()]
    assert len(gold)==50 and sum(g['verified'] for g in gold)==50
    with (OUT/(label+'_tests.txt')).open('wb') as f:
        code=subprocess.run([sys.executable,'-B',str(checkout/'eval/portable_runner.py'),'--without-eda'],cwd=cwd,env=ENV,
            stdout=f,stderr=subprocess.STDOUT).returncode
    audits=[json.loads(p.read_text(encoding='utf-8')) for p in (checkout/'portable_access_audits').glob('*.json')]
    denied=[x for a in audits for x in a['denied_accesses']]
    results.append(dict(environment=label,exit_code=code,checkout=str(checkout),audit_processes=len(audits),denied_attempts=denied,
                        original_html_absent=True,parent_csvs_absent=True,cwd_outside_repository=True,golden=50,verified=50))
    print(label,code,'processes',len(audits),'denied',len(denied),flush=True)
dump('environment_results.json',results)
allowed=set(changes)|{'.gitattributes'}
unexpected=[p for p,h in before['files'].items() if p not in allowed and (not (ROOT/p).is_file() or sha(ROOT/p)!=h)]
preserved=dict(head=git('rev-parse','HEAD').decode().strip()==before['head'],index=sha(ROOT/'.git/index')==before['index_sha256'],
    cached_same_context=hashlib.sha256(git('--attr-source=HEAD','diff','--cached','--binary')).hexdigest()==before['cached_sha256'],
    staged=len(git('diff','--cached','--name-only','-z').split(b'\0'))-1,unexpected_changed=unexpected)
dump('preservation.json',preserved)
ready=all(r['exit_code']==0 and r['audit_processes']>1 and not r['denied_attempts'] for r in results) and not unexpected and all(preserved[k] for k in ['head','index','cached_same_context'])
dump('result.json',dict(status='READY_TO_COMMIT' if ready else 'BLOCKED',environments=results,preservation=preserved,commit_executed=False,push_executed=False))
(OUT/'git_status_final.txt').write_bytes(git('status','--short'))
print((OUT/'result.json').read_text(encoding='utf-8'))
