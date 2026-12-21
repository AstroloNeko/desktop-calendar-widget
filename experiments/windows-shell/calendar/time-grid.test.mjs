import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createElement} from 'react'
import {renderToStaticMarkup} from 'react-dom/server'
import {createServer} from 'vite'

const server=await createServer({root:import.meta.dirname,server:{middlewareMode:true,hmr:false},
  optimizeDeps:{noDiscovery:true,include:[]},appType:'custom'})
test.after(()=>server.close())
const {banners,columns,monday,layout,shift}=await server.ssrLoadModule('/time-grid-model.ts')
const {globalViews,globalView,flowLabels}=await server.ssrLoadModule('/workspace-model.ts')
const {Grid}=await server.ssrLoadModule('/time-grid.tsx')
const {result:data}=JSON.parse(readFileSync(new URL('../../../tests/fixtures/te4-time-range.json',import.meta.url)))
const render=(single,range=data)=>renderToStaticMarkup(createElement(Grid,{
  data:range,date:'2027-01-02',today:'2026-01-01',single,select(){},filters:null,focus:''}))

test('Monday navigation crosses years and leap day',()=>{
  assert.equal(monday('2027-01-03'),'2026-12-28')
  assert.equal(shift('2028-02-28',1),'2028-02-29')
})
test('TE4 mixed fixture preserves midnight and distinct point markers',()=>{
  const [a,b,c]=columns(data,null,'')
  assert.equal(a.rail.length,1)
  assert.equal(a.cards[0].after,true)
  assert.equal(b.cards[0].before,true)
  assert.equal(b.cards[0].end,15)
  assert.equal(b.cards[1].kind,'ddl')
  assert.equal(b.cards[2].free,true)
  assert.equal(c.cards[0].label,'17:45')
  assert.ok(columns(data,[],'').every(d=>!d.cards.length&&!d.rail.length))
  assert.equal(columns(data,[],'task')[0].cards.length,1)
})
test('one marker for coincident point and deadline, two for distinct instants',()=>{
  const ref={eventId:'p',occurrenceId:null}
  const at={instant:data.days[0].origin,clock:'00:00'}
  const day={...data.days[0],anchors:[],points:[{...ref,at}],deadlines:[ref],slices:[]}
  const entry={...data.events[0],...ref,deadline:at}
  const cards=()=>columns({...data,events:[entry],days:[day]},null,'')[0].cards
  assert.deepEqual(cards().map(c=>c.kind),['ddl'])
  entry.deadline={instant:new Date(Date.parse(at.instant)+3600000).toISOString(),clock:'01:00'}
  assert.equal(cards().length,2)
})
test('overlap groups reuse lanes, adjacent groups reset and tiny cards stay inside',()=>{
  const cards=[[0,60],[10,40],[20,80],[40,70],[80,100],[1439,1440]].map(([start,end],id)=>({id:String(id),start,end}))
  const groups=layout(cards,1440)
  assert.deepEqual(groups.map(c=>c.lanes),[3,3,3,3,1,1])
  assert.equal(groups[1].lane,groups[3].lane)
  assert.equal(groups.at(-1).bottom,1440)
})
test('single focus keeps one column and removes other days, read only surface',()=>{
  assert.equal((render(false).match(/class="tg-track"/g)||[]).length,3)
  const html=render(true)
  assert.equal((html.match(/class="tg-track"/g)||[]).length,1)
  assert.match(html,/续 · 00:00/)
  assert.doesNotMatch(html,/17:45|draggable|contenteditable|<input/)
})
test('repeated hour uses distinct elapsed positions, not local clock strings',()=>{
  const range=structuredClone(data)
  const d=range.days[0],entry=range.events[0]
  d.minutes=1500
  d.points=[1,2].map((h,i)=>{
    range.events.push({...entry,eventId:String(i)})
    return {eventId:String(i),occurrenceId:null,at:{clock:'01:30',instant:new Date(Date.parse(d.origin)+(h*60+30)*60000).toISOString()}}
  })
  assert.deepEqual(columns(range,null,'')[0].cards.slice(0,2).map(c=>c.start),[90,150])
  assert.match(render(false,range),/25 h/)
})
test('adjacent all-day ranges join, gaps and independent deadlines never shade extra days',()=>{
  const range=structuredClone(data)
  const e={...range.events[0],eventId:'field',anchorKind:'allDay',anchorAvailability:'busy',
    deadline:range.days[2].date,eventType:'urgent',floatingTime:null}
  range.events=[e]
  range.days.forEach((day,i)=>Object.assign(day,{anchors:i<2?[e]:[],deadlines:i===2?[e]:[],points:[],slices:[]}))
  const rows=()=>banners(columns(range,null,'')).map(b=>[b.first,b.last,b.busy])
  assert.deepEqual(rows(),[[0,1,true],[2,2,false]])
  assert.equal(render(false,range).match(/tg-stripes/g).length,2)
  assert.equal(render(true,range).match(/tg-stripes/g).length,1)
  range.days[1].anchors=[]
  range.days[2].anchors=[e]
  assert.deepEqual(rows().map(r=>r[0]).sort(),[0,2])
  e.anchorAvailability='free'
  assert.doesNotMatch(render(false,range),/tg-stripes/)
  assert.equal(banners(columns(range,[],'')).length,0)
})
test('dense rail, escaped labels and incomplete warning',()=>{
  const range=structuredClone(data)
  const d=range.days[0]
  for(const i of [1,2,3]){
    const entry={...range.events[0],eventId:String(i),title:'<img>'}
    range.events.push(entry)
    d.anchors.push(entry)
  }
  range.incomplete=true
  const html=render(false,range)
  assert.match(html,/范围不完整/)
  assert.match(html,/另 1 项/)
  assert.doesNotMatch(html,/<img>/)
})

test('Global replaces calendar with week and reads old preferences as flow',()=>{
  assert.deepEqual(globalViews,['week','flow','timeline'])
  assert.equal(globalView('calendar'),'flow')
  assert.equal(globalView('timeline'),'timeline')
  assert.equal(globalView('flow'),'flow')
})
test('monthly schedule carries holiday preferences and independent manual leave',()=>{
  const dates=['2026-12-31','2027-01-01','2027-01-02','2027-01-03']
  const month={dates,dayStates:[{custom:'leave'},{holidayLabel:'元旦'},{custom:'holiday'},{}]}
  const labels=Object.freeze({'2026-12-31':'工作日','2027-01-01':'元旦','2027-01-03':'休息日'})
  assert.deepEqual(Object.values(flowLabels(labels,month,true)).sort(),['请假','元旦','放假','休息日'].sort())
  const hidden=flowLabels(labels,month,false)
  assert.equal(hidden[dates[0]],'请假')
  assert.equal(hidden[dates[1]],'')
  assert.equal(hidden[dates[2]],'放假')
})
