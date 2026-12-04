import {useEffect,useRef,useState} from 'react'
import {settingsClient as client,type SettingsState,type Fields} from './settings-client'
import './settings.css'

const labels:Record<string,string>={theme:'主题',opacity:'窗口透明度',agenda_open:'紧凑日程区',show_holidays:'显示节假日与常用节日',window_mode:'紧凑窗口模式',global_pinned:'Global 置顶',
  assistant_hotkey:'助理快捷键',global_view_hotkey:'Global 快捷键',enabled:'启用',private:'隐藏通知内容',windows:'Windows 提醒',qq:'QQ 提醒',aggregate:'合并同时提醒',merge_backlog:'合并积压提醒',
  time:'提醒时间',general_days:'一般事项提前天数',ddl_days:'DDL 提前天数',endpoint:'模型 HTTPS 地址',model:'模型名称',timeout:'超时秒数',consent:'允许将消息发送至模型服务',
  port:'本机 API 端口',http_enabled:'启用本机 API',remote_enabled:'启用远程服务',remote_safety_check_minutes:'兜底检查间隔（分钟）',
  timed:'定时事项',untimed:'全天事项',evening_enabled:'晚间简报',evening_time:'晚间时间',completion:'已完成',unfinished:'未完成',upcoming:'即将开始',overdue:'逾期',days:'简报天数',send_empty:'发送空简报'}
