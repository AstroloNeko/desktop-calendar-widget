"""Schema 2 desktop owner. Composed under one verified profile lease."""
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import timezone
from uuid import uuid4
import json

from calendar_executor import SerialExecutor
from . import quick_memos
from desktop_storage_startup import open_time_storage
from .time_contract import _check, _shape, _zone, Moment
from .time_projection import DayPolicy, decode_item, project
from .time_views import ViewCache
from .time_desktop import DesktopViews
from .reminders.time_plans import plan, due


def _timing_days(t, zone):
    # Conservative endpoints only. The projection still clips half-open blocks
    # and removes skipped workdays, including inside a multi-day interval.
    for moment in (t.deadline, t.anchor.start_marker if t.anchor else None, t.anchor.start if t.anchor else None):
        if moment:
            yield moment.instant.astimezone(zone).date() if isinstance(moment, Moment) else moment
    if t.anchor and t.anchor.end_exclusive:
        yield t.anchor.last_day
    for block in t.blocks:
        for moment in (block.start, block.end):
            yield moment.instant.astimezone(zone).date()


def _bounds(values, policy, zone):
    days = []
    for value in values:
        if value is None:
            continue
        days.extend(_timing_days(decode_item(value, policy)[0].timing, zone))
    return (min(days).isoformat(), max(days).isoformat()) if days else (None, None)


