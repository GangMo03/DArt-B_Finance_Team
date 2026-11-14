"""Install the portable audit in child interpreters only when explicitly enabled."""
import os,sys
from pathlib import Path
if os.environ.get('DARTB_PORTABLE_ROOT'):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from portable_access_guard import install
    install()