const localLabels:Record<string,string>={search:'搜索 / 命令',primary:'打开当天 / 新建',today:'回到今天',toggle_view:'切换视图',undo:'撤销',redo:'重做',previous_month:'上月',next_month:'下月',left_day:'前一天',right_day:'后一天',up_week:'上一周',down_week:'下一周',save_editor:'保存编辑',save_event:'保存事项'}
Object.assign(labels,localLabels)
const options:Record<string,(number|string)[]>={theme:['modern','slate'],opacity:[1,.97,.92],window_mode:['desktop','pinned'],general_days:[0,1,3],ddl_days:[0,1,3],remote_safety_check_minutes:[0,10,30,60]}
function Controls({values,prefix=''}:{values:Fields;prefix?:string}){
  return <>{Object.entries(values).filter(([k])=>k in labels).map(([k,v])=><label key={k}>{labels[k]}
    {options[k]?<select name={prefix+k} defaultValue={String(v)}>{options[k].map(o=><option key={o}>{o}</option>)}</select>:
    typeof v==='boolean'?<input name={prefix+k} type="checkbox" defaultChecked={v}/>:
    <input name={prefix+k} type={typeof v==='number'?'number':k==='time'||k==='evening_time'?'time':'text'} defaultValue={String(v)}/>}</label>)}</>
}
function collect(form:HTMLFormElement,values:object,prefix=''){
  const result:Fields={}
  for(const [k,v] of Object.entries(values)){
    const el=form.elements.namedItem(prefix+k) as HTMLInputElement|null
    if(el)result[k]=typeof v==='boolean'?el.checked:typeof v==='number'?Number(el.value):el.value.trim()
  }
  return result
}
export default function Settings({close,date}:{close:()=>void;date:string}){
  const [state,set]=useState<SettingsState>(),[tab,pick]=useState('外观'),[message,notice]=useState(''),[busy,wait]=useState(false)
  const [day,setDay]=useState<Awaited<ReturnType<typeof client.day>>>(),[end,setEnd]=useState(date),[dayChoice,chooseDay]=useState('')
  useEffect(()=>{if(tab!=='日期')return;let live=true
    client.day(date).then(value=>{if(live){setDay(value);chooseDay(value.status)}}).catch(e=>{if(live)notice(String(e))})
    return ()=>{live=false}
  },[date,tab])
  const [rows,showRows]=useState<Awaited<ReturnType<typeof client.reminders>>>()
  const [page,setPage]=useState(0),[history,setHistory]=useState<Awaited<ReturnType<typeof client.remoteHistory>>>([])
  const [release,setRelease]=useState<Awaited<ReturnType<typeof client.releases>>>()
  const [remoteStatus,status]=useState('')
  const box=useRef<HTMLDialogElement>(null),active=useRef(false),locked=useRef(false)
  useEffect(()=>{
    active.current=true;box.current?.showModal()
    client.read().then(s=>{if(active.current)set(s)}).catch(e=>{if(active.current)notice(String(e))})
    return ()=>{active.current=false}
  },[])
  useEffect(()=>{
    if(tab!=='远程')return
    let live=true
    const off=window.calendarSettings.onRemote(data=>{if(live)status(data.status)})
    return ()=>{live=false;off()}
  },[tab])
  async function run(task:()=>Promise<unknown>,success='已保存'){
    if(locked.current)return
    locked.current=true;wait(true);notice('')
    try{const result=await task();if(active.current){
      if(result&&typeof result==='object'&&'version' in result){set(result as SettingsState);setHistory([]);showRows(undefined);status('')}
      notice(result===false?'操作未执行':success)
    }}catch(e){if(active.current)notice(String(e))}
    finally{locked.current=false;if(active.current)wait(false)}
  }
  function loadPage(n:number){return run(async()=>{const result=await client.reminders(n);if(active.current){showRows(result);setPage(n)}},'已读取提醒状态')}
  const v=state
  return <dialog className="settings-center" ref={box} onCancel={close}><header><h2>设置中心</h2><button onClick={close}>关闭</button></header>
    <nav>{['外观','日期','提醒','AI','远程','数据','帮助'].map(t=><button key={t} aria-pressed={tab===t} onClick={()=>{pick(t);notice('')}}>{t}</button>)}</nav>
    {v&&<form key={tab+v.version} onSubmit={e=>{
      e.preventDefault();const form=e.currentTarget
      if(tab==='日期'&&day)void run(async()=>{const changed=await client.setDay(date,end,dayChoice,day.cursor);if(active.current)setDay(await client.day(date));return changed})
      if(tab==='外观')void run(()=>client.save('saveAppearance',v.version,{...collect(form,v.appearance),keyboard_hotkeys:collect(form,v.appearance.keyboard_hotkeys,'key-')}))
      if(tab==='提醒'){
        const fields=collect(form,v.reminders),brief=collect(form,v.reminders.brief,'brief-')
        const risk=!!(fields.qq||brief.qq||v.reminders.private&&!fields.private)
        if(risk&&!confirm('这些设置可能向已绑定的 QQ 通道发送私人日历内容。授权保存？'))return
        void run(()=>client.save('saveReminders',v.version,{...fields,brief,authorized:risk}))
      }
      if(tab==='AI'){
        const input=form.elements.namedItem('secret') as HTMLInputElement
        const patch=collect(form,v.provider);if(input.value)patch.api_key=input.value
        input.value='';void run(()=>client.save('saveProvider',v.version,patch))
      }
      if(tab==='远程'){
        const patch=collect(form,v.remote),token=form.elements.namedItem('workerToken') as HTMLInputElement
        const url=(form.elements.namedItem('url') as HTMLInputElement).value.trim()
        if(url!==v.remote.remote_url)patch.remote_url=url
        if(token.value)patch.remote_token=token.value
        token.value='';void run(()=>client.save('saveRemote',v.version,patch))
      }
    }}><fieldset disabled={busy}>
      {tab==='外观'&&<><Controls values={{...v.appearance,keyboard_hotkeys:''}}/>{v.registered&&<p>已注册　Global {v.registered.global||'未注册'} · 助理 {v.registered.assistant||'未注册'}</p>}<details><summary>本地快捷键</summary><Controls values={v.appearance.keyboard_hotkeys} prefix="key-"/></details></>}
      {tab==='日期'&&<><p>起始日期　{date}</p><label>结束日期<input type="date" min={date} value={end} onChange={e=>setEnd(e.target.value)}/></label>
        <label>日期状态<select value={dayChoice} onChange={e=>chooseDay(e.target.value)}><option value="normal">正常</option><option value="leave">请假</option><option value="holiday">假日</option></select></label></>}
      {tab==='帮助'&&<><p>在「搜索 / 命令」输入事项名称或日期，也可查看未来 7 天与全部 DDL。</p><p>Flow 和 Timeline 可拖动事项或端点，Esc 取消。按住 Ctrl 多选，Shift 连选。</p><p>当前快捷键可在外观页查看或修改。</p>
        <button type="button" onClick={()=>void run(async()=>{const r=await client.releases('current');if(active.current)setRelease(r)},'已读取本地更新记录')}>版本与更新日志</button>
        {release&&<><select aria-label="版本" value={release.current} onChange={e=>{const v=e.target.value;void run(async()=>{const r=await client.releases(v);if(active.current)setRelease(r)},'已读取')}}>{release.versions.map(v=><option key={v}>{v}</option>)}</select><pre>{release.notes}</pre></>}</>}
      {tab==='提醒'&&<><Controls values={v.reminders}/><details><summary>早晚简报</summary><Controls values={v.reminders.brief} prefix="brief-"/></details>
        {['morning','evening'].map(slot=><button type="button" key={slot} onClick={async e=>{
          const form=e.currentTarget.form!,brief=collect(form,v.reminders.brief,'brief-')
          try{const r=await client.preview(slot,brief,(form.elements.namedItem('private') as HTMLInputElement).checked)
            if(active.current)notice([r.at,r.count+' 项',r.progress,...r.titles].filter(Boolean).join(' · '))}
          catch(error){if(active.current)notice(String(error))}
        }}>{slot==='morning'?'预览晨间简报':'预览晚间简报'}</button>)}
        <details><summary>通道与简报试发</summary><select name="deliverySlot" aria-label="试发内容"><option value="test">通道测试</option><option value="morning">晨间简报</option><option value="evening">晚间简报</option></select>
          {['windows','qq'].map(channel=><button type="button" key={channel} onClick={e=>{const form=e.currentTarget.form!
            const slot=(form.elements.namedItem('deliverySlot') as HTMLSelectElement).value
            if(channel==='qq'&&!confirm('向当前绑定的 QQ 通道发送所选测试内容？'))return
            void run(()=>client.delivery(slot,channel,v.version,collect(form,v.reminders.brief,'brief-'),(form.elements.namedItem('private') as HTMLInputElement).checked),'已提交测试，可查看投递结果')
          }}>试发 {channel==='windows'?'Windows 替身通知':'QQ'}</button>)}
          <button type="button" onClick={async()=>{try{const results=await client.deliveries();if(active.current)notice(results.map(r=>[r.channel,r.status,r.detail].join(' ')).join(' · ')||'暂无试发')}catch(e){if(active.current)notice(String(e))}}}>查看试发结果</button></details>
        <button type="button" onClick={()=>void loadPage(0)}>查看提醒状态</button>
        {rows&&<><nav><button type="button" disabled={!page} onClick={()=>void loadPage(page-1)}>上一页</button>
        <button type="button" disabled={(page+1)*50>=rows.total} onClick={()=>void loadPage(page+1)}>下一页</button></nav>
        {rows.rows.map((r,i)=><details key={i}><summary>{r.when} · {r.title} · {r.status}</summary><p>{r.detail}　Windows {r.windows}　QQ {r.qq}</p>
          {r.snoozed&&<button type="button" onClick={()=>void run(async()=>{const changed=await client.cancelSnooze(r.id,r.plan,rows.cursor)
            if(active.current)showRows(await client.reminders(page));return changed},'已取消稍后提醒')}>取消稍后提醒</button>}</details>)}</>}</>}
      {tab==='AI'&&<><p>本机 API {v.provider.httpRunning?'运行中':v.provider.http_enabled?'未启动，请检查端口':'已关闭'}</p><Controls values={v.provider}/><label>API Key（{v.provider.hasKey?'已配置，留空保留':'尚未配置'}）<input type="password" name="secret" autoComplete="new-password" maxLength={2048}/></label>
        <button type="button" onClick={()=>void run(client.checkProvider,'已收到模型响应')}>测试已保存配置</button>
        <button type="button" onClick={()=>void run(()=>client.save('saveProvider',v.version,{api_key:''}),'已移除密钥')}>移除密钥</button><button type="button" onClick={()=>void run(client.copyToken,'本机 API Token 已复制')}>复制本机 Token</button>
        <button type="button" onClick={()=>{if(confirm('重置 AI 配置、清除模型密钥并关闭远程服务？'))void run(()=>client.clearProvider(v.version),'已重置 AI 配置')}}>清除 AI 设置</button></>}
      {tab==='远程'&&<><p>{v.remote.bound?'已绑定 '+v.remote.remote_display_name:'未绑定'}　{remoteStatus||v.remote.status}</p>
        <Controls values={v.remote}/><label>服务地址<input name="url" defaultValue={String(v.remote.remote_url)}/></label>
        <label>手动 Worker Token（留空保留）<input type="password" name="workerToken" autoComplete="new-password"/></label><label>设备绑定码<input name="code" autoComplete="off"/></label>
        <button type="button" onClick={e=>{const form=e.currentTarget.form!;const url=(form.elements.namedItem('url') as HTMLInputElement).value
          const code=form.elements.namedItem('code') as HTMLInputElement;const value=code.value;code.value='';void run(()=>client.bind(v.version,url,value),'绑定完成')}}>绑定</button>
        <button type="button" disabled={!v.remote.bound} onClick={()=>{if(confirm('解绑并停止当前设备的远程服务？'))void run(()=>client.unbind(v.version),'已解绑')}}>解绑</button>
        <button type="button" onClick={()=>void run(client.checkRemote,'已请求连接检查')}>立即检查队列</button><button type="button" onClick={e=>{const url=(e.currentTarget.form!.elements.namedItem('url') as HTMLInputElement).value
        void run(async()=>{if(!await client.health(url))throw Error('公共健康检查失败')},'公共健康检查通过')}}>测试连接</button>
        <button type="button" onClick={()=>void run(async()=>{const h=await client.remoteHistory();if(active.current)setHistory(h)},'已读取当前绑定的处理历史')}>最近处理</button>
        {history.map((r,i)=><p key={i}>{r.channel} · {r.result} · {r.upload} · {r.notification}</p>)}</>}
      {tab==='数据'?<><p>当前存储　{v.storage}</p>{[['backup','创建备份'],...(v.storage==='JSON'?[['upgrade','升级到 SQLite']]:[['restore','恢复备份'],['import','导入旧 JSON']])].map(([action,text])=>
        <button type="button" key={action} onClick={()=>void run(()=>client.file(action),'文件操作已完成')}>{text}</button>)}</>:tab!=='帮助'&&<button>保存当前页</button>}
    </fieldset></form>}
    <footer><output role="status">{message}</output><button disabled={busy} onClick={()=>void run(client.read,'已重新读取')}>重新读取</button></footer></dialog>
}