class TimeRuntime:
    @classmethod
    @contextmanager
    def open(cls, options, confirm, *, review_json=None, **kwargs):
        if review_json is not None:
            _zone(kwargs['zone'])  # Validate the host time zone before any profile change.
        with open_time_storage(options, confirm, series_reader=True, review_json=review_json) as repo:
            owner = cls(repo, **kwargs)
            owner.profile_root = repo.profile_root
            try:
                yield owner
            finally:
                owner.stop()

    def __init__(self, repository, *, zone, notify, submit=None, brief_backend=None, brief_qq=None):
        self.profile_root = None
        self._core = None
        self.pending_binding = None
        self.settings_nonce = uuid4().bytes
        self.zone = _zone(zone)
        self.zone_id = zone
        self.repo = repository
        self.repo.calendar_zone = zone
        self.notify = notify
        self.submit = submit
        self.briefs = None
        if brief_backend is not None:
            from .reminders.time_summary import BriefOwner
            self.briefs = BriefOwner(self,brief_backend,brief_qq)
        self.sequence = 0
        self.snapshot = None
        self.views = ViewCache()
        self.desktop = DesktopViews()
        self.plans = {}
        self.review = set()
        self.executor = SerialExecutor(None, capacity=32)
        try:
            self.executor(self._refresh)
        except BaseException:
            self.stop()
            raise

    def shell_preferences(self):
        from .bridge_settings import SHELL_KEYS
        def read():
            self._ensure()
            return deepcopy({k:v for k,v in self.snapshot['preferences'].items() if k in SHELL_KEYS})
        return self.executor(read)

    def weather_profile(self):
        _check(self.profile_root is not None, 'active_profile_required')
        def read():
            self._ensure()
            return (self.profile_root, self.snapshot['revision'].epoch,
                    deepcopy(self.snapshot['preferences'].get('weather_v1')))
        return self.executor(read)

    def save_shell_preference(self, key, value):
        _check(key in ('web_window_geometry','weather_v1'), 'invalid_settings')
        values = {key:deepcopy(value)}
        def persist():
            self._ensure()
            self.repo.save_layout(values, expected_revision=self.snapshot['revision'])
            self.snapshot['preferences'].update(values)
        self.executor(persist)

    def stop(self):
        self.executor.stop(timeout=None)

    def _refresh(self, ids=None, previous=None, revision=None):
        self.views.invalidate(ids)
        self.desktop.invalidate(ids)
        if ids is None:
            snap = self.repo.read_calendar_snapshot(scheduling=True)
            policy = DayPolicy(snap['date_states'])
            records = {v.fields['id']:v for v in snap['events']}
            self._display_spans = {}
        else:
            updated, config, ledger = self.repo.read_time_changes(ids, revision)
            records = self.records.copy()
            for key in ids:
                if key not in updated:
                    records.pop(key, None)
            records.update(updated)
            policy = self.policy
            snap = dict(previous, revision=revision, events=list(records.values()),
                        config=config, ledger=ledger)
        if snap['series']:
            self.snapshot, self.records, self.policy = snap, records, policy
            self.review = set(records)
            self.plans.clear()
            self.pending = []
            return
        if ids is None:
            self.plans.clear()
            self.review.clear()
        for key in records if ids is None else ids:
            self._display_spans.pop(key, None)
            self.plans.pop(key, None)
            self.review.discard(key)
            if key not in records:
                continue
            try:
                item, legacy = decode_item(records[key], policy)
                trigger = plan(item, legacy, policy, snap, self.zone_id)
                if trigger:
                    self.plans[key] = trigger
            except (ValueError, TypeError, OverflowError, AttributeError):
                self.review.add(key)
            else:
                days = tuple(_timing_days(item.timing, self.zone))
                if days:
                    self._display_spans[key] = (min(days), max(days))
        self.snapshot = snap
        self.records = records
        self.policy = policy
        self.pending = sorted(self.plans.values(), key=lambda p:p.instant, reverse=True)

    def _display_snapshot(self):
        # Only bounded desktop reads get this hint. Search, reminders, writes
        # and recovery always receive the unmodified authoritative snapshot.
        return dict(self.snapshot, display_spans=(self.zone_id, self._display_spans))

    def _ensure(self):
        if self.snapshot is None or self.snapshot['revision'] != self.repo.revision():
            self._refresh()

    def _cursor(self):
        token = self.snapshot['revision']
        return dict(session=token.handle, epoch=token.epoch, seq=self.sequence,
                    revision=asdict(token))

    def request(self, method, params):
        args = deepcopy(params)
        return self.executor(lambda: self._request(method, args))

    def _request(self, method, params):
        self._ensure()
        cursor = self._cursor()
        if method in quick_memos.METHODS:
            return quick_memos.request_for(self.repo, cursor, method, params)
        if method == 'health':
            _shape(params, ())
            return dict(cursor=cursor,storage='sqlite',contract=2)
        if self._core is not None:
            if method in ('saveProvider', 'saveRemote'):
                from .bridge_settings import save
                _shape(params, ('version','payload'))
                return save(self, method, params)
            if method == 'remoteHistory':
                _shape(params, ())
                from .bridge_settings import remote_history
                return remote_history(self._core)
            if method == 'releaseHistory':
                _shape(params, ('version',))
                from .bridge_settings import release_history
                return release_history(params['version'])
            if method in ('testDelivery', 'deliveryTests'):
                return self._core.delivery.test_request(method, params)
        if method == 'weatherState':
            _shape(params, ())
            return dict(version=cursor['session'],enabled=False,city='',retryAfter=0,visible=False,status='disabled')
        from .bridge_editor import AUXILIARY
        if method in AUXILIARY or method in ('previewSchedule','commitSchedule','editorRead','create','bulkEvents','undo','redo','receipt'):
            from .time_desktop import command
            return command(self,cursor,method,params)
        if method == 'subscribe':
            _shape(params, ())
            return dict(cursor=cursor, contract=2, readOnly=bool(self.snapshot['series']),
                        categories=[dict(id=c.id,name=c.name) for c in self.snapshot['categories']],
                        reminderReview=len(self.review))
        if method in ('dayStatus', 'holidayLabels'):
            from .time_contract import _day
            _shape(params, ('date',))
            day = _day(params['date'])
            if method == 'holidayLabels':
                from .bridge_settings import holidays
                return holidays(self.policy, day)
            return dict(status=self.policy.date_status(day) or 'normal', cursor=cursor)
        if method == 'setDayStatus':
            _shape(params, ('date','end','status','cursor','operation'))
            _check(not self.snapshot['series'], 'series_read_only')
            return self._commit('set_day_status', params['operation'], params['cursor'],
                                params['date'], params['end'], params['status'])
        if method == 'timeRange':
            return deepcopy(project(self._display_snapshot(), params, cursor))
        if method in ('renderMonth','renderEvent'):
            return self.desktop.render(self._display_snapshot(),cursor,self.zone_id,method,params)
        if method == 'workspace':
            return self.desktop.schedule(self._display_snapshot(),cursor,self.zone_id,params)
        if method == 'saveReminders' and self.briefs:
            return self.briefs.save_preferences(cursor, params)
        if method in ('workspaceState','setDisplay','setSidebar','compactInfo','appearanceState','commandSearch',
                      'settingsState','saveAppearance','saveReminders','briefPreview'):
            return self.desktop.presentation(self,cursor,method,params)
        if method == 'workspaceSearch':
            _shape(params, ('text',))
            found = self.views.search(self.snapshot,cursor,self.zone_id,params['text'],0)
            return dict(cursor=cursor,rows=[dict(id=r['eventId'],title=r['title'],date=r['date'])
                                           for r in found['rows'][:20] if not r['series']])
        if method in ('timeViews','timeSearch'):
            if method == 'timeSearch':
                _shape(params, ('cursor','text','page'), ('zone',))
            else:
                _shape(params, ('cursor','date','mode'), ('page','zone'))
            _check(params['cursor']==cursor, 'stale_cursor')
            zone = params.get('zone', self.zone_id)
            _check(type(zone) is str and 0 < len(zone) <= 128, 'unknown_zone')
            _zone(zone)
            if method == 'timeSearch':
                return self.views.search(self.snapshot, cursor, zone, params['text'], params['page'])
            return self.views.read(self._display_snapshot(), cursor, params['date'], params['mode'], zone,
                                   params.get('page',0))
        if method in ('reminderStatus', 'cancelSnooze'):
            from .reminders.time_actions import reminder_request
            return reminder_request(self, cursor, method, params)
        if method == 'timeBrief':
            from .reminders.time_summary import preview
            _shape(params, ('cursor','date','slot'))
            _check(params['cursor']==cursor, 'stale_cursor')
            config = self.snapshot['config']
            return dict(cursor=cursor, **preview(self.snapshot,params['date'],params['slot'],self.zone_id,
                                                config.get('brief'),config.get('private',False) is not False))
        if method == 'timeGridDraft':
            from .time_editor import grid_draft
            _shape(params, ('cursor','target','start','end'))
            _check(params['cursor']==cursor, 'stale_cursor')
            _check(not self.snapshot['series'], 'series_read_only')
            return dict(cursor=cursor, draft=grid_draft(self.records, params, self.zone_id))
        if method in ('timeEditorRead', 'timeEditorSave', 'timeEditorPreview'):
            from .time_editor import draft, prepare
            from .time_editor_fields import editor_options, with_details, with_reminder
            saving = method == 'timeEditorSave'
            fields = ('cursor','eventId')
            checking = method == 'timeEditorPreview'
            _shape(params, (*fields,'draft','operation') if saving else (*fields,'draft') if checking else fields,
                   ('convertLegacy',) if saving else ())
            _check(params['cursor']==cursor, 'stale_cursor')
            _check(not self.snapshot['series'], 'series_read_only')
            key = params['eventId']
            _check(key is None or (type(key) is str and key in self.records), 'missing_event')
            old = self.records.get(key)
            legacy = old is not None and old.timing is None
            from .time_legacy_edit import legacy_draft, prepare_legacy
            if not saving and not checking:
                data = legacy_draft(old,self.policy,self.zone_id) if legacy else draft(old) if old else None
                return dict(cursor=cursor, eventId=key, draft=data, legacy=legacy,
                            **editor_options(old,self.snapshot))
            data = params['draft']
            _check(type(data) is dict and 'title' in data, 'invalid_fields')
            if checking:
                data['title'] = 'preview'
            _check('details' not in data or type(data['details']) is dict, 'invalid_fields')
            details = data.pop('details', None)
            _check('reminder' not in data or type(data['reminder']) is dict, 'invalid_reminder_mode')
            reminder = data.pop('reminder', None)
            if legacy:
                value = prepare_legacy(old, data, self.policy, self.zone_id, self.snapshot['config'],
                                       convert=checking or params.get('convertLegacy'),
                                       replace_rule=reminder is not None)
            else:
                _check('convertLegacy' not in params, 'invalid_fields')
                value = prepare(old, data, self.policy)
            if details is not None:
                value = with_details(value, details, self.snapshot['categories'])
            value = with_reminder(value, reminder, self.policy)
            if old and (old.timing != value.timing or old.rule != value.rule):
                _check(key not in self.snapshot['ledger'].get('snoozes', {}) and
                       not (key in self.plans and self.plans[key].base_key), 'snooze_review_required')
            if checking:
                from .time_editor import preview
                return dict(cursor=cursor, **preview(self.records, old, data, self.policy,
                                                     self.zone_id, candidate=value))
            key = value.fields['id']
            _check(old is not None or key not in self.records, 'identity_conflict')
            result = self._commit('apply_changes', params['operation'], cursor, {key:value},
                                  reminder_edit=reminder is not None,
                                  convert_ids=[key] if legacy and value.timing is not None else [])
            return dict(result,eventId=key)
        if method == 'timeReceipt':
            _shape(params, ('operation',))
            _check(type(params['operation']) is str and params['operation'].strip(), 'invalid_operation')
            receipt = self.repo.receipt(params['operation'])
            return dict(cursor=cursor, committedRevision=receipt['committed_revision'] if receipt else None)
        if method == 'timeDelete':
            _shape(params, ('eventId','operation','cursor','confirm'))
            _check(params['cursor']==cursor, 'stale_cursor')
            key = params['eventId']
            _check(type(key) is str and key in self.records and params['confirm'] is True, 'invalid_delete')
            _check(not self.records[key].fields['snooze_until'] and
                   key not in self.snapshot['ledger'].get('snoozes', {}), 'snooze_review_required')
            return self._commit('apply_changes', params['operation'], cursor, {key:None})
        if method == 'timePatch':
            _shape(params, ('eventId','fields','operation','cursor'))
            _check(params['cursor']==cursor, 'stale_cursor')
            key, fields = params['eventId'], params['fields']
            _check(type(key) is str and key in self.records and type(fields) is dict
                   and fields and fields.keys() <= {'title','done','categoryId'}, 'invalid_patch')
            old = self.records[key]
            if 'done' in fields:
                _check(type(fields['done']) is bool, 'invalid_patch')
                _check(not old.fields['snooze_until'] and
                       key not in self.snapshot['ledger'].get('snoozes', {}), 'snooze_review_required')
            if 'categoryId' in fields:
                cid = fields.pop('categoryId')
                category = next((c for c in self.snapshot['categories'] if c.id==cid), None)
                _check(cid is None or category is not None, 'missing_category')
                fields.update(category_id=cid, color_mode='inherit' if category else 'override',
                              color=category.color if category else old.fields['color'])
            updated = replace(old, fields={**old.fields, **fields})
            return self._commit('apply_changes', params['operation'], cursor, {key:updated})
        if method in ('timeUndo','timeRedo'):
            _shape(params, ('target','operation','cursor'))
            return self._commit(method[4:].lower(), params['operation'], params['cursor'],
                                expected_operation=params['target'])
        raise ValueError('unsupported_method')

    def apply(self, changes, *, cursor, operation):
        """Trusted application service input only. Never expose whole aggregates over IPC."""
        frozen = deepcopy((changes, cursor))
        return self.executor(lambda: self._commit('apply_changes', operation, frozen[1], frozen[0]))

    def _commit(self, action, operation, cursor, *args, **kwargs):
        self._ensure()
        _check(cursor == self._cursor(), 'stale_cursor')
        previous = self.records
        result = getattr(self.repo, action)(*args, expected_revision=self.snapshot['revision'],
                                            operation_id=operation, **kwargs)
        if result.changed and not result.replayed:
            prior_snapshot, self.snapshot = self.snapshot, None
            self.sequence += 1
            affected = json.loads(self.repo.receipt(operation)['affected_ids'])
            if 'table' in affected or 'dateRange' in affected:
                # Auxiliary writes can change multiple projections, even without event IDs.
                self._refresh()
                ids, first, last = [], None, None
            else:
                ids = affected['events']
                self._refresh(ids, prior_snapshot, result.revision)
                first, last = _bounds([rows.get(k) for k in ids for rows in (previous, self.records)],
                                      self.policy, self.zone)
            self.notify(dict(type='events' if 0<len(ids)<=100 else 'invalidate',
                             cursor=self._cursor(), operation=operation, ids=ids[:100],
                             first=first, last=last, zone=self.zone_id, visibleInvalidated=True))
        return dict(cursor=self._cursor(), changed=result.changed, replayed=result.replayed,
                    committedRevision=result.revision.generation)

    def reminder_tick(self, now):
        return self.executor(lambda: self._tick(now))

    def _tick(self, now):
        from .reminders.time_plans import channel_eligible
        from .reminders.time_retry import next_attempt, DEFINITE_FAILURE
        _check(now.utcoffset() is not None, 'missing_offset')
        if self.snapshot is None:
            self._refresh()
        snap = self.snapshot
        if self.briefs and not snap['series']:
            self.briefs.delivery.tick(now.astimezone(self.zone).replace(tzinfo=None))
        if self.submit is None or snap['config'].get('windows', True) is not True:
            return ()
        at = now.astimezone(timezone.utc).isoformat()
        submitted = []
        index = len(self.pending)
        while index and self.pending[index-1].instant <= now:
            index -= 1
            trigger = self.pending[index]
            ledger = snap['ledger']
            try:
                attempt = (next_attempt(ledger,trigger,now,self.zone_id)
                           if due(trigger, now) and channel_eligible(trigger, snap, self.zone_id) else 0)
            except (ValueError, TypeError, OverflowError, KeyError, AttributeError):
                self.review.add(trigger.event_id)
                attempt = 0
            if attempt is None:
                continue
            if not attempt:
                self.pending.pop(index)
                continue
            snap['ledger'] = self.repo.record_trigger(trigger, at, expected_revision=snap['revision'],
                                                      expected_ledger=ledger, attempt=attempt)
            submitted.append(trigger.key)
            # If submission or acknowledgment raises, the durable claim remains
            # unknown and the next tick cannot dispatch it again.
            result = self.submit(trigger)
            if result is True or result is DEFINITE_FAILURE:
                snap['ledger'] = self.repo.record_trigger(trigger, at, expected_revision=snap['revision'],
                    expected_ledger=snap['ledger'], attempt=attempt,
                    outcome='accepted' if result is True else 'failed')
            if result is not DEFINITE_FAILURE:
                self.pending.pop(index)
        return tuple(submitted)
