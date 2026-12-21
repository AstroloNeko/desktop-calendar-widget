"""Independent dcal entry point. SDK imports are confined to the stdio subcommand."""
import argparse
import asyncio
import json
import sys

from desktop_calendar.dcal_client import EXIT, call, failure


def shape(fields, *required):
    return dict(type='object', properties=fields, required=list(required), additionalProperties=False)


TEXT = dict(type='string', minLength=1)
OP = dict(type='string', pattern='^[0-9a-f]{32}$',
          description='Stable random 32 lowercase hex ID. Never retry an unknown write with a new ID.')
PAGE = dict(limit=dict(type='integer', minimum=1, maximum=100), cursor=TEXT)
DATES = shape(dict(start=TEXT, end=TEXT, done=dict(type='boolean'), **PAGE), 'start', 'end')
FIELDS = dict(title=TEXT, date=TEXT, time=dict(type=['string','null']),
              category_id=dict(type=['string','null']), event_type=dict(enum=['general','urgent','ddl']))
TARGET = dict(id=TEXT, expectedRevision=TEXT, operationId=OP)
TOOLS = {
    'time_capabilities': ('查询时间读写契约版本及范围上限', shape({})),
    'time_range': ('只读日程与冲突。start 含当天，stop 不含当天，YYYY-MM-DD，最多 31 天。'
                   'zone 为 IANA 时区。逐页读取，incomplete 时不可断言空闲。', shape(
        dict(start=TEXT,stop=TEXT,zone=TEXT,**PAGE),'start','stop','zone')),
    'events_list': ('查询日程，起止日期 YYYY-MM-DD', DATES),
    'ddl_list': ('查询指定日期范围的截止事项', DATES),
    'events_get': ('读取单条日程及修订号', shape(dict(id=TEXT),'id')),
    'categories_list': ('列出分类', shape(PAGE)),
    'events_create': ('新增单条日程，日期 YYYY-MM-DD，时间 HH:mm', shape(
        dict(**FIELDS,operationId=OP),'title','date','operationId')),
    'events_update': ('提交单条修改，等待桌面用户审批', shape(
        dict(**TARGET,patch=dict(**shape(FIELDS),minProperties=1)),*TARGET,'patch')),
    'events_complete': ('提交完成请求，等待桌面用户审批', shape(TARGET,*TARGET)),
    'memos_create': ('仅新增备忘录，不支持普通事项级撤销', shape(
        dict(content=dict(**TEXT,maxLength=2000),operationId=OP),'content','operationId')),
    'operations_get': ('查询本授权操作回执，未知时禁止重放', shape(dict(operationId=OP),'operationId')),
    'operations_cancel': ('取消本授权待审批操作', shape(dict(operationId=OP),'operationId')),
}


async def serve(client, development):
    from mcp import types
    from mcp.server.lowlevel import Server
    from mcp.server.stdio import stdio_server
    from jsonschema import Draft202012Validator

    server = Server('Desktop Calendar')
    validators = {name: Draft202012Validator(spec) for name, (_,spec) in TOOLS.items()}
    gate = asyncio.Lock()

    @server.list_tools()
    async def listing():
        return [types.Tool(name=name,description=desc,inputSchema=spec)
                for name,(desc,spec) in TOOLS.items()]

    @server.call_tool(validate_input=False)
    async def invoke(name, arguments):
        # Never echo invalid inputs (especially memo text) in validation diagnostics.
        if name not in validators or not validators[name].is_valid(arguments):
            result = failure('invalid_arguments')
        else:
            async with gate:
                result = await asyncio.to_thread(call,client,'mcp',name,arguments,development)
        return types.CallToolResult(structuredContent=result,
            content=[types.TextContent(type='text',text=json.dumps(result,ensure_ascii=False))],
            isError=result['status'] in ('error','unknown','expired'))

    async with stdio_server() as streams:
        await server.run(*streams,server.create_initialization_options())


def main(argv):
    for stream in (sys.stdout,sys.stderr):
        stream.reconfigure(encoding='utf-8')
    structured = '--json' in argv
    if structured:
        argv.remove('--json')

    from desktop_calendar.updates.update_state import update_in_progress
    try:
        updating = update_in_progress()
    except OSError:
        updating = True
    if updating:
        if structured:
            print(json.dumps(failure('unavailable')))
        else:
            print('月历正在更新或无法确认更新状态，请稍后重试。', file=sys.stderr)
        return 5

    class Parser(argparse.ArgumentParser):
        def error(self,message):
            if structured:
                print(json.dumps(failure('invalid_arguments')))
                self.exit(2)
            super().error('参数无效，请查看 --help')

    parser = Parser(prog='dcal',allow_abbrev=False)
    parser.add_argument('--dev-profile',action='store_true',help='使用隔离开发版授权')
    parser.add_argument('--client',required=True,help='桌面授权 ID')
    parser.add_argument('--json',action='store_true',help='输出结构化 JSON')
    commands = parser.add_subparsers(required=True)
    commands.add_parser('mcp',help='启动 stdio 服务').set_defaults(method='mcp')
    groups = {}
    for name,(description,spec) in TOOLS.items():
        group,verb = name.split('_')
        if group not in groups:
            groups[group] = commands.add_parser(group).add_subparsers(required=True)
        sub = groups[group].add_parser(verb,description=description,help=description,allow_abbrev=False)
        sub.set_defaults(method=name)
        for field,rule in spec['properties'].items():
            option = {'operationId':'operation-id','expectedRevision':'expected-revision'}.get(field,field.replace('_','-'))
            kw = dict(dest=field,required=field in spec['required'],default=argparse.SUPPRESS)
            if field=='patch':
                kw.update(type=json.loads,help='变更字段 JSON 对象')
            if field=='limit':
                kw.update(type=int)
            if field=='done':
                kw.update(choices=['true','false'])
            if field=='operationId':
                kw.update(help=OP['description'])
            if field=='content':
                kw.update(help='使用 - 从标准输入读取，避免正文进入命令历史')
            sub.add_argument('--'+option,**kw)
    args = vars(parser.parse_args(argv))
    development = args.pop('dev_profile')
    method,client = args.pop('method'),args.pop('client')
    args.pop('json')
    if method=='mcp':
        if structured:
            parser.exit(2,'MCP requires stdio without --json\n')
        asyncio.run(serve(client,development))
        return 0
    if args.get('content')=='-':
        try:
            data=sys.stdin.buffer.read(8193)
            if len(data)>8192:
                parser.error('content')
            args['content']=data.decode('utf-8').rstrip('\r\n')
        except UnicodeError:
            parser.error('content')
    if 'done' in args:
        args['done']=args['done']=='true'
    result = call(client,'cli',method,args,development)
    status=result['status']
    code=result.get('error',{}).get('code',status)
    if structured:
        print(json.dumps(result,ensure_ascii=False))
    else:
        print(code,result.get('operationId',''))
        if 'data' in result:
            print(json.dumps(result['data'],ensure_ascii=False,indent=2))
        if method=='memos_create':
            print('备忘录不支持事项级撤销')
        if status=='unknown':
            print('结果未知，请查询原操作回执，切勿重试写入。')
        if status=='pending':
            print('等待桌面用户审批')
    return EXIT.get(code,1 if status=='error' else 0)


if __name__=='__main__':
    sys.exit(main(sys.argv[1:]))
