"""Stage local reminder preferences and delivery boundaries in the same transaction."""
from copy import deepcopy
from datetime import datetime, timezone

from .notification_model import BRIEF_SLOTS, brief_enabled, brief_policy_key
from .reminder_config import config_plan, put, verify_plan
from .reminder_engine import normalize_config
from .time_plans import plan
from ..time_contract import _check, _zone
from ..time_projection import DayPolicy, decode_item


def prepare(raw, ledger, patch, records, document, zone, *, route=None):
    before = normalize_config(raw)
    versions = ledger.get('config_versions', {})
    _check(type(versions) is dict, 'delivery_review_required')
    proposal = config_plan(dict(config=before, versions=versions), patch)
    if not proposal['fields']:
        return None
    after = verify_plan(proposal, before, versions)
    # The minimal time lab cannot change routes. A disconnected desktop can
    # disable them, but cannot authorize a new push or reveal private titles.
    if route is None:
        _check(not proposal['fields'].keys() & {'qq','brief.qq'}, 'remote_unavailable')
    if proposal['remote_authorization'] and (after['qq'] or after['brief']['qq']):
        _check(route == 'verified','remote_unavailable')
    stored = deepcopy(raw)
    stored['legacy_explicit'] = before['legacy_explicit']
    versions = ledger.setdefault('config_versions', {})
    for field, edit in proposal['fields'].items():
        put(stored, field, edit['after'])
        versions[field] = versions.get(field, 0) + 1
    _check(normalize_config(stored)==after, 'invalid_reminder_config')
    now = datetime.now(timezone.utc)
    local = now.astimezone(_zone(zone)).replace(tzinfo=None).isoformat()
    boundaries = ledger.setdefault('config_cutovers', {})
    _check(type(boundaries) is dict, 'cutover_review_required')
    for channel in ('windows','qq'):
        if after[channel] and not before[channel]:
            boundaries['event.'+channel] = now.isoformat()
    if after['enabled'] and not before['enabled']:
        for channel in ('windows','qq'):
            boundaries['default_event.'+channel] = now.isoformat() if channel=='windows' else local
    for slot in BRIEF_SLOTS:
        old, new = before['brief'], after['brief']
        for channel in ('windows','qq'):
            if new[channel] and brief_enabled(new,slot) and not (old[channel] and brief_enabled(old,slot)):
                boundaries[brief_policy_key(slot)+'.'+channel] = local
    for batch in ledger.get('batches',{}).values():
        for channel in ('windows','qq'):
            entry = batch['channels'].get(channel)
            if not entry or entry['status'] not in ('pending','failed','rate_limited'):
                continue
            enabled = after[channel]
            if batch['kind']=='brief':
                enabled = after['brief'][channel] and brief_enabled(after['brief'],batch.get('brief_slot','morning'))
            if not enabled:
                entry.update(status='cancelled',reason='提醒或通知通道设置已关闭')

    policy = DayPolicy(document['date_states'])
    snap = dict(ledger=ledger, notified=set(document['notified']))
    for record in records.values():
        item, legacy = decode_item(record.value, policy)
        new_plan = plan(item, legacy, policy, dict(snap,config=stored), zone)
        if not new_plan or new_plan.instant >= now:
            continue
        # Compare identities even when the old v1 marker hides the prior plan.
        # Only this comparison omits markers. The new plan and dispatch keep them.
        prior = dict(snap,config=raw)
        if legacy is not None:
            prior['notified'] = frozenset()
        previous = plan(item, legacy, policy, prior, zone)
        # Moving a default clock into the past is not an instruction to catch up.
        # Never overwrite existing claims, including failed and unknown sends.
        if previous and previous.key != new_plan.key:
            ledger.setdefault('deliveries',{}).setdefault(new_plan.key,
                dict(status='expired',at=now.isoformat(),attempts=0))
    return stored
