"""A single visible workspace period, owned by the leased bridge executor."""
import calendar
from dataclasses import replace
import json

from calendar_flow_layout import build_calendar_flow_layout
from timeline_model import _timeline_item, build_month_timeline, timeline_sort_key


def encode_item(item):
    return dict(id=item.id,title=item.title,color=item.color,kind=item.task_type,done=item.completed,
                before=item.continues_from_previous_period,after=item.continues_to_next_period,
                start=str(item.start_date),end=str(item.end_date),category=item.category_name,effectiveDays=item.effective_days_count,
                ddl=str(item.ddl_date) if item.ddl_date else None, notes=item.notes[:500],
                segments=[[str(s.start_date),str(s.end_date)] for s in item.segments])


def encode_week(week):
    return dict(index=week.index,days=list(map(str,week.dates)),hidden=week.hidden_counts,
                risk=sorted(map(str,week.folded_risk_dates)),blocks=[
                    dict(item=encode_item(b.item),left=b.start_column,right=b.end_column,lane=b.lane,
                         start=str(b.start_date),before=b.continues_before,after=b.continues_after,
                         ddl=str(b.ddl_date) if b.ddl_date else None) for b in week.blocks if b.visible])


class WorkspaceProjection:
    def __init__(self):
        self.key = self.cursor = self.model = None
        self.weeks = {}
        self.unfinished = self.deadlines = 0

    def query(self, store, day, params, cursor, change):
        mode = params['mode']
        selected = json.loads(params['filter'])
        if (mode not in ('flow','timeline') or not params['page'].isascii() or not params['page'].isdigit()
                or len(params['page']) > 7 or selected is not None and (not isinstance(selected,list)
                or any(x is not None and not isinstance(x,str) for x in selected))):
            raise ValueError('工作台查询无效')
        reveal=params.get('focus')
        key = day.year,day.month,params['filter'],reveal
        categories = None if selected is None else set(selected)
        uncategorized = categories is None or None in categories
        full = key != self.key or self.cursor != cursor
        touched = None
        incremental = (full and key == self.key and change and self.cursor['seq']+1 == cursor['seq']
                       and all(self.cursor[k]==cursor[k] for k in ('session','epoch'))
                       and self.cursor['revision']['session']==cursor['revision']['session'])
        if incremental:
            model = self.model
            old = model.item_by_id(change.event_id)
            event = change.after.event()
            item = (_timeline_item(store,event,model.period_start,model.period_end)
                    if event and (event.id==reveal or store.event_matches_category_filter(
                        event,categories,include_uncategorized=uncategorized)) else None)
            for sign,entry in ((-1,old),(1,item)):
                if entry and not entry.completed:
                    self.unfinished += sign
                    self.deadlines += sign * int(entry.ddl_date is not None)
            rows = [r for r in model.items if r.id!=change.event_id]
            if item:
                rows.append(item)
            self.model = replace(model,items=tuple(sorted(rows,key=timeline_sort_key)))
            first = calendar.Calendar().monthdatescalendar(day.year,day.month)[0][0]
            touched = {(d-first).days//7 for r in (old,item) if r for d in r.visible_effective_dates}
        elif full:
            self.model = build_month_timeline(store,day.year,day.month,category_ids=categories,
                                              include_uncategorized=uncategorized,reveal_event_ids=(reveal,) if reveal else ())
            self.unfinished=sum(not i.completed for i in self.model.items)
            self.deadlines=sum(bool(i.ddl_date) and not i.completed for i in self.model.items)
            self.weeks.clear()
        self.key,self.cursor = key,cursor
        model = self.model
        result = dict(cursor=cursor,days=[str(d.date) for d in model.days],total=len(model.items),unfinished=self.unfinished,deadlines=self.deadlines,
                      dayLabels={str(d.date):d.holiday_name or ('工作日' if d.is_workday else '休息日') for d in model.days},
                      metrics=dict(monthBuilds=int(bool(full and not incremental)),weeksPacked=0))
        if mode=='flow':
            if not self.weeks or touched:
                layout=build_calendar_flow_layout(model,week_indexes=touched if self.weeks else None)
                self.weeks.update((w.index,dict(encode_week(w),version=cursor['seq'])) for w in layout.weeks)
                result['metrics']['weeksPacked']=len(layout.weeks)
            result['weeks']=[self.weeks[i] for i in sorted(self.weeks)]
        else:
            if full:
                self.weeks.clear()
            page=min(int(params['page']),max(0,(len(model.items)-1)//32))
            if params.get('focus'):
                page=next((i//32 for i,item in enumerate(model.items) if item.id==params['focus']),page)
            result.update(page=page,rows=[encode_item(r) for r in model.items[page*32:page*32+32]])
        return result
