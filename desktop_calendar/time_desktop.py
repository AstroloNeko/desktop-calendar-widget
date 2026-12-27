"""Read adapters for the desktop clients of the isolated time owner."""
from copy import deepcopy
import json
from uuid import uuid4
from . import bridge_editor
import re
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from time import perf_counter

from .bridge_projection import CalendarProjection
from calendar_core import Store
from .time_contract import _check, _shape, _day
from .storage.time_records import Aggregate
from .time_projection import DayPolicy, calculate_range, decode_item
from .time_service import Moment, _boundary, overdue
from .time_views import ViewCache


def _page(value):
    _check(type(value) is str and value.isascii() and value.isdigit() and len(value)<=8,'invalid_page')
    return int(value)


class QuickContext(DayPolicy):
    def __init__(self,snapshot):
        super().__init__(snapshot['date_states'])
        self.categories = snapshot['categories']

    category_by_id = Store.category_by_id
    sorted_categories = Store.sorted_categories


class EditorDraft(QuickContext):
    """Detached Store rule context. Only the owner can publish the result."""
    routine_planned_on = Store.routine_planned_on
    persist_routine = Store.persist_routine

    def __init__(self, snapshot):
        super().__init__(snapshot)
        self.routines = list(snapshot['routines'])
        self.settings = {}
        self.notified = set()
        self.events = []  # Repository handles both legacy and native references.
        self.changed = False

    def _commit_fields(self, *, operation_id, categories=None, routines=None, **unused):
        # Notification claims are durable and never cleared by editor changes.
        if categories is not None:
            self.changed = categories != self.categories
            self.categories = categories
        if routines is not None:
            self.changed = routines != self.routines
            self.routines = routines

    _publish_event_references = Store._publish_event_references

    def upsert_category(self, item, **options):
        Store.upsert_category(self,item,**options)
        return self

    def delete_category(self, identifier, **options):
        Store.delete_category(self,identifier,**options)
        return self

    def upsert_routine(self, item, **options):
        self.persist_routine(Store.prepare_routine(self,item),**options)
        return self

    def delete_routine(self, identifier, **options):
        Store.delete_routine(self,identifier,**options)
        return self

    def set_routine_completed(self, identifier, day, done, **options):
        # The Store method updates references after saving. Isolate that row.
        self.routines = [deepcopy(r) if r.id == identifier else r for r in self.routines]
        Store.set_routine_completed(self,identifier,day,done,**options)
        return self


def _shift(record, days):
    delta = timedelta(days=days)
    if record.timing is None:
        due = record.fields['due']
        start = _day(due[:10]) + delta
        _day(str(start))
        return replace(record,fields=dict(record.fields,due=str(start)+due[10:]))
    timing = deepcopy(record.timing)
    anchor = timing['anchor'] or {}
    _check(anchor or timing['blocks'], 'fixed_deadline_only')
    for name in ('date','startDate','endDate','endDateExclusive'):
        if name in anchor:
            anchor[name] = str(_day(anchor[name],exclusive=name=='endDateExclusive') + delta)
    moments = [anchor[k] for k in ('at','startAt') if k in anchor]
    moments.extend(b[k] for b in timing['blocks'] for k in ('start','end'))
    for m in moments:
        m['local'] = (datetime.fromisoformat(m['local'])+delta).isoformat(timespec='minutes')
        m.pop('fold',None)  # Ambiguous destinations need an explicit editor choice.
    return replace(record,timing=timing)


