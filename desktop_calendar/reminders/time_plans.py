"""TE-4 reminder anchors. Only decoded instants enter the native UTC queue."""
from dataclasses import dataclass, replace
from datetime import datetime, time, timezone, timedelta
import hashlib
import json

from ..time_contract import DAY, Moment, _check, _moment, _shape
from .reminder_engine import _plan_for_event, normalize_config, snoozed_plan, CATCHUP
from .reminder_rules import MAX_DAYS, MAX_MINUTES, normalize_event_rule


@dataclass(frozen=True)
class Trigger:
    event_id: str
    key: str
    instant: datetime
    anchor: str
    block_id: str | None = None
    occurrence_id: str | None = None
    base_key: str | None = None


def _wall(day, clock, zone, fold=None):
    raw = dict(local=datetime.combine(day, clock).isoformat(timespec='minutes'), zone=zone)
    if fold is not None:
        raw['fold'] = fold
    return _moment(raw)


def stored_instant(stamp, zone):
    """v1 ledger timestamps can include seconds, unlike minute-based editor fields."""
    if stamp.tzinfo is not None:
        return stamp.astimezone(timezone.utc)
    minute = _wall(stamp.date(), stamp.time(), zone).instant
    return minute + timedelta(seconds=stamp.second, microseconds=stamp.microsecond)


def resolve(timing, rule):
    """Absolute, elapsed minutes or local calendar days. Never guess a sibling."""
    kind = rule.get('anchor')
    if kind == 'absolute':
        _shape(rule, ('mode','anchor','at'))
        return _moment(rule['at']).instant
    keys = ['mode','anchor']
    if kind == 'block':
        keys.append('blockId')
        source = next((b.start for b in timing.blocks if b.block_id == rule.get('blockId')), None)
    elif kind == 'deadline':
        source = timing.deadline
    elif kind == 'start' and timing.anchor:
        a = timing.anchor
        source = a.workdays[0] if a.workdays else (a.start_marker or a.start)
    else:
        source = None
    _check(source is not None, 'missing_reminder_anchor')
    if 'minutes' in rule:
        _shape(rule, [*keys,'minutes'])
        n = rule['minutes']
        _check(isinstance(source, Moment) and type(n) is int and 0 <= n <= MAX_MINUTES,
               'invalid_reminder_minutes')
        return source.instant - timedelta(minutes=n)
    days = rule.get('days')
    _check(type(days) is int and 0 <= days <= MAX_DAYS, 'invalid_reminder_days')
    if isinstance(source, Moment) and 'time' not in rule:
        _shape(rule, [*keys,'days'], ('fold',))
        if days == 0:
            _check('fold' not in rule, 'invalid_fold')
            return source.instant
        day, clock, zone = source.local.date(), source.local.time(), source.zone
    else:
        _shape(rule, [*keys,'days','zone','time'], ('fold',))
        # Legacy date reminders keep their configured clock when the date
        # acquires a block. They do not become elapsed-minute offsets.
        day, zone = source.local.date() if isinstance(source, Moment) else source, rule['zone']
        _check(type(rule['time']) is str and len(rule['time']) == 5, 'invalid_reminder_clock')
        clock = time.fromisoformat(rule['time'])
        _check(clock.isoformat(timespec='minutes') == rule['time'], 'invalid_reminder_clock')
    return _wall(day - days * DAY, clock, zone, rule.get('fold')).instant


def native_trigger(item, rule):
    _check(rule.get('mode') == 'zoned', 'invalid_reminder_mode')
    instant = resolve(item.timing, rule)
    return Trigger(item.event_id, _native_key(item, rule, instant), instant, rule['anchor'],
                   rule.get('blockId'), item.occurrence_id)


def _native_key(item, rule, instant):
    raw = json.dumps([2, item.key, rule, instant.isoformat()], sort_keys=True).encode()
    return hashlib.sha256(raw).hexdigest()


def conversion_identity(old, policy, config, zone):
    """Recover the v1 identity even for completed events or disabled delivery."""
    from calendar_core import Event
    event = Event.from_dict(dict(old.fields, done=False))
    base = _plan_for_event(policy, event, normalize_config(config), preview=True)
    _check(base is not None and zone, 'reminder_review_required')
    instant = _wall(base.when.date(), base.when.time(), zone).instant
    return instant.isoformat(), [base.key, f"{event.id}:reminder:{base.when.isoformat(timespec='minutes')}"]


def protect_rule_edit(old, new, policy, config, state, zone, now):
    """A newly chosen alarm is not a request to catch up past notifications."""
    from ..time_projection import decode_item
    if not new.rule or new.rule['mode']=='off' or old and old.rule==new.rule:
        return
    key = new.fields['id']
    snap = dict(ledger=state, config=config, notified=set())
    prior = plan(*decode_item(old,policy),policy,snap,zone) if old else None
    updated = dict(config, events={key:new.rule})
    current = plan(*decode_item(new,policy),policy,dict(snap,config=updated),zone)
    if not current or prior and current.key==prior.key:
        return
    # Do not change a pending, failed or uncertain claim, including a QQ-only batch.
    entries = state.get('deliveries', {})
    handled = state.get('handled', {})
    qq = {k for batch in state.get('batches',{}).values() if batch.get('kind') in ('event','ddl')
          for event,k in batch['members'] if event==key}
    def claimed(k):
        return k in entries or k in handled or k in qq
    if claimed(current.key):
        return
    if current.instant < now or prior and prior.instant==current.instant and claimed(prior.key):
        state.setdefault('deliveries',{})[current.key] = dict(status='expired',at=now.isoformat(),attempts=0)


