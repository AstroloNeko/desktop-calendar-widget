"""Detached, complete event aggregates. SQL helpers operate inside the caller's transaction."""
from dataclasses import asdict, dataclass
from datetime import datetime
import json
import re

from calendar_core import Event, Store, normalize_category_id
from desktop_calendar.reminders.reminder_rules import CONFIG_KEY, normalize_event_rule
from desktop_calendar.time_contract import decode_timing
from . import sqlite_schema_v2 as schema
from .sqlite_calendar_repository import encoded
from .sqlite_calendar_schema import COLUMNS, preference_scope

FIELDS = tuple(COLUMNS['events'])
COMMON = tuple(k for k in FIELDS if k not in schema.LEGACY)
BLOCK_FIELDS = 'ordinal,block_id,start_wall,end_wall,availability,start_utc,end_utc'


@dataclass(frozen=True)
class Aggregate:
    fields: dict
    timing: dict | None  # None means a complete v1 Event, never an empty native timing.
    rule: dict | None = None


@dataclass(frozen=True)
class Stored:
    value: Aggregate
    order: int


def require(ok, code='invalid_aggregate'):
    if not ok:
        raise ValueError(code)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), 'duplicate_field')
    return obj


class Context:
    # Reuse Store's effective-day rules, without opening a v1 Store over a v2 file.
    is_workday = Store.is_workday

    def __init__(self, db):
        self.db = db
        self.calendar = db.execute('SELECT id FROM calendars').fetchone()[0]
        self.days = None
        self.categories = None
        row = db.execute('SELECT value_json FROM preferences WHERE key=?',(CONFIG_KEY,)).fetchone()
        self.config = json.loads(row[0], object_pairs_hook=unique) if row else {}
        require(type(self.config) is dict and type(self.config.get('version',1)) is int
                and self.config.get('version',1)==1 and type(self.config.get('events',{})) is dict,
                'unsupported_reminder_config')
        self.rules = self.config.get('events',{})

    def date_status(self, day):
        if self.days is None:
            self.days = dict(self.db.execute('SELECT day,state FROM date_states'))
        return self.days.get(day.isoformat())

    def validate(self, key, value, *, decoded=None):
        require(type(value) is Aggregate and type(value.fields) is dict)
        fields = value.fields
        legacy = value.timing is None
        require(fields.keys()==set(FIELDS if legacy else COMMON) and fields['id']==key)
        require(type(key) is str and key.strip() and type(fields['title']) is str and fields['title'].strip())
        require(type(fields['notes']) is str and type(fields['done']) is bool
                and type(fields['created_at']) is str and fields['created_at'])
        require(type(fields['color']) is str and re.fullmatch('#[0-9a-fA-F]{6}',fields['color']))
        require(fields['reminder'] is None or type(fields['reminder']) is int and fields['reminder']>=0)
        if fields['snooze_until'] is not None:
            datetime.fromisoformat(fields['snooze_until'])
        cid = fields['category_id']
        require(normalize_category_id(cid)==cid and fields['color_mode'] in ('override','inherit'))
        if cid is not None:
            if self.categories is None:
                self.categories = dict(self.db.execute('SELECT id,color FROM categories'))
            require(cid in self.categories,'missing_category')
        if fields['color_mode']=='inherit':
            require(cid is not None and self.categories[cid]==fields['color'],'category_color')
        if value.rule is not None:
            require(type(value.rule) is dict, 'invalid_rule')
            if not legacy and value.rule.get('mode') == 'zoned':
                from desktop_calendar.reminders.time_plans import resolve
                decoded = decoded or decode_timing(value.timing, is_workday=self.is_workday)
                resolve(decoded, value.rule)
            else:
                require(normalize_event_rule(value.rule)==value.rule,'invalid_rule')
        if legacy:
            require(all(type(fields[k]) is bool for k in ('has_time','skip_non_working_days','end_as_ddl')))
            require(type(fields['duration_days']) is int and asdict(Event.from_dict(fields.copy()))==fields)
            return None
        require(fields['event_type'] in ('general','urgent'))
        return decoded if decoded is not None else decode_timing(value.timing,is_workday=self.is_workday)

    def read(self, key=None):
        # Two indexed queries for one target, or two scans for a whole snapshot, never N+1.
        params = () if key is None else (self.calendar,key)
        blocks = {}
        sql = 'SELECT event_id,'+BLOCK_FIELDS+' FROM time_blocks'
        if key is not None:
            sql += ' WHERE calendar_id=? AND event_id=?'
        for row in self.db.execute(sql+' ORDER BY event_id,ordinal',params):
            blocks.setdefault(row[0],[]).append(tuple(row)[1:])
        sql = 'SELECT * FROM events' + ('' if key is None else ' WHERE calendar_id=? AND id=?')
        result = {}
        for row in self.db.execute(sql+' ORDER BY order_key,id',params):
            identifier = row['id']
            legacy = row['time_version']==1
            fields = {k:row[k] for k in (FIELDS if legacy else COMMON)}
            for k in ('done','has_time','skip_non_working_days','end_as_ddl'):
                if k in fields:
                    require(fields[k] in (0,1))
                    fields[k] = bool(fields[k])
            timing = decoded = None
            if not legacy:
                children = blocks.pop(identifier,[])
                decoded = schema.read_timing(row['timing_json'],row['tz_rules'],children,is_workday=self.is_workday)
                timing = json.loads(row['timing_json'])
                timing['blocks'] = [dict(blockId=b,start=json.loads(s),end=json.loads(e),availability=a)
                                    for _,b,s,e,a,_,_ in children]
            item = Aggregate(fields,timing,self.rules.get(identifier))
            self.validate(identifier,item,decoded=decoded)
            result[identifier] = Stored(item,row['order_key'])
        require(not blocks,'orphan_block')
        return result

    def write(self, calendar, key, before, after, generation):
        db = self.db
        if after is None:
            db.execute('DELETE FROM time_blocks WHERE calendar_id=? AND event_id=?',(calendar,key))
            db.execute('DELETE FROM events WHERE calendar_id=? AND id=?',(calendar,key))
            return
        value = after.value
        timing = self.validate(key,value)
        if timing is None and before is not None and before.value.timing is not None:
            db.execute('DELETE FROM time_blocks WHERE calendar_id=? AND event_id=?',(calendar,key))
        header = None if timing is None else encoded({k:v for k,v in value.timing.items() if k!='blocks'})
        names = (*schema.EVENT_COLUMNS,'time_version','timing_json','tz_rules')
        args = (calendar,*(value.fields.get(k) for k in FIELDS),after.order,generation,
                2 if timing else 1,header,schema.TZ_RULES if timing else None)
        updates = ','.join(f'{k}=excluded.{k}' for k in names if k not in ('id','calendar_id'))
        db.execute(f"INSERT INTO events({','.join(names)}) VALUES({','.join('?' for _ in names)}) "
                   f"ON CONFLICT(calendar_id,id) DO UPDATE SET {updates}",args)
        if timing is None:
            return
        existing = {r[1]:tuple(r) for r in db.execute(
            f'SELECT {BLOCK_FIELDS} FROM time_blocks WHERE calendar_id=? AND event_id=?',(calendar,key))}
        desired = {}
        for i,b in enumerate(timing.blocks):
            raw = value.timing['blocks'][i]
            desired[b.block_id] = (i,b.block_id,encoded(raw['start']),encoded(raw['end']),b.availability,
                                   int(b.start.instant.timestamp()),int(b.end.instant.timestamp()))
        # Release moved ordinals first, so swaps work without replacing unchanged siblings.
        for bid,row in existing.items():
            if desired.get(bid)!=row:
                db.execute('DELETE FROM time_blocks WHERE calendar_id=? AND event_id=? AND block_id=?',
                           (calendar,key,bid))
        for bid,row in desired.items():
            if existing.get(bid)!=row:
                db.execute(f'INSERT INTO time_blocks(calendar_id,event_id,time_version,{BLOCK_FIELDS}) '
                           'VALUES(?,?,2,?,?,?,?,?,?,?)',(calendar,key,*row))

    def write_rules(self, calendar, changes):
        rules = self.rules.copy()
        for key,target in changes.items():
            if target is None or target.value.rule is None:
                rules.pop(key,None)
            else:
                rules[key] = target.value.rule
        if rules!=self.rules:
            self.db.execute('INSERT INTO preferences VALUES(?,?,?,?) ON CONFLICT(calendar_id,key) '
                            'DO UPDATE SET value_json=excluded.value_json',
                            (calendar,preference_scope(CONFIG_KEY),CONFIG_KEY,encoded(dict(self.config,events=rules))))
