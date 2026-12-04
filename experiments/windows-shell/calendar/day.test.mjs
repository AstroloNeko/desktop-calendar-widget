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
