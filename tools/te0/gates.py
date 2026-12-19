"""Run py -3 -B tools/te0/gates.py from repo root. No installed client or real profile."""
from pathlib import Path
from contextlib import closing
import hashlib,sys,os,tempfile,json,sqlite3,zipfile,shutil
from datetime import date
base=Path(__file__).resolve().parents[2]/'build/te0'
base.mkdir(parents=True, exist_ok=True)
sys.path.insert(0,str(base.parents[1]))
assert not sys.flags.optimize
def run(tmp):
    for key in ['APPDATA','LOCALAPPDATA','USERPROFILE','TEMP','TMP']:
        p=tmp/key;p.mkdir();os.environ[key]=str(p)
    tempfile.tempdir=os.environ['TEMP']
    from calendar_core import Store,Event,DATA_DIR
    from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle, LifecycleError,inspect_database,digest
    from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository
    from desktop_calendar.storage.upgrade_snapshot import create_snapshot,verify_snapshot
    from desktop_calendar.storage.calendar_sqlite_backup import create_sqlite_backup,read_container
    from desktop_calendar.updates.update_storage_guard import capabilities,check_directory
    from desktop_calendar.updates.update_payload import stage_verified_updater,PayloadError
    from desktop_calendar.reminders.reminder_engine import _plan_for_event,normalize_config
    from event_commands import EventCommandHistory
    from desktop_calendar.bridge_projection import CalendarProjection
    assert DATA_DIR==tmp/'APPDATA/DesktopCalendar'
    m=StorageLifecycle(DATA_DIR,existing_only=True)
    with m.lease():
        state=m._initialize_desktop()
        db,active=m.update_source();assert active
        st=Store(db,repository_factory=SqliteCalendarRepository)
        try:
            hist=EventCommandHistory(st)
            ev=Event('te0','work','2026-12-18T14:00',duration_days=3,skip_non_working_days=True,end_as_ddl=True)
            hist.commit(hist.preview_upsert(ev),operation_id='te0-add')
            rec=st.repository.receipt('te0-add');assert rec and rec['changed']
            def plan():
                return _plan_for_event(st,st.event_by_id('te0'),normalize_config({}),{'minutes':60},preview=True)
            a=plan();assert str(a.when)=='2026-12-22 13:00:00'
            proj=CalendarProjection()
            cur=lambda i:dict(seq=i,epoch=state['epoch'],session='t',revision={'session':'t'})
            day=date(2026,12,18)
            proj.query(st,day,cur(1))
            ch=hist.update('te0',due='2026-12-18T15:00')
            delta=proj.query(st,day,cur(2),identifier='te0',change=ch)
            assert not delta.get('reload') and delta['metrics']['expansions']==1
            assert proj.query(st,day,dict(cur(3),epoch='other'),identifier='te0',change=ch)['reload']
            b=plan();assert a.key!=b.key
            hist.undo();assert plan()==a
            hist.redo();assert plan()==b
            hist.undo();assert plan()==a
            assert st.repository.receipt('te0-add')==rec
            print('v1 plan',a.when,'edit',b.when,'undo/redo key, receipt, epoch guard OK; patch',delta['metrics'])
        finally:st.repository.close()
    z=base.parent/'ie8/71d6ab5/build/phase5/rc-83dc479877354cc5b9dd901b5c895376/release/DesktopCalendar-win64.zip'
    assert digest(z)=='2ce7bc1a8755647e5aef945f8a9138b1dd43dec21f1073aa8d8c7dcb7ae4b9fa'
    with zipfile.ZipFile(z) as f:
        updater=f.read('DesktopCalendar/DesktopCalendarUpdater.exe')
    exe=stage_verified_updater(z)
    assert exe.read_bytes()==updater
    print('real v0.17 zip verified, staged updater byte-identical (never executed)')
    v='0.18.0'
    src=tmp/'DesktopCalendar';src.mkdir()
    (src/'app-version.txt').write_text(v,encoding='ascii')
    (src/'storage-transition.json').write_text('{"from":[1],"target":2}',encoding='ascii')
    for schemas,extra,ok in [([1],False,True),([1,2],False,False),([2],False,False),([1],True,False)]:
        doc=dict(capabilities(v),sqlite_schemas=schemas)
        if extra:doc['target']=2
        (src/'storage-capabilities.json').write_text(json.dumps(doc))
        arch=tmp/'fixture.zip'
        with zipfile.ZipFile(arch,'w') as f:
            for path in src.iterdir():f.write(path,'DesktopCalendar/'+path.name)
            for name in ['DesktopCalendar.exe','_internal/fixture']:f.writestr('DesktopCalendar/'+name,b'test')
            f.writestr('DesktopCalendar/DesktopCalendarUpdater.exe',updater)
        try:assert stage_verified_updater(arch).read_bytes()==updater
        except PayloadError:assert not ok
        else:assert ok
        try:check_directory(src)
        except LifecycleError:assert not ok
        else:assert ok
        print('fixture stage + directory',schemas,'extra',extra,'allowed',ok)
    with m.lease() as lease:
        snap=create_snapshot(m,lease,'update')
        assert verify_snapshot(snap,m.root)['storage']['epoch']==state['epoch']
        bak=tmp/'regular.zip';create_sqlite_backup(db,bak)
        meta,payload,kind=read_container(bak);assert kind=='sqlite'
        candidate=tmp/'copy.db';candidate.write_bytes(payload)
        assert inspect_database(candidate)==inspect_database(db)
        before=digest(db)
        def verify(c):
            assert c.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
            assert not c.execute('PRAGMA foreign_key_check').fetchall()
            assert c.execute('SELECT due FROM events WHERE id=?',('te0',)).fetchone()[0]==ev.due
            assert c.execute('SELECT request_hash FROM operation_receipts WHERE operation_id=?',('te0-add',)).fetchone()[0]==rec['request_hash']
        with closing(sqlite3.connect(candidate)) as c:
            verify(c)
            for stop in [1,2,3,None]:
                try:
                    c.execute('BEGIN IMMEDIATE')
                    for i,sql in enumerate(['CREATE TABLE te0(id TEXT PRIMARY KEY, kind TEXT NOT NULL)',"INSERT INTO te0 SELECT id,'legacy' FROM events",'PRAGMA user_version=2'],1):
                        c.execute(sql)
                        if i==stop:raise InterruptedError
                    c.commit()
                except InterruptedError:
                    c.rollback()
                    assert c.execute('PRAGMA user_version').fetchone()==(1,)
                    assert not c.execute("SELECT 1 FROM sqlite_master WHERE name='te0'").fetchone()
                verify(c)
                if stop:
                    trial=tmp/'old-extra.db'
                    with closing(sqlite3.connect(trial)) as t:
                        c.backup(t);t.execute('create table te0(x)')
                    try:inspect_database(trial)
                    except LifecycleError as err:assert 'unexpected_database_tables' in str(err)
                    else:raise AssertionError
        try:inspect_database(candidate)
        except LifecycleError as e:assert 'database_schema' in str(e)
        else:raise AssertionError
        assert digest(db)==before and m.update_source()==(db,True)
        print('v1 snapshot + Format2, 3 candidate SQL rollback points, v1 extra table & v2 rejection, source unchanged OK')
with tempfile.TemporaryDirectory(dir=base) as temp:run(Path(temp))
