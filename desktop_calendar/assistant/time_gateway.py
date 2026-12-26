"""Run the existing chat planner on one time owner. No second Store or history."""
from calendar import monthrange
from copy import deepcopy
from dataclasses import asdict
from datetime import timedelta

from calendar_core import Event, MutationUncertainError, Store
from event_commands import EventCommandHistory
from ..reminders.reminder_rules import CONFIG_KEY
from ..storage.time_records import Aggregate
from ..time_desktop import QuickContext
from ..time_projection import decode_item
from ..time_service import _on
from ..time_views import _search_index
from .calendar_action_gateway import CalendarActionGateway
from .calendar_chat_protocol import fail, require_calendar_write
from .calendar_chat_tools import iso_day, reference_today


def _read_only():
    fail('该事项含新版时间信息，当前助理只能查询。请在日周视图中编辑。', 'unsupported_version')


class _ChatRows:
    """Non-writing interface used for catalog queries and post-commit checks."""
    def __init__(self, owner):
        self.owner = owner

    def list_categories(self):
        return self.owner.snapshot['categories']

    def list_routines(self):
        return self.owner.snapshot['routines']

    def receipt(self, operation):
        return self.owner.repo.receipt(operation)

    def existing_event_ids(self, ids):
        self.owner._ensure()
        return self.owner.records.keys() & set(ids)


class _PreviewContext(QuickContext):
    """Detached legacy rule context, refreshed only on the serial executor."""
    duration_for_range = Store.duration_for_range
    effective_event_color = Store.effective_event_color
    make_quick_event = staticmethod(Store.make_quick_event)
    prepare_routine = Store.prepare_routine
    routine_planned_on = Store.routine_planned_on

    def __init__(self, owner):
        self.owner = owner
        self.repository = _ChatRows(owner)
        self.revision = None

    def refresh(self):
        owner = self.owner
        owner._ensure()
        snap = owner.snapshot
        if snap['series']:
            fail('当前助理无法完整读取循环实例，请使用日历查看。', 'unsupported_version')
        if self.revision == snap['revision']:
            return
        super().__init__(snap)
        self.events = [Event.from_dict(dict(row.fields)) for row in owner.records.values() if row.timing is None]
        self.routines = deepcopy(snap['routines'])
        self.notified = set(snap['notified'])
        self.settings = {CONFIG_KEY: deepcopy(snap['config'])}
        self.revision = snap['revision']

    def event_by_id(self, identifier):
        row = self.owner.records.get(identifier)
        if row and row.timing is not None:
            _read_only()
        return Store.event_by_id(self, identifier)

    def prepare_event(self, event):
        self.event_by_id(event.id)
        return Store.prepare_event(self, event)

    def _commit(self, method, operation, data):
        owner = self.owner
        if not operation or self.revision != owner.snapshot['revision']:
            fail('日历已变化，请重新预览。', 'operation_conflict')
        require_calendar_write()
        try:
            owner._commit(method, operation, owner._cursor(), data)
            self.refresh()
        except Exception as error:
            # A failed publication after commit cannot be treated as a failed write.
            owner.snapshot = None
            try:
                proof = owner.repo.receipt(operation)
            except Exception as check:
                raise MutationUncertainError('暂时无法读取操作回执。') from check
            if not proof:
                raise
            raise MutationUncertainError('请核对操作回执，未自动重试。') from error

    def persist_routine(self, item, *, operation_id):
        self._commit('save_routine', operation_id, item)

    def persist_event_state(self, key, event, *, index, notification_keys, **options):
        self.persist_event_states([(key, event, index, notification_keys)], **options)

    def persist_event_states(self, states, *, operation_id, reminder_rules=None):
        # Reversible calendar changes must never roll back delivery evidence.
        changes = {}
        for key, event, _, _ in states:
            old = self.owner.records.get(key)
            if old and old.timing is not None:
                _read_only()
            if old and (old.fields['snooze_until'] or key in self.owner.snapshot['ledger'].get('snoozes', {})):
                fail('该事项仍有旧版稍后提醒，请先在日历核对。', 'operation_conflict')
            rule = (reminder_rules or {}).get(key, old.rule if old else None)
            changes[key] = Aggregate(asdict(event), None, rule) if event else None
        self._commit('apply_changes', operation_id, changes)


