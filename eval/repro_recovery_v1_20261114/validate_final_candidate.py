"""Include remaining observed read dependencies and report true isolated results."""
import csv,hashlib,json,os,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
ENV=dict(os.environ,GIT_OPTIONAL_LOCKS='0',PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def git(*a,env=ENV):return subprocess.check_output(['git',*a],cwd=ROOT,env=env)
def dump(n,d):(OUT/n).write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
before=json.loads((OUT/'baseline.json').read_text(encoding='utf-8'))
previous=json.loads((OUT/'candidate_final.json').read_text(encoding='utf-8'))
missing=json.loads((OUT/'remaining_missing_read_dependencies.json').read_text(encoding='utf-8'))
assert len(missing)==14 and all((ROOT/p).is_file() for p in missing)
policy=json.loads((OUT/'policy_manifest.json').read_text(encoding='utf-8'))
me='eval/repro_recovery_v1_20261114/validate_final_candidate.py'
policy['raw_paths']=sorted(set(policy['raw_paths'])|set(missing)|{me})
policy['additional_observed_read_dependencies']=missing
dump('policy_manifest.json',policy)
attrs=(ROOT/'.gitattributes').read_text(encoding='utf-8')+'\n# Actual read dependencies found after earlier hash checks passed.\n'
for p in sorted(missing+[me]):
    pattern=json.dumps('/'+''.join('\\'+c if c in '*?[]\\' else c for c in p),ensure_ascii=False)
    attrs+=pattern+' -text\n'
(ROOT/'.gitattributes').write_text(attrs,encoding='utf-8')
index=OUT/'complete.index';assert not index.exists();env=dict(ENV,GIT_INDEX_FILE=str(index))
git('read-tree',previous['tree'],env=env)
entries=[]
for p in missing+[me,'.gitattributes','eval/repro_recovery_v1_20261114/policy_manifest.json']:
    obj=git('hash-object','-w','--no-filters','--',p).decode().strip();entries.append(f'100644 {obj}\t{p}\0')
subprocess.run(['git','update-index','-z','--index-info'],cwd=ROOT,env=env,input=''.join(entries).encode(),check=True)
tree=git('write-tree',env=env).decode().strip()
actual=sorted(git('diff-tree','--no-commit-id','--name-only','-r','-z',before['head'],tree).decode().strip('\0').split('\0'))
assert not any(p.startswith('src/') for p in actual)
with (OUT/'commit_candidates_latest.csv').open('w',encoding='utf-8',newline='') as f:
    w=csv.writer(f);w.writerow(['path','bytes','sha256']);w.writerows((p,(ROOT/p).stat().st_size,sha(ROOT/p)) for p in actual)
dump('candidate_latest.json',dict(tree=tree,files=len(actual),bytes=sum((ROOT/p).stat().st_size for p in actual),paths=actual))
results=[]
reads=json.loads((OUT/'test_read_dependencies.json').read_text(encoding='utf-8'))
for label,config in [('windows',['-c','core.autocrlf=true']),('lf',['-c','core.autocrlf=false','-c','core.eol=lf'])]:
    checkout=ROOT.parent/('golden_v1_recovery_complete_'+label+'_20261114');assert not checkout.exists();checkout.mkdir()
    git(*config,'checkout-index','--all','--prefix='+checkout.as_posix()+'/',env=env)
    assert not (checkout/'actual_eda.html').exists()
    audit=[];absent=[]
    for p in reads:
        if p.startswith('eval/repro_recovery_v1_20261114/') or not (ROOT/p).is_file():continue
        q=checkout/p
        if not q.is_file():absent.append(p)
        else:audit.append(dict(path=p,identical=sha(ROOT/p)==sha(q)))
    dump('complete_'+label+'_source_byte_audit.json',audit)
    with (OUT/('complete_'+label+'_tests.txt')).open('wb') as f:
        code=subprocess.run([sys.executable,'-B','eval/run_tests.py','--without-eda'],cwd=checkout,env=ENV,stdout=f,stderr=subprocess.STDOUT).returncode
    results.append(dict(environment=label,exit_code=code,checkout=str(checkout),missing_read_dependencies=absent,
                        byte_mismatches=[x['path'] for x in audit if not x['identical']]))
    print(label,code,flush=True)
changed=[p for p,h in before['files'].items() if not (ROOT/p).is_file() or sha(ROOT/p)!=h]
preserved=dict(head=git('rev-parse','HEAD').decode().strip()==before['head'],index=sha(ROOT/'.git/index')==before['index_sha256'],
    cached_same_attribute_context=hashlib.sha256(git('--attr-source=HEAD','diff','--cached','--binary')).hexdigest()==before['cached_sha256'],
    staged=len(git('diff','--cached','--name-only','-z').split(b'\0'))-1,changed_existing_files=changed)
dump('preservation_latest.json',preserved)
dump('result_latest.json',dict(status='READY_TO_COMMIT' if all(x['exit_code']==0 and not x['byte_mismatches'] and not x['missing_read_dependencies'] for x in results) and not changed else 'BLOCKED',
    environments=results,preservation=preserved,commit_executed=False,push_executed=False))
(OUT/'git_status_latest.txt').write_bytes(git('status','--short'))
print((OUT/'result_latest.json').read_text(encoding='utf-8'))
