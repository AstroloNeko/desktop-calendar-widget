"""Old startup/installer compatibility oracle, not a migration implementation."""
from pathlib import Path
import os,sys,json,sqlite3,tempfile,shutil
from contextlib import closing
base=Path(__file__).resolve().parents[2]/'build/te0'
base.mkdir(parents=True, exist_ok=True)
sys.path.insert(0,str(base.parents[1]))
assert not sys.flags.optimize
with tempfile.TemporaryDirectory(dir=base) as folder:
    tmp=Path(folder)
    for env in ['APPDATA','LOCALAPPDATA','TEMP','TMP','USERPROFILE']:
        d=tmp/env;d.mkdir();os.environ[env]=str(d)
    tempfile.tempdir=os.environ['TEMP']
    from calendar_core import DATA_DIR,Store
    from desktop_storage_startup import open_desktop_storage
    from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle,LifecycleError,inspect_database,digest
    from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository
    from desktop_calendar.storage.release_evidence import verify_package
    from desktop_calendar.storage.upgrade_snapshot import release_identity
    assert DATA_DIR==tmp/'APPDATA/DesktopCalendar'
    m=StorageLifecycle(DATA_DIR,existing_only=True)
    with m.lease():
        db=DATA_DIR/('calendar-'+'1'*32+'.sqlite3')
        st=Store(db,repository_factory=SqliteCalendarRepository);st.repository.close()
        m.witness.write_bytes(b'Native SQLite profile initialization v1\n')
        initial=dict(format=1,epoch='1'*32,operation='initialize',state='ACTIVE',database=db.name,identity=inspect_database(db))
        m._write(initial)
    session=open_desktop_storage();session.close()
    old=digest(db)
    for stage in ['reserved','candidate','validated','placed','active-v2']:
        with m.lease():
            target=DATA_DIR/('calendar-'+'2'*32+'.sqlite3')
            scratch=DATA_DIR/'trial.db'
            if stage=='candidate':
                shutil.copyfile(db,scratch)
                with closing(sqlite3.connect(scratch)) as c:c.execute('pragma user_version=2')
            if stage=='placed':scratch.rename(target)
            guard=dict(format=1,state='RECOVERY_REQUIRED',operation='schema_upgrade',step=stage)
            if stage=='active-v2':
                guard=dict(initial,operation='schema_upgrade',database=target.name,epoch='2'*32,identity=dict(initial['identity'],schema=2))
            m._write(guard)
        for read in [open_desktop_storage,m.update_source]:
            try:read()
            except LifecycleError as e:assert ('database_schema' if stage=='active-v2' else 'recovery_required' if read==open_desktop_storage else '拒绝更新') in str(e),e
            else:raise AssertionError(stage)
        assert m._read()==guard and digest(db)==old
        print(stage,'v0.17 startup & installer denied, original intact')
    rc=next((base.parent/'ie8/71d6ab5/build/phase5').glob('rc-*/release/DesktopCalendar-win64.zip'))
    identity=release_identity(rc.parents[1]/'dist/DesktopCalendar')
    assert identity['version']=='0.17.0' and identity['components']
    try:verify_package(rc,identity)
    except LifecycleError:print('v0.17 source rejected by existing v0.15-only downgrade allowlist')
    else:raise AssertionError
