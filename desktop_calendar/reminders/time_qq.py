"""QQ event delivery on the time owner's immutable plans and shared receipt ledger."""
from collections import defaultdict
from copy import deepcopy
from dataclasses import replace
import logging

from calendar_core import Event
from .notification_dispatch import ACK_TIMEOUT, MAX_ATTEMPTS, TERMINAL
from .notification_model import Notice, batch_identity, identity
from .qq_reminders import ACTIONS
from .reminder_engine import CATCHUP, RETRY
from .time_plans import channel_eligible
from .time_retry import _instant


def notice_kind(owner, trigger):
    if trigger.anchor == 'legacy':
        event = Event.from_dict(owner.records[trigger.event_id].fields.copy())
        return 'ddl' if owner.policy.event_has_deadline(event) else 'event'
    return 'ddl' if trigger.anchor == 'deadline' else 'event'


def grants_enabled(binding):
    return (binding is not None and getattr(binding.worker, 'time_reminders', False) is True
            and bool(binding.time_authority) and binding.time_authority == binding.worker.time_authority
            and 'proactive_action' in binding.worker.interaction_capabilities)


def issue_actions(owner, batch, binding, private, now):
    """Bind to this attempt before the handoff. Never upgrade a pre-existing notification."""
    entry = batch['channels']['qq']
    entry.pop('timeGrant', None)
    if not grants_enabled(binding):
        return
    actions = [a for a in ACTIONS[batch['kind']] if a in binding.supported_actions
               and (not private or a == 'acknowledge')]
    if not actions:
        return
    snap = owner.snapshot
    versions = snap['ledger'].get('config_versions', {})
    fields = ('private', 'brief.qq', 'brief.enabled', 'brief.evening_enabled') if batch['kind'] == 'brief' else (
        'private', 'qq', 'enabled')
    entry['timeGrant'] = dict(
        authority=binding.time_authority,
        epoch=snap['revision'].epoch, revision=snap['revision'].generation, scope=binding.scope,
        issued=now.isoformat(), attempt=entry['attempts'], kind=batch['kind'], actions=actions,
        order=identity(entry.get('members', ())), private=private, zone=owner.zone_id,
        versions={name: versions.get(name, 0) for name in fields})


def _attempt(batch, task, queue, now, zone):
    entry = batch['channels']['qq']
    status = entry['status']
    if status == 'dispatching':
        if task not in queue.inflight or now >= _instant(entry['at'],zone) + ACK_TIMEOUT:
            return 'unknown'
        return None
    if status in TERMINAL or entry['attempts'] >= MAX_ATTEMPTS:
        return 'finished'
    if status in ('failed', 'rate_limited'):
        if entry.get('retryable') is not True:
            return 'finished'
        retry = (_instant(entry['retry_at'],zone) if 'retry_at' in entry
                 else _instant(entry['at'],zone) + RETRY)
        if now < retry:
            return None
    elif status != 'pending':
        return None
    return 'dispatching'


def _live(owner, batch, start, now):
    """A prior cloud ID must never be repurposed for another set of items."""
    entry = batch['channels']['qq']
    members = entry.get('members', batch['members'])
    if not members or len(members) > 500:
        return False
    for event, key in members:
        plan = owner.plans.get(event)
        if (not plan or plan.key != key or [event,key] not in batch['members']
                or not start <= plan.instant <= now < plan.instant + CATCHUP
                or key in owner.snapshot['ledger'].get('handled', {})
                or _instant(batch['planned_at'][key],owner.zone_id) != plan.instant
                or not channel_eligible(plan,owner.snapshot,owner.zone_id,'qq')):
            return False
    return True