def _periods(timing, zone):
    anchor = timing.anchor
    if anchor:
        if anchor.workdays:
            for day in anchor.workdays:
                yield day, day
        else:
            start = _on(anchor.start, zone)
            yield start, anchor.last_day or start
    for block in timing.blocks:
        yield _on(block.start, zone), (block.end.instant-timedelta(microseconds=1)).astimezone(zone).date()


class TimeAgentGateway(CalendarActionGateway):
    def __init__(self, owner, clock):
        self.owner = owner
        self.clock = clock
        store = _PreviewContext(owner)
        super().__init__(store, EventCommandHistory(store), dispatch=self._dispatch_time,
                         reminder_now=lambda: clock().astimezone(owner.zone).replace(tzinfo=None))

    def _dispatch_time(self, function):
        def run():
            self.store.refresh()
            try:
                return function()
            finally:
                # EventCommandHistory is only a v1 preview/validation adapter here.
                # Undo and Redo belong exclusively to the time repository.
                self.commands.clear()
        return self.owner.executor(run)

    def _state(self, identifier):
        state = super()._state(identifier)
        if state is not None:
            # A change followed by Undo may restore identical fields. The preview
            # still belongs to the earlier business revision.
            token = self.owner.snapshot['revision']
            state['time_revision'] = [token.epoch,token.generation]
        return state

    def recover(self, operation):
        if operation['preview'].get('object_type') == 'habit':
            if not self.dispatch(lambda: self.repository.receipt(operation['operation_id'])):
                return False
        return super().recover(operation)

    def time_settings(self):
        from ..reminders.reminder_engine import normalize_config
        engine = self.owner.briefs
        status = engine.delivery.qq_status()[0] if engine else 'unbound'
        return normalize_config(self.owner.snapshot['config']), status

    def time_reminders(self, kind, source):
        from ..reminders.time_actions import plan_rows
        if source not in ('desktop', 'loopback-http'):
            fail('请在桌面端核对提醒。', 'reminder_unavailable')
        if kind not in ('all', 'failed', 'unknown', 'snoozed'):
            fail('当前仅支持查询现有计划、失败、结果未知及稍后提醒。', 'reminder_unavailable')
        owner = self.owner
        config, _ = self.time_settings()
        state = owner.snapshot['ledger']
        rows = {}
        for trigger, row, channels in plan_rows(owner):
            key = trigger.key
            when = trigger.instant.astimezone(owner.zone)
            rows[key] = dict(key=key, title=row['title'], event_id=trigger.event_id,
                             revision=key, when=when.replace(tzinfo=None), done=False, current=True,
                             display_zone=owner.zone_id, instant=trigger.instant.isoformat(),
                             processed_at=state.get('handled',{}).get(key), next_attempt=None,
                             snoozed=row['snoozed'], status=row['status'], send_states=channels,
                             windows=row['windows'], qq=row['qq'])
        return config, rows, state, dict(current_only=True, needs_review=len(owner.review))

    def time_brief(self, args, source):
        from ..reminders.reminder_engine import normalize_config
        from ..reminders.time_brief import build_time_brief, to_preview_dict
        snap = self.owner.snapshot
        config = normalize_config(snap['config'])
        day = iso_day(args['date']) if 'date' in args else reference_today(self.reminder_now().date)
        brief = build_time_brief(snap, self.clock(), self.owner.zone_id, config['brief'],
            slot=args.get('slot','morning'), scope=args.get('scope','agenda'), brief_date=day,
            private=config['private'] and source == 'wechat')
        return to_preview_dict(brief, section_limit=5)

    def _native_detail(self, row, item, periods):
        fields = row.fields
        category = self.store.category_by_id(fields['category_id'])
        deadline = _on(item.timing.deadline, self.owner.zone) if item.timing.deadline else None
        first = min((a for a, _ in periods), default=deadline)
        last = max((b for _, b in periods), default=deadline)
        def label(moment):
            return moment.instant.astimezone(self.owner.zone).strftime('%Y-%m-%d %H:%M')

        timing = item.timing
        parts = []
        if timing.anchor:
            anchor = timing.anchor
            if anchor.kind == 'point':
                parts.append(label(anchor.start))
            elif anchor.workdays:
                parts.append(f'{anchor.workdays[0]} 起 · {len(anchor.workdays)} 个工作日')
            else:
                start = label(anchor.start_marker) if anchor.start_marker else str(anchor.start)
                span = start if first == anchor.last_day else f'{start} 至 {anchor.last_day}'
                parts.append(span + (' 全天' if anchor.kind == 'allDay' else ''))
        if timing.blocks:
            block = timing.blocks[0]
            parts.append(f'{label(block.start)} – {label(block.end)}')
            if len(timing.blocks) > 1:
                parts.append(f'另 {len(timing.blocks)-1} 个时段')
        if deadline:
            from ..time_contract import Moment
            at = label(timing.deadline) if isinstance(timing.deadline,Moment) else str(deadline)
            parts.append('截止 ' + at)
        parts.append('仅可查询')
        return dict(id=fields['id'], title=fields['title'], date=str(first), end=str(last),
                    schedule=' · '.join(parts),
                    category_id=fields['category_id'], category=category.name if category else None,
                    event_type=fields['event_type'], color=fields['color'], done=fields['done'],
                    time=None, deadline=str(deadline) if deadline else None, read_only=True,
                    display_zone=self.owner.zone_id, timing=deepcopy(row.timing))

    def detail(self, identifier):
        def read():
            row = self.owner.records.get(identifier)
            if row is None or row.timing is None:
                return super(TimeAgentGateway, self).detail(identifier)
            item, _ = decode_item(row, self.owner.policy)
            periods = list(_periods(item.timing, self.owner.zone))
            return dict(self._native_detail(row, item, periods), notes=row.fields['notes'])
        return self.dispatch(read)

    def target_candidates(self, args, titles, *, exact_title_without_date=False):
        # Never choose a legacy homonym by silently omitting a matching native row.
        if not (exact_title_without_date and titles and 'start' not in args and 'end' not in args):
            if not all(k in args for k in ('start', 'end')):
                fail('请提供起止日期。', 'clarification_required')
        return self.dispatch(lambda: self._find(args, target=True, titles=titles))

    def _query(self, args):
        return self._find(args)

    def _find(self, args, *, target=False, titles=None):
        owner = self.owner
        today = reference_today(self.reminder_now().date)
        start = iso_day(args.get('start', today.replace(day=1).isoformat()))
        end = iso_day(args.get('end', start.isoformat()))
        undated = 'start' not in args and 'end' not in args
        if undated:
            end = today.replace(day=monthrange(today.year, today.month)[1])
        if end < start or (end-start).days > 366:
            fail('查询范围应为0至366天。', 'clarification_required')
        unrestricted = undated and (target or args.get('keyword'))
        matches = None
        if not target and args.get('keyword'):
            index = _search_index(owner.snapshot, owner.zone_id)
            matches = {r.key for r in index.query(args['keyword'], limit=len(owner.records)) if r.kind == 'event'}
        found = []
        for key, row in owner.records.items():
            f = row.fields
            if (matches is not None and key not in matches or titles is not None and f['title'].strip() not in titles
                    or any(k in args and f[k] != args[k] for k in ('category_id','done'))):
                continue
            item, old = decode_item(row, owner.policy)
            periods = list(_periods(item.timing, owner.zone))
            deadline = _on(item.timing.deadline, owner.zone) if item.timing.deadline else None
            due = deadline and start <= deadline <= end
            if args.get('ddl_only'):
                if not deadline or not (unrestricted or due):
                    continue
            elif not (unrestricted or due or any(a <= end and start <= b for a,b in periods)):
                continue
            if target and old is None:
                _read_only()
            detail = self._detail(old) if old else self._native_detail(row, item, periods)
            if not target:
                detail.pop('notes', None)
            found.append(detail)
        found.sort(key=lambda x:(x['date'],x['id']))
        return dict(events=found[:30], total=len(found), truncated=len(found)>30)
