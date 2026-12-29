"""Inspect current time plans and attributable receipts. Never drive either outbox."""
from dataclasses import dataclass
from datetime import datetime, timezone

from .notification_model import batch_identity
from .reminder_engine import CATCHUP, RETRY
from .reminder_overview import CHANNEL_LABELS
from .reminder_runtime import missed, processed_at
from .time_actions import plan_rows
from .time_plans import channel_eligible
from .time_qq import _attempt, _live
from .time_retry import _instant, next_attempt


_LABELS = dict(CHANNEL_LABELS, accepted='已提交', exhausted='重试已结束',
               snoozed='原提醒已停止', planned='已计划', due='已到期')
_FAILED = {'failed', 'exhausted', 'rate_limited', 'user_opt_out'}
_CHANNELS = {'windows': 'Windows', 'qq': 'QQ'}


@dataclass(frozen=True)
class ReminderMatch:
    title: str
    when: datetime
    states: dict
    handled: bool
    snoozed: bool
    historical: bool
    missed: bool
    attempt: datetime | None

    def display(self, title, zone):
        def stamp(instant):
            return instant.astimezone(zone).isoformat(' ', timespec='minutes')
        parts = [stamp(self.when), title]
        if self.historical:
            parts.append('历史记录')
        if self.handled:
            parts.append('已处理')
        if self.snoozed:
            parts.append('稍后提醒')
        if self.missed:
            parts.append('已错过')
        if self.attempt and self.attempt != self.when:
            parts.append('预计重试 ' + stamp(self.attempt))
        if not self.states and not self.handled:
            parts.append('无可核实的投递记录')
        parts.extend(f'{_CHANNELS[name]} {_LABELS[status]}' for name, status in self.states.items())
        return ' · '.join(parts)


@dataclass(frozen=True)
class ReminderResult:
    rows: list
    notice: str
    keys: tuple = ()  # Parallel private plan identities. Never part of the wire format.


def _retry(owner, trigger, channel, batch, now, cutover):
    """Ask the real retry policy at the earliest future instant, without claiming it."""
    ledger = owner.snapshot['ledger']
    if channel == 'windows':
        if next_attempt(ledger, trigger, now, owner.zone_id) is not None:
            return None
        record = ledger['deliveries'][trigger.key]
        entry = batch['channels']['windows'] if batch else record
        if record.get('windowsRetries'):
            entry = record['windowsRetries'][-1]
    else:
        entry = batch['channels']['qq']
        if not entry.get('retryable') or cutover is None:
            return None
    at = (_instant(entry['retry_at'], owner.zone_id) if 'retry_at' in entry
          else _instant(entry['at'], owner.zone_id) + RETRY)
    if at <= now or at >= trigger.instant + CATCHUP:
        return None
    if channel == 'windows':
        return at if next_attempt(ledger, trigger, at, owner.zone_id) else None
    if (at < _instant(batch['expires'], owner.zone_id) and _live(owner, batch, cutover, at)
            and _attempt(batch, None, owner.briefs.delivery, at, owner.zone_id) == 'dispatching'):
        return at
    return None


def _matches(row, kind, due):
    states = set(row.states.values())
    if kind == 'attention':
        return not row.handled and (due or row.missed or
                                    bool(states & (_FAILED | {'unknown', 'cancelled', 'expired'})))
    if kind == 'failed':
        return bool(states & _FAILED)
    if kind == 'unknown':
        return 'unknown' in states
    if kind == 'next':
        return row.attempt is not None
    if kind == 'snoozed':
        return row.snoozed
    if kind == 'missed':
        return row.missed
    return kind == 'all'


def _evidence(owner, channels, binding):
    # Only a member's own planned_at is a valid date filter. A merged backlog's
    # batch time, a Windows receipt's "at" and a title are not plan identities.
    snapshot = owner.snapshot
    ledger = snapshot['ledger']
    incomplete = bool(owner.review or snapshot.get('series'))
    batches, instances = {}, {t.key: (t.event_id, t.instant) for t in owner.plans.values()}
    for identifier, batch in ledger.get('batches', {}).items():
        if batch.get('kind') not in ('event', 'ddl'):
            continue
        members = batch['members']
        if identifier != batch_identity(batch['kind'], members):
            incomplete = True
            continue
        included = set(map(tuple, members))
        for name in channels:
            entry = batch['channels'].get(name)
            if not entry:
                continue
            if name == 'qq' and (not binding or batch.get('scope') != binding.scope):
                incomplete = True
                continue
            if entry.get('attempts') and 'members' not in entry:
                incomplete = True
                continue
            for event, key in entry.get('members', members):
                if (event, key) not in included or event not in owner.records:
                    incomplete = True
                    continue
                try:
                    stamp = _instant(batch.get('planned_at', {}).get(key), owner.zone_id)
                except (ValueError, TypeError, OverflowError):
                    incomplete = True
                    continue
                if instances.setdefault(key, (event, stamp)) != (event, stamp) or (key, name) in batches:
                    raise ValueError('ambiguous_receipt')
                batches[key, name] = batch

    deliveries = ledger.get('deliveries', {})
    if 'windows' in channels and (deliveries.keys() - instances.keys() or snapshot.get('notified')):
        incomplete = True
    return instances, batches, incomplete


