import type {Cursor} from './model'

type Ref={eventId:string;occurrenceId:string|null}
type Stamp={instant:string;clock:string}
type Entry=Ref & {
  title:string;color:string;categoryId:string|null;done:boolean
  anchorAvailability?:string|null;eventType?:string;anchorKind:string|null;floatingDate:string|null;floatingTime:string|null
  deadline:Stamp|string|null
  blocks:{blockId:string;start:Stamp;end:Stamp}[]
}
type Slice=Ref & {blockId:string;startMinute:number;endMinute:number;availability:string
  startClock:string;endClock:string;start:string;end:string}
type Day={date:string;minutes:number;origin:string;ticks:string[];items:Ref[];anchors:Ref[]
  deadlines:Ref[];points:(Ref & {at:Stamp})[];slices:Slice[]}
export type RangeData={contract:2;cursor:Cursor;zone:string;days:Day[];events:Entry[]
  incomplete:boolean;warnings:unknown[]}
export const key=(r:Ref)=>JSON.stringify([r.eventId,r.occurrenceId])
export const shift=(date:string,n:number)=>new Date(Date.parse(date)+n*86400000).toISOString().slice(0,10)
export const monday=(date:string)=>shift(date,-((new Date(date).getUTCDay()+6)%7))
export const elapsed=(instant:string,origin:string)=>(Date.parse(instant)-Date.parse(origin))/60000

type Card={entry:Entry;id:string;label:string;start:number;end:number;kind:'block'|'point'|'ddl'
  before?:boolean;after?:boolean;free?:boolean}
type Placed=Card & {lane:number;lanes:number;bottom:number}

// Visual occupancy includes a short marker's minimum hit area. Business conflicts
// are exclusively Python's responsibility. Adjacent groups regain full width.
export function layout(cards:Card[],minutes:number){
  const result:Placed[]=[]
  let ends:number[]=[],until=0,base=0
  function finish(){
    for(let i=base;i<result.length;i++)result[i].lanes=ends.length
    base=result.length
    ends=[]
  }
  for(const card of cards.sort((a,b)=>a.start-b.start||b.end-a.end||a.id.localeCompare(b.id))){
    const start=Math.min(card.start,minutes-20)
    const bottom=Math.max(card.end,start+20)
    if(start>=until)finish()
    let lane=ends.findIndex(end=>end<=start)
    if(lane<0)lane=ends.length
    ends[lane]=bottom
    until=Math.max(until,bottom)
    result.push({...card,start,bottom,lane,lanes:1})
  }
  finish()
  return result
}

export function columns(data:RangeData,filters:(string|null)[]|null,focus:string){
  const entries=new Map(data.events.filter(e=>!filters||filters.includes(e.categoryId)||e.eventId===focus)
    .map(e=>[key(e),e]))
  return data.days.map(day=>{
    const cards:Card[]=[],rail=new Map<string,{entry:Entry;deadline:boolean}>()
    function marker(entry:Entry,start:number,label:string,kind:'point'|'ddl'){
      cards.push({entry,id:kind+key(entry),start,end:start,label,kind})
    }
    for(const r of day.anchors){
      const e=entries.get(key(r))
      if(!e)continue
      if(e.floatingTime&&e.floatingDate===day.date&&day.minutes===1440){
        const [h,m]=e.floatingTime.split(':').map(Number)
        marker(e,h*60+m,e.floatingTime,e.deadline?'ddl':'point')
      }else rail.set(key(e),{entry:e,deadline:false})
    }
    for(const p of day.points){
      const e=entries.get(key(p))
      // A point and its coincident deadline share one visible diamond.
      if(e&&(!e.deadline||typeof e.deadline==='string'||e.deadline.instant!==p.at.instant))
        marker(e,elapsed(p.at.instant,day.origin),p.at.clock,'point')
    }
    for(const r of day.deadlines){
      const e=entries.get(key(r))
      if(!e||!e.deadline)continue
      if(typeof e.deadline!=='string')marker(e,elapsed(e.deadline.instant,day.origin),e.deadline.clock,'ddl')
      else if(!e.floatingTime||day.minutes!==1440)rail.set(key(e),{entry:e,deadline:true})
    }
    for(const s of day.slices){
      const e=entries.get(key(s))
      if(!e)continue
      const original=e.blocks.find(b=>b.blockId===s.blockId)!
      const before=original.start.instant!==s.start,after=original.end.instant!==s.end
      cards.push({entry:e,id:JSON.stringify([key(e),s.blockId]),kind:'block',
        start:s.startMinute,end:s.endMinute,before,after,free:s.availability==='free',
        label:(before?'续 · ':'')+s.startClock+'–'+(s.endMinute===day.minutes?'24:00':s.endClock)+(after?' ↗':'')})
    }
    // Only actual all-day anchors shade a column. A detached DDL never reserves a day.
    const anchored=new Set(day.anchors.map(key))
    const rows=[...rail.values()].map(row=>({...row,anchored:anchored.has(key(row.entry)),
      busy:anchored.has(key(row.entry))&&row.entry.anchorKind==='allDay'&&row.entry.anchorAvailability==='busy'}))
    return {day,rail:rows,cards:layout(cards,day.minutes)}
  })
}

// Join only adjacent visible dates of one occurrence, keeping gaps in workday spans.
export function banners(days:ReturnType<typeof columns>){
  type Bar={entry:Entry;first:number;last:number;row:number;busy:boolean;deadline:number}
  const bars:Bar[]=[],tails=new Map<string,Bar>()
  days.forEach(({rail},i)=>{
    for(const {entry,deadline,busy,anchored} of rail){
      const id=key(entry)
      let bar=anchored?tails.get(id):undefined
      if(!bar||bar.last!==i-1){
        bar={entry,first:i,last:i,row:0,busy,deadline:-1}
        bars.push(bar)
        if(anchored)tails.set(id,bar)
      }
      bar.last=i
      if(deadline)bar.deadline=i
    }
  })
  const rank=(bar:Bar)=>Number(bar.busy)*4+Number(bar.entry.eventType==='urgent')*2+Number(bar.deadline>=0)
  bars.sort((a,b)=>rank(b)-rank(a)||(b.last-b.first)-(a.last-a.first)||a.first-b.first)
  const lanes=days.map(()=>new Set<number>())
  const next=new Map<number,number>()
  for(const bar of bars){
    const span=lanes.slice(bar.first,bar.last+1)
    const interval=bar.first*days.length+bar.last
    bar.row=next.get(interval)??0
    while(span.some(s=>s.has(bar.row)))bar.row++
    next.set(interval,bar.row+1)
    for(const s of span)s.add(bar.row)
  }
  return bars
}
