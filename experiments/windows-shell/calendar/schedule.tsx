import {memo} from 'react'
import type {CSSProperties} from 'react'
import type {Item,Schedule,Week} from './workspace-model'

interface Props {data:Schedule;selected:string;date:string;choose:(day:string)=>void;pick:(item:Item,date:string)=>void}
const FlowWeek=memo(function FlowWeek({week,selected,date,choose,pick}:Omit<Props,'data'>&{week:Week}){
  return <div className="flow-week">
    {week.days.map((day,i)=><button key={day} data-axis-day={day} className="flow-date" aria-pressed={date===day} title={day}
      style={{gridColumn:i+1,gridRow:1}} onClick={()=>choose(day)}>{Number(day.slice(-2))}
      {week.hidden[i]>0&&<small className={week.risk.includes(day)?'risk':''}> +{week.hidden[i]}</small>}</button>)}
    {week.blocks.map(b=><button key={b.item.id+b.start} data-done={b.item.done} data-record={b.item.id} data-entity="event" data-schedule="flow" data-start={b.start===b.item.start} data-end={week.days[b.right]===b.item.end} className="flow-block" aria-pressed={b.item.id===selected}
      style={{gridColumn:(b.left+1)+' / '+(b.right+2),gridRow:b.lane+2,borderLeftColor:b.item.color}}
      title={b.item.title} onClick={()=>pick(b.item,b.start)}>{b.before?'‹ ':''}{b.item.title}{b.ddl?' · DDL':''}{b.after?' ›':''}</button>)}
  </div>
})
export const Flow=memo(function Flow({data,selected,date,choose,pick}:Props){
  return <section aria-label="月度排期" className="flow">{data.weeks?.map(week=><FlowWeek key={week.index}
    week={week} selected={week.blocks.some(b=>b.item.id===selected)?selected:''}
    date={week.days.includes(date)?date:''} choose={choose} pick={pick}/>)}</section>
})

export const Timeline=memo(function Timeline({data,selected,date,choose,pick}:Props){
  const col=(d:string)=>Number(d.slice(-2))+1
  return <section aria-label="时间轴" className="axis-scroll"><div className="axis" style={{'--days':data.days.length} as CSSProperties}>
    <strong className="axis-name">事项</strong>{data.days.map(day=><button key={day} data-axis-day={day} aria-pressed={day===date}
      onClick={()=>choose(day)} title={day+' '+data.dayLabels[day]}>{Number(day.slice(-2))}</button>)}
    {data.rows?.map((item,i)=><div className="axis-row" key={item.id}>
      <button data-done={item.done} data-record={item.id} data-entity="event" className="axis-name" style={{gridRow:i+2,gridColumn:1}} title={item.title}
        aria-pressed={selected===item.id} onClick={()=>pick(item,item.segments[0][0])}>{item.title}</button>
      {item.segments.map(([start,end])=><button data-done={item.done} data-record={item.id} data-entity="event" data-schedule="timeline" data-start={start===item.start} data-end={end===item.end} className="axis-segment" key={start} title={item.title+' · '+start+' — '+end}
        aria-label={item.title+' '+start} aria-pressed={selected===item.id}
        style={{gridRow:i+2,gridColumn:col(start)+' / '+(col(end)+1),borderColor:item.color,backgroundColor:item.color}}
        onClick={()=>pick(item,start)}>{item.ddl && start<=item.ddl && item.ddl<=end?'◆':''}</button>)}
    </div>)}
  </div></section>
})