def reminder_query(owner, config, first, last, kind, channel, now, *, title=None, at=None):
    """A channel filter restricts both the predicates and the displayed evidence."""
    snapshot = owner.snapshot
    ledger = snapshot['ledger']
    deliveries = ledger.get('deliveries', {})
    channels = (channel,) if channel else tuple(_CHANNELS)
    queue = owner.briefs.delivery if owner.briefs else None
    binding = queue.binding() if queue and 'qq' in channels else None
    boundary = ledger.get('qq_cutover', {})
    cutover = (_instant(boundary['at'], owner.zone_id)
               if binding and boundary.get('scope') == binding.scope else None)
    ready = dict(windows=owner.submit is not None,
                 qq=bool(binding and queue.qq.proactive_capability(binding) is True))
    notice = []
    if not config['enabled']:
        notice.append('日程提醒已关闭。')
    elif not any(config[name] for name in channels):
        notice.append((_CHANNELS[channel] if channel else 'Windows 和 QQ') + ' 提醒已关闭。')
    else:
        for name in channels:
            if config[name] and not ready[name]:
                notice.append(_CHANNELS[name] + ' 投递暂不可用。')

    plans = {t.key: (t, row, states) for t, row, states in plan_rows(owner)}
    instances, batches, incomplete = _evidence(owner, channels, binding)
    handled_keys = ledger.get('handled', {})
    rows = []
    for key, (event, when) in instances.items():
        if not first <= when.astimezone(owner.zone).date() <= last:
            continue
        if title and title.casefold() not in owner.records[event].fields['title'].casefold():
            continue
        if at and when.astimezone(owner.zone).strftime('%Y-%m-%dT%H:%M') != at:
            continue
        trigger, row, status = plans.get(key, (None, {}, {}))
        handled = bool(processed_at({'handled': handled_keys}, batches.get((key, 'qq'), {}), key))
        states, attempts = {}, []
        for name in channels:
            batch = batches.get((key, name))
            code = batch['channels'][name]['status'] if batch else None
            if name == 'windows' and key in deliveries:
                # A Windows retry can supersede a migrated batch failure.
                record = deliveries[key]
                if 'batch' not in record or record.get('windowsRetries'):
                    code = status.get('windows') if trigger else (record.get('windowsRetries') or [record])[-1]['status']
            if name == 'qq' and code == 'dispatching':
                task = (batch_identity(batch['kind'], batch['members']), name, batch['channels'][name]['attempts'])
                if _attempt(batch, task, queue, now, owner.zone_id) == 'unknown':
                    code = 'unknown'
            if code:
                states[name] = code
            if (not trigger or handled or not config['enabled'] or not config[name]
                    or event in owner.review or not channel_eligible(trigger, snapshot, owner.zone_id, name)
                    or name == 'qq' and (not binding or cutover and when < cutover)):
                continue
            if code in ('failed', 'rate_limited') and ready[name]:
                retry = _retry(owner, trigger, name, batch, now, cutover)
                if retry:
                    attempts.append(retry)
            if code or key in deliveries or status.get(name):
                continue
            if when > now:
                states[name] = 'planned'
                if ready[name]:
                    attempts.append(when)
            elif now - when < CATCHUP:
                states[name] = 'due'
            else:
                # No evidence that the channel was enabled before the catch-up
                # window elapsed. Never turn missing evidence into a failure.
                incomplete = True
        if not states and (channel or not trigger):
            continue
        codes = {name: 'submitted' if code == 'accepted' else code for name, code in states.items()}
        value = ReminderMatch(owner.records[event].fields['title'], when, states, handled,
                              row.get('snoozed', False), not trigger, missed(codes, when, now),
                              min(attempts, default=None))
        if _matches(value, kind, bool(trigger and states and when <= now < when + CATCHUP)):
            rows.append((value.attempt if kind == 'next' else when, key, value))
    rows.sort()
    if kind == 'next':
        rows = rows[:1]
    notice.append('仅含当前计划与可核实的投递记录。')
    if incomplete:
        notice.append('部分记录无法核实。')
    return ReminderResult([r for _, _, r in rows], ''.join(notice),
                          tuple(None if row.historical else key for _, key, row in rows))
