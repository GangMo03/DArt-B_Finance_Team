"""Access audit shared by the ordinary runner and its Python subprocesses."""
import atexit,json,os,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
_installed=False
def install():
    global _installed
    if _installed:return
    _installed=True
    expected=os.environ.get('DARTB_PORTABLE_ROOT')
    if expected:assert Path(expected).resolve()==ROOT
    runtime=[Path(sys.prefix).resolve(),Path(sys.base_prefix).resolve()]
    denied=[]
    def audit(event,args):
        if event!='open':return
        try:path=Path(args[0]).resolve()
        except (TypeError,ValueError,OSError):return
        if path==ROOT/'actual_eda.html':
            denied.append(str(path));raise FileNotFoundError('Original EDA HTML unavailable in portable run')
        if ROOT in path.parents or path==ROOT:return
        if any(p==path or p in path.parents for p in runtime):return
        if path.suffix.lower() in {'.csv','.json','.jsonl','.html','.zip','.py'}:
            denied.append(str(path));raise FileNotFoundError('External project input forbidden: '+str(path))
    sys.addaudithook(audit)
    def record():
        out=ROOT/'portable_access_audits';out.mkdir(exist_ok=True)
        (out/(str(os.getpid())+'.json')).write_text(json.dumps(dict(denied_accesses=denied,external_inputs_allowed=False,
            cwd=str(Path.cwd()),runtime_roots=[str(p) for p in runtime]),ensure_ascii=False,indent=2),encoding='utf-8')
    atexit.register(record)
