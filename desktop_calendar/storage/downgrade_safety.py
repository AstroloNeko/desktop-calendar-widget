"""Prepare *offline copies* for the specific behaviour of the pinned 0.15.0 reader."""
from contextlib import closing
from dataclasses import asdict
import hashlib
import json
import re
import secrets
import sqlite3

from desktop_calendar.assistant.calendar_chat_sessions import _retired_record
from desktop_calendar.reminders.notification_dispatch import TERMINAL
from desktop_calendar.storage.release_evidence import require
from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository, encoded
from calendar_core import Store


def _receipts(db):
    return {row[0]: row[1:] for row in db.execute('SELECT * FROM operation_receipts')}


def _bridge_keys(records):
    by_token = {}
    for key, row in records.items():
        if key.startswith('bridge:'):
            match = re.fullmatch(r'bridge:[0-9a-f]{32}:([a-zA-Z0-9_-]{8,64})', key)
            require(match and by_token.setdefault(match[1], row) == row, 'ambiguous_operation')
    return by_token


def prepare_database(candidate, current, epoch):
    """No synthetic negative receipt: 0.15.0 treats *any* revision as success.

    Only bind exact historical commits proven by both databases at the restored
    tip. A post-snapshot Bridge request cannot safely be represented. Preserve
    its evidence in the protection snapshot and reject before publishing.
    """
    prior = Store(candidate, repository_factory=SqliteCalendarRepository)
    try:
        require(not prior.load_error, 'unreadable_candidate')
        expected = {'events':[asdict(event) for event in prior.events], 'notified':sorted(prior.notified)}
    finally:
        prior.repository.close()
    with closing(sqlite3.connect(current.as_uri()+'?mode=ro&immutable=1', uri=True)) as live, \
            closing(sqlite3.connect(candidate)) as db, db:
        calendar, revision = db.execute('SELECT id,revision FROM calendars').fetchone()
        current_calendar, current_revision = live.execute('SELECT id,revision FROM calendars').fetchone()
        require(calendar == current_calendar and revision <= current_revision, 'calendar_lineage')
        old, now = _receipts(db), _receipts(live)
        require(all(now.get(k) == v for k,v in old.items()), 'receipt_lineage')
        historic, latest = _bridge_keys(old), _bridge_keys(now)
        require(historic == latest, 'post_snapshot_bridge_operation')
        for key in now.keys() - old.keys():
            # Only host-generated one-shot repository keys and proven aliases.
            require(re.fullmatch('[0-9a-f]{32}',key) or key.startswith('bridge:'),
                    'external_operation_requires_review')
        for token, row in historic.items():
            require(row[3] in ('events','events,notified'), 'unprovable_bridge_effect')
            request = {k:expected[k] for k in row[3].split(',')}
            require(row[1] == revision and row[2] == 1 and json.loads(row[4]).get('events')
                    and hashlib.sha256(encoded(request).encode()).hexdigest() == row[0],
                    'unprovable_bridge_effect')
            db.execute('INSERT INTO operation_receipts VALUES(?,?,?,?,?,?,?)',
                       ('bridge:'+epoch+':'+token, *row))
        live.row_factory = sqlite3.Row
        document = SqliteCalendarRepository._document(None, live, include_events=False)
    store = Store(candidate, repository_factory=SqliteCalendarRepository)
    try:
        require(not store.load_error, 'unreadable_candidate')
        # Keep the latest delivery evidence. Both channels, explicit event
        # overrides, legacy habits and both brief slots must stay suspended.
        state = document['settings'].get('native_reminder_state', {})
        previous = store.settings.get('native_reminder_state', {})
        for key in ('deliveries', 'batches', 'handled', 'runtime_actions', 'config_actions'):
            require(set(previous.get(key, {})) <= set(state.get(key, {})), 'lost_delivery_evidence')
        require(state.get('version', 1) == 1, 'unknown_reminder_schema')
        for batch in state.get('batches', {}).values():
            for entry in batch['channels'].values():
                require(entry['status'] in TERMINAL and not entry.get('paused_for_completion'),
                        'notification_requires_review')
        config = dict(store.settings.get('native_reminders', {}))
        config.update(enabled=False, windows=False, qq=False, legacy_explicit=False,
                      brief=dict(config.get('brief', {}), enabled=False, evening_enabled=False,
                                 windows=False, qq=False))
        for rule in config.get('events', {}).values():
            rule.pop('explicit', None)
        store.repository.apply_changes({'notified': store.notified | set(document['notified'])},
            preference_updates={'native_reminders':config, 'native_reminder_state':state,
                                'routine_reminder_enabled':False})
    finally:
        store.repository.close()


def check_auxiliary(profile, protector, *, retire=False):
    """Validate all DPAPI envelopes. Only modify staged copies, never snapshots."""
    jobs = set()
    for path in profile.rglob('*'):
        if path.name == 'configuration.dpapi':
            config = json.loads(protector.decrypt(path.read_bytes()))
            require(config.get('version',1) == 1, 'unsupported_configuration')
            if retire:
                config.update(remote_enabled=False, http_enabled=False, consent=False,
                              token=secrets.token_urlsafe(32))
                path.write_bytes(protector.encrypt(json.dumps(config).encode()))
        if path.name not in ('sessions.sqlite3', 'wechat-jobs.sqlite3'):
            continue
        uri = path.as_uri() + ('?mode=rw' if retire else '?mode=ro&immutable=1')
        with closing(sqlite3.connect(uri, uri=True)) as db, db:
            for rowid, kind, identifier, owner, blob in db.execute('SELECT rowid,* FROM records').fetchall():
                value = json.loads(protector.decrypt(blob))
                if kind == 'wechat-job':
                    jobs.add((path.relative_to(profile), identifier, owner))
                    if retire:
                        require(value['state'] == 'submitted' and value['id'] == identifier,
                                'remote_job_requires_review')
                if retire and kind in ('session','task','operation','request'):
                    if kind in ('task','operation'):
                        require(value['status'] not in ('executing','confirmed','uncertain'),
                                'agent_requires_review')
                    updated = _retired_record(kind, value)
                    if updated != value:
                        db.execute('UPDATE records SET payload=? WHERE rowid=?',
                                   (protector.encrypt(json.dumps(updated).encode()),rowid))
    return jobs
