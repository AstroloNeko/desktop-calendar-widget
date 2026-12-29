"""One bounded interpretation step for the time owner. No calendar access or authority."""
from copy import deepcopy
import json
import time

from .calendar_chat_protocol import ChatError, fail
from .calendar_chat_tools import FIELDS, SCHEMAS, obj, text, validate
from .operation_plan import compile_proposal, validate_target_plan

_BOOL = {'type': 'boolean'}
_CLOCK = {**text(5), 'pattern': r'[0-2][0-9]:[0-5][0-9]'}
_FIELDS = obj({
    'title': {**text(300), 'minLength': 1},
    'date': text(10), 'end_date': text(10), 'time': _CLOCK, 'end_time': _CLOCK,
    'all_day': _BOOL, 'zone': text(128), 'availability': {'type':'string', 'enum':['free','busy']},
    'shift_minutes': {'type':'integer', 'minimum':-525600, 'maximum':525600},
    'shift_days': {'type':'integer', 'minimum':-366, 'maximum':366},
    'priority': {'type':'string', 'enum':['general','urgent']},
    'deadline': obj({'mode': {'type':'string', 'enum':['none','linked_end','fixed']},
                     'date': text(10), 'time': _CLOCK, 'zone': text(128)}, ('mode',)),
    'notes': text(500), 'category': text(80), 'color': text(7),
})
_TARGET = SCHEMAS['propose_events']['properties']['target']
_SCHEMAS = {
    'query_events': obj({'start': text(10), 'end': text(10), 'keyword': text(100),
                         'ddl_only': _BOOL, 'done': _BOOL}, ('start','end')),
    'propose_events': obj({
        'action': {'type':'string', 'enum':['create','update','complete','delete']},
        'items': {'type':'array','minItems':1,'maxItems':1,'items':obj({'fields':_FIELDS}, ('fields',))},
        'target': _TARGET, 'fields': _FIELDS, 'done': _BOOL,
    }, ('action',)),
    'revise_event': obj({'fields': _FIELDS}, ('fields',)),
    'clarify': obj({'missing': {'type':'string', 'enum':['date','time','target','intent']}}, ('missing',)),
}
_DESCRIPTIONS = {
    'query_events':'查询日期闭区间，keyword 按标题筛选，ddl_only 仅按截止日期。',
    'propose_events':(
        '仅提议。新增用 items=[{fields}]，其他操作指定 target（引用时省略），'
        'update 只传改动的 fields，complete 传 done，delete 不传字段。'
        'target.titles 只用用户给出的原题，quantity 通常为 one，明确全部删除才用 all_matches。'
        'date、end_date 是安排首末日，time、end_time 为 24 小时制时分。仅给开始时刻是时间点，'
        '只给日期不占时，全天忙碌才设 all_day。跨午夜写明确的次日 end_date。'
        '推迟或提前用带符号的 shift_minutes 或 shift_days，勿推测原时段。'
        'deadline 是独立截止，固定时指定 mode=fixed 和 date，随结束用 linked_end，不推测截止时分。'
        '省略未提及字段，不填默认提醒。'),
    'revise_event':'仅修改当前待确认草案。fields 只含这轮明确变更的值，补充地点用 notes。',
    'clarify':'意图、日期、时刻或目标不清时，选择需要追问的内容。',
}


def interpret(service, message, sent, zone, *, locked=False, pending=False, question=None, extra=None):
    """The provider receives the user's words, never journal keys, candidate IDs or receipts."""
    if not service.inference_enabled():
        fail('内置助理已关闭。可用 /today、/tomorrow、/week、/ddl、/reminders 或 /brief 查询。',
             'model_unavailable')
    schemas = deepcopy(_SCHEMAS)
    descriptions = dict(_DESCRIPTIONS)
    if extra:
        # All three proposal sites share _FIELDS in this per-turn copy.
        rule = deepcopy(FIELDS['reminder_rule'])
        rule['properties'].update(anchor={'type':'string','enum':['start','deadline']}, zone=text(128))
        schemas['propose_events']['properties']['fields']['properties']['reminder_rule'] = rule
        descriptions['propose_events'] += (
            '单事项提醒用 reminder_rule。disabled 关闭，absolute 给 at=YYYY-MM-DDTHH:MM，'
            'relative 给 anchor=start/deadline 和 minutes 或 days，可给当地 time。'
            'default 仅在用户要求应用当前默认值时指定。')
    if not pending:
        del schemas['revise_event']
    if locked:
        schemas = {k:v for k,v in schemas.items() if k in ('propose_events','clarify')}
    elif extra:
        for name, (schema, desc) in extra.items():
            schemas[name], descriptions[name] = schema, desc
    tools = [dict(type='function', function=dict(name=k, description=descriptions[k], parameters=v))
             for k,v in schemas.items()]
    here = sent.astimezone(zone)
    instructions = (
        f'你是日历意图解析器。发送时间 {here.isoformat(timespec="minutes")}，星期{here.isoweekday()}，'
        f'档案时区 {zone.key}。日期 YYYY-MM-DD，本周从周一开始。严格只调用一个工具，'
        '不执行、不批准、不返回操作编号。不清楚就 clarify。'
        + ('用户引用的唯一目标已锁定，不能建立、替换目标。' if locked else '')
        + ('当前有待确认草案，补充信息必须用 revise_event。' if pending else ''))
    messages = [dict(role='system',content=instructions)]
    if question:
        messages.extend([dict(role='user',content=question['request']),
                         dict(role='assistant',content=question['prompt'])])
    messages.append(dict(role='user',content=message))
    start = time.monotonic()
    try:
        bounded = getattr(service.provider, 'complete_bounded', None)
        reply = bounded(messages, tools, 30) if callable(bounded) else service.provider.complete(messages, tools)
        if time.monotonic()-start > 30:
            fail('理解请求超时，请重新发送。', 'planning_timeout')
        calls = reply['tool_calls']
        if type(calls) is not list or len(calls)!=1 or calls[0].get('type','function')!='function':
            raise ValueError
        name = calls[0]['function']['name']
        args = json.loads(calls[0]['function']['arguments'])
        validate(args, schemas[name])
    except ChatError as error:
        if error.code=='model_unavailable':
            fail('内置助理暂不可用，可使用 /help 查看快捷命令。','model_unavailable')
        fail('未能安全解析这条消息，请换一种说法。','invalid_arguments')
    except (AttributeError, TypeError, ValueError, KeyError, IndexError, OSError, RecursionError):
        fail('未获得有效的操作计划，请重试或使用快捷命令。', 'invalid_arguments')
    if not service.inference_enabled() or service.stopped:
        fail('助理授权已改变，请重新发送。','remote_authorization_changed')
    if name == 'propose_events':
        if args['action']=='create':
            if locked or 'items' not in args:
                fail('请单独说明新增事项。')
            _, fields = compile_proposal(args)
            args = dict(action='create', fields=fields)
        else:
            if locked:
                if 'target' in args:
                    fail('引用与指定目标冲突，请重新查询。','reference_conflict')
                args['target'] = dict(quantity='one',titles=[])
            if 'target' not in args:
                fail('请指定事项标题、日期或引用查询中的编号。')
            validate_target_plan(args)
    return name, deepcopy(args)
