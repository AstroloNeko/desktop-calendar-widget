"""Read-only QQ queries on the calendar owner's serial executor.

The negotiated v2 event row cannot carry both ends of a block and a deadline
clock. Keep the whole display in reply_text, with no artificial action targets.
"""
from datetime import date, datetime, timedelta, timezone
import re
import sqlite3

from .assistant.calendar_chat_protocol import ChatError, envelope
from .reminders.qq_brief_v2_adapter import _AVAILABILITY_LABELS
from .reminders.reminder_engine import normalize_config
from .reminders.time_brief import (
    _format_clock, _is_fold_ambiguous, build_time_brief, render_qq_text,
)
from .time_contract import DAY, Moment
from .time_projection import calculate_range, display_events


# The text receipt is limited to 1900 bytes. Reserve room for Markdown escaping
# (including hostile titles) and the cloud card header as well.
TEXT_BUDGET = 1450
MAX_ROWS = 30
_CLOUD_ZONE = timezone(timedelta(hours=8))
_FILTERS = {'all': '全部提醒', 'next': '下一次提醒', 'attention': '需要处理',
            'missed': '已错过', 'snoozed': '稍后提醒', 'failed': '发送失败', 'unknown': '结果不确定'}
_READ_ERRORS = (AttributeError, KeyError, IndexError, TypeError, ValueError, OverflowError,
                OSError, RuntimeError, sqlite3.Error)


def _privacy_version(snapshot):
    return snapshot['ledger'].get('config_versions', {}).get('private', 0)


def query_response(owner, clock, context, record, sent):
    def read():
        text = read_time_query(owner, context, record['text'], sent, datetime.fromtimestamp(clock(), timezone.utc))
        snapshot = owner.snapshot
        return envelope(record['session_id'], record['request_id'], assistant_message=text, plain_reminder=True,
                        time_query=dict(epoch=snapshot['revision'].epoch, policy=_privacy_version(snapshot),
                                        private=snapshot['config'].get('private', False) is not False))
    try:
        return owner.executor(read)
    except ChatError:
        raise
    except _READ_ERRORS:
        raise ChatError('query_failed', '未能核实查询结果，请稍后重试或打开桌面月历查看。') from None


def may_upload(worker, record):
    """Recheck a queued read against the current owner, policy and handshake."""
    from .remote_interaction import time_owner
    owner = time_owner(worker.service.gateway)
    guard = record['time_query_guard']
    if record.get('time_turn'):
        from .assistant.calendar_chat_protocol import fingerprint
        from .remote_time_interaction import enabled
        if (not enabled(worker) or guard.get('binding') != fingerprint(worker.config)
                or guard.get('authority') != worker.time_authority):
            return False
    if (not worker.time_queries or not owner or worker.interaction_version != 2
            or record['agent_journal'] != worker.agent_journal
            or record['time_query_capability'] not in worker.interaction_capabilities):
        return False

    def current():
        owner._ensure()
        return (owner.snapshot['revision'].epoch == guard['epoch']
                and (guard['private'] or (owner.snapshot['config'].get('private', False) is False
                     and _privacy_version(owner.snapshot) == guard['policy'])))

    try:
        return owner.executor(current)
    except _READ_ERRORS:
        return False


def _relative(which, day):
    if which == 'week':
        monday = day - day.weekday() * DAY
        return monday, monday + 6 * DAY
    if which == 'ddl':
        return day, day + 30 * DAY
    if which == 'tomorrow':
        day += DAY
    return day, day


def _require_range(valid):
    if not valid:
        raise ChatError('invalid_job', '查询日期或筛选条件不一致，请重新发送快捷命令。')


