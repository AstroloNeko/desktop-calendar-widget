"""Opt-in city weather. No location lookup, calendar access or network on construction."""
from email.utils import parsedate_to_datetime
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
from threading import RLock, Thread, Timer
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler
from uuid import uuid4


KEY = 'weather_v1'
TTL = 1800
TIMEOUT = 10
LIMIT = 16384
CONDITIONS = {
    'clear': (0,), 'mostly_clear': (1,), 'partly_cloudy': (2,), 'overcast': (3,),
    'fog': (45, 48), 'drizzle': (51, 53, 55), 'freezing_rain': (56, 57, 66, 67),
    'rain': (61, 63, 65), 'snow': (71, 73, 75, 77, 85, 86),
    'showers': (80, 81, 82), 'thunderstorm': (95, 96, 99),
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(kind, params):
    endpoint = {'search': 'https://geocoding-api.open-meteo.com/v1/search',
                'forecast': 'https://api.open-meteo.com/v1/forecast'}[kind]
    with build_opener(NoRedirect()).open(endpoint + '?' + urlencode(params), timeout=TIMEOUT) as response:
        data = response.read(65537)
        if response.status != 200 or len(data) > 65536:
            raise ValueError()
        return json.loads(data.decode('utf8'))


def number(value, limit):
    return type(value) in (int, float) and abs(value) <= limit


def label(value):
    return isinstance(value, str) and 0 < len(value) <= 64 and value.isprintable() and value.strip()


def city_valid(city):
    return (isinstance(city, dict) and label(city.get('name'))
            and number(city.get('latitude'), 90) and number(city.get('longitude'), 180))


def saved_city(city):
    # Never promote an arbitrary imported preference into a precise location request.
    return (city_valid(city) and set(city) == {'name','region','country','latitude','longitude'}
            and all(city[k] == '' or label(city[k]) for k in ('region','country'))
            and all(city[k] == round(city[k], 2) for k in ('latitude','longitude')))


def candidates(data):
    ranks = ['PPLC', 'PPLA', 'PPLA2', 'PPLA3', 'PPLA4', 'PPL', 'PCLS']
    rows = data.get('results', [])
    if not isinstance(rows, list) or data.get('error'):
        raise ValueError()
    result = []
    for code in ranks:
        for row in rows:
            if not city_valid(row) or row.get('feature_code') != code:
                continue
            region = row.get('admin1')
            country = row.get('country_code')
            city = dict(name=row['name'], region=region.split(' or ')[0] if label(region) else '',
                        country=country if label(country) else '',
                        latitude=round(row['latitude'], 2), longitude=round(row['longitude'], 2))
            if any(all(old[k] == city[k] for k in ('name','country','region'))
                   and abs(old['latitude']-city['latitude']) < .1
                   and abs(old['longitude']-city['longitude']) < .1 for old in result):
                continue
            result.append(city)
    return result[:5]


def normalize(data, now):
    row = data['current']
    temp, day, code = row['temperature_2m'], row['is_day'], row['weather_code']
    observed = row['time']
    if not (number(temp, 100) and type(day) is int and day in (0, 1)
            and type(code) is int and type(observed) is int and -900 <= now-observed <= 3600):
        raise ValueError()
    condition = next(k for k, codes in CONDITIONS.items() if code in codes)
    return dict(temperature=round(temp), condition=condition, isDay=bool(day), observedAt=observed)


def cache_path(root, isolated):
    base = Path(tempfile.gettempdir() if isolated else os.environ.get('LOCALAPPDATA') or tempfile.gettempdir())
    profile = hashlib.sha256(os.fsencode(os.path.normcase(str(root.resolve())))).hexdigest()
    return base/'DesktopCalendarWeather'/profile/'current.json'


class WeatherService:
    """Only the frame reader writes settings. Workers publish detached results under a generation fence."""
    def __init__(self, runtime, changed, *, isolated, transport=fetch, clock=time.time):
        self.runtime, self.changed, self.transport, self.clock = runtime, changed, transport, clock
        self.lock = RLock()
        self.closed = False
        self.jobs = {}
        self.choices = {}
        self.version = uuid4().hex
        self.retry = self.search_after = self.failures = 0
        self.current = self.city = None
        self.path = cache_path(runtime.storage_session.manager.root, isolated)
        self.epoch = runtime.storage_session.state['epoch']
        config = runtime.executor(lambda: runtime._store.settings.get(KEY))
        # Restoring/importing a profile must not silently authorize a new network request.
        if isinstance(config, dict) and config.get('epoch') == self.epoch and saved_city(config.get('city')):
            self.city = config['city']
            self._load()

    def _identity(self):
        return hashlib.sha256(json.dumps([self.epoch, self.city], sort_keys=True).encode()).hexdigest()

    def _load(self):
        try:
            with self.path.open('rb') as stream:
                raw = stream.read(LIMIT+1)
            if len(raw) > LIMIT:
                return
            cache = json.loads(raw)
            now, stamp = self.clock(), cache['at']
            if cache['key'] == self._identity() and 0 <= now-stamp < TTL:
                self.current = normalize(cache, stamp)
                self.retry = stamp + TTL
        except (OSError, ValueError, KeyError, TypeError, StopIteration, RecursionError, OverflowError):
            pass

    def _cache(self, data=None):
        try:
            if data is None:
                self.path.unlink(missing_ok=True)
                return
            raw = json.dumps(dict(key=self._identity(), at=self.clock(), current={
                k:data['current'][k] for k in ('time','temperature_2m','weather_code','is_day')})).encode()
            if len(raw) > LIMIT:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            out = tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False)
            try:
                with out:
                    out.write(raw)
                os.replace(out.name, self.path)
            finally:
                Path(out.name).unlink(missing_ok=True)
        except OSError:
            pass  # Disposable cache. Never turn a disk error into a calendar failure.

    def state(self):
        with self.lock:
            remaining = max(0, math.ceil(self.retry-self.clock()))
            if self.current and remaining > TTL:  # Clock moved backwards.
                self.current = None
                self.retry = remaining = 0
            visible = bool(self.current and remaining)
            status = ('disabled' if not self.city else 'ready' if visible else
                      'offline' if remaining else 'loading' if 'forecast' in self.jobs else 'due')
            return dict(version=self.version, enabled=bool(self.city), visible=visible, status=status,
                        city=self.city['name'] if self.city else '', retryAfter=remaining,
                        **(self.current if visible else {}))

    def _save(self, choice):
        if choice and choice not in self.choices:
            raise ValueError('weather_invalid_choice')
        city = self.choices.get(choice)
        def persist():
            self.runtime._presentation = True
            self.runtime._store.save_preferences({KEY:dict(city=city, epoch=self.epoch) if city else {}})
        try:
            self.runtime._call(persist)
        except Exception:
            # Never keep authorizing traffic after a possibly committed opt-out.
            self.city = self.current = None
            self.version = uuid4().hex
            self.choices.clear()
            self._cache()
            self.changed()
            raise ValueError('execution_uncertain') from None
        self.version, self.city = uuid4().hex, city
        self.choices.clear()
        self.current = None
        self.retry = self.failures = 0
        self._cache()
        self.changed()
        return self.state()

    def submit(self, method, p, reply):
        with self.lock:
            if method == 'weatherState' and not p:
                return reply(self.state(), None)
            if p.get('version') != self.version:
                raise ValueError('weather_stale')
            if method == 'saveWeather' and set(p) == {'version','choice'} and isinstance(p['choice'], str):
                return reply(self._save(p['choice']), None)
            now = self.clock()
            if method == 'weatherSearch' and set(p) == {'version','query'} and label(p['query']):
                if now < self.search_after or 'search' in self.jobs:
                    raise ValueError('weather_busy')
                self.search_after = now + 2
                self.choices.clear()
                self._start('search', dict(name=p['query'].strip(), count=10, language='zh', format='json'), reply)
            elif method == 'weatherRefresh' and set(p) == {'version'}:
                if self.city and now >= self.retry and 'forecast' not in self.jobs:
                    self._start('forecast', dict(latitude=self.city['latitude'], longitude=self.city['longitude'],
                                current='temperature_2m,weather_code,is_day', timeformat='unixtime'), None)
                reply(self.state(), None)
            else:
                raise ValueError('invalid_params')

    def _start(self, kind, params, reply):
        version = self.version
        # A socket timeout alone cannot bound DNS or slow trickle responses. Keep
        # a timed-out worker's slot until it exits; never accumulate stuck threads.
        def finish(data=None, wait=0, timeout=False):
            with self.lock:
                if self.closed or self.jobs.get(kind) is not timer:
                    if not timeout and not self.closed and kind in self.jobs and self.jobs[kind] is None:
                        self.jobs.pop(kind, None)
                        if not reply and self.city and self.clock() >= self.retry:
                            self.changed()
                    return
                timer.cancel()
                if timeout:
                    self.jobs[kind] = None
                else:
                    del self.jobs[kind]
                if version != self.version:
                    if reply:
                        reply(None, 'weather_stale')
                    else:
                        self.changed()
                    return
                if reply:
                    self.search_after = max(self.search_after, self.clock()+wait)
                    if not isinstance(data, list):
                        return reply(None, 'weather_search_failed')
                    self.choices = {uuid4().hex:c for c in data}
                    return reply([dict(choice=k, name=c['name'], region=c['region'], country=c['country'])
                                  for k,c in self.choices.items()], None)
                if data:
                    self.current, raw = data
                    self._cache(raw)
                    self.failures, delay = 0, TTL
                else:
                    self.current = None
                    self._cache()
                    delay = max(wait, (300,900,1800,3600)[min(3,self.failures)])
                    self.failures += 1
                self.retry = self.clock()+delay
                self.changed()

        def run():
            try:
                raw = self.transport(kind, params)
                data = candidates(raw) if reply else (normalize(raw, self.clock()), raw)
            except HTTPError as exc:
                value = exc.headers.get('Retry-After','') if exc.headers else ''
                exc.close()
                try:
                    wait = int(value) if value.isdecimal() and len(value)<=8 else max(
                        0, math.ceil(parsedate_to_datetime(value).timestamp()-self.clock()))
                except (ValueError, TypeError, OverflowError, OSError):
                    wait = 3600 if exc.code == 429 else 0
                finish(wait=wait)
            except Exception:
                finish()
            else:
                finish(data)
        timer = Timer(TIMEOUT, finish, kwargs={'timeout':True})
        timer.daemon = True
        self.jobs[kind] = timer
        timer.start()
        Thread(target=run, name='weather-'+kind, daemon=True).start()

    def close(self):
        with self.lock:
            self.closed = True
            for timer in self.jobs.values():
                if timer:
                    timer.cancel()
            self.jobs.clear()
            self.choices.clear()
