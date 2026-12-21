import {useEffect,useRef,useState} from 'react'
import {createRoot} from 'react-dom/client'
import {equal,type Cursor} from './model'
import {Grid} from './time-grid'
import {TimeViews,type ViewAPI} from './time-views-lab'
import {monday,shift,type RangeData} from './time-grid-model'
import {TimeEditor} from './time-editor'
import {initialDraft,submit,type Draft,type EditorAPI} from './time-editor-client'
import {gestures,type Proposal} from './time-gesture'
import './tokens.css'
import './time-editor-lab.css'

type HistoryCommand=(p:{cursor:Cursor;operation:string;target:string})=>Promise<{
  cursor:Cursor;changed:boolean;replayed:boolean;committedRevision:number}>
type Change={done:boolean}|{categoryId:string|null}
type Command={cursor:Cursor;operation:string;eventId:string}
type Category={id:string;name:string}
type Lab={
  timeViews:ViewAPI['timeViews']
  timeSearch:ViewAPI['timeSearch']
  timeBrief:ViewAPI['timeBrief']
  timePatch(p:Command&{fields:Change}):ReturnType<HistoryCommand>
  timeDelete(p:Command&{confirm:true}):ReturnType<HistoryCommand>
  timeGridDraft(p:Proposal&{cursor:Cursor}):Promise<{cursor:Cursor;draft:Draft}>
  timeEditorPreview:EditorAPI['preview'];timeUndo:HistoryCommand;timeRedo:HistoryCommand
  subscribe():Promise<{cursor:Cursor;categories:Category[]}>
  timeRange(p:{cursor:Cursor;zone:string;working:never[];fromDate:string;toDateExclusive:string}):Promise<RangeData>
  timeEditorRead:EditorAPI['read'];timeEditorSave:EditorAPI['save']
}
const lab=(window as unknown as {editorLab:Lab}).editorLab
const api={read:lab.timeEditorRead,save:lab.timeEditorSave,preview:lab.timeEditorPreview}
const zone='Asia/Shanghai'
const today=new Intl.DateTimeFormat('sv-SE',{timeZone:zone}).format(new Date())