def _bulk(owner, cursor, key, identifier, data):
    _check(type(data) is dict, 'invalid_payload')
    action = data.get('action')
    options = {'complete':('done',),'category':('category_id',),'shift':('days',),'delete':()}
    _check(type(action) is str and action in options,'unsupported_bulk')
    _shape(data, ('action','ids',*options[action]))
    ids = data['ids']
    _check(type(ids) is list and ids and all(type(i) is str and i in owner.records for i in ids)
           and len(set(ids))==len(ids) and (identifier=='new' or ids==[identifier]),'unsupported_bulk')
    if action=='complete':
        _check(type(data['done']) is bool,'invalid_completion')
    elif action=='category':
        cid = data['category_id']
        category = QuickContext(owner.snapshot).category_by_id(cid)
        _check(cid is None or category is not None and category.id==cid,'missing_category')
    elif action=='shift':
        _check(type(data['days']) is int and abs(data['days'])<=365000,'invalid_shift')
    changes = {}
    for i in ids:
        old = owner.records[i]
        fields = old.fields
        if action!='category':
            _check(not fields['snooze_until'] and i not in owner.snapshot['ledger'].get('snoozes',{}),
                   'snooze_review_required')
        if action=='complete':
            value = replace(old,fields=dict(fields,done=data['done']))
        elif action=='category':
            updated = dict(fields,category_id=cid)
            if fields['color_mode']=='inherit':
                if category:
                    updated['color'] = category.color
                else:
                    updated['color_mode'] = 'override'
            value = replace(old,fields=updated)
        elif action=='shift':
            value = _shift(old,data['days']) if data['days'] else old
            from .reminders.time_plans import plan
            item, legacy = decode_item(value,owner.policy)
            plan(item,legacy,owner.policy,owner.snapshot,owner.zone_id)
        else:
            value = None
        changes[i] = value
    return owner._commit('apply_changes',key,cursor,changes)


def command(owner, cursor, method, p):
    _check(not owner.snapshot['series'], 'series_read_only')
    if method == 'editorRead':
        _shape(p, ('kind','id','date','page'))
        _check(p['kind']!='event' or p['id']=='new','use_time_editor')
        return dict(cursor=cursor, **bridge_editor.read(EditorDraft(owner.snapshot),p,_day(p['date'])))
    if method == 'previewSchedule':
        from .time_schedule import schedule
        _shape(p, ('cursor','id','payload'))
        _check(p['cursor']==cursor,'stale_cursor')
        _check(type(p['payload']) is str and len(p['payload'])<=65536,'invalid_payload')
        return schedule(owner,cursor,p['id'],json.loads(p['payload']))
    operation = p.get('operation')
    _check(type(operation) is str and re.fullmatch(r'[a-zA-Z0-9_-]{8,64}',operation),'invalid_operation')
    key = 'bridge:' + cursor['epoch'] + ':' + operation
    if method == 'receipt':
        _shape(p, ('operation',))
        receipt = owner.repo.receipt(key)
        return dict(persistent=True,committedRevision=receipt['committed_revision'] if receipt else None)
    _check(p.get('cursor')==cursor,'stale_cursor')
    _check(not owner.repo.receipt(key),'already_committed')
    if method in ('undo','redo'):
        _shape(p, ('cursor','operation'))
        target = owner.repo.history_target(method,owner.snapshot['revision'])
        if not target:
            return dict(changed=False)
        return owner._commit(method,key,cursor,expected_operation=target)
    if method == 'create':
        _shape(p, ('cursor','operation','date','title'), ('kind','color','categoryId','colorMode'))
        color, mode, category = p.get('color'),p.get('colorMode'),p.get('categoryId')
        _check(type(p['title']) is str and 0<len(p['title'].strip())<=200,'invalid_title')
        _check(p.get('kind','general') in ('general','urgent','ddl'),'invalid_kind')
        _check(color is None or type(color) is str and re.fullmatch('#[0-9a-fA-F]{6}',color),'invalid_color')
        _check(mode is None or mode=='inherit' and category or mode=='override' and color,'invalid_color_mode')
        _check('categoryId' not in p or type(category) is str and category.strip(),'invalid_category')
        event = Store.make_quick_event(p['title'],_day(p['date']),color=color,event_type=p.get('kind','general'),
             category_id=category or '',color_mode=mode,context=QuickContext(owner.snapshot))
        _check(event.id not in owner.records,'identity_conflict')
        result = owner._commit('apply_changes',key,cursor,{event.id:Aggregate(asdict(event),None)})
        return dict(result,ids=[event.id])
    _shape(p, ('cursor','operation','id','payload'))
    _check(type(p['payload']) is str and len(p['payload'])<=65536,'invalid_payload')
    data = json.loads(p['payload'])
    identifier = p['id']
    _check(type(identifier) is str and identifier.strip(),'invalid_id')
    if method == 'commitSchedule':
        from .time_schedule import schedule
        return schedule(owner,cursor,identifier,data,key)
    if method == 'bulkEvents':
        return _bulk(owner,cursor,key,identifier,data)
    _check(method in bridge_editor.AUXILIARY and type(data) is dict,'invalid_payload')
    draft = EditorDraft(owner.snapshot)
    target = uuid4().hex if identifier=='new' else identifier
    result = bridge_editor.auxiliary(draft,draft,method,identifier,data,target,key)
    table = 'categories' if method.endswith('Category') else 'routines'
    if method == 'saveRoutine':
        commit = owner._commit('save_routine',key,cursor,bridge_editor.routine(draft,target))
    else:
        commit = owner._commit('apply_auxiliary',key,cursor,table,getattr(draft,table))
    return {**result, **commit}


