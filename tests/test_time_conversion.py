"""Only disposable, isolated v1 profiles. No startup or activation of v2."""
from contextlib import closing
from dataclasses import replace
from datetime import date
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from calendar_core import Event, EventCategory, RoutineItem, Store
from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle, LifecycleError, digest, inspect_database
from desktop_calendar.storage import time_conversion as conversion, sqlite_schema_v2 as schema
from desktop_calendar.time_contract import TimeContractError
from tools.te2.schema_probe import GOLD, compare, snapshot


class ConversionTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.manager = StorageLifecycle(Path(tmp)/'synthetic', isolated=True)
        self.lease = self.enterContext(self.manager.lease())
        self.state = self.manager._initialize_desktop()
        self.path, active = self.manager.update_source()
        self.assertTrue(active)
        self.source = conversion.preview(self.manager,self.lease)

    def build(self):
        return conversion.convert(self.manager,self.lease,approved_source=self.source)

    def unchanged(self):
        self.assertEqual(conversion.preview(self.manager,self.lease), self.source)
        self.assertEqual(self.state, self.manager._read())

    def test_v017_equivalence_wal_and_reopen(self):
        gold = json.loads(GOLD.read_text(encoding='utf8'))
        self.assertEqual(len(gold),10)
        with closing(sqlite3.connect(self.path)) as reader:
            reader.execute('BEGIN')
            reader.execute('SELECT * FROM events').fetchall()
            store = Store(self.path)
            try:
                events = [Event(id=k,title=k,created_at='2026-01-01T00:00:00',**v['source'])
                          for k,v in gold.items()]
                events.append(Event('extra','legacy span','2026-12-18T17:34:56',event_type='ddl',
                                    skip_non_working_days=True,duration_days=3,category_id='lab',
                                    snooze_until='2026-12-24T18:00'))
                store._commit_fields(events=events,categories=[EventCategory('lab','Lab')],
                                     routines=[RoutineItem('h','habit',created_on='2026-12-01',
                                                           habit_done=['2026-12-12'])],
                                     notified={gold['last']['reminder'][2]},operation_id='seed')
                store.set_date_status(date(2026,12,21),'leave')
                store.set_date_status(date(2026,12,22),'holiday')
                store.repository.commit_memo('memoCreate',dict(content='fixture',operation='a'*32,
                                             epoch=self.state['epoch'],expectedRevision=0))
            finally:
                store.repository.close()
            self.assertGreater(Path(str(self.path)+'-wal').stat().st_size,0)
            self.source = conversion.preview(self.manager,self.lease)
            before = digest(self.path)
            result = self.build()
            self.assertEqual(before,digest(self.path))
            self.unchanged()
        with closing(sqlite3.connect(result.path)) as db, closing(sqlite3.connect(self.path)) as src:
            compare(db,result.path,gold)
            tables = snapshot(db)
            for name,rows in snapshot(src).items():
                if name=='events':
                    self.assertEqual(rows,sorted((r[:-3] for r in tables[name]),key=repr))
                elif name!='schema_migrations':
                    self.assertEqual(rows,tables[name],name)
        conversion.verify_candidate(self.manager,self.lease,result)
        with self.assertRaisesRegex(LifecycleError,'database_schema'):
            inspect_database(result.path)

    def test_repeated_build_never_replaces_candidate(self):
        a,b = self.build(),self.build()
        self.assertNotEqual(a.path,b.path)
        conversion.verify_candidate(self.manager,self.lease,a)
        self.unchanged()

    def test_identical_candidate_substitution(self):
        result = self.build()
        original = result.path.rename(result.path.with_suffix('.original'))
        result.path.write_bytes(original.read_bytes())
        with self.assertRaisesRegex(LifecycleError,'conversion_candidate_changed'):
            conversion.verify_candidate(self.manager,self.lease,result)
        self.unchanged()

    def test_abrupt_exit_leaves_only_inactive_staging(self):
        # A new interpreter acquires its own lease. No fault hooks in product startup.
        child = """
import os, sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from desktop_calendar.storage.calendar_storage_lifecycle import StorageLifecycle
from desktop_calendar.storage.time_conversion import preview,convert
def stop(name):
    if name == sys.argv[3]:
        os._exit(73)
manager = StorageLifecycle(Path(sys.argv[2]), isolated=True, checkpoint=stop)
with manager.lease() as lease:
    convert(manager,lease,approved_source=preview(manager,lease))
"""
        self.lease.__exit__(None,None,None)
        for phase in ('before_commit','reopen'):
            run = subprocess.run([sys.executable,'-I','-B','-c',child,str(GOLD.parents[2]),
                                  str(self.manager.root),phase],timeout=25)
            self.assertEqual(run.returncode,73)
            with self.manager.lease() as lease:
                self.assertEqual(conversion.preview(self.manager,lease),self.source)
        self.lease = self.enterContext(self.manager.lease())
        self.assertEqual(len(list(self.manager.root.glob('time-stage-*'))),2)
        self.build()
        self.unchanged()

    def test_stale_memo_without_revision_change(self):
        store = Store(self.path)
        try:
            store.repository.commit_memo('memoCreate',dict(content='fixture',operation='a'*32,
                                         epoch=self.state['epoch'],expectedRevision=0))
        finally:
            store.repository.close()
        self.assertEqual(self.source.revision,inspect_database(self.path)['revision'])
        with self.assertRaisesRegex(LifecycleError,'conversion_changed'):
            self.build()

    def test_lease_and_authority(self):
        with self.assertRaisesRegex(LifecycleError,'conversion_lease'):
            conversion.preview(self.manager,self.manager.lease())
        with self.assertRaisesRegex(LifecycleError,'directory_busy'):
            with self.manager.lease():
                self.fail()
        self.source = replace(self.source,epoch='0'*32)
        with self.assertRaisesRegex(LifecycleError,'conversion_changed'):
            self.build()
        self.manager.witness.write_bytes(b'invalid')
        with self.assertRaises(LifecycleError):
            self.build()

    def test_unsupported_layout(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('CREATE INDEX unexpected ON events(title)')
        with self.assertRaisesRegex(LifecycleError,'conversion_schema'):
            self.build()

    def test_stage_faults(self):
        for phase in ('snapshot','schema','events','before_commit','reopen'):
            def fail(name):
                if name==phase:
                    raise InterruptedError(name)
            self.manager.checkpoint = fail
            with self.subTest(phase=phase), self.assertRaisesRegex(InterruptedError,phase):
                self.build()
            self.unchanged()
        self.manager.checkpoint = lambda _:None
        self.build()
        self.unchanged()

    def test_space_and_access(self):
        with patch.object(conversion,'shutil') as disk:
            disk.disk_usage.return_value.free = 0
            with self.assertRaisesRegex(LifecycleError,'conversion_space'):
                self.build()
        with patch.object(conversion,'_copy',side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                self.build()
        self.unchanged()

    def test_snapshot_and_candidate_tampering(self):
        a = self.build()
        with closing(sqlite3.connect(a.path)) as db:
            db.execute("UPDATE calendars SET revision=revision+1")
            db.commit()
        with self.assertRaisesRegex(LifecycleError,'conversion_mismatch'):
            conversion.verify_candidate(self.manager,self.lease,replace(a,sha256=digest(a.path)))
        b = self.build()
        (b.snapshot/'manifest.json').write_bytes(b'{}')
        with self.assertRaises(LifecycleError):
            conversion.verify_candidate(self.manager,self.lease,b)
        self.unchanged()

    def test_source_changed_after_snapshot(self):
        def change(name):
            if name=='reopen':
                with closing(sqlite3.connect(self.path)) as db:
                    db.execute("UPDATE calendars SET revision=revision+1")
                    db.commit()
        self.manager.checkpoint = change
        with self.assertRaisesRegex(LifecycleError,'conversion_changed'):
            self.build()
        self.assertEqual(self.manager.update_source(),(self.path,True))


class SchemaTests(unittest.TestCase):
    def test_frozen_layout(self):
        # Detect implicit v2 drift from future edits to shared v1 DDL.
        for version, expected in (
            (1,'8984290c374a8052eb09e0590c3fdf3551023ee6d50b9174a1477800f3b2401b'),
            (2,'e507132bd9d22952d94eb5bd35d678c66a1807eda63923a22b8e209330ee5b79'),
        ):
            raw = json.dumps(schema.layout(version),separators=(',',':')).encode()
            self.assertEqual(hashlib.sha256(raw).hexdigest(),expected)

    def test_parent_discriminator_block_and_exception_keys(self):
        db = self.enterContext(closing(sqlite3.connect(':memory:')))
        db.execute('PRAGMA foreign_keys=ON')
        for sql in schema.statements():
            db.execute(sql)
        db.execute("INSERT INTO calendars VALUES('c','test','local-naive',0)")
        header = '{"contract":2,"anchor":null,"deadline":null,"estimateMinutes":null}'
        db.execute("""INSERT INTO events(calendar_id,id,title,color,event_type,notes,done,
                   created_at,color_mode,order_key,revision,time_version,timing_json,tz_rules)
                   VALUES('c','e','demo','#123456','general','',0,'2026-01-01','override',0,0,2,?,?)""",
                   (header,schema.TZ_RULES))
        a = '{"local":"2027-01-01T23:30","zone":"UTC"}'
        b = '{"local":"2027-01-02T00:30","zone":"UTC"}'
        db.execute("""INSERT INTO time_blocks VALUES('c','e',2,'a',0,1798846200,1798849800,?,?,'busy')""",(a,b))
        rows = db.execute('SELECT ordinal,block_id,start_wall,end_wall,availability,start_utc,end_utc FROM time_blocks')
        self.assertEqual(schema.read_timing(header,schema.TZ_RULES,rows).blocks[0].block_id,'a')
        db.execute("INSERT INTO time_series VALUES('c','s','e',2,1,'{}')")
        db.execute("INSERT INTO time_exceptions VALUES('c','s','o','orig',1,NULL,NULL,NULL)")
        for sql in ("UPDATE events SET due='2027-01-01'", "UPDATE events SET timing_json='{\"blocks\":[]}'",
                    "UPDATE events SET time_version=1", "UPDATE time_blocks SET end_utc=start_utc",
                    "UPDATE time_blocks SET event_id='other'", "UPDATE time_blocks SET availability='bad'",
                    "INSERT INTO time_blocks SELECT * FROM time_blocks",
                    "INSERT INTO time_exceptions VALUES('c','s','new','orig',1,NULL,NULL,NULL)",
                    "UPDATE time_exceptions SET cancelled=0", "DELETE FROM events"):
            with self.subTest(sql=sql),self.assertRaises(sqlite3.IntegrityError):
                db.execute(sql)

    def test_native_time_validation(self):
        header = '{"contract":2,"anchor":null,"deadline":null,"estimateMinutes":null}'
        a = '{"local":"2027-01-01T23:30","zone":"UTC"}'
        b = '{"local":"2027-01-02T00:30","zone":"UTC"}'
        row = (0,'a',a,b,'busy',1798846200,1798849800)
        timing = schema.read_timing(header,schema.TZ_RULES,[row])
        self.assertEqual(len(timing.blocks),1)
        for text,rules,rows in [(header,'old',[row]), (header,schema.TZ_RULES,[]),
                                (header,schema.TZ_RULES,[row[:-1]+(0,)]),
                                (header,schema.TZ_RULES,[row,row]),
                                ('{"anchor":null,'+header[1:],schema.TZ_RULES,[row])]:
            with self.assertRaises(TimeContractError):
                schema.read_timing(text,rules,rows)