def plan(item, legacy, policy, snapshot, calendar_zone):
    base = _base_plan(item, legacy, policy, snapshot, calendar_zone)
    if base is None:
        return None
    # New snoozes are tied to the exact plan. A changed or completed item
    # cannot inherit them, and prior channel receipts remain immutable.
    follow = snapshot['ledger'].get('timeSnoozes', {}).get(base.key)
    if follow is None:
        return base
    _check(isinstance(follow, dict) and follow.get('event') == base.event_id,
           'snooze_review_required')
    if follow.get('cancelled') is True:
        return base
    from .notification_model import identity
    at = datetime.fromisoformat(follow['at'])
    _check(at.utcoffset() is not None and follow['key'] ==
           identity('time-snooze', base.key, follow['source'], follow['at']), 'snooze_review_required')
    return replace(base, key=follow['key'], instant=at.astimezone(timezone.utc), base_key=base.key)


def _base_plan(item, legacy, policy, snapshot, calendar_zone):
    if item.completed:
        return None
    config = normalize_config(snapshot['config'])
    state = snapshot['ledger']
    snooze = state.get('snoozes', {}).get(item.event_id)
    if legacy is None:
        rule = snapshot['config'].get('events', {}).get(item.event_id)
        if not config['enabled'] or not rule or rule.get('mode') == 'off':
            return None
        _check(not snooze, 'snooze_review_required')
        trigger = native_trigger(item, rule)
        # Match by event and UTC instant even if a block was recreated. Undo
        # must see claims made after conversion, including uncertain delivery.
        links = state.get('legacyTriggers', {}).get(item.event_id, {})
        link = links.get(trigger.instant.isoformat())
        if link and link[1] in snapshot['notified']:
            return None
        # Respect an existing block-specific claim from an earlier build.
        if trigger.key in state.get('deliveries', {}) or trigger.key in state.get('handled', {}):
            return trigger
        if link:
            return replace(trigger, key=link[0])
        timing = item.timing
        single = trigger.anchor == 'block' and len(timing.blocks) == 1
        point = (trigger.anchor == 'start' and not timing.blocks and timing.anchor
                 and timing.anchor.kind == 'point')
        if links and (single or point):
            # Both representations of the converted start share the existing
            # single-block key. Honor older point claims without rewriting them.
            stable = {k:v for k,v in rule.items() if k != 'blockId'}
            point_key = _native_key(item, dict(stable, anchor='start'), trigger.instant)
            if not timing.anchor and (point_key in state.get('deliveries', {})
                                      or point_key in state.get('handled', {})):
                return replace(trigger, key=point_key)
            stable['anchor'] = 'block'
            raw = json.dumps(['converted-block', item.key, stable, trigger.instant.isoformat()],
                             sort_keys=True).encode()
            return replace(trigger, key=hashlib.sha256(raw).hexdigest())
        return trigger
    base = _plan_for_event(policy, legacy, config)
    if base is None:
        return None
    entry = state.get('deliveries', {})
    if snooze:
        _check(snooze.get('base') == base.key, 'snooze_review_required')
        # Validate the original plan and key. Interpret the persisted time
        # in the profile zone without going through the host local clock.
        base = snoozed_plan(base, snooze)
        at = stored_instant(datetime.fromisoformat(snooze['at']), calendar_zone)
        return Trigger(legacy.id, base.key, at, 'legacy')
    elif legacy.snooze_until and base.key not in entry:
        raise ValueError('snooze_review_required')
    elif f"{legacy.id}:reminder:{base.when.isoformat(timespec='minutes')}" in snapshot['notified']:
        return None
    at = _wall(base.when.date(), base.when.time(), calendar_zone).instant
    return Trigger(legacy.id, base.key, at, 'legacy')


def channel_eligible(trigger, snapshot, zone, channel='windows'):
    """Apply v1 channel and default-rule enable boundaries before claiming."""
    cutovers = snapshot['ledger'].get('config_cutovers', {})
    _check(type(cutovers) is dict, 'cutover_review_required')
    for name in ('event.'+channel, 'default_event.'+channel):
        if name not in cutovers:
            continue
        if name == 'default_event.'+channel and trigger.anchor == 'legacy':
            config = snapshot['config']
            rule = normalize_event_rule(config.get('events', {}).get(trigger.event_id)) or {}
            if (rule.get('mode') in ('relative', 'absolute', 'custom')
                    and (rule.get('explicit') or config.get('legacy_explicit', config.get('enabled')) is True)):
                continue
        # v1 persisted local wall clocks with seconds and optional microseconds.
        # Reject ambiguous or missing local times rather than guessing a fold.
        raw = cutovers[name]
        _check(type(raw) is str and 'T' in raw, 'cutover_review_required')
        boundary = stored_instant(datetime.fromisoformat(raw), zone)
        if trigger.instant < boundary:
            return False
    return True


def due(trigger, now):
    _check(now.utcoffset() is not None, 'missing_offset')
    return timedelta() <= now.astimezone(timezone.utc) - trigger.instant <= CATCHUP