def query_days(context, text, sent, zone):
    """Resolve only proven relative intents. The structured job is mandatory."""
    _require_range(sent.utcoffset() is not None)
    local = sent.astimezone(zone).date()
    cloud = sent.astimezone(_CLOUD_ZONE).date()
    command = context['command']
    if command == 'brief':
        supplied = (date.fromisoformat(context['date']),) * 2
    else:
        supplied = date.fromisoformat(context['start']), date.fromisoformat(context['end'])

    parts = text.casefold().strip().replace('／', '/', 1).split()
    canonical = bool(parts and parts[0].startswith('/'))
    if canonical:
        _require_range(parts[0] == '/' + command)
    relative = command
    if command in ('brief', 'reminders'):
        # Old peers send a Chinese fallback with absolute dates. It no longer
        # identifies whether the user typed an ISO date or a relative shortcut.
        if not canonical:
            choices = ('today', 'tomorrow') if command == 'brief' else ('today', 'tomorrow', 'week')
            if any(supplied == _relative(k, cloud) != _relative(k, local) for k in choices):
                raise ChatError('invalid_job', '无法核实跨时区的查询日期，请在桌面月历查看。')
            return supplied
        # Only the agreed canonical tokens disambiguate dates. Never infer
        # permissions, a filter, or a different request from free-form text.
        args = parts[1:]
        defaults = {'scope': 'agenda'} if command == 'brief' else {'filter': 'all', 'channel': None}
        for key, default in defaults.items():
            value = context.get(key, default)
            if value in args:
                args.remove(value)
            else:
                _require_range(value == default)
        _require_range(len(args) <= 1)
        token = args[0] if args else 'today'
        relative = {'今天': 'today', '明天': 'tomorrow', '本周': 'week'}.get(token, token)
        if relative not in ('today', 'tomorrow', 'week'):
            first, last = map(date.isoformat, supplied)
            _require_range(token == (first if first == last else first + '..' + last)
                           or command == 'reminders' and token == first + '..' + last)
            return supplied
        _require_range(command == 'reminders' or relative != 'week')
    else:
        _require_range(not canonical or len(parts) == 1)
        _require_range(context['ddl_only'] == (command == 'ddl'))
        if command == 'ddl':
            _require_range(context.get('done', False) is False)

    result = _relative(relative, local)
    _require_range(supplied in (result, _relative(relative, cloud))
                   and 1900 <= result[0].year <= result[1].year <= 2199)
    return result


def _date_range(first, last):
    return str(first) if first == last else f'{first} 至 {last}'


def _numbered(header, lines, total, *, on_shown=None):
    """Truncate between complete rows, before assigning any invisible numbers."""
    shown = 0
    result = header
    for line in lines:
        candidate = f'{result}\n{shown+1}. {line}'
        more = f'\n另有 {total-shown-1} 项，请在桌面月历查看。' if shown + 1 < total else ''
        if shown == MAX_ROWS or len((candidate + more).encode('utf-8')) > TEXT_BUDGET:
            break
        result = candidate
        if on_shown:
            on_shown(shown)
        shown += 1
    if shown != total:
        result += f'\n另有 {total-shown} 项，请在桌面月历查看。'
    return result


def _title(raw):
    clean = re.sub(r'[\x00-\x1f\u202a-\u202e\u2066-\u2069]', ' ', raw)
    name = ' '.join(clean.split()) or '未命名事项'
    return name if len(name) <= 72 else name[:71] + '…'


def _clock(moment, tz, *, offset=False):
    return _format_clock(moment.instant, tz, include_offset=(
        offset or moment.zone != tz.key or _is_fold_ambiguous(moment.instant, tz)))


def _block_label(block, tz):
    start, end = block.start.instant.astimezone(tz), block.end.instant.astimezone(tz)
    offset = start.utcoffset() != end.utcoffset()
    left, right = _clock(block.start, tz, offset=offset), _clock(block.end, tz, offset=offset)
    if start.date() != end.date():
        right = f'{end.date()} {right}'
    label = f'{start.date()} {left}–{right}'
    return label if block.availability == 'busy' else label + f'（{_AVAILABILITY_LABELS[block.availability]}）'


def _dates(anchor, first, last):
    if not anchor.workdays or len(anchor.workdays) == (anchor.end_exclusive - anchor.start).days:
        return _date_range(anchor.start, anchor.last_day)
    # Do not fill a weekend, holiday or personal leave in a workday span.
    spans = []
    for day in anchor.workdays:
        if not first <= day <= last:
            continue
        if spans and spans[-1][1] + DAY == day:
            spans[-1][1] = day
        else:
            spans.append([day, day])
    return '、'.join(_date_range(a, b) for a, b in spans)


def _agenda_line(item, source, tz, first, last, block_ids, ddl_only):
    timing = item.timing
    anchor = timing.anchor
    details = []
    if not ddl_only:
        if anchor and anchor.kind != 'point':
            days = _dates(anchor, first, last)
            if days:
                if anchor.kind == 'allDay':
                    days += ' 全天（' + _AVAILABILITY_LABELS[anchor.availability] + '）'
                if source['floatingTime'] and not timing.deadline:
                    days += ' ' + source['floatingTime']
                details.append(days)
        if anchor and (anchor.kind == 'point' or anchor.start_marker):
            start = anchor.start_marker or anchor.start
            details.append(f'{start.instant.astimezone(tz).date()} {_clock(start, tz)}'
                           + (' 开始' if anchor.start_marker else ''))
        details.extend(_block_label(b, tz) for b in sorted(timing.blocks, key=lambda b:b.start.instant)
                       if b.block_id in block_ids)
    due = timing.deadline
    if due:
        if isinstance(due, Moment):
            cutoff = f'{due.instant.astimezone(tz).date()} {_clock(due, tz)}'
        else:
            cutoff = str(due) + (' ' + source['floatingTime'] if source['floatingTime'] else '')
        details.append('截止 ' + cutoff)
    title = _title(source['title'])
    if source['eventType'] == 'urgent':
        title = '紧急 · ' + title
    if item.completed:
        title = '已完成 · ' + title
    return ' · '.join([title, *details])


