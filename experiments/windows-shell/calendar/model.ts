export interface Cursor {session:string; seq:number; revision:{session:string;generation:number}; epoch:string|null}
export interface Row {id:string;title:string;color:string;kind:string;rank:number;order:number;days:number[];done:number[];timeLabel?:string|null;times?:Record<number,string>;progress?:Record<number,string>;span:boolean;deadline:number}
export interface Change {cursor:Cursor;type:string;ids:string[]}
export interface DayState {custom:'normal'|'leave'|'holiday';weekend:boolean;holidayKind:'festival'|'day_off'|'workday'|null;holidayLabel:string}
export interface Page {dayStates?:DayState[];dots?:string[][];cursor:Cursor;days:string[];rows:Row[];next:string|null;metrics:Metrics}
export interface Patch {dots?:Record<number,string[]>;cursor:Cursor;row:Row|null;positions:Record<number,number>;reload?:boolean;metrics:Metrics}
export interface Metrics {scans:number;expansions:number;projections:number;backendMs:number}
export interface API {
  compactInfo():Promise<CompactInfo>
  fixtureDate?:string|null
  connect():Promise<unknown>; renderMonth(p:{date:string;page:string}):Promise<Page>
  renderEvent(p:{date:string;id:string}):Promise<Patch>
  changed(fn:(c:Change)=>void):()=>void; offline(fn:(message:string)=>void):()=>void
  create(p:Write & {date:string;title:string;kind?:string;color?:string;categoryId?:string;colorMode?:'inherit'|'override'}):Promise<unknown>
  edit(p:Write & {id:string;title:string}):Promise<unknown>
  delete(p:Write & {id:string}):Promise<unknown>; undo(p:Write):Promise<unknown>
  resources():Promise<{electron:unknown[];wire:unknown;mainUptimeMs:number;python:{cpuSeconds:number;workingSetKiB:number}}>
}
interface Write {operation:string;cursor:Cursor}
export interface DeadlineGroup {total:number;rows:{tier:'overdue'|'due_soon'|'future';id:string;title:string;color:string;end:string}[]}
export interface CompactInfo {theme:'modern'|'slate';agendaOpen:boolean;categories?:{id:string;name:string;color:string}[];pinned:DeadlineGroup;regular:DeadlineGroup;nextBoundary:number|null}
export const sameEra=(a:Cursor,b:Cursor)=>a.session===b.session && a.epoch===b.epoch && a.revision.session===b.revision.session
export const equal=(a:Cursor,b:Cursor)=>sameEra(a,b) && a.seq===b.seq && a.revision.generation===b.revision.generation
export function formatErrorText(error:unknown):string{
  const raw=error instanceof Error?error.message:String(error??'')
  const clean=raw
    .replace(/^Error invoking remote method '[^']+':\s*/i,'')
    .replace(/^(?:(?:Error|ValueError|RuntimeError):\s*)+/i,'')
    .trim()
  return clean||'操作未能完成，请重试'
}
const routine=(r:Row)=>Number(r.kind==='habit'||r.kind==='todo')
export class Month {
  dates:string[]
  cells:Row[][]
  deadlines:boolean[]
  index:Map<string,Row>
  cursor:Cursor
  readonly dayStates:DayState[]
  readonly dots:string[][]
  constructor(days:string[], rows:Row[], cursor:Cursor, dayStates:DayState[]=[], dots:string[][]=[]) {
    this.dayStates=dayStates
    this.dots=dots
    this.dates=days; this.cursor=cursor; this.cells=days.map(()=>[]); this.index=new Map()
    for(const row of rows) {
      if(!routine(row))this.index.set(row.id,row)
      for(const d of row.days) this.cells[d].push(row)
    }
    this.cells.forEach((cell,d)=>cell.sort((a,b)=>Number(a.done.includes(d))-Number(b.done.includes(d)) ||
      a.rank-b.rank || routine(a)-routine(b) || a.order-b.order))
    this.deadlines=this.cells.map((cell,d)=>cell.some(row=>row.deadline===d))
  }
  apply(id:string,p:Patch) {
    const old=this.index.get(id)
    for(const d of new Set([...(old?.days??[]),...(p.row?.days??[])])) {
      const cell=this.cells[d].filter(r=>r!==old)
      if(p.row && Object.hasOwn(p.positions,d)) cell.splice(p.positions[d],0,p.row)
      this.cells[d]=cell
      this.deadlines[d]=cell.some(row=>row.deadline===d)
    }
    this.index.delete(id)
    if(p.row) this.index.set(id,p.row)
    for(const [offset,ids] of Object.entries(p.dots??{}))this.dots[Number(offset)]=ids
    this.cursor=p.cursor
  }
}
export class View {
  settingsVersion=0
  domainTick=0
  ddlVersion=0
  api:API
  update:()=>void
  date=''
  month:Month|null=null
  error=''
  pending=false
  ticket=0
  remove:(()=>void)[]=[]
  metrics={requests:0,scans:0,expansions:0,projections:0,backendMs:0,roundTripMs:0}
  constructor(api:API, update:()=>void){this.api=api;this.update=update}
  mount(){
    this.remove=[this.api.changed(c=>void this.change(c)),this.api.offline(reason=>{
      this.ticket++;this.month=null;this.pending=false;this.error=reason?formatErrorText(reason):'';this.update()
    })]
  }
  dispose(){this.ticket++;this.remove.forEach(f=>f());this.remove=[];this.month=null}
  record(m:Metrics,start:number){
    this.metrics.requests++;this.metrics.roundTripMs+=performance.now()-start
    for(const k of ['scans','expansions','projections','backendMs'] as const)this.metrics[k]+=m[k]
  }
  async load(date:string){
    const preserve=Boolean(this.month && this.date===date)
    this.date=date
    const t=++this.ticket
    this.pending=true;this.error=''
    if(!preserve)this.month=null
    this.update()
    try{
      await this.api.connect()
      let page:string|null='0', first:Page|undefined
      const rows:Row[]=[]
      do {
        if(t!==this.ticket)return
        const start=performance.now()
        const result:Page=await this.api.renderMonth({date,page})
        if(t!==this.ticket)return
        this.record(result.metrics,start)
        if(first && !equal(result.cursor,first.cursor)){await this.load(date);return}
        first??=result;rows.push(...result.rows);page=result.next
      }while(page!==null)
      this.month=new Month(first.days,rows,first.cursor,first.dayStates,first.dots)
      this.domainTick++
      this.ddlVersion++
    }catch(e){if(t===this.ticket){this.error=formatErrorText(e);this.month=null}}
    finally{if(t===this.ticket){this.pending=false;this.update()}}
  }
  async change(c:Change){
    const m=this.month
    if(m && sameEra(c.cursor,m.cursor) && (equal(c.cursor,m.cursor)||c.cursor.seq<m.cursor.seq))return
    if(m && !this.pending && c.type==='presentation' && sameEra(c.cursor,m.cursor) &&
        c.cursor.seq===m.cursor.seq+1 && c.cursor.revision.generation>m.cursor.revision.generation){
      m.cursor=c.cursor;this.update();return
    }
    if(!m || this.pending || !sameEra(c.cursor,m.cursor)|| c.cursor.seq!==m.cursor.seq+1 ||
        c.cursor.revision.generation<=m.cursor.revision.generation || c.type!=='events'||c.ids.length!==1){
      if(c.type==='invalidate'||!m||!sameEra(c.cursor,m.cursor)||c.cursor.seq!==m.cursor.seq+1)this.settingsVersion++
      if(this.date)await this.load(this.date)
      return
    }
    const t=++this.ticket
    this.pending=true
    try{
      const start=performance.now()
      const p=await this.api.renderEvent({id:c.ids[0],date:this.date})
      if(t!==this.ticket)return
      if(p.reload||!equal(p.cursor,c.cursor)){await this.load(this.date);return}
      this.record(p.metrics,start);m.apply(c.ids[0],p)
      this.domainTick++
      if('ddlChanged' in p && p.ddlChanged)this.ddlVersion++
    }catch(e){if(t===this.ticket){this.error=formatErrorText(e);this.month=null}}
    finally{if(t===this.ticket){this.pending=false;this.update()}}
  }
}
