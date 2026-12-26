import test from 'node:test'
import assert from 'node:assert/strict'
import {createElement} from 'react'
import {renderToStaticMarkup} from 'react-dom/server'
import {createServer} from 'vite'

test('date cell keeps manual status when system holiday labels are hidden',async t=>{
  const server=await createServer({root:import.meta.dirname,server:{middlewareMode:true,hmr:false},
    optimizeDeps:{noDiscovery:true,include:[]},appType:'custom'})
  t.after(()=>server.close())
  const {Day}=await server.ssrLoadModule('/calendar-components.tsx')
  const state={custom:'leave',weekend:false,holidayKind:'day_off',holidayLabel:'国庆'}
  const cell=(showHolidays,custom)=>renderToStaticMarkup(createElement(Day,{
    date:'2026-10-01',rows:[],state:{...state,custom},showHolidays
  }))
  assert.match(cell(true,'leave'),/>国庆</)
  assert.match(cell(false,'leave'),/>请假</)
  assert.match(cell(false,'holiday'),/>放假</)
  assert.doesNotMatch(cell(false,'normal'),/国庆|请假|放假/)
})

test('both agendas display the projected time and progress for the selected day',async t=>{
  const server=await createServer({root:import.meta.dirname,server:{middlewareMode:true,hmr:false},
    optimizeDeps:{noDiscovery:true,include:[]},appType:'custom'})
  t.after(()=>server.close())
  const {Agenda}=await server.ssrLoadModule('/calendar-components.tsx')
  const row={id:'a',title:'事项',done:[],kind:'general',deadline:-1,span:true,timeLabel:'14:00',progress:{1:'第2/6天',2:'第3/6天'}}
  for(const compact of [false,true]){
    const render=(i,r)=>renderToStaticMarkup(createElement(Agenda,{compact,date:'2026-08-03',rows:[r],i}))
    assert.match(render(1,row),/>14:00 · 第2\/6天</)
    assert.match(render(2,row),/>14:00 · 第3\/6天</)
    assert.doesNotMatch(render(2,{...row,span:false,timeLabel:null,progress:{}}),/14:00|23:59|第3\/6天/)
    const completed=render(1,{...row,done:[1]})
    assert.match(completed,/data-done="true"/)
    assert.doesNotMatch(completed,/已完成/)
  }

  // Compact timeRight alignment puts projected time on top row and progress in subtitle
  const stitchCompact=renderToStaticMarkup(createElement(Agenda,{compact:true,timeRight:true,date:'2026-08-03',rows:[row],i:1}))
  assert.match(stitchCompact,/class="agenda-time tabular-nums">14:00</)
  assert.match(stitchCompact,/class="agenda-sub">第2\/6天</)
  assert.doesNotMatch(stitchCompact,/已完成/)

  // Global Agenda omits redundant "一般" label for single-day general events
  const singleUntimed={id:'g1',title:'普通事项',done:[],kind:'general',deadline:-1,span:false}
  const singleTimed={...singleUntimed,id:'g2',timeLabel:'09:30–11:45'}
  const globalUntimed=renderToStaticMarkup(createElement(Agenda,{compact:false,date:'2026-08-03',rows:[singleUntimed],i:1}))
  const globalTimed=renderToStaticMarkup(createElement(Agenda,{compact:false,date:'2026-08-03',rows:[singleTimed],i:1}))
  assert.doesNotMatch(globalUntimed,/一般/)
  assert.doesNotMatch(globalTimed,/一般/)
  assert.match(globalTimed,/class="agenda-sub">09:30–11:45</)
})
