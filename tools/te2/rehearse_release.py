"""Offline only. Exercise signed-off 0.17 PYZ and locally frozen helper entry points.
Never execute an installed desktop image, access a real profile or use the public mutex.
Pass --components <staging tree under build/> to include the local desktop payload.
Default runs simulate the declarations. With --runtime-sha256 <digest> as the last
argument, require real staging metadata and run only the pinned local stdio helper.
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
        if name in self.pyz.toc and (name.startswith('desktop_calendar') or name=='backend'
                                     or (repo/(name+'.py')).is_file()):
            return importlib.util.spec_from_loader(name,self,is_package=self.pyz.toc[name][0]==1)

    def create_module(self,spec):
        return None

    def exec_module(self,module):
        # The executable contains these modules. Use the actual container for
        # provenance hashing instead of inventing a non-existent .py file.
        module.__file__ = str(self.image)
        exec(self.pyz.extract(module.__name__),module.__dict__)

    def script(self,name):
        ns = dict(__name__='offline_entry',__file__=str(self.image))
        exec(marshal.loads(self.archive.extract(name)),ns)
        return ns


RUNTIME = Path('_internal/CalendarRuntime/CalendarRuntime.exe')


def run(archive, components=None, runtime_sha=None):
    assert sha(archive)=='2ce7bc1a8755647e5aef945f8a9138b1dd43dec21f1073aa8d8c7dcb7ae4b9fa'
    base.mkdir(parents=True, exist_ok=True)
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
            extra = [] if components is None else ['--components',str(components)]
            if runtime_sha:
                extra.extend(['--runtime-sha256',runtime_sha])
            subprocess.run([sys.executable,'-B',__file__,str(archive),phase,tmp,*extra],
                           env=env,check=True,timeout=100)
            print(phase,'OK',flush=True)


def review_desktop_upgrade(manager, loader=None):
    """Drive the private startup protocol on the profile created by the old PYZ."""
    from io import BytesIO
    if loader is None:
        with patch.object(sys, 'path', [str(repo/'experiments/windows-shell'), *sys.path]):
            from product_backend import serve_desktop
    else:
        # Exercise embedded code through the private source harness. Never opt
        # an actual frozen process into fixture mode or launch the desktop.
        serve_desktop = loader.script('product_backend')['serve_desktop']
        assert sys.modules['backend'].__loader__ is loader
    state = manager._read()
    source = manager.root/state['database']
    original = sha(source)
    for approve in (False, True):
        stream = BytesIO(b'upgrade-time-v2\n' if approve else b'cancel\n')
        output = BytesIO()
        serve_desktop(stream, output, isolated_directory=manager.root,
                      zone='Asia/Shanghai', review_upgrade=True)
        review, admission = map(json.loads,output.getvalue().splitlines())
        assert review['method']=='storage.timeReview' and Path(review['params']['source'])==source
        assert admission['id']==0 and sha(source)==original
        if approve:
            assert admission['result'] is True and manager._read()['epoch']!=state['epoch']
        else:
            assert admission['error']['message']=='migration_cancelled' and manager._read()==state


def review_runtime(manager, executable, expected_hash):
    """Start the exact staged helper on this run's synthetic data. Never launch Electron."""
    root = manager.root.parents[1]
    assert root.parent == base and manager.root == root/'APPDATA/DesktopCalendar'
    assert executable.resolve(strict=True) == root/'install/DesktopCalendar'/RUNTIME
    assert sha(executable) == expected_hash
    before = manager._read()
    source = manager.root/before['database']
    original = sha(source)
    assert before['identity']['schema'] == 1
    assert not (manager.root/'ai-assistant').exists()
    env = dict(os.environ, APPDATA=str(manager.root.parent), DESKTOP_CALENDAR_BRIEF_ZONE='Asia/Shanghai')
    for key in ('USERPROFILE','APPDATA','LOCALAPPDATA','TEMP','TMP'):
        assert Path(env[key]).resolve(strict=True).parent == root
    def exchange(answer):
        body = answer + b''.join((json.dumps(dict(jsonrpc='2.0', id=i, method=method, params=params))+'\n').encode()
                                 for i,(method,params) in enumerate([
                                     ('hello',{'version':1}),('settingsState',{}),('shutdown',{})],1))
        proc = subprocess.run([str(executable),'--desktop-stdio'], input=body, capture_output=True,
                              cwd=executable.parent, env=env, timeout=45, check=True,
                              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        messages = [json.loads(line) for line in proc.stdout.splitlines()]
        assert sha(source) == original and messages
        if answer:
            review = messages.pop(0)
            assert review.get('method') == 'storage.timeReview', review.get('error')
            assert Path(review['params']['source']) == source
        if answer == b'cancel\n':
            assert len(messages)==1 and messages[0]['id']==0
            assert messages[0]['error']['message']=='migration_cancelled' and manager._read()==before
            return
        replies = [msg for msg in messages if 'id' in msg]
        assert [msg['id'] for msg in replies]==[0,1,2,3], [msg.get('error') for msg in replies]
        assert replies[0]['result'] is True and all('result' in msg for msg in replies)
        hello = replies[1]['result']
        assert hello['contract']==2 and hello['storage']=='sqlite' and hello['zone']=='Asia/Shanghai'
        assert 'reminders' in replies[2]['result']
        assert replies[2]['result']['remote']['qqQueryOnly'] is True
        return hello['cursor']['epoch']
    exchange(b'cancel\n')
    epoch = exchange(b'upgrade-time-v2\n')
    assert epoch != before['epoch'] and manager._read()['epoch']==epoch
    assert exchange(b'')==epoch
    print('Packaged Runtime: decline, approve, settings, restart OK',flush=True)


def component_files(folder):
    assert folder.is_relative_to(repo/'build') and folder != repo/'build'
    for name in ('DesktopCalendar.exe', 'DesktopCalendarUpdater.exe', 'DesktopCalendarRepair.exe',
                 '_internal/CalendarRuntime/CalendarRuntime.exe', 'dcal/dcal.exe',
                 'resources/app/calendar/dist/index.html'):
        assert (folder/name).is_file(), name
    metadata = {'app-version.txt', 'storage-capabilities.json', 'storage-transition.json'}
    for path in sorted(folder.rglob('*')):
        assert not path.is_symlink() and not path.is_junction() and path.resolve().is_relative_to(folder)
        if path.is_file() and path.relative_to(folder).as_posix() not in metadata:
            assert path.suffix.lower() not in ('.sqlite3','.dcalbackup','.dpapi')
            yield path.relative_to(folder)


def child(archive,phase,root,components=None,runtime_sha=None):
    assert root.parent==base and Path(os.environ['APPDATA']).parent==root
    tempfile.tempdir = str(root/'TEMP')
    profile = root/'APPDATA/DesktopCalendar'
    install = root/'install/DesktopCalendar'
    old = root/'old/DesktopCalendar'
    package = root/'qa.zip'
    helpers = components or base/'dist'
    if phase=='package':
        from desktop_calendar.updates.update_storage_guard import check_directory, release_metadata
        with zipfile.ZipFile(package,'x') as z:
            if components:
                for rel in component_files(components):
                    z.write(components/rel,'DesktopCalendar/'+rel.as_posix())
            else:
                for name in ('DesktopCalendarRepair.exe','DesktopCalendarUpdater.exe'):
                    z.write(helpers/name,'DesktopCalendar/'+name)
                z.writestr('DesktopCalendar/DesktopCalendar.exe',b'inert QA boundary - never launch')
                z.writestr('DesktopCalendar/_internal/qa.txt',b'fixture')
                z.writestr('DesktopCalendar/resources/app/calendar/dist/assets/qa.js',b'// synthetic')
            if runtime_sha:
                assert check_directory(components,time_schema=True)=='0.18.0'
            for name,content in release_metadata('0.18.0').items():
                if runtime_sha:
                    z.write(components/name,'DesktopCalendar/'+name)
                else:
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
            assert sha(staged)==sha(helpers/'DesktopCalendarUpdater.exe')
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
            assert sha(staged)==sha(helpers/'DesktopCalendarUpdater.exe')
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
        assert (install/'app-version.txt').read_text().strip()=='0.18.0'
        if runtime_sha:
            for name in ('app-version.txt','storage-capabilities.json','storage-transition.json'):
                assert sha(install/name)==sha(components/name)
        assets = 'resources/app/calendar/dist/assets'
        expected = {p.name for p in (components/assets).iterdir()} if components else {'qa.js'}
        assert expected and {p.name for p in (install/assets).iterdir()}==expected
        if components:
            for rel in component_files(components):
                assert sha(install/rel)==sha(components/rel), rel
        return
    loader = None
    if components and phase=='convert' and not runtime_sha:
        loader = Frozen(install/'_internal/CalendarRuntime/CalendarRuntime.exe')
        sys.meta_path.insert(0,loader)
    from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle
    from desktop_calendar.storage.upgrade_snapshot import verify_snapshot
    from desktop_calendar.storage.calendar_sqlite_backup import read_container
    from desktop_storage_startup import open_time_storage, StartupOptions
    m=StorageLifecycle(profile,isolated=True)
    docs = {d.name:verify_snapshot(d,profile) for d in (profile/'upgrade-snapshots').glob('v1-*')}
    historic, = [name for name,d in docs.items() if d['purpose']=='update' and d['storage']['schema']==1]
    assert docs[historic]['target']['sha256']==sha(package)
    formats = {read_container(p,allow_time=True)[0]['format_version'] for p in (profile/'backups').iterdir()}
    if phase=='convert':
        assert formats=={2}
        if runtime_sha:
            review_runtime(m,install/RUNTIME,runtime_sha)
        else:
            review_desktop_upgrade(m, loader)
        if loader:
            assert sys.modules['desktop_calendar.time_runtime'].__loader__ is loader
        with open_time_storage(StartupOptions(profile),None) as r:
            assert r.get_event('sample').fields['title']=='synthetic'
    else:
        assert phase=='restore' and formats=={2,3}
        from desktop_calendar.updates import update_state
        from desktop_calendar.storage.offline_downgrade import restore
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
    components = runtime_sha = None
    if sys.argv[-2]=='--runtime-sha256':
        runtime_sha = sys.argv[-1]
        assert len(runtime_sha)==64
        del sys.argv[-2:]
    if sys.argv[-2]=='--components':
        components = Path(sys.argv[-1]).resolve(strict=True)
        assert components.is_relative_to(repo/'build') and components != repo/'build'
        del sys.argv[-2:]
    if runtime_sha:
        assert components and sha(components/RUNTIME)==runtime_sha
    if len(sys.argv)==2:
        run(archive,components,runtime_sha)
    else:
        child(archive,sys.argv[2],Path(sys.argv[3]),components,runtime_sha)
