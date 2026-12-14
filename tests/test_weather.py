"""Isolated SQLite, fake provider, no live DNS or user location."""
import queue
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit
from urllib.error import HTTPError

from desktop_calendar import weather
from desktop_calendar.bridge_runtime import BridgeRuntime
from test_calendar_chat import ScriptedProvider
from test_calendar_runtime import EphemeralProtection


def city(name, code, lat=22.25, region=''):
    return dict(name=name, admin1=region, country_code='HK', feature_code=code, latitude=lat, longitude=114.169)


class WeatherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.now = 1800000000
        self.events = []
        self.signal = threading.Event()
        self.calls = []
        self.block = None
        self.error = None
        self.open()

    def open(self):
        self.runtime = BridgeRuntime(self.root/'profile', self.events.append, provider=ScriptedProvider([]),
                                     protector=EphemeralProtection())
        self.addCleanup(self.runtime.stop)
        with patch.object(weather, 'cache_path', return_value=self.root/'cache'/'current.json'):
            self.service = weather.WeatherService(self.runtime, self.signal.set, isolated=True,
                                                 transport=self.transport, clock=lambda:self.now)
        self.addCleanup(self.service.close)

    def transport(self, kind, params):
        self.calls.append((kind,params))
        if kind == 'search':
            return dict(results=[city('香港','PCLS'), city('香港','PPLC',22.278), city('深圳','PPL',24)])
        if self.block:
            self.block.wait(3)
        if self.error:
            raise self.error
        return dict(current=dict(time=self.now, temperature_2m=21.8, weather_code=2, is_day=1))

    def call(self, method, **p):
        q = queue.Queue()
        if method != 'weatherState':
            p.setdefault('version', self.service.version)
        self.service.submit(method, p, lambda result,error:q.put((result,error)))
        result, error = q.get(timeout=2)
        self.assertIsNone(error)
        return result

    def enable(self, i=0):
        choices = self.call('weatherSearch',query='香港')
        self.assertEqual(len(choices),2)
        self.assertNotIn('latitude',str(choices))
        self.call('saveWeather',choice=choices[i]['choice'])
        self.signal.clear()

    def refresh(self):
        self.signal.clear()
        self.call('weatherRefresh')
        self.assertTrue(self.signal.wait(2))
        return self.call('weatherState')

    def test_opt_in_and_stale_choice(self):
        self.assertEqual(self.call('weatherRefresh')['status'],'disabled')
        self.assertFalse(self.calls)
        before = self.service.version
        with self.assertRaises(ValueError):
            self.call('saveWeather',choice='fake')
        with self.assertRaises(ValueError):
            self.call('weatherSearch',query=' ',url='invalid')
        self.enable()
        with self.assertRaisesRegex(ValueError,'weather_stale'):
            self.call('weatherRefresh',version=before)
        self.assertEqual(self.events[-1]['type'],'presentation')
        self.assertEqual(len(self.calls),1)

    def test_cache_restart_ttl_corruption_and_disable(self):
        self.enable()
        cursor = self.runtime.cursor()
        count = len(self.events)
        state = self.refresh()
        self.assertEqual(state['temperature'],22)
        self.assertEqual(state['condition'],'partly_cloudy')
        self.assertNotIn('longitude',str(state))
        self.assertEqual(self.calls[-1][1]['latitude'],22.28)
        self.assertEqual(cursor,self.runtime.cursor())
        self.assertEqual(count,len(self.events))
        self.service.close()
        self.runtime.stop()
        self.open()
        self.assertTrue(self.call('weatherRefresh')['visible'])
        self.assertEqual(len(self.calls),2)
        self.now += 1801
        self.assertFalse(self.call('weatherState')['visible'])
        self.refresh()
        self.service.path.write_bytes(b'bad')
        self.service.close()
        self.runtime.stop()
        self.open()
        self.assertEqual(self.call('weatherState')['status'],'due')
        self.refresh()
        self.call('saveWeather',choice='')
        self.assertFalse(self.service.path.exists())
        self.assertFalse(self.call('weatherState')['enabled'])

    def test_network_does_not_block_calendar_or_overwrite_new_city(self):
        self.enable()
        self.block = threading.Event()
        self.addCleanup(self.block.set)
        for _ in range(3):
            self.assertEqual(self.call('weatherRefresh')['status'],'loading')
        self.runtime.request('create',dict(cursor=self.runtime.cursor(),date='2026-12-15',
                                          operation='weather-test',title='local'))
        self.assertEqual(len(self.runtime.request('day',dict(date='2026-12-15'))['items']),1)
        self.now += 3
        self.enable(1)
        self.block.set()
        self.assertTrue(self.signal.wait(2))
        self.assertEqual(len(self.calls),3)
        self.assertFalse(self.service.path.exists())
        self.assertEqual(self.call('weatherState')['city'],'深圳')

    def test_timeout_quarantines_late_result(self):
        self.enable()
        self.block = threading.Event()
        self.addCleanup(self.block.set)
        with patch.object(weather,'TIMEOUT',0.05):
            self.assertEqual(self.refresh()['retryAfter'],300)
        self.call('saveWeather',choice='')
        self.signal.clear()
        self.block.set()
        self.assertFalse(self.signal.wait(.1))
        self.assertFalse(self.service.path.exists())

    def test_backoff_and_retry_after(self):
        self.enable()
        self.error = TimeoutError()
        for delay in [300,900,1800,3600]:
            self.assertEqual(self.refresh()['retryAfter'],delay)
            self.assertEqual(self.call('weatherRefresh')['status'],'offline')
            self.now += delay
        self.assertEqual(len(self.calls),5)
        self.error = HTTPError('test',429,'test',{'Retry-After':'7200'},None)
        self.assertEqual(self.refresh()['retryAfter'],7200)

    def test_restore_requires_new_consent(self):
        self.enable()
        self.refresh()
        manager = self.runtime.storage_session.manager
        self.service.close()
        self.runtime.stop()
        backup = self.root/'backup.dcalbackup'
        manager.backup(backup)
        with patch('desktop_calendar.assistant.llm_provider.UserProtection',return_value=EphemeralProtection()):
            manager.restore(backup,authorize_replacement=True,reminder_replay_reviewed=True)
        self.open()
        self.assertEqual(self.call('weatherRefresh')['status'],'disabled')
        self.assertEqual(len(self.calls),2)

    def test_invalid_upstream_values(self):
        for item in [{'temperature_2m':float('nan')},{'time':1},{'weather_code':True},{'is_day':2}]:
            raw = self.transport('forecast',{})
            raw['current'].update(item)
            with self.assertRaises(ValueError):
                weather.normalize(raw,self.now)
        self.assertIsNone(weather.NoRedirect().redirect_request())

    def test_endpoint_and_privacy_boundary(self):
        self.enable()
        self.refresh()
        _, params = self.calls[-1]
        with patch.object(weather,'build_opener') as factory:
            response = MagicMock(status=200)
            factory.return_value.open.return_value.__enter__.return_value = response
            response.read.return_value = b'{}'
            weather.fetch('forecast', params)
            args, kwargs = factory.return_value.open.call_args
            url = urlsplit(args[0])
            self.assertEqual((url.scheme,url.netloc,url.path),('https','api.open-meteo.com','/v1/forecast'))
            self.assertEqual(parse_qs(url.query),dict(latitude=['22.28'],longitude=['114.17'],
                             current=['temperature_2m,weather_code,is_day'],timeformat=['unixtime']))
            self.assertEqual(kwargs['timeout'],10)
            response.read.return_value = b' '*65537
            with self.assertRaises(ValueError):
                weather.fetch('forecast', params)
        self.assertFalse(weather.saved_city(dict(self.service.city, latitude=22.281234)))

    def test_close_discards_inflight_result(self):
        self.enable()
        self.block = threading.Event()
        self.addCleanup(self.block.set)
        self.call('weatherRefresh')
        self.service.close()
        self.block.set()
        self.assertFalse(self.signal.wait(.1))
        self.assertFalse(self.service.path.exists())
