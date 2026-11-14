"""Complete EOL policy for inherited LF inputs; validate without committing."""
import csv,hashlib,json,os,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
ENV=dict(os.environ,GIT_OPTIONAL_LOCKS='0',PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(name,d):(OUT/name).write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def git(*args,env=ENV):return subprocess.check_output(['git',*args],cwd=ROOT,env=env)
policy=json.loads((OUT/'policy_manifest.json').read_text(encoding='utf-8'))
initial=json.loads((OUT/'candidate.json').read_text(encoding='utf-8'))
baseline=json.loads((OUT/'baseline.json').read_text(encoding='utf-8'))
previous_checkout=ROOT.parent/'golden_v1_isolated_validation_20261114'
raw=set(policy['raw_paths']);crlf=set(policy['inherited_crlf_paths'])
stable=[]
for p in json.loads((OUT/'test_read_dependencies.json').read_text(encoding='utf-8')):
    if p in raw or p in crlf or p.startswith('eval/repro_recovery_v1_20261114/'):continue
    a=ROOT/p;b=previous_checkout/p
    if a.is_file() and b.is_file():
        assert sha(a)==sha(b),('not a byte-stable HEAD input',p)
        stable.append(p)
(OUT/'attributes_attempt1.txt').write_bytes((ROOT/'.gitattributes').read_bytes())
text=(ROOT/'.gitattributes').read_text(encoding='utf-8')
text+='\n# Inherited LF and binary inputs must not be expanded by core.autocrlf=true.\n'
def pattern(p):return json.dumps('/'+''.join('\\'+c if c in '*?[]\\' else c for c in p),ensure_ascii=False)
text+='\n'.join(pattern(p)+' -text' for p in sorted(stable))+'\n'
name='eval/repro_recovery_v1_20261114/finish_recovery.py'
text+=pattern(name)+' -text\n';raw.add(name)
(ROOT/'.gitattributes').write_text(text,encoding='utf-8')
policy['raw_paths']=sorted(raw);policy['inherited_unchanged_lf_binary_paths']=sorted(stable)
policy['second_attempt_reason']='Protect previously matching LF/binary HEAD inputs from Windows autocrlf expansion'
dump('policy_manifest.json',policy)

index=OUT/'recovered_final.index';assert not index.exists();env=dict(ENV,GIT_INDEX_FILE=str(index))
git('read-tree',initial['tree'],env=env)
entries=[]
for p in ['.gitattributes','eval/repro_recovery_v1_20261114/policy_manifest.json',name]:
    obj=git('hash-object','-w','--no-filters','--',p).decode().strip();entries.append(f'100644 {obj}\t{p}\0')
subprocess.run(['git','update-index','-z','--index-info'],input=''.join(entries).encode(),cwd=ROOT,env=env,check=True)
tree=git('write-tree',env=env).decode().strip()
actual=sorted(git('diff-tree','--no-commit-id','--name-only','-r','-z',baseline['head'],tree).decode().strip('\0').split('\0'))
assert not any(p.startswith('src/') for p in actual)
with (OUT/'selected_files_final.csv').open('w',encoding='utf-8',newline='') as f:
    w=csv.writer(f);w.writerow(['path','bytes','sha256']);w.writerows((p,(ROOT/p).stat().st_size,sha(ROOT/p)) for p in actual)
dump('candidate_final.json',dict(tree=tree,parent_head=baseline['head'],files=len(actual),bytes=sum((ROOT/p).stat().st_size for p in actual),
    inherited_stable_policy_paths=len(stable),inherited_crlf_policy_paths=len(crlf),actual_changed_paths=actual))

results=[]
for label,config in [('windows',['-c','core.autocrlf=true']),('lf',['-c','core.autocrlf=false','-c','core.eol=lf'])]:
    checkout=ROOT.parent/('golden_v1_recovery_final_'+label+'_20261114');assert not checkout.exists();checkout.mkdir()
    git(*config,'checkout-index','--all','--prefix='+checkout.as_posix()+'/',env=env)
    assert not (checkout/'actual_eda.html').exists()
    audit=[]
    for p in json.loads((OUT/'test_read_dependencies.json').read_text(encoding='utf-8')):
        a=ROOT/p;b=checkout/p
        if a.is_file() and b.is_file() and not p.startswith('eval/repro_recovery_v1_20261114/'):
            audit.append(dict(path=p,identical=sha(a)==sha(b)))
    dump('final_'+label+'_source_byte_audit.json',audit)
    with (OUT/('final_'+label+'_tests.txt')).open('wb') as f:
        code=subprocess.run([sys.executable,'-B','eval/run_tests.py','--without-eda'],cwd=checkout,env=ENV,stdout=f,stderr=subprocess.STDOUT).returncode
    results.append(dict(environment=label,exit_code=code,checkout=str(checkout),byte_mismatches=[r['path'] for r in audit if not r['identical']]))
    print(label,code,flush=True)

# Demonstrate the external parent-directory data dependency without moving originals.
checkout=Path(results[-1]['checkout'])
probe="""import sys,runpy
from pathlib import Path
root=Path.cwd().resolve()
def audit(event,args):
 if event!='open':return
 try:p=Path(args[0]).resolve()
 except (TypeError,ValueError,OSError):return
 if p.parent==root.parent and p.suffix.lower()=='.csv':raise FileNotFoundError('External parent CSV deliberately unavailable: '+str(p))
sys.addaudithook(audit)
sys.path.insert(0,str(root/'eval'))
import unittest
suite=unittest.defaultTestLoader.discover(str(root/'eval'),pattern='test_event_market_review.py')
result=unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(0 if result.wasSuccessful() else 1)
"""
with (OUT/'external_parent_csv_probe.txt').open('wb') as f:
    probe_code=subprocess.run([sys.executable,'-B','-c',probe],cwd=checkout,env=ENV,stdout=f,stderr=subprocess.STDOUT).returncode

unexpected=[]
for p,h in baseline['files'].items():
    if not (ROOT/p).is_file() or sha(ROOT/p)!=h:unexpected.append(p)
preserved=dict(head=git('rev-parse','HEAD').decode().strip()==baseline['head'],index=sha(ROOT/'.git/index')==baseline['index_sha256'],
    cached=hashlib.sha256(git('--attr-source=HEAD','diff','--cached','--binary')).hexdigest()==baseline['cached_sha256'],
    cached_comparison_attribute_context='HEAD (same policy as baseline; new working attributes can change diff rendering)',
    staged=len(git('diff','--cached','--name-only','-z').split(b'\0'))-1,unexpected_changed=unexpected)
dump('final_preservation.json',preserved)
dump('final_result.json',dict(status='READY_TO_COMMIT' if all(r['exit_code']==0 and not r['byte_mismatches'] for r in results) and probe_code==0 and not unexpected and all(preserved[k] for k in ('head','index','cached')) else 'BLOCKED',
    environments=results,external_parent_csv_probe_exit_code=probe_code,preservation=preserved,commit_executed=False,push_executed=False))
(OUT/'git_status_final.txt').write_bytes(git('status','--short'))
print((OUT/'final_result.json').read_text(encoding='utf-8'))
