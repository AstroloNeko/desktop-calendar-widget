"""Desktop-only fields. A time proposal or an external tool never supplies storage identities."""
from copy import deepcopy
from dataclasses import replace
import re

from calendar_core import Event
from .reminders.reminder_rules import effective_mode
from .reminders.time_plans import resolve
from .time_contract import TimeContractError, _check, _shape, decode_timing


def _display_rule(old):
    if not old:
        return dict(mode='off')
    rule = deepcopy(old.rule or {})
    if old.timing is None:
        event = Event.from_dict(old.fields.copy())
        mode = effective_mode(event, rule)
        if mode == 'disabled':
            label = '已关闭'
        elif mode == 'absolute':
            label = rule['at'].replace('T', ' ')
        elif 'minutes' in rule or (event.has_time and not rule):
            label = f"提前 {rule.get('minutes', event.reminder)} 分钟"
        elif 'days' in rule:
            label = f"提前 {rule['days']} 天 · {rule.get('time', '原时刻')}"
        else:
            label = '跟随默认设置'
        return dict(mode='legacy', label=label, custom=mode not in ('default','disabled'))
    if not rule or rule.get('mode') == 'off':
        return dict(mode='off')
    _check(rule.get('mode')=='zoned','reminder_review_required')
    if rule['anchor']=='block':
        rule.pop('blockId')
        rule['anchor']='start'
    return rule


def editor_options(old, snapshot):
    result = dict(categories=[dict(id=c.id,name=c.name,color=c.color) for c in snapshot['categories']],
                  remindersEnabled=snapshot['config'].get('enabled') is True,
                  reminder=_display_rule(old))
    if old:
        fields = old.fields
        result['details'] = dict(categoryId=fields['category_id'],color=fields['color'],
                                 colorMode=fields['color_mode'],notes=fields['notes'])
    return result


def with_details(candidate, details, categories):
    _shape(details, ('categoryId','color','colorMode','notes'))
    cid, mode, color, notes = (details[k] for k in ('categoryId','colorMode','color','notes'))
    _check(cid is None or type(cid) is str and cid.strip(), 'missing_category')
    category = next((c for c in categories if c.id==cid), None)
    _check(cid is None or category is not None, 'missing_category')
    _check(mode in ('override','inherit') and (category or mode=='override'), 'invalid_color_mode')
    _check(type(color) is str and re.fullmatch('#[0-9a-fA-F]{6}',color), 'invalid_color')
    _check(mode!='inherit' or color==category.color, 'category_color')
    if notes != candidate.fields['notes']:
        _check(type(notes) is str and '\0' not in notes and len(notes)<=8000, 'invalid_notes')
    return replace(candidate, fields=dict(candidate.fields,category_id=cid, color_mode=mode,
                                          color=color, notes=notes))


def with_reminder(candidate, requested, policy):
    """The owner binds a user-visible start to the sole block, never to a supplied ID."""
    rule = candidate.rule
    if requested is not None:
        _check(type(requested) is dict and requested.get('mode') in ('off','zoned'),
               'invalid_reminder_mode')
        rule = requested.copy()
        if rule['mode']=='off':
            _shape(rule, ('mode',))
        else:
            _check(rule.get('anchor') in ('start','deadline','absolute') and 'blockId' not in rule,
                   'invalid_reminder_anchor')
            if rule['anchor']=='start' and candidate.timing['blocks']:
                block, = candidate.timing['blocks']
                rule.update(anchor='block',blockId=block['blockId'])
    if candidate.timing and rule and rule.get('mode')!='off':
        _check(rule.get('mode')=='zoned', 'reminder_review_required')
        timing = decode_timing(candidate.timing, is_workday=policy.is_workday)
        try:
            resolve(timing, rule)
        except TimeContractError as error:
            if str(error) in ('ambiguous_time','nonexistent_time','invalid_fold','unknown_zone','invalid_local'):
                raise TimeContractError('reminder_'+str(error)) from None
            raise
        except (ValueError, OverflowError):
            raise TimeContractError('invalid_reminder_clock') from None
    return replace(candidate, rule=rule)
