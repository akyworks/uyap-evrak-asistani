"""Testler gerçek kullanıcı ayarlarına dokunmasın ve ekrana pencere açmasın."""
import os
import sys
import tempfile

_ev = tempfile.mkdtemp(prefix="evrak-test-")
os.environ.update(HOME=_ev, APPDATA=_ev, USERPROFILE=_ev)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