function LabWindow(){
  const [day,select]=useState(monday(today))
  const [single,focus]=useState(false)
  const [views,previewViews]=useState(false)
  const [quick,typeQuick]=useState('')
  const [uncertain,lockQuick]=useState('')
  const [range,display]=useState<RangeData>()
  const [categories,list]=useState<Category[]>([])
  const [removing,confirmRemoval]=useState('')
  const [message,report]=useState('')
  const [editing,edit]=useState<{initial:Draft;eventId:string|null;cursor:Cursor;legacy?:boolean}>()
  const [version,refresh]=useState(0)
  const board=useRef<HTMLElement>(null)
  const [history,setHistory]=useState<{target:string;redo:boolean;cursor:Cursor}>()
  const [pending,wait]=useState(false)
  const dropping=useRef(false)
  const first=monday(day)
  const current=range?.days[0]?.date===first?range:undefined
  useEffect(()=>{
    if(!current||!board.current||pending||editing||views)return
    let live=true
    const cursor=current.cursor
    const dispose=gestures(board.current,current,async (proposal,drop)=>{
      if(!live||dropping.current)return
      if(drop&&proposal.target){
        dropping.current=true
        wait(true)
        try{
          const eventId=proposal.target.eventId
          const {draft,cursor:base}=await lab.timeGridDraft({...proposal,cursor})
          if(!equal(base,cursor))throw Error('stale_cursor')
          const preview=await lab.timeEditorPreview!({cursor,eventId,draft})
          if(!equal(preview.cursor,cursor))throw Error('stale_cursor')
          const notice=[preview.late?'超过原截止时间':'',preview.incomplete?'冲突检查不完整':'',
            preview.conflicts.length?'与「'+preview.conflicts.join('」「')+'」重叠':''].filter(Boolean)
          const operation=crypto.randomUUID()
          const reply=await submit(api,cursor,eventId,draft,operation)
          if(!reply.result){
            report(reply.message)
            if(reply.locked){setHistory(undefined);display(undefined);refresh(v=>v+1)}
            return
          }
          const saved=reply.result.cursor
          if(saved.seq===cursor.seq)return
          setHistory({cursor:saved,target:operation,redo:false})
          report(['已调整，可撤销',...notice].join(' · '))
          // Keep the mounted viewport and scroll offset during the verified range refresh.
          const next=await lab.timeRange({cursor:saved,zone,working:[],fromDate:first,toDateExclusive:shift(first,7)})
          if(!equal(next.cursor,saved))throw Error('stale_cursor')
          display(next)
        }catch{
          report('请核对最新日程，勿重复操作。')
          display(undefined);refresh(v=>v+1)
        }finally{dropping.current=false;wait(false)}
        return
      }
      try{
        const result=await lab.timeGridDraft({...proposal,cursor})
        if(live&&!dropping.current&&equal(cursor,result.cursor)){
          report('')
          edit({initial:result.draft,cursor,eventId:proposal.target?.eventId??null})
        }
      }catch{if(live)report('无法调整该时段，请重新核对。')}
    })
    return ()=>{live=false;dispose()}
  },[current,day,single,pending,editing,views])
  async function change(eventId:string,fields:Change|null){
    if(!current||pending||dropping.current||editing||(!fields&&removing!==eventId))return
    const cursor=current.cursor,operation=crypto.randomUUID(),command={eventId,cursor,operation}
    dropping.current=true
    wait(true)
    confirmRemoval('')
    try{
      const r=await (fields?lab.timePatch({...command,fields}):lab.timeDelete({...command,confirm:true}))
      const c=r.cursor
      if(!r.changed||r.replayed||c.session!==cursor.session||c.epoch!==cursor.epoch||
        c.revision.session!==cursor.revision.session||c.seq!==cursor.seq+1||
        c.revision.generation!==cursor.revision.generation+1||r.committedRevision!==c.revision.generation)throw Error()
      const next=await lab.timeRange({cursor:c,zone,working:[],fromDate:first,toDateExclusive:shift(first,7)})
      const item=next.events.find(e=>e.eventId===eventId)
      if(!equal(next.cursor,c)||next.incomplete||
        (fields?(!item||('done' in fields?item.done!==fields.done:item.categoryId!==fields.categoryId)):!!item))throw Error()
      setHistory({cursor:c,target:operation,redo:false})
      display(next)
      report(fields?'已更新，可撤销':'已删除，可撤销')
    }catch{
      setHistory(undefined);display(undefined);refresh(v=>v+1)
      report('结果待核对，请勿重复操作。操作号 '+operation)
    }finally{dropping.current=false;wait(false)}
  }
  async function revert(){
    if(dropping.current||!history||pending||!current||!equal(history.cursor,current.cursor))return
    const operation=crypto.randomUUID()
    wait(true)
    try{
      const r=await (history.redo?lab.timeRedo:lab.timeUndo)({cursor:history.cursor,target:history.target,operation})
      const prev=history.cursor,c=r.cursor
      if(!r.changed||r.replayed||c.session!==prev.session||c.epoch!==prev.epoch||c.seq!==prev.seq+1||
        c.revision.session!==prev.revision.session||c.revision.generation!==prev.revision.generation+1||
        r.committedRevision!==c.revision.generation)throw Error()
      setHistory({...history,redo:!history.redo,cursor:c})
      report(history.redo?'已重做':'已撤销')
    }catch{setHistory(undefined);report('操作结果待核对，请勿重复操作。'+operation)}
    finally{display(undefined);refresh(v=>v+1);wait(false)}
  }
  useEffect(()=>{
    let live=true
    display(undefined)
    lab.subscribe().then(({cursor,categories})=>{
      if(live)list(categories)
      return lab.timeRange({cursor,zone,working:[],fromDate:first,toDateExclusive:shift(first,7)})
    })
      .then(data=>{if(live)display(data)}).catch(()=>{if(live)report('读取失败，请重新打开隔离窗口。')})
    return ()=>{live=false}
  },[first,version])
  async function quickAdd(){
    if(!current||pending||editing||views||uncertain||dropping.current||!quick.trim())return
    const cursor=current.cursor,operation=crypto.randomUUID()
    dropping.current=true
    wait(true)
    try{
      const reply=await submit(api,cursor,null,{...initialDraft(day,zone),title:quick.trim()},operation)
      if(!reply.result){
        report(reply.message)
        if(reply.locked){lockQuick(reply.message);display(undefined);refresh(v=>v+1)}
        return
      }
      setHistory({cursor:reply.result.cursor,target:operation,redo:false})
      typeQuick('')
      report('已快录并回读，可撤销')
      display(undefined);refresh(v=>v+1)
    }finally{dropping.current=false;wait(false)}
  }
  async function open(eventId:string|null){
    if(!current||pending||dropping.current)return
    report('')
    const cursor=current.cursor
    if(!eventId){edit({cursor,eventId,initial:initialDraft(day,zone)});return}
    try{
      const r=await api.read({cursor,eventId})
      if(dropping.current)return
      if(!equal(cursor,r.cursor)||eventId!==r.eventId)throw Error()
      edit({cursor,eventId,initial:r.draft,legacy:r.legacy})
    }catch{report('当前事项无法安全编辑，请刷新。')}
  }
  return <main className="te-lab">
    <header><strong>时间编辑器</strong><span>本周示例 · 斜纹表示全天忙碌 · 退出即清空 · 不发送提醒</span>
      <button data-views disabled={!current||pending} onClick={()=>previewViews(true)}>多视图核对</button>
      <button disabled={pending} onClick={()=>select(shift(day,-7))}>上周</button>
      <input disabled={pending} aria-label="定位日期" type="date" value={day} onChange={e=>{if(e.target.value)select(e.target.value)}}/>
      <button disabled={pending} onClick={()=>select(shift(day,7))}>下周</button>
      <button data-history disabled={!current||pending||!history||!equal(history.cursor,current.cursor)}
        onClick={()=>void revert()}>{history?.redo?'重做':'撤销'}</button>
      <button disabled={!current||pending} onClick={()=>open(null)}>＋ 新增事项</button>
    </header>
    <div className="te-help">拖空白新建 · 拖卡片移动或拉伸，松手保存 · 单击编辑 · Esc 取消 · 聚焦卡片后 ↑↓ 移动，Alt 调开始，Shift 调结束</div>
    <section ref={board} className="te-board">
      {current&&<Grid interactive data={current} date={day} today={today} single={single} filters={null} focus=""
        select={(d,s)=>{if(!pending){select(d);focus(s)}}}/>}
      <aside><strong>本周事项</strong><p role="status">{message}</p>
        <form onSubmit={e=>{e.preventDefault();void quickAdd()}}>
          <input aria-label="快录标题" maxLength={500} value={quick} placeholder={'快录到 '+day.slice(5)}
            disabled={pending||!!uncertain} onChange={e=>typeQuick(e.target.value)}/>
          <button data-quick disabled={!current||pending||!!uncertain||!quick.trim()}>快录到 {day.slice(5)}</button>
          {uncertain&&<small role="alert">{uncertain}</small>}
        </form>
        {current?.events.map(e=><div key={e.eventId} className="te-entry">
          <button data-edit disabled={pending} onClick={()=>open(e.eventId)}>{e.done?'✓ ':''}{e.title}</button>
          <details name="actions" onToggle={()=>confirmRemoval('')}>
            <summary aria-label={'管理'+e.title}>···</summary>
            <fieldset disabled={pending}>
              <select aria-label="分类" value={e.categoryId??''} onChange={ev=>void change(e.eventId,{categoryId:ev.target.value||null})}>
                <option value="">未分类</option>
                {categories.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
              <button data-done onClick={()=>void change(e.eventId,{done:!e.done})}>{e.done?'恢复未完成':'完成'}</button>
              {removing===e.eventId?<><button onClick={()=>confirmRemoval('')}>取消</button>
                <button data-confirm onClick={()=>void change(e.eventId,null)}>确认删除「{e.title}」</button></>:
                <button data-remove onClick={()=>confirmRemoval(e.eventId)}>删除</button>}
            </fieldset>
          </details>
        </div>)}
      </aside>
    </section>
    {views&&current&&<TimeViews initial={day} today={today} cursor={current.cursor}
      api={lab} close={()=>previewViews(false)}/>}
    {editing&&<dialog ref={el=>{if(el&&!el.open)el.showModal()}} onCancel={e=>e.preventDefault()}>
      <TimeEditor {...editing} zone={zone} api={api} close={()=>edit(undefined)}
        saved={(cursor,_,operation)=>{
          if(operation)setHistory({cursor,target:operation,redo:false})
          display(undefined);edit(undefined);report('已保存并回读');refresh(v=>v+1)}}/>
    </dialog>}
  </main>
}
createRoot(document.getElementById('root')!).render(<LabWindow/>)
