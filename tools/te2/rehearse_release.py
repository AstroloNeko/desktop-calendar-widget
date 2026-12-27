"""Offline only. Exercise signed-off 0.17 PYZ and locally frozen helper entry points.
Never execute an installed desktop image, access a real profile or use the public mutex.
"""
import hashlib
import importlib.util
import json
import marshal
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch
import uuid
import zipfile
from PyInstaller.archive.readers import CArchiveReader

repo = Path(__file__).resolve().parents[2]
base = repo/'build/te2-e'
sys.path.insert(0,str(repo))
assert __debug__


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


class Frozen:
    def __init__(self,image):
        self.image = image
        self.archive = CArchiveReader(str(image))
        self.pyz = self.archive.open_embedded_archive('PYZ.pyz')

    def find_spec(self,name,path=None,target=None):
        if name in self.pyz.toc and (name.startswith('desktop_calendar') or (repo/(name+'.py')).is_file()):
            return importlib.util.spec_from_loader(name,self,is_package=self.pyz.toc[name][0]==1)

    def create_module(self,spec):
        return None

    def exec_module(self,module):
        module.__file__ = str(self.image.parent/(module.__name__+'.py'))
        exec(self.pyz.extract(module.__name__),module.__dict__)

    def script(self,name):
        ns = dict(__name__='offline_entry',__file__=str(self.image))
        exec(marshal.loads(self.archive.extract(name)),ns)
        return ns


def run(archive):
    assert sha(archive)=='2ce7bc1a8755647e5aef945f8a9138b1dd43dec21f1073aa8d8c7dcb7ae4b9fa'
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        root = Path(tmp)
        for env in ('TEMP','TMP','LOCALAPPDATA','USERPROFILE','APPDATA','OTHER'):
            (root/env).mkdir()
        with zipfile.ZipFile(archive) as z:
            for dest in ('old','install'):
                z.extractall(root/dest)
        for phase in ('package','stage','install','convert','repair','reinstall','restore','read'):
            env = os.environ.copy()
            for key in ('TEMP','TMP','LOCALAPPDATA','USERPROFILE','APPDATA'):
                env[key] = str(root/key)
            if phase in ('convert','restore'):
                env['APPDATA'] = str(root/'OTHER')
            subprocess.run([sys.executable,'-B',__file__,str(archive),phase,tmp],
                           env=env,check=True,timeout=100)
            print(phase,'OK',flush=True)


def review_desktop_upgrade(manager):
    """Drive the private startup protocol on the profile created by the old PYZ."""
    from io import BytesIO
    with patch.object(sys, 'path', [str(repo/'experiments/windows-shell'), *sys.path]):
        import product_backend
    state = manager._read()
    source = manager.root/state['database']
    original = sha(source)
    for approve in (False, True):
        stream = BytesIO(b'upgrade-time-v2\n' if approve else b'cancel\n')
        output = BytesIO()
        product_backend.serve_desktop(stream, output, isolated_directory=manager.root,
                                      zone='Asia/Shanghai', review_upgrade=True)
        review, admission = map(json.loads,output.getvalue().splitlines())
        assert review['method']=='storage.timeReview' and Path(review['params']['source'])==source
        assert admission['id']==0 and sha(source)==original
        if approve:
            assert admission['result'] is True and manager._read()['epoch']!=state['epoch']
        else:
            assert admission['error']['message']=='migration_cancelled' and manager._read()==state