class DesktopViews:
    def __init__(self):
        self.month = ViewCache()
        self.workspace = ViewCache()
        self.settings_version = uuid4().hex

    def presentation(self, owner, cursor, method, p):
        saved = owner.snapshot['preferences']
        if method in ('saveAppearance','saveReminders'):
            from .bridge_settings import validated_appearance
            from .storage.time_repository import DISPLAY_KEYS
            from .storage.time_records import unique
            _shape(p, ('version','payload'))
            version = self.presentation(owner,cursor,'settingsState',{})['version']
            _check(p['version']==version,'设置已变化，请重新打开设置后再保存。')
            _check(type(p['payload']) is str and len(p['payload'])<=65536,'invalid_payload')
            patch = json.loads(p['payload'],object_pairs_hook=unique)
            _check(type(patch) is dict and patch,'invalid_settings')
            route = None
            if method=='saveAppearance':
                _check(patch.keys() <= DISPLAY_KEYS,'invalid_appearance')
                normalized = validated_appearance(self.presentation(owner,cursor,'appearanceState',{}),patch)
                patch = {key:normalized[key] for key in patch}
                kind = 'appearance'
            else:
                authorized = patch.pop('authorized',False)
                _check(type(authorized) is bool, 'invalid_settings')
                if owner._core is None:
                    _check(not authorized, 'remote_unavailable')
                else:
                    # This runs under the delivery locks and the verified worker generation.
                    status, scope = owner.briefs.delivery.qq_status()
                    route = 'verified' if authorized and status=='available' and scope else 'disable_only'
                kind = 'reminders'
            result = owner._commit('save_settings','settings:'+uuid4().hex,cursor,kind,patch,route=route)
            if result['changed']:
                self.settings_version = uuid4().hex
            return self.presentation(owner,result['cursor'],'settingsState',{})
        if method=='briefPreview':
            from .reminders.time_summary import preview
            _shape(p, ('slot','payload'))
            _check(type(p['payload']) is str and len(p['payload'])<=65536,'invalid_payload')
            draft = json.loads(p['payload'])
            _shape(draft, ('brief','private'), ('zone',))
            _check(type(draft['brief']) is dict and type(draft['private']) is bool,'invalid_preview')
            # The isolated owner, not the host OS or renderer, selects the day and zone.
            day = datetime.now(owner.zone).date().isoformat()
            private = owner.snapshot['config'].get('private', False) is not False or draft['private']
            return preview(owner.snapshot,day,p['slot'],owner.zone_id,draft['brief'],private)
        if method in ('setDisplay','setSidebar'):
            _check(p.get('cursor')==cursor,'stale_cursor')
            if method=='setDisplay':
                _shape(p, ('mode','cursor'))
                _check(p['mode'] in ('week','flow','timeline'),'invalid_view')
                values = dict(web_global_view=p['mode'])
                if p['mode']!='week':
                    values['global_display_mode']=p['mode']
            else:
                _shape(p, ('open','width','cursor'))
                width = _page(p['width'])
                _check(100<=width<=800 and p['open'] in ('yes','no'),'invalid_sidebar')
                values = dict(web_sidebar_width=width,web_sidebar_open=p['open']=='yes')
            if any(saved.get(k)!=v for k,v in values.items()):
                owner.repo.save_layout(values,expected_revision=owner.snapshot['revision'])
                saved.update(values)
            return {}
        if method=='commandSearch':
            _shape(p, ('group','page','text'))
            _check(not owner.snapshot['series'],'series_read_only')
            group, page = p['group'], _page(p['page'])
            _check(group in ('search','ddl','week') and type(p['text']) is str
                   and len(p['text'])<=200 and page<=1000000,'invalid_search')
            if group=='search':
                index = owner.views.search_index(owner.snapshot,cursor,owner.zone_id)
                start = page*20
                found = index.query(p['text'].strip(),limit=start+21,time_grid=True)
                return dict(cursor=cursor,more=len(found)>start+20,rows=[
                    dict(id=r.key,title=r.title,kind=r.kind,
                         date=str(r.document.start if r.document else r.target_date or ''))
                    for r in found[start:start+20]])
        else:
            _shape(p, ())
        if method=='settingsState' and owner._core is not None:
            from .bridge_settings import snapshot
            return snapshot(owner)
        if method in ('appearanceState','settingsState'):
            from .bridge_settings import appearance, REMINDERS
            prefs = appearance(SimpleNamespace(settings={'theme':'slate',**saved}))
            if method=='appearanceState':
                return prefs
            from .reminders.reminder_engine import normalize_config
            config = normalize_config(owner.snapshot['config'])
            from version import __version__
            return dict(version=self.settings_version, appearance=prefs, provider={}, remote={},
                        productVersion=__version__, isolatedTimeZone=owner.zone_id,
                        reminders={k:config[k] for k in (*REMINDERS,'brief')}, storage='SQLite')
        categories = [dict(id=c.id,name=c.name,color=c.color) for c in owner.snapshot['categories']]
        if method=='workspaceState':
            mode = saved.get('web_global_view',saved.get('global_display_mode'))
            width = saved.get('web_sidebar_width')
            return dict(mode=mode if mode in ('week','timeline') else 'flow',
                        width=width if type(width) is int and 100<=width<=800 else 260,
                        opened=saved.get('web_sidebar_open',True) is not False,
                        theme=saved.get('theme','slate'),categories=categories)
        now = datetime.now(timezone.utc)
        day = timedelta(days=1)
        pinned, regular, completed, boundaries = [], [], [], []
        for identifier, record in owner.records.items():
            item,_ = decode_item(record,owner.policy)
            deadline = item.timing.deadline
            if deadline is None or (item.completed and method!='commandSearch'):
                continue
            if isinstance(deadline,Moment):
                end = deadline.instant
            elif item.legacy_deadline_clock is not None:
                end = datetime.combine(deadline,item.legacy_deadline_clock,owner.zone).astimezone(timezone.utc)
            else:
                end = _boundary(deadline+day,owner.zone)
            past = overdue(item,now,owner.zone_id)
            soon = past or end<=now+day
            if not past:
                boundaries.append(end if soon else end-day)
            fields = record.fields
            row = dict(id=identifier,title=fields['title'],color=fields['color'],
                       tier='overdue' if past else 'due_soon' if soon else 'future',
                       end=end.astimezone(owner.zone).replace(tzinfo=None).isoformat(timespec='minutes'))
            if method=='commandSearch':
                row['date']=str(end.astimezone(owner.zone).date() if isinstance(deadline,Moment) else deadline)
            if item.completed:
                row['tier']='completed'
                completed.append((end,identifier,row))
            else:
                (pinned if soon else regular).append((end,identifier,row))
        if method=='commandSearch':
            deadlines = [dict(id=key,title=r['title'],kind='event',tier=r['tier'],date=r['date'])
                         for bucket in (pinned,regular,completed) for _,key,r in sorted(bucket)]
            if group=='week':
                today = now.astimezone(owner.zone).date()
                result, sources, warnings = calculate_range(owner.snapshot,str(today),str(today+7*day),owner.zone_id)
                _check(not set(result.issues)-{'conflict_limit'} and not warnings,'incomplete_projection')
                rows = {r['id']:r for r in deadlines if r['tier']=='overdue'}
                for part in result.days:
                    for item in part.items:
                        if not item.completed:
                            rows.setdefault(item.event_id,dict(id=item.event_id,title=sources[item.event_id]['title'],
                                                              kind='event',date=str(part.day)))
                deadlines = list(rows.values())
            start = page*32
            return dict(cursor=cursor,more=len(deadlines)>start+32,rows=deadlines[start:start+32])
        def group(rows):
            return dict(total=len(rows),rows=[r for _,_,r in sorted(rows)[:4]])
        return dict(cursor=cursor,theme=saved.get('theme','slate'),categories=categories,
                    agendaOpen=saved.get('agenda_open',True),
                    pinned=group(pinned),regular=group(regular),
                    nextBoundary=min(boundaries).timestamp()*1000 if boundaries else None)

    def invalidate(self, ids):
        self.month.invalidate(ids)
        self.workspace.invalidate(ids)

    def render(self, snapshot, cursor, zone, method, p):
        patch = method == 'renderEvent'
        _shape(p, ('date','id') if patch else ('date','page'))
        started = perf_counter()
        cache = self.month
        old = cache.data
        previous_key = getattr(cache,'key',None)
        changed = cache.changed.copy()
        data = cache.read(snapshot,cursor,p['date'],'compact',zone,desktop=True)
        rebuilt = old is not data
        rows = data['entries']
        if patch:
            identifier = p['id']
            if (not old or previous_key != cache.key or changed != {identifier} or
                    old['cursor']['seq']+1 != cursor['seq']):
                return dict(cursor=cursor,reload=True)
            before = next((r for r in old['entries'] if r.get('eventId')==identifier),None)
            row = next((r for r in rows if r.get('eventId')==identifier),None)
            positions = {}
            for i in row['days'] if row else ():
                rank = CalendarProjection._key(row,i)
                positions[i] = sum(i in other['days'] and CalendarProjection._key(other,i)<rank
                                   for other in rows)
            touched = set(before['days'] if before else ()) | set(positions)
            result = dict(row=row,positions=positions,dots={i:data['dots'][i] for i in touched},
                          ddlChanged=any(r and r['deadline']>=0 for r in (before,row)))
        else:
            start = _page(p['page'])
            result = dict(days=data['days'],rows=rows[start:start+128],dayStates=data['dayStates'],
                          dots=data['dots'],next=str(start+128) if start+128<len(rows) else None)
        result = deepcopy(result)
        metrics = dict(scans=int(rebuilt and not cache.last_partial),
                       expansions=len(changed) if rebuilt and cache.last_partial else 0,
                       projections=int(rebuilt),backendMs=(perf_counter()-started)*1000)
        return dict(result,cursor=cursor,metrics=metrics,issues=list(data['issues']))

    def schedule(self, snapshot, cursor, zone, p):
        _shape(p, ('date','mode','page','filter'), ('focus',))
        _check(p['mode'] in ('flow','timeline') and type(p['filter']) is str,'invalid_view')
        page = _page(p['page'])
        selected = json.loads(p['filter'])
        focus = p.get('focus')
        _check(selected is None or type(selected) is list and
               all(v is None or type(v) is str for v in selected),'invalid_filter')
        selection = (frozenset(selected),focus) if selected is not None else None
        data = self.workspace.read(snapshot,cursor,p['date'],p['mode'],zone,
                                   desktop=True,selection=selection)
        result = {k:data[k] for k in ('days','dayLabels','total','unfinished','deadlines','cursor','issues')}
        if p['mode']=='timeline':
            rows = data['rows']
            page = min(page,max(0,len(rows)-1)//32)
            if focus:
                page = next((i//32 for i,row in enumerate(rows) if row['id']==focus),page)
            result.update(page=page,rows=rows[page*32:page*32+32])
        else:
            result['weeks'] = data['weeks']
        return deepcopy(result)
