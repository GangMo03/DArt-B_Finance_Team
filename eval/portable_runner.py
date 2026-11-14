"""Run the unchanged ordinary suite with external project data access denied."""
import os,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
    temp=ROOT/'.portable-test-temp';temp.mkdir(exist_ok=True)
    for key in ['TMP','TEMP','TMPDIR']:os.environ[key]=str(temp)
    import tempfile
    tempfile.tempdir=str(temp)
    os.environ['DARTB_PORTABLE_ROOT']=str(ROOT)
    os.environ['PYTHONPATH']=str(ROOT/'eval/portable_bootstrap')
    from portable_access_guard import install
    install()
    import run_tests
    return run_tests.main()
if __name__=='__main__':raise SystemExit(main())