class EventOutbox:
    def __init__(self, owner):
        self.owner = owner
        self.queue = owner.briefs.delivery
        self.source = None
        self.pending = []
        self.waiting = set()

    def _reload(self, state):
        self.source = self.owner.pending
        self.waiting.clear()
        claimed = set(state.get('deliveries', {}))
        for key, batch in state.get('batches', {}).items():
            if batch.get('kind') not in ('event','ddl') or 'qq' not in batch.get('channels', {}):
                continue
            claimed.update(k for _,k in batch['members'])
            if batch['channels']['qq']['status'] not in TERMINAL:
                self.waiting.add(key)
        self.pending = sorted((p for p in self.owner.plans.values() if p.key not in claimed),
                              key=lambda p:(p.instant,p.key), reverse=True)

    def _new(self, now, start, binding, batches):
        owner = self.owner
        snap = owner.snapshot
        config = snap['config']
        groups = defaultdict(list)
        index = len(self.pending)
        while index and self.pending[index-1].instant <= now:
            index -= 1
            t = self.pending[index]
            if (t.instant < start or now >= t.instant + CATCHUP
                    or t.key in snap['ledger'].get('handled', {})):
                continue
            try:
                if not channel_eligible(t, snap, owner.zone_id, 'qq'):
                    continue
            except (KeyError, ValueError, TypeError, OverflowError):
                owner.review.add(t.event_id)
                continue
            window = t.instant.replace(second=0, microsecond=0)
            if config.get('merge_backlog', True) and window < now.replace(second=0, microsecond=0):
                window = 'backlog'
            groups[notice_kind(owner,t), window if config.get('aggregate',True) else t.key].append(t)
        for (kind, _), group in groups.items():
            for offset in range(0,len(group),500):
                plans = group[offset:offset+500]
                members = [[t.event_id,t.key] for t in plans]
                key = batch_identity(kind, members)
                when = plans[0].instant
                batch = self.queue.new_record(kind,when,when+CATCHUP,members,('qq',),binding.scope)
                batch.update(timeQQ=True, planned_at={t.key:t.instant.isoformat() for t in plans})
                batches[key] = batch
        return index

    def tick(self, now):
        owner, queue = self.owner, self.queue
        snap = owner.snapshot
        state = snap['ledger']
        binding = queue.binding()
        if not binding:
            return
        if self.source is not owner.pending:
            self._reload(state)
        boundary = state.get('qq_cutover', {})
        changed = boundary.get('scope') != binding.scope
        if changed:
            boundary = dict(scope=binding.scope, at=now.isoformat())
        start = _instant(boundary['at'], owner.zone_id)
        private = snap['config'].get('private', False) is not False
        if not grants_enabled(binding):
            binding = replace(binding, supported_actions=())
        batches, outgoing, finished = {}, [], set()
        index = self._new(now,start,binding,batches)
        available = queue.qq.proactive_capability(binding) is True
        for key in sorted(self.waiting.union(batches)):
            batch = batches.get(key) or state['batches'][key]
            entry = batch['channels']['qq']
            task = (key, 'qq', entry['attempts'])
            try:
                status = _attempt(batch, task, queue, now, owner.zone_id)
                if status == 'finished':
                    finished.add(key)
                    continue
                if status == 'unknown':
                    # A lost receipt stays unknown, even if the transport is offline.
                    batch = batches[key] = deepcopy(batch)
                    batch['timeQQ'] = True
                    batch['channels']['qq']['status'] = status
                    finished.add(key)
                    continue
                if (batch['scope'] != binding.scope or key != batch_identity(batch['kind'], batch['members'])
                        or now >= _instant(batch['expires'],owner.zone_id)
                        or not _live(owner,batch,start,now)):
                    if task in queue.inflight:
                        queue.qq.cancel(key,task[2])
                    finished.add(key)
                    continue
                if not status or not available:
                    continue
                batch = batches[key] = deepcopy(batch)
                batch['timeQQ'] = True
                entry = batch['channels']['qq']
                members = entry.setdefault('members', deepcopy(batch['members']))
                attempt = entry['attempts'] + 1
                entry.update(status=status, attempts=attempt, at=now.isoformat(), reason='')
                issue_actions(owner, batch, binding, private, now)
                items = tuple({} if private else {'title':owner.records[event].fields['title'][:200]}
                              for event,_ in members)
                outgoing.append(Notice(key,batch['kind'],_instant(batch['when'],owner.zone_id),
                    _instant(batch['expires'],owner.zone_id),items,attempt=attempt,scope=binding.scope,
                    event_id=members[0][0] if len(members)==1 else ''))
            except (KeyError, ValueError, TypeError, OverflowError):
                owner.review.update(event for event,_ in batch['members'])
                finished.add(key)
        if changed or batches:
            snap['ledger'] = owner.repo.record_qq_events(batches, cutover=boundary if changed else None,
                expected_revision=snap['revision'], expected_ledger=state)
        del self.pending[index:]
        self.waiting.update(batches)
        self.waiting.difference_update(finished)
        for key in finished:
            attempt = (batches.get(key) or state['batches'][key])['channels']['qq']['attempts']
            queue.inflight.discard((key,'qq',attempt))
            queue.replace_on_cancel.discard((key,'qq',attempt))
            queue.qq_notices.pop((key,attempt),None)
        for notice in outgoing:
            queue.inflight.add((notice.key,'qq',notice.attempt))
            queue.qq_notices[notice.key,notice.attempt] = ((),private,notice)
            try:
                queue.qq.send(notice,binding,private)
            except Exception:
                # Queue admission may have succeeded. Only settle from a receipt.
                logging.exception('QQ reminder handoff uncertain')
