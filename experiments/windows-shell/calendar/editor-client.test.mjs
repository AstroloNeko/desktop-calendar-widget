import test from 'node:test'
import assert from 'node:assert/strict'
import {quickAdd,save,schedule,scheduleErrorMessage} from './editor-client.ts'

const cursor={session:'session',epoch:'epoch',seq:1,revision:{session:'s',generation:1}}
const request={kind:'event',id:'a',day:'2026-12-03',cursor}
test('uncertain write checks its receipt and never replays, including across restore',async t=>{
  let calls=0,epoch='epoch',receipt=null,id,reads=0
  t.after(()=>delete globalThis.window)
  globalThis.window={bridge:{
    saveEvent:async p=>{calls++;id=p.operation;throw Error('execution_uncertain')},
    health:async()=>({cursor:{...cursor,epoch}}),
    receipt:async p=>{reads++;assert.equal(p.operation,id);return {committedRevision:receipt}}
  }}
  await assert.rejects(save('saveEvent',request,{}),/结果未知/)
  receipt=2
  assert.deepEqual(await save('saveEvent',request,{}),{changed:true})
  epoch='restored'
  await assert.rejects(save('saveEvent',request,{}),/结果未知/)
  assert.equal(calls,3);assert.equal(reads,2)
})
test('unchanged drag needs no preflight and failed preflight admits no commit',async t=>{
  let calls=0
  t.after(()=>delete globalThis.window)
  globalThis.window={bridge:{previewSchedule:async()=>{calls++;throw Error('stale_snapshot')}}}
  await schedule(request,'move',request.day,request.day)
  assert.equal(calls,0)
  await assert.rejects(schedule(request,'move',request.day,'2026-12-04'),/stale_snapshot/)
  assert.equal(calls,1)
})
test('schedule forwards exact payload, checks preview cursor, skips noop commit and uses unique operation',async t=>{
  const previews=[],commits=[]
  let nextChanged=true,previewCursor=cursor
  t.after(()=>delete globalThis.window)
  globalThis.window={bridge:{
    previewSchedule:async p=>{previews.push(p);return {changed:nextChanged,cursor:previewCursor,ids:['a'],startDate:'2026-12-04',endDate:'2026-12-05',deadlineDate:null,effectiveDays:['2026-12-04','2026-12-05']}},
    commitSchedule:async p=>{commits.push(p);return {changed:true}},
  }}
  assert.equal(await schedule(request,'move','2026-12-03','2026-12-04'),true)
  assert.equal(previews.length,1);assert.equal(commits.length,1)
  assert.equal(previews[0].id,'a');assert.equal(commits[0].id,'a')
  assert.deepEqual(previews[0].cursor,cursor);assert.deepEqual(commits[0].cursor,cursor)
  assert.equal(previews[0].payload,commits[0].payload)
  assert.deepEqual(JSON.parse(previews[0].payload),{edge:'move',anchor:'2026-12-03',target:'2026-12-04'})
  assert.match(commits[0].operation,/^[0-9a-f-]{36}$/i)

  nextChanged=false
  assert.equal(await schedule(request,'end','2026-12-04','2026-12-06'),false)
  assert.equal(previews.length,2);assert.equal(commits.length,1)

  nextChanged=true;previewCursor={...cursor,seq:2}
  await assert.rejects(schedule(request,'start','2026-12-03','2026-12-02'),/stale_cursor/)
  assert.equal(commits.length,1)
})
test('scheduleErrorMessage translates C2-A codes cleanly and keeps unknown outcome notice',()=>{
  const ipc=code=>new Error(`Error invoking remote method 'bridge': ValueError: ${code}`)
  const codes=[
    ['stale_cursor',/已更新/],
    ['stale_snapshot',/已更新/],
    ['ambiguous_schedule',/多个时间块/],
    ['deadline_only',/固定截止/],
    ['fixed_deadline_only',/固定截止/],
    ['invalid_schedule_anchor',/有效排期日期/],
    ['clipped_schedule_edge',/跨月被截断/],
    ['point_move_only',/单一时间点/],
    ['snooze_review_required',/暂缓提醒/],
    ['display_day_mismatch',/时区偏移/],
    ['ambiguous_time',/夏令时重复时刻/],
    ['start_ambiguous_time',/夏令时重复时刻/],
    ['end_ambiguous_time',/夏令时重复时刻/],
    ['nonexistent_time',/夏令时跳过时刻/],
    ['start_nonexistent_time',/夏令时跳过时刻/],
    ['invalid_range',/范围无效/],
    ['missing_event',/不存在/],
    ['series_read_only',/循环系列/],
    ['already_committed',/无需重复/],
  ]
  for(const [code,expected] of codes){
    const text=scheduleErrorMessage(ipc(code))
    assert.match(text,expected,code)
    assert.doesNotMatch(text,/Error invoking remote method/i,code)
    assert.equal(text.includes(code),false,code)
  }
  const uncertain=scheduleErrorMessage(new Error('提交结果未知，请刷新核对。操作号 op-1，档案 ep-1'))
  assert.equal(uncertain,'提交结果未知，请刷新核对。操作号 op-1，档案 ep-1')
})
test('quickAdd forwards categoryId/colorMode cleanly and keeps uncertain write safe without replay',async t=>{
  const sent=[]
  t.after(()=>delete globalThis.window)
  globalThis.window={bridge:{
    create:async p=>{sent.push(p);return {changed:true}},
    health:async()=>({cursor}),
    receipt:async()=>({committedRevision:null})
  }}
  await quickAdd(cursor,'2026-12-03','分类DDL',{kind:'ddl',categoryId:'work',colorMode:'inherit'})
  await quickAdd(cursor,'2026-12-03','自定义色',{kind:'general',categoryId:'work',color:'#eb7c4d',colorMode:'override'})
  assert.equal(sent.length,2)
  assert.equal(sent[0].categoryId,'work')
  assert.equal(sent[0].colorMode,'inherit')
  assert.equal('color' in sent[0],false)
  assert.equal(sent[1].color,'#eb7c4d')
  assert.equal(sent[1].colorMode,'override')

  let uncertainCalls=0
  globalThis.window={bridge:{
    create:async()=>{uncertainCalls++;throw Error('execution_uncertain')},
    health:async()=>({cursor}),
    receipt:async()=>({committedRevision:null})
  }}
  await assert.rejects(quickAdd(cursor,'2026-12-03','故障事项',{kind:'general'}),/结果未知/)
  assert.equal(uncertainCalls,1)
})
