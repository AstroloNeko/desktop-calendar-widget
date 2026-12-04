"""Fixed model replies for the isolated 4C/4D manual acceptance launcher."""
from datetime import date
import json


class AcceptanceProvider:
    def complete(self, messages, tools):
        text = next(m['content'] for m in reversed(messages) if m['role']=='user')
        day = date.today().isoformat()
        target = dict(start=day,end=day,titles=['验收会议'],quantity='one')
        if messages[-1]['role']=='tool':
            return {'content':'已查询当天事项。'}
        if text=='今天新增验收会议':
            name, args = 'propose_events', dict(action='create',items=[dict(fields=dict(title='验收会议',date=day))])
        elif text=='把今天的验收会议改到16:00':
            name, args = 'propose_events', dict(action='update',target=target,fields=dict(time='16:00'))
        elif text=='删除今天的验收会议':
            name, args = 'propose_events', dict(action='delete',target=target)
        elif text=='查询今天的事项':
            name, args = 'query_events', dict(start=day,end=day)
        elif text=='模拟模型超时':
            raise TimeoutError()
        else:
            return {'content':'离线验收使用实验 README 中的固定语句。'}
        return {'tool_calls':[{'id':'fixture-call','type':'function','function':{
            'name':name,'arguments':json.dumps(args,ensure_ascii=False)}}]}