def _agenda(owner, context, first, last, private, *, targets=None, keyword=''):
    start, stop = first.isoformat(), (last + DAY).isoformat()
    snapshot = owner._display_snapshot()
    events = display_events(snapshot, start, stop, owner.zone_id)
    result, sources, warnings = calculate_range(dict(snapshot, events=events), start, stop, owner.zone_id)
    ddl_only = context['command'] == 'ddl'
    done = False if ddl_only else context.get('done')
    rows, blocks = {}, {}
    for day in result.days:
        clocks = {}
        for part in day.slices:
            key = part.target.event_id, part.target.occurrence_id
            blocks.setdefault(key, set()).add(part.target.block_id)
            clocks.setdefault(key, part.span.start)
        for point in day.points:
            a = point.timing.anchor
            clocks[point.key] = (a.start_marker or a.start).instant
        for item in day.deadlines:
            if isinstance(item.timing.deadline, Moment) and (ddl_only or item.key not in clocks):
                clocks[item.key] = item.timing.deadline.instant
        for item in day.deadlines if ddl_only else day.items:
            if item.key in rows or done is not None and item.completed != done:
                continue
            if keyword and keyword.casefold() not in sources[item.event_id]['title'].casefold():
                continue
            clock = clocks.get(item.key)
            floating = sources[item.event_id]['floatingTime']
            # Preserve elapsed order through a repeated local hour. A floating
            # legacy clock remains a display hint, never a persisted instant.
            if clock:
                order = clock.timestamp()
            elif floating:
                order = datetime.fromisoformat(f'{day.day}T{floating}').replace(tzinfo=owner.zone).timestamp()
            else:
                order = float('inf') if ddl_only else float('-inf')
            rows[item.key] = (day.day, order, item.event_id, item.occurrence_id or '', item)

    partial = result.incomplete or bool(warnings)
    count = len(rows)
    summary = f'已核实 {count} 项，部分日程未能完整展开' if partial else f'共 {count} 项'
    if private:
        return summary + '，请在桌面月历查看。'
    name = '未完成截止' if ddl_only else '日程'
    header = f'{name} · {_date_range(first, last)} · {owner.zone_id}\n{summary}'

    ordered = sorted(rows.values())

    def lines():
        for *_, item in ordered:
            yield _agenda_line(item, sources[item.event_id], owner.zone, first, last,
                               blocks.get(item.key, ()), ddl_only)

    def bind(index):
        # Keep holes for unsupported rows. A number on the phone must never
        # slide to a different event when a recurring or complex row is shown.
        from .assistant.time_event_plan import bind_target
        item = ordered[index][-1]
        targets.append(bind_target(owner, item.event_id) if item.occurrence_id is None else None)

    return _numbered(header, lines(), count,
                     on_shown=bind if targets is not None and not partial else None)


def read_time_query(owner, context, text, sent, now, *, targets=None, reminder_keys=None):
    """Called only for a validated QQ quick query, never for actions or chat."""
    first, last = query_days(context, text, sent, owner.zone)
    owner._ensure()
    snapshot = owner.snapshot
    config = normalize_config(snapshot['config'])
    private = snapshot['config'].get('private', False) is not False
    if context['command'] == 'reminders':
        from .reminders.time_query import reminder_query
        result = reminder_query(owner, config, first, last, context['filter'], context.get('channel'), now)
        count = len(result.rows)
        if private:
            return result.notice + f'匹配 {count} 项，请在桌面月历查看。'
        label = _FILTERS[context['filter']]
        channel = {'windows': 'Windows · ', 'qq': 'QQ · ', None: ''}[context.get('channel')]
        header = (f'{channel}{label} · {_date_range(first, last)} · {owner.zone_id}\n'
                  f'{result.notice}匹配 {count} 项')
        return _numbered(header, (row.display(_title(row.title), owner.zone) for row in result.rows), count,
                         on_shown=(lambda n: reminder_keys.append(result.keys[n])) if reminder_keys is not None else None)
    if context['command'] == 'brief':
        brief = build_time_brief(snapshot, sent, owner.zone_id, config['brief'], scope=context['scope'],
                                 brief_date=first, private=private)
        if private and brief.stats.incomplete:
            return '简报未能完整展开，请在桌面月历查看。'
        header = '' if private else f'{"截止简报" if context["scope"] == "ddl" else "行程简报"} · {owner.zone_id}\n'
        return header + render_qq_text(brief, max_bytes=TEXT_BUDGET - len(header.encode('utf-8')))
    return _agenda(owner, context, first, last, private, targets=targets)
