"""Typed editor projections and commands for the isolated Web client."""
from dataclasses import replace
from datetime import date
import json
import re
from uuid import uuid4

from calendar_core import EventCategory, RoutineItem
from desktop_calendar.reminders.reminder_rules import normalize_event_rule, stored_event_rule
from event_input import build_event_candidate
from habit_schedule import SCHEDULE_FIELDS, validate_schedule_input
from schedule_drag import ScheduleDrag


WRITES = {'saveEvent', 'saveRoutine', 'saveCategory', 'deleteRoutine', 'deleteCategory',
          'completeRoutine', 'bulkEvents', 'commitSchedule', 'redo'}
FIELDS = {name: ('id', 'payload') for name in WRITES}
FIELDS.update(editorRead=('kind', 'id', 'date', 'page'), redo=(),
              previewSchedule=('id', 'payload', 'cursor'))
ROUTINE = ('title', 'kind', 'color', 'enabled', 'reminder_enabled', 'reminder_time', *SCHEDULE_FIELDS)


def existing(item):
    if item is None:
        raise ValueError('对象已删除，请重新打开')
    return item


def routine(store, identifier):
    return next((r for r in store.routines if r.id == identifier), None)


def read(store, p, day):
    kind, identifier = p['kind'], p['id']
    if not re.fullmatch(r'[0-9]{1,7}', p['page']):
        raise ValueError('页码无效')
    offset = int(p['page']) * 32
    if kind == 'completions':
        item = existing(routine(store,identifier))
        history = item.habit_done if item.kind=='habit' else ([item.completed_on] if item.completed_on else [])
        end = max(0,len(history)-offset)
        return dict(total=len(history), days=history[max(0,end-32):end][::-1])
    if kind in ('routines', 'categories'):
        items = store.routines if kind == 'routines' else store.categories
        return dict(total=len(items), rows=[dict(id=x.id, title=x.title if kind == 'routines' else x.name)
                                           for x in items[offset:offset+32]])
    new = identifier == 'new'
    if kind == 'event':
        item = None if new else existing(store.event_by_id(identifier))
        values = dict(title='', date=day.isoformat(), time=None, event_type='general', notes='',
                      duration_days=1, skip_non_working_days=False, end_as_ddl=False, category_id=None,
                      color='#6687F2', color_mode='override', done=False, reminder=None)
        if item:
            values.update({k: getattr(item, k) for k in values if k not in ('date','time')})
            values.update(date=str(item.due_date), time=item.due[11:16] if item.has_time else None)
        categories = list(store.categories[:32])
        selected = store.category_by_id(item.category_id) if item and item.category_id else None
        if selected and selected not in categories:
            categories.append(selected)
        return dict(values=values, categoryTotal=len(store.categories), rule=stored_event_rule(store.settings, identifier),
                    end=str(store.event_end_date(item)) if item else str(day),
                    categories=[dict(id=c.id,name=c.name) for c in categories])
    if kind == 'routine':
        item = RoutineItem('new','', start_on=str(day), weekdays=[day.weekday()], workdays_only=False) if new else existing(routine(store, identifier))
        values = {k:getattr(item,k) for k in ROUTINE}
        start = date.fromisoformat(item.start_on or item.created_on)
        values.update(start_on=str(start), month_day=item.month_day or start.day, year_month=item.year_month or start.month)
        return dict(values=values, done=item.is_done_on(day), planned=store.routine_planned_on(item,day),
                    completions=len(item.habit_done) if item.kind=='habit' else int(bool(item.completed_on)))
    if kind == 'category':
        item = None if new else existing(store.category_by_id(identifier))
        return dict(values=dict(name=item.name if item else '', color=item.color if item else '#6687F2'))
    raise ValueError('编辑对象类型无效')


def shape(data, required):
    if not isinstance(data, dict) or set(data) != set(required):
        raise ValueError('操作字段无效')


