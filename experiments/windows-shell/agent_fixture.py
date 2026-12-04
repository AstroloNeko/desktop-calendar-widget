"""Fixed model replies for the isolated 4C/4D manual acceptance launcher."""
from datetime import date
import json


class AcceptanceProvider:
    def install_remote_fixture(self, core):
        from desktop_calendar.remote_service import RemoteWorker
        from desktop_calendar.assistant.calendar_chat_sessions import ChatJournal
        class OfflineClient:
            def __init__(self, url):
                pass
            def request(self, path, token=None, body=None):
                if path=='/api/notifications/proactive':
                    data=json.loads(body)
                    return {k:data[k] for k in ('account_id','notification_id','channel','attempt')} | {'status':'sent','outcome':'sent'}
                return {'status':'ok','job':None}
        from desktop_calendar.remote_notifications import VerifiedAccount
        class OfflineNotifications:
            def __init__(self, contract, client, publish):
                self.publish = publish
            def configure(self,generation,*binding):
                if binding and binding[2]:
                    self.publish(generation,VerifiedAccount(binding[2],'离线设备',2,proactive_enabled=True))
                    self.publish(generation,True)
            def stop(self):
                pass
        journal = ChatJournal(core.configuration.folder / 'wechat-jobs.sqlite3',core.configuration.protector)
        core.remote = RemoteWorker(core.service,journal,client_factory=OfflineClient,
                                   notification_factory=OfflineNotifications,
                                   on_status_change=lambda: core.on_remote_status_change and core.on_remote_status_change())

    def bind(self, url, code):
        from desktop_calendar.remote_cloud import Binding
        if code != 'LAB-4E':
            raise ValueError('离线绑定码为 LAB-4E')
        return Binding('lab-device','fixture-local-token','离线设备')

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
