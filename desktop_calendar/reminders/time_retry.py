"""Resume only proven Windows failures from a previous delivery owner."""
from datetime import datetime, timedelta

from .notification_dispatch import MAX_ATTEMPTS, TERMINAL
from .notification_model import identity
from .reminder_engine import CATCHUP, RETRY
from .time_plans import _wall
from ..time_contract import _check


# False/None/exception still mean unknown. Only an explicit negative receipt
# from the trusted backend may release a reserved attempt.
DEFINITE_FAILURE = object()


def _require(ok):
    _check(ok, 'delivery_review_required')


def _instant(value, zone):
    _require(type(value) is str and 'T' in value)
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is not None:
        return stamp
    minute = _wall(stamp.date(), stamp.time(), zone).instant
    return minute + timedelta(seconds=stamp.second, microseconds=stamp.microsecond)


def _batch_failure(state, record, trigger, now, zone):
    identifier = record['batch']
    batch = state['batches'][identifier]
    _require(batch['kind'] in ('event','ddl') and 'status' not in record)
    members = batch['members']
    pair = [trigger.event_id,trigger.key]
    _require(type(members) is list and members.count(pair) == 1)
    keys = sorted(key for _,key in members)
    _require(len(set(keys)) == len(keys) and identifier == (
        keys[0] if len(keys)==1 else identity(batch['kind'], keys)))
    channels = batch['channels']
    _require(type(channels) is dict and channels)
    if 'windows' not in channels:
        return None  # QQ-only batches never authorize Windows delivery.
    entry = channels['windows']
    if entry['status'] in TERMINAL:
        return None
    _require(entry['status']=='failed' and entry['members'].count(pair)==1)
    _require(_instant(batch['planned_at'][trigger.key],zone)==trigger.instant)
    if now >= _instant(batch['expires'],zone):
        return None
    return entry


def next_attempt(state, trigger, now, zone):
    """Positive attempt number, zero to discard, None to keep waiting."""
    key = trigger.key
    if key in state.get('handled',{}) or now >= trigger.instant + CATCHUP:
        return 0
    entries = state.get('deliveries',{})
    if key not in entries:
        return 1
    record = entries[key]
    _require(type(record) is dict)
    entry = record
    if 'batch' in record:
        entry = _batch_failure(state, record, trigger, now, zone)
        if entry is None:
            return 0
    elif record['status'] in TERMINAL or record['status'] in ('accepted','snoozed','exhausted'):
        return 0
    _require(entry['status']=='failed')
    previous = entry['attempts']
    _require(type(previous) is int and previous > 0)
    history = record.get('windowsRetries', [])
    _require(type(history) is list and len(history) < MAX_ATTEMPTS)
    for retry in history:
        previous += 1
        _require(retry['attempts']==previous)
        if retry['status'] in ('accepted','unknown'):
            return 0
        _require(retry['status']=='failed')
        entry = retry
    if previous >= MAX_ATTEMPTS or entry.get('retryable',True) is False:
        return 0
    _require(entry.get('retryable',True) is True)
    last = _instant(entry['at'],zone)
    earliest = _instant(entry['retry_at'],zone) if 'retry_at' in entry else last + RETRY
    _require(earliest > last)
    return None if now < earliest else previous + 1
