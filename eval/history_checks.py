"""Opt-in historical session checks, distinct from portable regression."""
import os,unittest
def historical(func):
    func._dartb_historical=True
    return unittest.skipUnless(os.environ.get('DARTB_RUN_HISTORICAL')=='1',
        'Historical worktree/index preservation audit; enable DARTB_RUN_HISTORICAL=1 explicitly')(func)
