"""Add final evidence records only; no commit/ref or real-index operation."""
import csv,hashlib,json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
ENV=dict(os.environ,GIT_OPTIONAL_LOCKS='0');ENV.pop('GIT_ATTR_SOURCE',None)
def git(*a,env=ENV):return subprocess.check_output(['git',*a],cwd=ROOT,env=env)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(n,d):(OUT/n).write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
result=json.loads((OUT/'result.json').read_text(encoding='utf-8'));assert result['status']=='READY_TO_COMMIT'
tested=json.loads((OUT/'candidate.json').read_text(encoding='utf-8'))
baseline=json.loads((OUT/'baseline.json').read_text(encoding='utf-8'))
summary=[]
for env in result['environments']:
    checkout=Path(env['checkout'])
    for p in sorted((checkout/'portable_access_audits').glob('*.json')):
        row=json.loads(p.read_text(encoding='utf-8'));assert not row['denied_accesses']
        summary.append(dict(environment=env['environment'],process_audit=p.name,**row))
dump('access_audits.json',summary)
names=['report.md','environment_results.json','result.json','preservation.json','test_identity_comparison.json',
       'windows_tests.txt','lf_tests.txt','historical_tests.txt','changed_files.csv','access_audits.json','finalize_candidate.py']
extras={('eval/portable_inputs_v1_20261114/'+n) for n in names}
selected=set(tested['paths'])|extras
changed=set(json.loads((ROOT/'eval/revisions/20261114_portable_inputs/authorized_changes.json').read_text(encoding='utf-8')))|{'.gitattributes'}
changed|={p for p in selected if p not in baseline['files']}
with (OUT/'changed_files.csv').open('w',encoding='utf-8',newline='') as f:
    w=csv.writer(f);w.writerow(['path','task_change'])
    w.writerows((p,'MODIFIED' if p in baseline['files'] else 'NEW') for p in sorted(changed))
tested_attrs=git('show',tested['tree']+':.gitattributes')
assert (ROOT/'.gitattributes').read_bytes()==tested_attrs
attrs=tested_attrs.decode('utf-8')+'\n# Final reproducibility records only; functional paths above remain unchanged.\n'
for p in sorted(extras):attrs+=json.dumps('/'+p,ensure_ascii=False)+' -text !eol\n'
(ROOT/'.gitattributes').write_text(attrs,encoding='utf-8')
report=OUT/'report.md';template=report.read_text(encoding='utf-8').replace('__COUNT__',str(len(selected)))
# Fixed-width byte placeholder avoids a self-referential report-size calculation.
report.write_text(template.replace('__BYTES__','00000000'),encoding='utf-8')
size=sum((ROOT/p).stat().st_size for p in selected)
assert len(str(size))==8
report.write_text(template.replace('__BYTES__',str(size)),encoding='utf-8')
assert size==sum((ROOT/p).stat().st_size for p in selected)
index=OUT/'final_records.index';assert not index.exists();env=dict(ENV,GIT_INDEX_FILE=str(index))
git('read-tree',tested['tree'],env=env)
entries=[]
for p in sorted(extras|{'.gitattributes'}):
    obj=git('hash-object','-w','--no-filters','--',p).decode().strip();entries.append(f'100644 {obj}\t{p}\0')
subprocess.run(['git','update-index','-z','--index-info'],cwd=ROOT,env=env,input=''.join(entries).encode(),check=True)
tree=git('write-tree',env=env).decode().strip()
only=git('diff-tree','--no-commit-id','--name-only','-r','-z',tested['tree'],tree).decode().strip('\0').split('\0')
assert set(only)==extras|{'.gitattributes'}
actual=set(git('diff-tree','--no-commit-id','--name-only','-r','-z',baseline['head'],tree).decode().strip('\0').split('\0'))
assert actual==selected
with (OUT/'commit_candidates_latest.csv').open('w',encoding='utf-8',newline='') as f:
    w=csv.writer(f);w.writerow(['path','bytes','sha256']);w.writerows((p,(ROOT/p).stat().st_size,sha(ROOT/p)) for p in sorted(selected))
dump('candidate_latest.json',dict(tree=tree,regression_tested_tree=tested['tree'],files=len(selected),bytes=size,
    final_delta_only_records=True,paths=sorted(selected),status='READY_TO_COMMIT'))
assert git('rev-parse','HEAD').decode().strip()==baseline['head']
assert sha(ROOT/'.git/index')==baseline['index_sha256']
assert hashlib.sha256(git('--attr-source=HEAD','diff','--cached','--binary')).hexdigest()==baseline['cached_sha256']
(OUT/'git_status_final.txt').write_bytes(git('status','--short'))
print(json.dumps(dict(status='READY_TO_COMMIT',tree=tree,files=len(selected),bytes=size,commit=False,push=False)))
