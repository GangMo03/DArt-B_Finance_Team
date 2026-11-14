"""One-shot v1 preparation. No original data or index mutations."""
import hashlib,json,re,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
REV=ROOT/'eval/revisions/20261114_v1_prepare'
OUT=ROOT/'eval/v1_preparation_20261114'

def dump(p,d):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def edit(name,raw):
    p=ROOT/name;b=REV/'before'/name
    if not b.exists():b.parent.mkdir(parents=True,exist_ok=True);b.write_bytes(p.read_bytes())
    p.write_bytes(raw if isinstance(raw,bytes) else raw.encode('utf-8'))
def begin():
    assert not REV.exists()
    REV.mkdir(parents=True);OUT.mkdir()
    baseline={}
    for p in ROOT.rglob('*'):
        if p.is_file() and not any(s in p.parts for s in ['.git','.venv','__pycache__']) and REV not in p.parents and OUT not in p.parents:
            baseline[p.relative_to(ROOT).as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
    dump(REV/'before_hashes.json',baseline)
    dump(REV/'git_before.json',dict(head=subprocess.check_output(['git','rev-parse','HEAD']).decode().strip(),index=hashlib.sha256(subprocess.check_output(['git','diff','--cached','--binary'])).hexdigest()))
    (OUT/'git_status_before.txt').write_bytes(subprocess.check_output(['git','status','--short']))
if __name__=='__main__':begin()
