"""Portable regression by default; explicit historical session mode is separate."""
import argparse,os,unittest
from pathlib import Path
from unittest.mock import patch

def main():
    p=argparse.ArgumentParser();p.add_argument('--historical',action='store_true');p.add_argument('--without-eda',action='store_true');a=p.parse_args()
    if a.historical:os.environ['DARTB_RUN_HISTORICAL']='1'
    else:os.environ.pop('DARTB_RUN_HISTORICAL',None)
    root=Path(__file__).resolve().parents[1];original_bytes=Path.read_bytes;original_text=Path.read_text
    def rb(path,*args,**kwargs):
        if a.without_eda and path.resolve()==(root/'actual_eda.html').resolve():raise FileNotFoundError('HTML intentionally unavailable to portable tests')
        return original_bytes(path,*args,**kwargs)
    def rt(path,*args,**kwargs):
        if a.without_eda and path.resolve()==(root/'actual_eda.html').resolve():raise FileNotFoundError('HTML intentionally unavailable to portable tests')
        return original_text(path,*args,**kwargs)
    with patch.object(Path,'read_bytes',rb),patch.object(Path,'read_text',rt):
        suite=unittest.defaultTestLoader.discover(str(root/'eval'),pattern='test_*.py')
        if a.historical:
            def historical_only(tests):
                for test in tests:
                    if isinstance(test,unittest.TestSuite):yield from historical_only(test)
                    elif getattr(getattr(test,test._testMethodName),'_dartb_historical',False):yield test
            suite=unittest.TestSuite(historical_only(suite))
        result=unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1
if __name__=='__main__':raise SystemExit(main())
