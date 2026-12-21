import {useEffect,useState} from 'react'
import {createRoot} from 'react-dom/client'
import {equal,type Cursor} from './model'
import {Grid} from './time-grid'
import {monday,shift,type RangeData} from './time-grid-model'
import {TimeEditor} from './time-editor'
import {initialDraft,type Draft,type EditorAPI} from './time-editor-client'
import './tokens.css'
import './time-editor-lab.css'

type Lab={
  subscribe():Promise<{cursor:Cursor}>
  timeRange(p:{cursor:Cursor;zone:string;working:never[];fromDate:string;toDateExclusive:string}):Promise<RangeData>
  timeEditorRead:EditorAPI['read'];timeEditorSave:EditorAPI['save']
}
const lab=(window as unknown as {editorLab:Lab}).editorLab
const api={read:lab.timeEditorRead,save:lab.timeEditorSave}
const zone='Asia/Shanghai'
const today=new Intl.DateTimeFormat('sv-SE',{timeZone:zone}).format(new Date())

function LabWindow(){
  const [day,select]=useState(monday(today))
  const [single,focus]=useState(false)
  const [range,display]=useState<RangeData>()
  const [message,report]=useState('')
  const [editing,edit]=useState<{initial:Draft;eventId:string|null;cursor:Cursor}>()
  const [version,refresh]=useState(0)
  const first=monday(day)
  useEffect(()=>{
    let live=true
    display(undefined)
    lab.subscribe().then(({cursor})=>lab.timeRange({cursor,zone,working:[],fromDate:first,toDateExclusive:shift(first,7)}))
      .then(data=>{if(live)display(data)}).catch(()=>{if(live)report('读取失败，请重新打开隔离窗口。')})
    return ()=>{live=false}
  },[first,version])
  async function open(eventId:string|null){
    if(!range)return
    report('')
    const cursor=range.cursor
    if(!eventId){edit({cursor,eventId,initial:initialDraft(day,zone)});return}
    try{
      const r=await api.read({cursor,eventId})
      if(!equal(cursor,r.cursor)||eventId!==r.eventId)throw Error()
      edit({cursor,eventId,initial:r.draft})
    }catch{report('当前事项无法安全编辑，请刷新。')}
  }
  return <main className="te-lab">
    <header><strong>时间编辑器</strong><span>本周示例 · 斜纹表示全天忙碌 · 退出即清空 · 不发送提醒</span>
      <button onClick={()=>select(shift(day,-7))}>上周</button>
      <input aria-label="定位日期" type="date" value={day} onChange={e=>{if(e.target.value)select(e.target.value)}}/>
      <button onClick={()=>select(shift(day,7))}>下周</button>
      <button disabled={!range} onClick={()=>open(null)}>＋ 新增事项</button>
    </header>
    <section className="te-board">
      {range&&<Grid data={range} date={day} today={today} single={single} filters={null} focus=""
        select={(d,s)=>{select(d);focus(s)}}/>}
      <aside><strong>本周事项</strong><p role="status">{message}</p>
        {range?.events.map(e=><button key={e.eventId} onClick={()=>open(e.eventId)}>{e.title}</button>)}
      </aside>
    </section>
    {editing&&<dialog ref={el=>{if(el&&!el.open)el.showModal()}} onCancel={e=>e.preventDefault()}>
      <TimeEditor {...editing} zone={zone} api={api} close={()=>edit(undefined)}
        saved={()=>{edit(undefined);report('已保存并回读');refresh(v=>v+1)}}/>
    </dialog>}
  </main>
}
createRoot(document.getElementById('root')!).render(<LabWindow/>)
