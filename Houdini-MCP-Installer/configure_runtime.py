import os
from pathlib import Path
import sys
from install import configure, documents, version
from fxhoudinimcp.houdini_package import plugin_path

installs = [Path(p) for p in sys.argv[1:]]
home = Path.home()
prefs = set()
for doc in documents(home):
    if doc.exists():
        for install in installs:
            major, minor, _ = version(install)
            prefs.add(doc/f'houdini{major}.{minor}')
        prefs.update(p for p in doc.glob('houdini*') if p.is_dir() and version(p)>=(20,5,0))
if os.environ.get('HOUDINI_USER_PREF_DIR'):
    pref = Path(os.environ['HOUDINI_USER_PREF_DIR'])
    if '__HVER__' in str(pref):
        for install in installs:
            a,b,_ = version(install)
            prefs.add(Path(str(pref).replace('__HVER__',f'{a}.{b}')))
    else:
        prefs.add(pref)
configure(plugin_path(), Path(sys.executable), sorted(prefs), Path(os.environ.get('CODEX_HOME',str(home/'.codex'))), installs[0]/'bin/hython.exe')