def valid_color(value):
    if not isinstance(value, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', value):
        raise ValueError('颜色格式无效')


def command(runtime, method, p, key=None):
    store, service = runtime._store, runtime._core.events
    mutations = runtime._core.mutations
    identifier, data = p['id'], json.loads(p['payload'])
    if not isinstance(data, dict):
        raise ValueError('表单格式无效')
    new = identifier == 'new'
    target = uuid4().hex if new else identifier
    if method == 'saveEvent':
        shape(data, ('values','rule'))
        current = None if new else existing(store.event_by_id(identifier))
        values = data['values']
        rule = data['rule']
        if rule is not None and (not isinstance(rule, dict) or normalize_event_rule(rule) != rule):
            raise ValueError('提醒规则无效')
        if current and isinstance(values,dict) and values.get('reminder') == current.reminder and rule == stored_event_rule(store.settings,identifier):
            values = {k:v for k,v in values.items() if k!='reminder'}
        if rule is not None and (not current or stored_event_rule(store.settings,identifier) != rule):
            if not isinstance(values,dict):
                raise ValueError('事项字段无效')
            values = dict(values, reminder=rule.get('minutes'))
        candidate = build_event_candidate(values, current=current, identifier=target, context=store)
        if current and current.done != candidate.done:
            candidate.snooze_until = None
        preview = service.preview_upsert(candidate, reminder_rule=rule)
    elif method in AUXILIARY:
        return auxiliary(store, mutations, method, identifier, data, target, key)
    elif method == 'bulkEvents':
        action = data.get('action')
        option = {'delete':(), 'shift':('days',), 'category':('category_id',), 'complete':('done',)}.get(action)
        if option is None:
            raise ValueError('批量操作无效')
        shape(data, ('ids','action',*option))
        ids = data['ids']
        if not isinstance(ids,list) or not ids or not all(isinstance(i,str) and 0<len(i)<=200 for i in ids):
            raise ValueError('请选择有效事项')
        if action == 'complete' and type(data['done']) is not bool:
            raise ValueError('完成状态无效')
        preview = service.preview_bulk(ids,action,**{k:data[k] for k in option})
    elif method in ('previewSchedule','commitSchedule'):
        shape(data, ('anchor','target','edge'))
        drag = ScheduleDrag(runtime._history, identifier, data['edge'], date.fromisoformat(data['anchor']), (0,0))
        drag.update(date.fromisoformat(data['target']), (6,0))
        if drag.error:
            raise ValueError(drag.error)
        preview = drag.finish()
        if method == 'previewSchedule' or preview is None:
            return dict(changed=preview is not None)
    else:
        raise ValueError('未知操作')
    result = service.commit(preview, operation_id=key)
    if result.changed:
        runtime._event_changed(result.change)
    return dict(ids=list(result.event_ids), changed=result.changed)


AUXILIARY = ('saveRoutine','saveCategory','deleteCategory','deleteRoutine','completeRoutine')


def auxiliary(store, mutations, method, identifier, data, target, key):
    new = identifier == 'new'
    if method == 'saveRoutine':
        shape(data, ROUTINE)
        if not isinstance(data['title'], str) or not data['title'].strip() or data['kind'] not in ('habit','todo'):
            raise ValueError('习惯名称或类型无效')
        valid_color(data['color'])
        if any(type(data[k]) is not bool for k in ('enabled','workdays_only','reminder_enabled')):
            raise ValueError('习惯开关无效')
        if not isinstance(data['weekdays'], list) or any(type(v) is not int or not 0<=v<=6 for v in data['weekdays']):
            raise ValueError('星期无效')
        if data['reminder_time'] is not None or data['reminder_enabled']:
            if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', str(data['reminder_time'])):
                raise ValueError('提醒时间无效')
        current = RoutineItem(target, data['title']) if new else existing(routine(store, identifier))
        if data['kind'] == 'habit':
            data.update(validate_schedule_input(**{k:data[k] for k in SCHEDULE_FIELDS}))
        else:
            data.update({k:getattr(current,k) for k in SCHEDULE_FIELDS})
        data['title'] = data['title'].strip()
        result = mutations.upsert_routine(replace(current, **data), operation_id=key)
        return dict(id=target, changed=result.changed)
    elif method == 'saveCategory':
        shape(data, ('name','color'))
        valid_color(data['color'])
        if not isinstance(data['name'], str) or not data['name'].strip():
            raise ValueError('分类名称不能为空')
        item = EventCategory(target, **data, sort_order=len(store.categories)) if new else replace(
            existing(store.category_by_id(identifier)), **data)
        return dict(id=target, changed=mutations.upsert_category(item, operation_id=key).changed)
    elif method in ('deleteCategory','deleteRoutine','completeRoutine'):
        if method == 'completeRoutine':
            shape(data, ('day','done'))
            result = mutations.set_routine_completed(identifier,date.fromisoformat(data['day']),data['done'],operation_id=key)
        else:
            shape(data, ())
            remove = mutations.delete_category if method == 'deleteCategory' else mutations.delete_routine
            result = remove(identifier, operation_id=key)
        return dict(changed=result.changed)
