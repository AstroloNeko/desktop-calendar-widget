import json
import unittest
from datetime import timedelta
from unittest.mock import patch

import test_time_runtime as fixture


class SettingsTests(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp
    runtime = fixture.RuntimeTests.runtime
    add = fixture.RuntimeTests.add

    def save(self, rt, method='saveReminders', **values):
        return rt.request(method,dict(version=rt.request('settingsState',{})['version'],
                                      payload=json.dumps(values)))

    def test_layout_does_not_invalidate_editor_and_survives_restart(self):
        with self.runtime() as rt:
            cursor = self.add(rt)
            rt.request('setDisplay',dict(mode='week',cursor=cursor))
            rt.request('setSidebar',dict(open='no',width='326',cursor=cursor))
            self.assertEqual(rt.request('health',{})['cursor'],cursor)
            self.save(rt,'saveAppearance',theme='modern',appearance_mode='dark',agenda_open=False)
            self.assertTrue(rt.request('undo',dict(operation='undo-settings',cursor=rt.request('health',{})['cursor']))['changed'])
        with self.runtime() as rt:
            view = rt.request('workspaceState',{})
            self.assertEqual((view['mode'],view['opened'],view['width']),('week',False,326))
            self.assertEqual(rt.request('appearanceState',{})['appearance_mode'],'dark')
            self.assertFalse(rt.request('compactInfo',{})['agendaOpen'])
            self.assertNotIn('task',rt.records)

    def test_config_and_rules_round_trip(self):
        with self.runtime() as rt:
            self.add(rt)
            rule = rt.records['task'].rule
            version = rt.request('settingsState',{})['version']
            old = rt.plans['task']
            state = self.save(rt,private=True,time='08:30',brief=dict(enabled=True,time='08:15'))
            self.assertNotEqual(version,state['version'])
            self.assertNotIn('events',state['reminders'])
            self.assertEqual(rt.plans['task'],old)
            with self.assertRaises(ValueError):
                rt.request('saveReminders',dict(version=version,payload='{"private":false}'))
            self.assertIn('brief.windows',rt.snapshot['ledger']['config_cutovers'])
        with self.runtime() as rt:
            self.assertEqual(rt.records['task'].rule,rule)
            self.assertEqual(rt.request('settingsState',{})['reminders'],state['reminders'])
            result = rt.request('briefPreview',dict(slot='morning',payload='{"brief":{},"private":false}'))
            self.assertTrue(result['private'])

    def test_defaults_move_untimed_without_replaying_claim(self):
        with self.runtime() as rt:
            rt.request('create',dict(cursor=rt.request('health',{})['cursor'],operation='untimed-test',
                                     date='2027-01-01',title='Synthetic'))
            key, = set(rt.records)-{'old'}
            self.save(rt,time='08:00')
            self.assertEqual(rt.plans[key].instant.astimezone(rt.zone).hour,8)
            now = rt.plans[key].instant+timedelta(minutes=3)
            rt.reminder_tick(now)
            self.assertEqual([x.event_id for x in self.sent].count(key),1)
            with patch('desktop_calendar.reminders.time_settings.datetime') as clock:
                clock.now.return_value = now
                self.save(rt,time='08:02')
            self.assertEqual(rt.reminder_tick(now),())
        with self.runtime() as rt:
            self.assertEqual(rt.reminder_tick(now),())

    def test_v1_marker_survives_clock_change_and_reopen(self):
        marker = 'dated:reminder:2027-01-01T09:00'
        manager = fixture.StorageLifecycle(self.root,isolated=True)
        with manager.lease():
            store = fixture.Store(manager.update_source()[0])
            with fixture.closing(store.repository):
                item = fixture.Event('dated','Synthetic','2027-01-01T00:00',has_time=False)
                store._commit_fields(events=[item],notified={marker},operation_id='seed-dated')
        now = fixture.datetime.fromisoformat('2027-01-01T01:15:00+00:00')
        with patch('desktop_calendar.reminders.time_settings.datetime') as clock:
            clock.now.return_value = now
            with self.runtime() as rt:
                self.assertEqual(rt.reminder_tick(now),())
                self.save(rt,time='09:10')
                self.assertEqual(rt.reminder_tick(now),())
            with self.runtime() as rt:
                self.assertIn(marker,rt.snapshot['notified'])
                self.assertEqual(rt.reminder_tick(now),())
                self.save(rt,time='09:30')
                self.assertEqual(rt.reminder_tick(now),())
                later = now+timedelta(minutes=15)
                self.assertEqual(rt.reminder_tick(later),(rt.plans['dated'].key,))
            with self.runtime() as rt:
                self.assertEqual(rt.reminder_tick(later),())
        self.assertEqual([t.event_id for t in self.sent],['dated'])

    def check_cutover(self, field):
        with self.runtime() as rt:
            self.add(rt)
            when = rt.plans['task'].instant
            self.save(rt,**{field:False})
            if field=='enabled':
                self.assertNotIn('task',rt.plans)
            with patch('desktop_calendar.reminders.time_settings.datetime') as clock:
                clock.now.return_value = when+timedelta(microseconds=1)
                self.save(rt,**{field:True})
            self.assertIn('task',rt.plans)
        with self.runtime() as rt:
            self.assertEqual(rt.reminder_tick(when+timedelta(minutes=1)),())
            self.assertNotIn(rt.plans['task'].key,rt.snapshot['ledger'].get('deliveries',{}))

    def test_channel_cutover(self):
        self.check_cutover('windows')

    def test_default_cutover(self):
        self.check_cutover('enabled')

    def test_unknown_kept_and_future_still_delivered(self):
        with self.runtime(submit=lambda t:None) as rt:
            self.add(rt)
            when = rt.plans['task'].instant
            key = rt.plans['task'].key
            self.assertIn(key,rt.reminder_tick(when))
            self.save(rt,private=True,brief=dict(time='08:27'))
            self.assertEqual(rt.snapshot['ledger']['deliveries'][key]['status'],'unknown')
            self.assertEqual(rt.reminder_tick(when),())
            self.assertGreater(rt.plans['old'].instant,when)
        with self.runtime() as rt:
            self.assertEqual(rt.reminder_tick(when),())
            self.assertIn(rt.plans['old'].key,rt.reminder_tick(rt.plans['old'].instant))

    def test_wall_clock_changes_validate_before_commit(self):
        with fixture.TimeRuntime.open(fixture.StartupOptions(self.root),lambda _:True,
                                      zone='America/New_York',notify=self.changes.append) as rt:
            for day,clock,reason in [('2027-03-14','02:30','nonexistent_time'),
                                     ('2027-11-07','01:30','ambiguous_time')]:
                rt.request('create',dict(cursor=rt.request('health',{})['cursor'],operation='create-'+day,
                                         date=day,title='Synthetic'))
                before = rt.repo.read_calendar_snapshot(scheduling=True)
                with self.assertRaisesRegex(ValueError,reason):
                    self.save(rt,time=clock)
                self.assertEqual(before,rt.repo.read_calendar_snapshot(scheduling=True))

    def test_refuse_invalid_and_rollback_both_rows(self):
        with self.runtime() as rt:
            before = rt.repo.read_calendar_snapshot(scheduling=True)
            for patch_data in [dict(qq=True),dict(brief=dict(qq=True)),dict(time='25:00'),
                               dict(enabled=1),dict(events={}),dict(authorized=True)]:
                with self.assertRaises(ValueError):
                    self.save(rt,**patch_data)
            with self.assertRaises(ValueError):
                self.save(rt,'saveAppearance',api_key='synthetic')
            with patch.object(rt.repo,'_commit',side_effect=OSError('injected')):
                with self.assertRaises(OSError):
                    self.save(rt,enabled=False,private=True)
            self.assertEqual(before,rt.repo.read_calendar_snapshot(scheduling=True))
            self.assertFalse(self.changes)
