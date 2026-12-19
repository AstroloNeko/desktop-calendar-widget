"""Check the exact released bytecode. No executable started."""
import sys,json,zipfile,hashlib,types,os,importlib.util,runpy,tempfile
from pathlib import Path
from PyInstaller.archive.readers import CArchiveReader
assert not sys.flags.optimize
base=Path(__file__).resolve().parents[2]/'build/te0'
base.mkdir(parents=True, exist_ok=True)
repo=base.parents[1]
rc=next((repo/'build/ie8/71d6ab5/build/phase5').glob('rc-*/release/DesktopCalendar-win64.zip'))
tree=rc.parents[1]/'dist/DesktopCalendar'
def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
assert sha(rc)=='2ce7bc1a8755647e5aef945f8a9138b1dd43dec21f1073aa8d8c7dcb7ae4b9fa'
sys.path.insert(0,str(repo))
with tempfile.TemporaryDirectory(dir=base) as folder:
    for var in ['TEMP','TMP','USERPROFILE','APPDATA','LOCALAPPDATA']:
        p=Path(folder)/var;p.mkdir();os.environ[var]=str(p)
    tempfile.tempdir=os.environ['TEMP']
    from desktop_calendar.storage.authority_state import LifecycleError
    for path in [tree/'DesktopCalendarUpdater.exe',rc.parent/'DesktopCalendarRepair.exe',tree/'_internal/CalendarRuntime/CalendarRuntime.exe']:
        if path.name=='DesktopCalendarRepair.exe':
            assert sha(path)=='e2bf8aa21b59bf1a745a6db52c7c9d1b321cb5db4e5109be12e56b0fdbfd836f'
        else:
            with zipfile.ZipFile(rc) as z:assert hashlib.sha256(z.read('DesktopCalendar/'+path.relative_to(tree).as_posix())).hexdigest()==sha(path)
        pyz=CArchiveReader(str(path)).open_embedded_archive('PYZ.pyz')
        g=types.ModuleType('guard')
        exec(pyz.extract('desktop_calendar.updates.update_storage_guard'),g.__dict__)
        v='0.18.0'
        for schemas,extra,ok in [([1],False,True),([1,2],False,False),([2],False,False),([1],True,False)]:
            cap=dict(g.capabilities(v),sqlite_schemas=schemas)
            if extra:cap['target']=2
            try:g.validate_capabilities(json.dumps(cap),v)
            except LifecycleError:assert not ok
            else:assert ok
        print(path.name,'guard 4/4; frozen tzdata:',any(k.startswith('tzdata') for k in pyz.toc))
    # Restart against packaged application modules, using the build interpreter and its stdlib.
    for k in list(sys.modules):
        if k.startswith('desktop_calendar'):del sys.modules[k]
    class Loader:
        def find_spec(self,name,path=None,target=None):
            if name in pyz.toc and (name.startswith('desktop_calendar') or (repo/(name+'.py')).is_file()):
                return importlib.util.spec_from_loader(name,self,is_package=pyz.toc[name][0]==1)
        def create_module(self,spec):return None
        def exec_module(self,m):
            m.__file__=str(tree/(m.__name__+'.py'))
            exec(pyz.extract(m.__name__),m.__dict__)
    loader=Loader()
    sys.meta_path.insert(0,loader)
    runpy.run_path(str(Path(__file__).with_name('restart.py')))
    for name in ['calendar_core','desktop_storage_startup','desktop_calendar.storage.calendar_storage_lifecycle']:
        assert sys.modules[name].__loader__ is loader
    print('confirmed packaged startup and lifecycle modules')
