import type {Month,View} from './model'
import type {RefObject} from 'react'
import {iso} from './dates'
import {commits} from './metrics'
const paint=()=>new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())))
export async function measureCalendar(view:View,m:Month,choose:(date:string)=>void,alive:RefObject<boolean>,firstCommit:RefObject<number>,cold:RefObject<Promise<unknown>|null>){
  const initial=await window.bridge.resources()
  await paint()
  const samples:number[]=[], base={...commits}, prev={...view.metrics}
  for(let n=0;n<30 && alive.current;n++){
    const start=performance.now();choose(m.dates[8+n%12]);await paint();samples.push(performance.now()-start)
  }
  samples.sort((a,b)=>a-b)
  const delta=Object.fromEntries(Object.entries(commits).map(([k,v])=>[k,v-base[k as keyof typeof base]]))
  const after=await window.bridge.resources()
  const selectionQueries=view.metrics.requests-prev.requests
  const date=view.date, adjacent=new Date(date.slice(0,7)+'-01T12:00:00')
  adjacent.setMonth(adjacent.getMonth()+1)
  const months:number[]=[], edits:number[]=[]
  const beforeMonths={...view.metrics}
  const queryDelta=(before:typeof view.metrics)=>Object.fromEntries(Object.entries(view.metrics)
    .map(([k,v])=>[k,v-before[k as keyof typeof before]]))
  const summary=(values:number[])=>{
    const sorted=[...values].sort((a,b)=>a-b)
    return {n:sorted.length,p50:sorted[Math.ceil(sorted.length*.5)-1],p95:sorted[Math.ceil(sorted.length*.95)-1]}
  }
  for(let n=0;n<6;n++){
    const target=n%2===0?iso(adjacent):date,start=performance.now()
    choose(target);await view.load(target);await paint()
    if(!view.month)throw Error(view.error||'月份读取失败')
    months.push(performance.now()-start)
  }
  const monthQueries=queryDelta(beforeMonths)
  const waitChange=async(seq:number)=>{
    const end=performance.now()+30000
    while(alive.current && (!view.month || view.month.cursor.seq<=seq || view.pending)){
      if(performance.now()>end)throw Error('等待提交通知超时')
      await paint()
    }
    await paint()
  }
  const targetDate=m.dates[10]
  choose(targetDate);await paint()
  const writeParams=()=>({cursor:view.month!.cursor,operation:crypto.randomUUID()})
  const create=writeParams()
  const created=await window.bridge.create({...create,date:targetDate,title:'性能实验临时事项'}) as {ids:string[]}
  const id=created.ids[0]
  let editDelta, editWire, editQueries
  try{
    await waitChange(create.cursor.seq)
    const baseEdit={...commits}, beforeEdit=await window.bridge.resources(), beforeQueries={...view.metrics}
    for(let n=0;n<6;n++){
      const args=writeParams(),start=performance.now()
      await window.bridge.edit({...args,id,title:'性能实验 '+n});await waitChange(args.cursor.seq)
      edits.push(performance.now()-start)
    }
    editDelta={cells:commits.cells-baseEdit.cells,agenda:commits.agenda-baseEdit.agenda,mutations:commits.mutations-baseEdit.mutations}
    editWire={before:beforeEdit.wire,after:(await window.bridge.resources()).wire}
    editQueries=queryDelta(beforeQueries)
  }finally{
    const args=writeParams()
    await window.bridge.delete({...args,id});await waitChange(args.cursor.seq)
  }
  const beforeIdle=await window.bridge.resources()
  const idleStart=performance.now()
  await new Promise(r=>setTimeout(r,3000))
  if(!alive.current)return
  const idle=await window.bridge.resources()
  return JSON.stringify({selection:{count:samples.length,p50:samples[14],p95:samples[28],...delta,
    projectionRequests:selectionQueries},month:summary(months),monthQueries,edit:summary(edits),editDelta,editWire,editQueries,
    dom:document.querySelectorAll('*').length,rendererFirstCalendarCommitMs:firstCommit.current,
    firstCommitResources:await cold.current, initial, afterSelection:after, idle, pythonIdlePercent:
    (idle.python.cpuSeconds-beforeIdle.python.cpuSeconds)*100000/(performance.now()-idleStart),
    viewQueries:view.metrics},null,2)
}
