import {useEffect,useRef,useState} from 'react'
import {createRoot} from 'react-dom/client'
import {equal,type Cursor} from './model'
import {Grid} from './time-grid'
import {monday,shift,type RangeData} from './time-grid-model'
import {TimeEditor} from './time-editor'
import {initialDraft,submit,type Draft,type EditorAPI} from './time-editor-client'
import {gestures,type Proposal} from './time-gesture'
import './tokens.css'
import './time-editor-lab.css'

type HistoryCommand=(p:{cursor:Cursor;operation:string;target:string})=>Promise<{
  cursor:Cursor;changed:boolean;replayed:boolean;committedRevision:number}>
type Lab={
  timeGridDraft(p:Proposal&{cursor:Cursor}):Promise<{cursor:Cursor;draft:Draft}>
  timeEditorPreview:EditorAPI['preview'];timeUndo:HistoryCommand;timeRedo:HistoryCommand
  subscribe():Promise<{cursor:Cursor}>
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
  const [range,display]=useState<RangeData>()
  const [message,report]=useState('')
  const [editing,edit]=useState<{initial:Draft;eventId:string|null;cursor:Cursor}>()
  const [version,refresh]=useState(0)
  const board=useRef<HTMLElement>(null)
  const [history,setHistory]=useState<{target:string;redo:boolean;cursor:Cursor}>()
  const [pending,wait]=useState(false)
  const dropping=useRef(false)
  const first=monday(day)
  const current=range?.days[0]?.date===first?range:undefined
  useEffect(()=>{
    if(!current||!board.current||pending||editing)return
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
  },[current,day,single,pending,editing])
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
    lab.subscribe().then(({cursor})=>lab.timeRange({cursor,zone,working:[],fromDate:first,toDateExclusive:shift(first,7)}))
      .then(data=>{if(live)display(data)}).catch(()=>{if(live)report('读取失败，请重新打开隔离窗口。')})
    return ()=>{live=false}
  },[first,version])
  async function open(eventId:string|null){
    if(!current||pending||dropping.current)return
    report('')
    const cursor=current.cursor
    if(!eventId){edit({cursor,eventId,initial:initialDraft(day,zone)});return}
    try{
      const r=await api.read({cursor,eventId})
      if(dropping.current)return
      if(!equal(cursor,r.cursor)||eventId!==r.eventId)throw Error()
      edit({cursor,eventId,initial:r.draft})
    }catch{report('当前事项无法安全编辑，请刷新。')}
  }
  return <main className="te-lab">
    <header><strong>时间编辑器</strong><span>本周示例 · 斜纹表示全天忙碌 · 退出即清空 · 不发送提醒</span>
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
        {range?.events.map(e=><button key={e.eventId} onClick={()=>open(e.eventId)}>{e.title}</button>)}
      </aside>
    </section>
    {editing&&<dialog ref={el=>{if(el&&!el.open)el.showModal()}} onCancel={e=>e.preventDefault()}>
      <TimeEditor {...editing} zone={zone} api={api} close={()=>edit(undefined)}
        saved={(cursor,_,operation)=>{
          if(operation)setHistory({cursor,target:operation,redo:false})
          display(undefined);edit(undefined);report('已保存并回读');refresh(v=>v+1)}}/>
    </dialog>}
  </main>
}
createRoot(document.getElementById('root')!).render(<LabWindow/>)