def child(archive,phase,root):
    assert root.parent==base and Path(os.environ['APPDATA']).parent==root
    tempfile.tempdir = str(root/'TEMP')
    profile = root/'APPDATA/DesktopCalendar'
    install = root/'install/DesktopCalendar'
    old = root/'old/DesktopCalendar'
    package = root/'qa.zip'
    if phase=='package':
        from desktop_calendar.updates.update_storage_guard import capabilities,transition
        with zipfile.ZipFile(package,'w') as z:
            for name in ('DesktopCalendarRepair.exe','DesktopCalendarUpdater.exe'):
                z.write(base/'dist'/name,'DesktopCalendar/'+name)
            for name,content in {
                'DesktopCalendar.exe':b'inert QA boundary - never launch',
                '_internal/qa.txt':b'fixture',
                'resources/app/calendar/dist/assets/qa.js':b'// synthetic',
                'app-version.txt':'0.18.0',
                'storage-capabilities.json':json.dumps(capabilities('0.18.0')),
                'storage-transition.json':json.dumps(transition('0.18.0'))
            }.items():
                z.writestr('DesktopCalendar/'+name,content)
        return
    if phase in ('stage','read'):
        loader = Frozen(old/'_internal/CalendarRuntime/CalendarRuntime.exe')
        sys.meta_path.insert(0,loader)
        from calendar_core import Event,Store,DATA_DIR
        from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle
        from desktop_calendar.updates.update_payload import stage_verified_updater
        assert DATA_DIR==profile and sys.modules[StorageLifecycle.__module__].__loader__ is loader
        m = StorageLifecycle(profile,existing_only=True)
        with m.lease():
            if phase=='stage':
                m._initialize_desktop()
            state,path = m._select()
            store = Store(path)
            try:
                if phase=='stage':
                    store._commit_fields(events=[Event('sample','synthetic','2027-01-05T12:00')])
                else:
                    assert state['operation']=='downgrade' and [e.id for e in store.events]==['sample']
                    assert not store.settings['native_reminders']['enabled']
            finally:
                store.repository.close()
        if phase=='stage':
            assert sys.modules[stage_verified_updater.__module__].__loader__ is loader
            staged=stage_verified_updater(package)
            assert sha(staged)==sha(base/'dist/DesktopCalendarUpdater.exe')
            (root/'staged').write_text(str(staged),encoding='utf8')
        return
    if phase in ('install','reinstall','repair'):
        if phase=='repair':
            loader=Frozen(install/'DesktopCalendarRepair.exe')
        else:
            loader=Frozen(Path((root/'staged').read_text(encoding='utf8')))
        sys.meta_path.insert(0,loader)
        ns=loader.script('repair_launcher' if phase=='repair' else 'updater')
        from desktop_calendar.updates import update_storage_guard
        assert update_storage_guard.__loader__ is loader
        if phase=='repair':
            assert ns['installation_directory'](install/'DesktopCalendarRepair.exe')==install
            try:
                ns['stage_verified_updater'](archive)
            except ns['RepairError']:
                pass
            else:
                raise AssertionError('old-only archive accepted')
            staged=ns['stage_verified_updater'](package)
            assert sha(staged)==sha(base/'dist/DesktopCalendarUpdater.exe')
            (root/'staged').write_text(str(staged),encoding='utf8')
            return
        from desktop_calendar.updates import update_state
        update_state.APP_MUTEX,update_state.UPDATE_MUTEX = uuid.uuid4().hex,uuid.uuid4().hex
        ns['ensure_no_calendar_instance']=lambda:None
        ns['wait_for_process']=lambda _:None
        ns['show_error']=lambda error:print(error,flush=True)
        temp=root/'input.zip'
        shutil.copyfile(package,temp)
        sys.argv=['qa','--archive',str(temp),'--pid','0','--install-dir',str(install),
                  '--executable','DesktopCalendar.exe']
        with patch('subprocess.Popen') as launch:
            assert ns['main']()==0
            launch.assert_called_once()
        assert (install/'app-version.txt').read_text()=='0.18.0'
        assert {p.name for p in (install/'resources/app/calendar/dist/assets').iterdir()}=={'qa.js'}
        return
    from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle
    from desktop_calendar.storage.upgrade_snapshot import verify_snapshot
    from desktop_calendar.storage.calendar_sqlite_backup import read_container
    from desktop_calendar.updates import update_state
    from desktop_calendar.storage.offline_downgrade import restore
    from desktop_storage_startup import open_time_storage, StartupOptions
    m=StorageLifecycle(profile,isolated=True)
    docs = {d.name:verify_snapshot(d,profile) for d in (profile/'upgrade-snapshots').glob('v1-*')}
    historic, = [name for name,d in docs.items() if d['purpose']=='update' and d['storage']['schema']==1]
    assert docs[historic]['target']['sha256']==sha(package)
    formats = {read_container(p,allow_time=True)[0]['format_version'] for p in (profile/'backups').iterdir()}
    if phase=='convert':
        assert formats=={2}
        review_desktop_upgrade(m)
        with open_time_storage(StartupOptions(profile),None) as r:
            assert r.get_event('sample').fields['title']=='synthetic'
    else:
        assert phase=='restore' and formats=={2,3}
        update_state.APP_MUTEX,update_state.UPDATE_MUTEX=uuid.uuid4().hex,uuid.uuid4().hex
        from desktop_calendar.storage.authority_state import LifecycleError
        marker = profile/'ai-assistant'/'retired-operations.dpapi'
        marker.parent.mkdir(exist_ok=True)
        with marker.open('xb') as f:
            f.write(b'unverified synthetic history')
        prior=m._read()
        try:
            restore(m,historic,archive,old,confirmed=True)
        except LifecycleError as exc:
            assert exc.code=='external_history_rescue_only' and m._read()==prior
        else:
            raise AssertionError('ambiguous history accepted')
        marker.rename(root/'synthetic-marker')
        protected=restore(m,historic,archive,old,confirmed=True)
        assert verify_snapshot(protected,profile)['storage']['schema']==2


if __name__=='__main__':
    archive = Path(sys.argv[1]).resolve(strict=True)
    if len(sys.argv)==2:
        run(archive)
    else:
        child(archive,sys.argv[2],Path(sys.argv[3]))
