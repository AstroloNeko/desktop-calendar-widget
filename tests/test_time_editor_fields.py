"""C5-C desktop edits on a synthetic upgrade, through the real serial owner."""
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
import unittest
from unittest.mock import patch

import test_time_runtime as fixture
from test_time_editor import timed
from desktop_calendar.time_contract import decode_timing


def details(**kw):
    return {**dict(categoryId=None, colorMode='override', color='#204060', notes='第一行\n第二行'), **kw}


def meeting(**kw):
    return {**timed('2091-01-02T08:30','2091-01-02T10:00'), 'deadline':dict(mode='none'), **kw}


def cursor(rt):
    return rt.request('subscribe',{})['cursor']


def read(rt, key):
    return rt.request('timeEditorRead',dict(cursor=cursor(rt),eventId=key))


def save(rt, data, op, key=None, **options):
    return rt.request('timeEditorSave',dict(eventId=key,draft=data,cursor=cursor(rt),operation=op,**options))


class EditorFields(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp
    runtime = fixture.RuntimeTests.runtime

    def category(self):
        manager = fixture.StorageLifecycle(self.root, isolated=True)
        with manager.lease():
            store = fixture.Store(self.root/manager._read()['database'])
            with closing(store.repository):
                return store.create_category('合成', '#225588')

    def test_create_edit_details_rule_receipt_undo_redo_restart(self):
        cat = self.category()
        meta = details(categoryId=cat.id,color=cat.color,colorMode='inherit')
        rule = dict(mode='zoned',anchor='start',minutes=15)
        with self.runtime() as rt:
            self.assertEqual(read(rt,None)['categories'],[dict(id=cat.id,name=cat.name,color=cat.color)])
            saved = save(rt,meeting(details=meta,reminder=rule),'add')
            key = saved['eventId']
            before = rt.records[key]
            self.assertEqual(read(rt,key)['details'],meta)
            self.assertEqual(read(rt,key)['reminder'],rule)
            self.assertEqual(before.rule['blockId'],before.timing['blocks'][0]['blockId'])
            self.assertEqual(rt.plans[key].instant.isoformat(),'2091-01-02T00:15:00+00:00')
            self.assertEqual(rt.repo.receipt('add')['committed_revision'],saved['committedRevision'])
            update = dict(read(rt,key)['draft'],details=details(),reminder=dict(mode='off'))
            save(rt,update,'change',key)
            after = rt.records[key]
            self.assertEqual(read(rt,key)['details'],details())
            self.assertEqual(before.timing,after.timing)
            self.assertNotIn(key,rt.plans)
            rt.request('timeUndo',dict(cursor=cursor(rt),target='change',operation='undo'))
            self.assertEqual(rt.records[key],before)
            self.assertIn(key,rt.plans)
            rt.request('timeRedo',dict(cursor=cursor(rt),target='change',operation='redo'))
            self.assertEqual(len(self.changes),4)
        with self.runtime() as rt:
            self.assertEqual(rt.records[key],after)
            self.assertNotIn(key,rt.plans)

    def test_legacy_metadata_only_preserves_format_rule_and_delivery(self):
        cat = self.category()
        with self.runtime() as rt:
            before = rt.records['old']
            prior = rt.plans['old']
            rt.reminder_tick(prior.instant)
            meta = details(categoryId=cat.id,color=cat.color,colorMode='inherit')
            save(rt,dict(read(rt,'old')['draft'],details=meta),'edit','old')
            self.assertTrue(read(rt,'old')['legacy'])
            self.assertEqual(read(rt,'old')['details'],meta)
            self.assertEqual(rt.records['old'].rule,before.rule)
            self.assertEqual(rt.plans['old'],prior)
            self.assertFalse(rt.reminder_tick(prior.instant))
            self.assertEqual(len(self.sent),1)

    def test_workdays_and_linked_clock_follow_leave_without_rewriting_anchor(self):
        placement = dict(kind='date',startDate='2027-04-28',workdayCount=2)
        rule = dict(mode='zoned',anchor='deadline',minutes=10)
        data = meeting(placement=placement,deadline=dict(mode='linked_end',time='16:00',zone='Asia/Shanghai'),
                       reminder=rule)
        with self.runtime() as rt:
            key = save(rt,data,'work')['eventId']
            self.assertEqual(read(rt,key)['draft']['placement'],placement)
            original = rt.records[key]
            prior = rt.plans[key]
            rt.request('setDayStatus',dict(date='2027-04-29',end='2027-04-29',status='leave',
                                          cursor=cursor(rt),operation='leave'))
            self.assertEqual(rt.records[key],original)
            self.assertEqual((rt.plans[key].instant-prior.instant).total_seconds(),86400)
            view = rt.request('timeEditorPreview',dict(cursor=cursor(rt),eventId=key,draft=data))
            self.assertEqual(view['workdays'],dict(first='2027-04-28',last='2027-04-30'))
            self.assertNotIn('date',read(rt,key)['draft']['deadline'])
            save(rt,dict(data,details=details()),'notes',key)
            self.assertEqual(rt.records[key].timing,original.timing)
        with self.runtime() as rt:
            self.assertEqual(rt.plans[key].instant.isoformat(),'2027-04-30T07:50:00+00:00')

    def test_legacy_workdays_keep_requested_start_convert_and_restore(self):
        with self.runtime() as rt:
            old = rt.records['old']
            work = replace(old,fields=dict(old.fields,skip_non_working_days=True,due='2027-04-28T14:00'))
            rt.apply({'old':work},cursor=cursor(rt),operation='seed-workdays')
            rt.request('setDayStatus',dict(date='2027-04-28',end='2027-04-28',status='holiday',
                                          cursor=cursor(rt),operation='holiday'))
            data = read(rt,'old')['draft']
            self.assertEqual(data['placement'],dict(kind='date',startDate='2027-04-28',workdayCount=2))
            prior = rt.plans['old']
            data['estimateMinutes']=45
            save(rt,data,'convert','old',convertLegacy=True)
            current = rt.records['old']
            self.assertEqual(current.timing['anchor'],data['placement'])
            self.assertEqual(rt.plans['old'].key,prior.key)
            self.assertEqual(str(decode_timing(current.timing,is_workday=rt.policy.is_workday).deadline_date),
                             '2027-04-30')
            rt.request('timeUndo',dict(cursor=cursor(rt),target='convert',operation='undo'))
            self.assertEqual(rt.records['old'],work)

    def test_legacy_workdays_metadata_keeps_original_clock_and_plan(self):
        with self.runtime() as rt:
            old = rt.records['old']
            work = replace(old,fields=dict(old.fields,skip_non_working_days=True,
                                           due='2027-04-28T14:00',end_as_ddl=False))
            rt.apply({'old':work},cursor=cursor(rt),operation='seed-clock')
            before = rt.plans['old']
            view = read(rt,'old')
            place = view['draft']['placement']
            self.assertEqual(place['startAt'],dict(local='2027-04-28T14:00',zone='Asia/Shanghai'))
            save(rt,dict(view['draft'],title='合成测试',details=details()),'annotate','old')
            self.assertTrue(read(rt,'old')['legacy'])
            self.assertEqual(rt.records['old'].fields['due'],work.fields['due'])
            self.assertEqual(rt.records['old'].fields['notes'],details()['notes'])
            self.assertEqual(rt.plans['old'],before)
            with self.assertRaisesRegex(ValueError,'workday_clock_unsupported'):
                save(rt,dict(view['draft'],estimateMinutes=60),'unsupported','old',convertLegacy=True)
            self.assertIsNone(rt.repo.receipt('unsupported'))
            self.assertEqual(rt.plans['old'],before)

    def test_workday_count_is_typed_even_when_old_value_equals_one(self):
        with self.runtime() as rt:
            placement = dict(kind='date',startDate='2027-04-28',workdayCount=1)
            key = save(rt,meeting(placement=placement),'one')['eventId']
            with self.assertRaisesRegex(ValueError,'invalid_workday_count'):
                save(rt,meeting(placement=dict(placement,workdayCount=True)),'bool',key)
            self.assertIsNone(rt.repo.receipt('bool'))
            self.assertEqual(read(rt,key)['draft']['placement'],placement)

    def test_legacy_override_requires_conscious_replacement(self):
        with self.runtime() as rt:
            old = replace(rt.records['old'],rule=dict(mode='relative',minutes=30,explicit=True))
            rt.apply({'old':old},cursor=cursor(rt),operation='seed-override')
            view = read(rt,'old')
            self.assertTrue(view['reminder']['custom'])
            absolute = dict(mode='zoned',anchor='absolute',at=dict(local='2091-01-01T11:00',zone='UTC'))
            data = dict(view['draft'],reminder=absolute)
            with self.assertRaisesRegex(ValueError,'explicit_conversion_required'):
                save(rt,data,'unsafe','old')
            self.assertIsNone(rt.repo.receipt('unsafe'))
            save(rt,data,'change','old',convertLegacy=True)
            self.assertEqual(read(rt,'old')['reminder'],absolute)
            self.assertEqual(rt.plans['old'].instant.isoformat(),'2091-01-01T11:00:00+00:00')
            rt.request('timeUndo',dict(cursor=cursor(rt),target='change',operation='undo'))
            self.assertEqual(rt.records['old'],old)

    def test_disabled_legacy_can_set_date_rule_without_inventing_a_prior_claim(self):
        with self.runtime() as rt:
            old = replace(rt.records['old'],rule=dict(mode='off'))
            rt.apply({'old':old},cursor=cursor(rt),operation='disable')
            rule = dict(mode='zoned',anchor='deadline',days=1,time='16:45',zone='Asia/Shanghai')
            save(rt,dict(read(rt,'old')['draft'],reminder=rule),'enable','old',convertLegacy=True)
            self.assertEqual(rt.plans['old'].instant.isoformat(),'2027-01-01T08:45:00+00:00')
            self.assertNotIn('old',rt.snapshot['ledger'].get('legacyTriggers',{}))

    def test_invalid_details_clocks_and_forged_identities_have_no_receipt(self):
        cat = self.category()
        data = [
            meeting(details=details(categoryId='deleted')),meeting(details=details(color='red')),
            meeting(details=details(colorMode='inherit',categoryId=cat.id)),
            meeting(details=details(notes='bad\0note')),meeting(details=details(done=True)),
            meeting(placement=dict(kind='date',startDate='2027-01-01',workdayCount=True)),
            meeting(placement=dict(kind='date',startDate='2027-01-01',workdayCount=2,endDate='2027-01-03')),
            meeting(reminder=dict(mode='zoned',anchor='start',minutes=-1)),
            meeting(reminder=dict(mode='zoned',anchor='block',blockId='forged',minutes=5)),
            meeting(reminder=dict(mode='zoned',anchor='deadline',minutes=0)),
            meeting(reminder=dict(mode='zoned',anchor='start',days=0,time='24:00',zone='UTC')),
            meeting(reminder=dict(mode='zoned',anchor='start',minutes=True)),
            meeting(reminder=dict(mode='zoned',anchor='absolute',
                                  at=dict(local='2027-03-14T02:30',zone='America/New_York'))),
            meeting(reminder=dict(mode='off',explicit=True)),meeting(reminder=None)]
        with self.runtime() as rt:
            before = rt.repo.read_calendar_snapshot(scheduling=True)
            for i,draft in enumerate(data):
                op = 'invalid'+str(i)
                with self.subTest(i=i), self.assertRaises(ValueError):
                    save(rt,draft,op)
                self.assertIsNone(rt.repo.receipt(op))
            self.assertEqual(rt.repo.read_calendar_snapshot(scheduling=True),before)
            self.assertFalse(self.changes)

    def test_explicit_past_alarm_rolls_back_together_and_never_backfills(self):
        data = meeting(reminder=dict(mode='zoned',anchor='absolute',
                                     at=dict(local='2019-06-10T09:00',zone='UTC')))
        with self.runtime() as rt:
            before = rt.repo.read_calendar_snapshot(scheduling=True)
            with patch.object(rt.repo,'_commit',side_effect=OSError),self.assertRaises(OSError):
                save(rt,data,'failure')
            self.assertEqual(rt.repo.read_calendar_snapshot(scheduling=True),before)
            self.assertIsNone(rt.repo.receipt('failure'))
            key = save(rt,data,'past')['eventId']
            plan = rt.plans[key]
            self.assertEqual(rt.snapshot['ledger']['deliveries'][plan.key]['status'],'expired')
            self.assertFalse(rt.reminder_tick(plan.instant))
        with self.runtime() as rt:
            self.assertFalse(rt.reminder_tick(plan.instant))

    def test_rule_change_same_instant_cannot_replay_unknown_send(self):
        with self.runtime(lambda t: self.sent.append(t) or None) as rt:
            data = meeting(reminder=dict(mode='zoned',anchor='start',minutes=15))
            key = save(rt,data,'first')['eventId']
            original = rt.plans[key]
            rt.reminder_tick(original.instant)
            claim = deepcopy(rt.snapshot['ledger']['deliveries'][original.key])
            self.assertEqual(claim['status'],'unknown')
            other = dict(mode='zoned',anchor='absolute',at=dict(local='2091-01-02T00:15',zone='UTC'))
            save(rt,dict(data,reminder=other),'switch',key)
            self.assertEqual(rt.plans[key].instant,original.instant)
            self.assertFalse(rt.reminder_tick(original.instant))
            rt.request('timeUndo',dict(cursor=cursor(rt),target='switch',operation='undo'))
            self.assertEqual(rt.snapshot['ledger']['deliveries'][original.key],claim)
            self.assertFalse(rt.reminder_tick(original.instant))
            self.assertEqual(len(self.sent),1)
