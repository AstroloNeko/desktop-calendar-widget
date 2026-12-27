"""Product stdio and the active-only time owner, with disposable SQLite fixtures."""
from contextlib import closing
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

from desktop_calendar import weather
from desktop_calendar.storage.calendar_storage_lifecycle import LifecycleError, digest
from desktop_calendar.time_runtime import TimeRuntime
from desktop_storage_startup import StartupOptions
import test_time_runtime as fixture
import test_weather as weather_fixture

with patch.object(sys, 'path', [str(Path(__file__).resolve().parents[1]/'experiments/windows-shell'), *sys.path]):
    import backend
    import product_backend


class DesktopOwnerTests(unittest.TestCase):
    setUp = fixture.RuntimeTests.setUp
    runtime = fixture.RuntimeTests.runtime
    weather_call = weather_fixture.WeatherTests.call

    def serve(self, source, output):
        product_backend.serve_desktop(source, output, isolated_directory=self.root, zone='Asia/Shanghai')

    @patch('version.__version__', '0.17.0')
    def test_frozen_entry_stays_on_existing_startup_path(self):
        source, output = io.BytesIO(), io.BytesIO()
        exe = self.root.parent/'test.exe'
        with patch.object(sys, 'frozen', True, create=True), patch.object(sys, '_MEIPASS', str(exe.parent), create=True), \
                patch.object(product_backend, 'WindowsNotificationBackend') as native, patch.object(product_backend, 'serve') as run:
            with self.assertRaisesRegex(ValueError, 'isolated_copy_required'):
                self.serve(source, output)
            for option in ('time_delivery', 'time_protection', 'time_chat'):
                with self.subTest(option=option), self.assertRaisesRegex(ValueError, 'invalid_desktop_startup'):
                    product_backend.serve_desktop(source, output, executable=exe, **{option:object()})
            native.assert_not_called()
            run.assert_not_called()
            product_backend.serve_desktop(source, output, executable=exe)
            run.assert_called_once_with(None, source, output, notification_backend=native.return_value)
            native.return_value.close.assert_called_once()
        with self.assertRaisesRegex(ValueError, 'isolated_copy_required'):
            backend.serve(None, source, output, time_session=dict(confirm=None, zone='Asia/Shanghai'))

    def test_no_automatic_migration_recovery_or_fallback(self):
        manager = StartupOptions(self.root).manager()
        state = manager._read()
        original = self.root/state['database']
        before = digest(original)
        with patch.object(backend, 'BridgeRuntime') as old:
            with self.assertRaisesRegex(LifecycleError, 'time_authority'):
                self.serve(io.BytesIO(), io.BytesIO())
            self.assertEqual(manager._read(), state)

            def interrupt(step):
                if step == 'TIME_PLACED':
                    raise OSError('interrupted')
            with patch.object(manager, 'checkpoint', interrupt), self.assertRaisesRegex(OSError, 'interrupted'):
                manager.migrate_time(lambda _: True)
            pending = manager._read()
            self.assertEqual(pending['state'], 'RECOVERY_REQUIRED')
            with self.assertRaisesRegex(LifecycleError, 'time_authority'):
                self.serve(io.BytesIO(), io.BytesIO())
            self.assertEqual(manager._read(), pending)
            old.assert_not_called()
        self.assertEqual(digest(original), before)

    def test_single_owner_shell_settings_and_restart(self):
        with self.runtime() as seed:
            epoch = seed.request('health', {})['cursor']['epoch']
        output = io.BytesIO()
        geometry = {k:dict(x=-350, y=100, width=420, height=700) for k in ('compact', 'global')}
        prefs = dict(material='frosted', opacity=.75, global_pinned=True, window_mode='pinned',
                     assistant_hotkey='alt+ctrl+u', global_view_hotkey='Ctrl+Alt+Y')

        def reply(i):
            return next(r for r in map(json.loads, output.getvalue().splitlines()) if r.get('id') == i)

        def send(i, method, **params):
            return (json.dumps(dict(jsonrpc='2.0', id=i, method=method, params=params))+'\n').encode()

        def frames():
            yield send(1, 'hello', version=1)
            hello = reply(1)['result']
            self.assertEqual((hello['contract'], hello['zone'], hello['readOnly']), (2, 'Asia/Shanghai', False))
            self.assertEqual(hello['cursor']['epoch'], epoch)
            with self.assertRaisesRegex(LifecycleError, 'directory_busy'), StartupOptions(self.root).manager().lease():
                self.fail('second owner')
            yield send(2, 'subscribe')
            yield send(3, 'settingsState')
            patch_data = dict(version=reply(3)['result']['version'], payload=json.dumps(prefs))
            yield send(4, 'checkAppearance', **patch_data)
            yield send(5, 'saveAppearance', **patch_data)
            yield send(6, 'health')
            yield send(7, 'saveGeometry', geometry=geometry)
            yield send(8, 'saveGeometry', geometry={**geometry, 'compact': dict(geometry['compact'], width=0)})
            yield send(9, 'windowGeometry')
            yield send(10, 'health')
            yield send(11, 'storageReview', action='restore', path='ignored')
            yield send(12, 'weatherState')
            yield send(13, 'shutdown')
            self.fail('shutdown must terminate the session')

        source = Mock()
        source.readline.side_effect = frames()
        with patch.object(TimeRuntime, 'open', wraps=TimeRuntime.open) as opened, \
                patch.object(backend, 'BridgeRuntime') as old, patch.object(backend, 'Endpoint') as endpoint, \
                patch.object(backend, 'WeatherService') as service, patch.object(backend, 'AgentPanel') as assistant:
            self.serve(source, output)
            opened.assert_called_once()
            for disabled in (old, endpoint, service, assistant):
                disabled.assert_not_called()
        self.assertEqual(reply(1)['result']['cursor'], reply(2)['result']['cursor'])
        normalized = reply(4)['result']
        self.assertEqual(normalized['assistant_hotkey'], 'Ctrl+Alt+U')
        self.assertEqual(reply(5)['result']['appearance'], normalized)
        cursor = reply(6)['result']['cursor']
        self.assertTrue(reply(7)['result'])
        self.assertIn('error', reply(8))
        self.assertEqual(reply(9)['result'], geometry)
        self.assertEqual(reply(10)['result']['cursor'], cursor)
        self.assertEqual(reply(11)['error']['message'], 'unsupported_method')
        self.assertFalse(reply(12)['result']['enabled'])
        self.assertTrue(reply(13)['result']['stopped'])
        with TimeRuntime.open(StartupOptions(self.root), None, zone='Asia/Shanghai', notify=self.changes.append) as rt:
            self.assertEqual(rt.shell_preferences()['web_window_geometry'], geometry)
            self.assertEqual(rt.request('appearanceState', {}), normalized)
            self.assertEqual(rt.request('health', {})['cursor']['epoch'], epoch)
            with self.assertRaisesRegex(ValueError, 'stale_cursor'):
                rt.request('timeDelete', dict(eventId='old', confirm=True, operation='stale', cursor=cursor))
            self.assertIn('old', rt.records)

    def test_weather_preferences_stay_in_same_owner_and_generation(self):
        def transport(kind, params):
            self.assertEqual(kind, 'search')
            return dict(results=[weather_fixture.city('香港', 'PCLS')])

        def service(rt):
            return closing(weather.WeatherService(rt, lambda:None, isolated=True, transport=transport))

        with patch.object(weather, 'cache_path', return_value=self.root.parent/'cache'/'test.json'):
            with self.runtime() as rt, service(rt) as self.service:
                cursor = rt.request('health', {})['cursor']
                city = self.weather_call('weatherSearch', query='香港')[0]
                self.weather_call('saveWeather', choice=city['choice'])
                self.assertEqual(rt.request('health', {})['cursor'], cursor)
                self.assertEqual(rt.weather_profile()[2]['epoch'], cursor['epoch'])
                with self.assertRaisesRegex(ValueError, 'invalid_settings'):
                    rt.save_shell_preference('native_reminders', {})
            with self.runtime() as rt, service(rt) as self.service:
                self.assertTrue(self.weather_call('weatherState')['enabled'])
                rt.save_shell_preference('weather_v1', dict(rt.weather_profile()[2], epoch='previous'))
            with self.runtime() as rt, service(rt) as self.service:
                self.assertFalse(self.weather_call('weatherState')['enabled'])
