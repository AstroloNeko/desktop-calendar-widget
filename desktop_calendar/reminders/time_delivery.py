"""Desktop time owner delivery loop. Only explicitly injected offline channels for now."""
from contextlib import contextmanager
from datetime import timedelta, timezone
import json
from uuid import uuid4
import logging
from queue import Empty
from threading import Event, Thread

from .notification_model import BRIEF_SLOTS, Notice
from .reminder_engine import CATCHUP, SNOOZES, notification_arguments
from .time_actions import activate
from .time_qq import EventOutbox, notice_kind
from .time_summary import BriefOwner, scheduled
from ..time_contract import _check, _shape


class TimeDelivery:
    def __init__(self, windows, *, clock, qq=None):
        self.windows = windows
        self.qq = qq
        self.clock = clock
        self.claims = {}
        self.tests = {}
        self.stop = Event()
        self.on_open = lambda action: None

    @contextmanager
    def running(self, owner):
        if owner.isolated_root is None or owner.submit or owner.briefs or self.stop.is_set():
            raise ValueError('isolated_delivery_required')
        self.owner = owner
        owner.briefs = BriefOwner(owner, self.windows, self.qq)
        self.outbox = EventOutbox(owner)
        owner.submit = self.submit
        worker = Thread(target=self._run, name='time-reminders', daemon=True)
        worker.start()
        try:
            yield self
        finally:
            self.stop.set()
            worker.join()
            try:
                try:
                    if self.qq:
                        self.qq.close()
                        # The QQ sender posts its receipt after submit returns. Wait
                        # outside the owner thread, never hold the lease indefinitely.
                        sender = getattr(self.qq, 'thread', None)
                        if isinstance(sender, Thread):
                            sender.join(timeout=2)
                finally:
                    self.windows.close()
                # Collect already returned receipts, never dispatch at shutdown.
                owner.executor(self._tick)
            finally:
                owner.submit = owner.briefs = None
                self.claims.clear()

    def _run(self):
        while not self.stop.is_set():
            try:
                self.tick()
            except Exception:
                logging.exception('Isolated time delivery tick failed')
            self.stop.wait(2)

    def submit(self, trigger):
        # Called by the serial executor only after the unknown claim commits.
        owner = self.owner
        record = owner.snapshot['ledger']['deliveries'][trigger.key]
        proof = record['windowsRetries'][-1] if record.get('windowsRetries') else record
        attempt = proof['attempts']
        when = trigger.instant.astimezone(owner.zone).replace(tzinfo=None)
        expires = (trigger.instant + CATCHUP).astimezone(owner.zone).replace(tzinfo=None)
        kind = notice_kind(owner, trigger)
        notice = Notice(trigger.key, kind, when, expires, (), event_id=trigger.event_id, attempt=attempt)
        self.claims[trigger.key, attempt] = trigger, proof.copy()
        private = owner.snapshot['config'].get('private', False) is not False
        text = '你有一项日程需要处理' if private else owner.records[trigger.event_id].fields['title']
        # Keep privacy cancellation in the same registry as briefs. The time
        # owner, not ReminderEngine's legacy event lookup, checks plan identity.
        owner.briefs.delivery.current_notices[notice.tag] = (notice, (), private)
        actions = [(f'{m} 分钟后', notification_arguments(notice, str(m))) for m in SNOOZES]
        self.windows.send(notice, '桌面月历 · ' + notice.title, text, actions)
        # Queue admission is not delivery. Only an explicit receipt settles it.

    def test_request(self, method, params):
        """An explicit manual test never owns a real trigger, retry or click."""
        owner = self.owner
        now = self.clock().astimezone(timezone.utc)
        for row in self.tests.values():
            if row['status'] == 'pending' and now >= row['expires']:
                row['status'] = 'unknown'
        if method == 'deliveryTests':
            _shape(params, ())
            return [dict(channel=r['channel'], status=r['status'], detail=r['detail'])
                    for r in self.tests.values()]
        _shape(params, ('slot','channel','version','payload'))
        slot, channel = params['slot'], params['channel']
        _check(slot in (*BRIEF_SLOTS, 'test') and channel in ('qq','windows'), 'invalid_test')
        _check(type(params['payload']) is str and len(params['payload']) <= 65536, 'invalid_payload')
        draft = json.loads(params['payload'])
        _shape(draft, ('private','brief'))
        _check(type(draft['private']) is bool and type(draft['brief']) is dict, 'invalid_preview')
        _check(not owner.snapshot['series'] and not self.stop.is_set(), 'test_unavailable')
        _check(not any(r['status']=='pending' and r['channel']==channel for r in self.tests.values()),
               '上一条试发仍在处理中')
        config = owner.briefs.config()
        private = slot == 'test' or config['private'] or draft['private']
        day = now.astimezone(owner.zone).date()
        summary = None if slot == 'test' else scheduled(
            owner.snapshot, day.isoformat(), slot, owner.zone_id, draft['brief'], private)
        key = uuid4().hex if summary is None else uuid4().hex + uuid4().hex
        when = now if channel == 'qq' else now.astimezone(owner.zone).replace(tzinfo=None)
        notice = Notice(key, 'test' if summary is None else 'brief', when, when+timedelta(minutes=2), (),
                        manual_test=summary is not None, brief_slot='morning' if summary is None else slot,
                        brief_date=day if summary is not None else None, time_brief=summary)
        queue = owner.briefs.delivery
        with queue.configuration_guard():
            binding = queue.binding() if channel == 'qq' else None
            _check(channel != 'qq' or binding is not None, '请先启用并核验远程绑定')
            _check(params['version'] == owner.request('settingsState', {})['version'], '设置已变化')
            if channel == 'qq':
                _check(binding == queue.binding(), '绑定已变化')
                self.qq.send(notice, binding, private)
            else:
                # Use the same cancellation guard as scheduled notices on a privacy change.
                queue.current_notices[notice.tag] = (notice, (), private)
                self.windows.send(notice, '桌面月历 · ' + notice.title + '（测试）', notice.windows_summary(), [])
        if len(self.tests) >= 8:
            del self.tests[next(k for k,r in self.tests.items() if r['status'] != 'pending')]
        self.tests[key] = dict(channel=channel, status='pending', detail='', expires=now+timedelta(minutes=2))
        return True

    def tick(self):
        return self.owner.executor(self._tick)

    def _tick(self):
        try:
            return self._process()
        except Exception:
            # Ledger-only commits do not advance the calendar revision. On a
            # lost response, reload before deciding whether anything is due.
            self.owner.snapshot = None
            raise

    def _process(self):
        owner = self.owner
        owner._ensure()
        now = self.clock()
        if now.utcoffset() is None:
            raise ValueError('missing_offset')
        if owner.snapshot['series']:
            return ()
        wall = now.astimezone(owner.zone).replace(tzinfo=None)
        if self.qq and not self.stop.is_set():
            self.qq.set_privacy(owner.snapshot['config'].get('private') is True)
        for channel, backend in (('windows', self.windows), ('qq', self.qq)):
            if backend is None:
                continue
            # Running ticks yield to business commands. At shutdown also drain
            # any remaining receipts that were already in the closed queue.
            limit = backend.events.qsize() if self.stop.is_set() else 32
            for _ in range(limit):
                try:
                    event = backend.events.get_nowait()
                except Empty:
                    break
                if channel == 'windows':
                    kind, event = event
                    if kind == 'native' and not self.stop.is_set():
                        activate(self, event, now.astimezone(timezone.utc))
                    if kind != 'notice_delivery':
                        continue
                key, attempt, status, reason = event
                if not isinstance(key, str) or type(attempt) is not int or attempt < 1:
                    continue
                probe = self.tests.get(key.removeprefix('brief-test:'))
                if probe and probe['channel'] == channel and attempt == 1:
                    if probe['status'] == 'pending':
                        probe['status'] = status
                        probe['detail'] = str(reason)
                    continue
                if channel == 'windows' and (key, attempt) in self.claims:
                    self._settle(key, attempt, status)
                    continue
                batch = owner.snapshot['ledger'].get('batches', {}).get(key, {})
                if channel == 'qq' and batch.get('timeQQ') is True:
                    if (key, channel, attempt) not in owner.briefs.delivery.inflight:
                        continue
                    owner.briefs.delivery.acknowledge(key, channel, attempt, status,
                                                      now.astimezone(timezone.utc), reason)
                elif batch.get('kind') == 'brief':
                    owner.briefs.delivery.acknowledge(key, channel, attempt, status, wall, reason)
        for identity, (trigger, _) in list(self.claims.items()):
            if now.astimezone(timezone.utc) >= trigger.instant + CATCHUP:
                self.claims.pop(identity)
        if self.stop.is_set():
            return ()
        notices = owner.briefs.delivery.current_notices
        for tag, (notice, _, _) in list(notices.items()):
            if notice.event_id and getattr(owner.plans.get(notice.event_id), 'key', None) != notice.key:
                self.windows.remove(tag)
                del notices[tag]
            elif wall >= notice.expires:
                del notices[tag]
        if self.qq and owner.snapshot['config'].get('qq') is True:
            try:
                self.outbox.tick(now.astimezone(timezone.utc))
            except (ValueError, TypeError, KeyError, OverflowError):
                logging.exception('QQ reminder needs review')
                owner._refresh()
        return owner._tick(now)

    def _settle(self, key, attempt, status):
        trigger, proof = self.claims.pop((key, attempt))
        if status not in ('submitted', 'failed'):
            return
        owner = self.owner
        snap = owner.snapshot
        ledger = snap['ledger']
        row = ledger.get('deliveries', {}).get(key, {})
        current = row['windowsRetries'][-1] if row.get('windowsRetries') else row
        if current != proof:
            return
        snap['ledger'] = owner.repo.record_trigger(
            trigger, proof['at'], expected_revision=snap['revision'], expected_ledger=ledger,
            attempt=attempt, outcome='accepted' if status == 'submitted' else 'failed')
        if status == 'failed' and owner.plans.get(trigger.event_id) == trigger and trigger not in owner.pending:
            owner.pending.append(trigger)
            owner.pending.sort(key=lambda t:t.instant, reverse=True)
