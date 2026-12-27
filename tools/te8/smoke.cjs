const assert=require('node:assert/strict')
const wait=ms=>new Promise(r=>setTimeout(r,ms))
module.exports=async (windows,panel,upgrade=false,host=false)=>{
  const [global,compact]=windows.map(win=>s=>win.webContents.executeJavaScript(s))
  async function visible(text){
    for(let i=0;i<60;i++){
      if((await Promise.all([global,compact].map(run=>run('document.body.innerText.includes('+JSON.stringify(text)+')')))).every(Boolean))return
      await wait(100)
    }
    for(const run of [global,compact])console.error(await run('document.body.innerText.slice(0,450)'))
    throw Error('missing '+text)
  }
  await visible('完整新增')
  const hello=await global('window.bridge.connect()')
  assert.equal(hello.contract,2)
  assert.equal(hello.readOnly,false)
  assert.equal(hello.zone,'Asia/Shanghai')
  for(const run of [global,compact]){
    const owner=await run('window.timeDesktop.session()')
    assert.deepEqual(owner,{session:hello.cursor.session,epoch:hello.cursor.epoch,zone:hello.zone,readOnly:false})
    assert.equal(await run('typeof window.timeDesktop.grid'),run===global?'function':'undefined')
  }
  const day=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date())
  let initialCursor=hello.cursor
  if(upgrade){
    const lookup=JSON.stringify({cursor:initialCursor,eventId:'legacy-book'})
    for(const read of [global,compact]){
      const book=await read('window.timeDesktop.read('+lookup+')')
      assert.equal(book.legacy,true)
      assert.equal(book.draft.title,'图书馆还书')
    }
    const at=clock=>({local:day+'T'+clock,zone:hello.zone})
    const entry={eventId:null,cursor:initialCursor,operation:'te8-first-after-upgrade',draft:{
      title:'升级后首次安排',priority:'general',estimateMinutes:null,deadline:{mode:'linked_end',source:'blockEnd'},
      placement:{kind:'timed',availability:'busy',start:at('10:00'),end:at('11:00')}}}
    const created=await compact('window.timeDesktop.save('+JSON.stringify(entry)+')')
    assert.equal(created.changed,true)
    initialCursor=created.cursor
    const reply=await global('window.timeDesktop.read('+JSON.stringify({cursor:initialCursor,eventId:created.eventId})+')')
    assert.deepEqual(reply.draft,entry.draft)
    console.log('TE8 upgrade, legacy read and first timed write in same desktop owner OK')
  }
  const p={eventId:null,cursor:initialCursor,operation:'te8-offscreen-create',draft:{
    title:'TE8验证',priority:'general',estimateMinutes:null,deadline:{mode:'none'},
    placement:{kind:'date',startDate:day,endDate:day}}}
  const saved=await global('window.timeDesktop.save('+JSON.stringify(p)+')')
  assert.equal(saved.changed,true)
  const read=await compact('window.timeDesktop.read('+JSON.stringify({cursor:saved.cursor,eventId:saved.eventId})+')')
  assert.deepEqual(read.draft,p.draft)
  await visible(p.draft.title)
  for(const group of ['search','week','ddl']){
    const result=await global('window.bridge.commandSearch('+JSON.stringify({group,page:'0',
      text:group==='search'?p.draft.title:''})+')')
    if(group!=='ddl')assert(result.rows.some(r=>r.id===saved.eventId))
    else assert(result.rows.length>0)
  }
  const until=async expr=>{
    for(let i=0;i<60;i++){
      if(await global(expr))return
      await wait(100)
    }
    throw Error('timeout '+expr)
  }
  await global(`{const b=document.querySelector('[aria-label="完整新增事项"]');b.focus();b.click()}`)
  await until('!!document.querySelector("dialog[open] .te-input-title")')
  await global(`document.querySelector('.te-editor footer button').click()`)
  await until('document.activeElement?.getAttribute("aria-label")==="完整新增事项"')
  await global(`[...document.querySelectorAll('.view-tab')].find(b=>b.textContent.includes('周')).click()`)
  await until('document.querySelectorAll(".tg-day").length===7 && !!document.querySelector(".tg-card[data-event]")')
  const focused=await global(`{const card=document.querySelector(".tg-card[data-event]")
    card.focus()
    card.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}))
    card.dataset.event}`)
  await until('!!document.querySelector("dialog[open] .te-input-title")')
  const expected=await global('window.timeDesktop.read('+JSON.stringify({cursor:saved.cursor,eventId:focused})+')')
  assert.equal(await global('document.querySelector("dialog[open] .te-input-title").value'),expected.draft.title)
  await global(`document.querySelector('.te-editor footer button').click()`)
  const removed=await compact('window.timeDesktop.remove('+JSON.stringify({cursor:saved.cursor,eventId:saved.eventId,
    confirm:true,operation:'te8-offscreen-remove'})+')')
  assert.equal(removed.changed,true)
  await until('document.querySelectorAll(".tg-day").length===7 && !document.body.innerText.includes("TE8验证")')
  const undo=await global('window.bridge.undo('+JSON.stringify({cursor:removed.cursor,operation:'te8-offscreen-undo'})+')')
  assert.equal(undo.changed,true)
  const restored=await compact('window.timeDesktop.read('+JSON.stringify({cursor:undo.cursor,eventId:saved.eventId})+')')
  assert.deepEqual(restored.draft,p.draft)
  await until(`document.querySelectorAll('.time-grid[data-seq="${undo.cursor.seq}"]:not([data-refreshing]) .tg-day').length===7 && document.body.innerText.includes("TE8验证")`)
  console.log('TE8 editor and interactive grid OK')
  console.log('TE8 shared runtime, create, read and dual refresh OK')
  const call=(run,name,args)=>run('window.'+name+'('+JSON.stringify(args)+')')
  const legacy={eventId:'legacy-book',cursor:undo.cursor}
  const original=await call(global,'timeDesktop.read',legacy)
  assert.equal(original.legacy,true)
  const local=original.draft.placement.startDate
  const at=clock=>({local:local+'T'+clock,zone:'Asia/Shanghai'})
  const draft={...original.draft,placement:{kind:'timed',start:at('16:00'),end:at('16:30'),availability:'busy'}}
  const edit={...legacy,draft,operation:'te8-offscreen-convert'}
  await assert.rejects(call(compact,'timeDesktop.save',edit),/explicit_conversion_required/)
  const converted=await call(global,'timeDesktop.save',{...edit,convertLegacy:true})
  assert.equal(converted.eventId,legacy.eventId)
  const updated=await call(compact,'timeDesktop.read',{...legacy,cursor:converted.cursor})
  assert.deepEqual(updated.draft,draft)
  await assert.rejects(call(compact,'timeDesktop.save',{...edit,operation:'te8-stale',convertLegacy:true}),/stale_cursor/)
  const memo=await global('window.calendarMemos.memoState()')
  const key={session:memo.session,epoch:memo.epoch,operation:require('node:crypto').randomUUID().replaceAll('-','')}
  const params={...key,expectedRevision:memo.revision,content:'TE8 synthetic note'}
  const created=await call(global,'calendarMemos.memoCreate',params)
  assert.equal((await call(global,'calendarMemos.memoCreate',params)).replayed,true)
  assert.equal((await call(global,'calendarMemos.memoReceipt',key)).id,created.id)
  const reverted=await call(compact,'bridge.undo',{cursor:converted.cursor,operation:'te8-revert-convert'})
  const previous=await call(global,'timeDesktop.read',{...legacy,cursor:reverted.cursor})
  assert.equal(previous.legacy,true)
  assert.deepEqual(previous.draft,original.draft)
  const after=await global('window.calendarMemos.memoState()')
  assert.equal(after.items.filter(item=>item.id===created.id).length,1)
  console.log('TE8 legacy conversion, stale draft rejection, undo and independent memo receipt OK')
  await global('window.calendarSettings.openWindow('+JSON.stringify(day)+')')
  const [settings]=panel.auxiliaryWindows()
  assert.equal(settings.isVisible(),false)
  const run=s=>settings.webContents.executeJavaScript(s)
  const ready=async expr=>{
    for(let i=0;i<60;i++){
      if(await run(expr))return
      await wait(100)
    }
    throw Error('missing '+expr)
  }
  const nav=tab=>run(`[...document.querySelectorAll('.settings-nav-item')].find(b=>b.innerText.trim()===${JSON.stringify(tab)}).click()`)
  if(host){
    await ready(`[...document.querySelectorAll('.settings-nav-item')].some(b=>b.innerText.trim()==='集成')`)
    await nav('集成')
    await ready(`[...document.querySelectorAll('button')].some(b=>b.innerText.trim()==='新建授权'&&!b.disabled)`)
    await run(`[...document.querySelectorAll('button')].find(b=>b.innerText.trim()==='新建授权').click()`)
    await ready('document.querySelectorAll(".ot-scope-option").length===5')
    assert.equal(await run('document.querySelectorAll(".ot-scope-option input:checked").length'),0)
    assert.equal(await run('typeof window.calendarTools.toolsDecision'),'undefined')
    for(const read of [global,compact])assert.equal(await read('typeof window.calendarTools'),'undefined')
    for(const kind of ['mcp','cli']){
      const grant=await call(run,'calendarTools.toolsGrant',{kind,label:'Smoke',scopes:['events.read','events.update']})
      const state=await run('window.calendarTools.toolsState({})')
      assert.equal(state.timeAccess,'readWrite')
      assert.equal(state.listening,true)
      assert.deepEqual(state.grants.map(g=>g.id),[grant.id])
      assert.equal(Object.hasOwn(state.grants[0],'secret'),false)
      await call(run,'calendarTools.toolsRevoke',{id:grant.id})
      assert.equal((await run('window.calendarTools.toolsState({})')).listening,false)
    }
    console.log('TE8 C5-E settings-only CLI/MCP grants, revocation and private approvals OK')
    await nav('远程')
    await ready('document.body.innerText.includes("/today 和 /brief")')
    assert.ok(await run('document.querySelector(".remote-guide-item")?.parentElement.textContent.includes("发送 /today")'))
    assert.equal(await run('document.body.textContent.includes("发送自然语言创建")'),false)
    console.log('TE8 C5-F QQ read-only scope and guide OK')
    await nav('提醒')
  }
  await ready('!!document.querySelector(".brief-preview-box")')
  if(!host)assert.deepEqual(await run('[...document.querySelectorAll(".settings-nav-item")].map(b=>b.innerText.trim())').then(a=>a.sort()),['外观','提醒','日期'])
  const readSettings=()=>run('window.calendarSettings.settingsState()')
  const initial=await readSettings()
  const clock=initial.reminders.time==='08:43'?'08:44':'08:43'
  await run(`if (!document.querySelector('[name=enabled]').checked) document.querySelector('[name=enabled]').click()
    document.querySelector('[name=time]').value='${clock}'
    document.querySelector('[name=private]').click()
    document.querySelector('button[form=settings-form][type=submit]').click()`)
  for(let i=0;i<40&&(await readSettings()).version===initial.version;i++)await wait(100)
  assert.equal((await readSettings()).reminders.private,!initial.reminders.private)
  assert.equal((await readSettings()).reminders.time,clock)
  assert.equal((await readSettings()).reminders.enabled,true)
  assert.equal(await run('document.body.innerText.includes("通道试发与回执")'),host)
  if(host){
    await run(`[...document.querySelectorAll('.delivery-toolbar button')].find(b=>b.innerText.includes('Windows')).click()`)
    await ready("window.calendarSettings.deliveryTests().then(rows=>rows.length===1&&rows[0].status==='submitted')")
    assert.deepEqual(await run('window.calendarSettings.remoteHistory()'),[])
    console.log('TE8 C5-E isolated Windows probe receipt and remote history OK')
  }
  await run(`[...document.querySelectorAll('button')].find(b=>b.innerText.trim()==='查看提醒状态').click()`)
  const hasPlan=`[...document.querySelectorAll('.reminder-table tbody tr')].some(tr=>
    tr.innerText.includes("图书馆还书") && tr.innerText.includes("${clock}"))`
  for(let i=0;i<40&&!await run(hasPlan);i++)await wait(100)
  assert.ok(await run(hasPlan),'expected the re-planned reminder in the isolated settings window')
  const schedule=await call(run,'calendarSettings.reminderStatus',{page:'0'})
  const book=schedule.rows.find(r=>r.id==='legacy-book')
  assert.ok(book&&!book.snoozed)
  assert.equal(await call(run,'calendarSettings.cancelSnooze',{cursor:schedule.cursor,
    id:book.id,plan:book.plan}),false)
  console.log('TE8 C5-B reminder plans, non-snooze rejection and channel visibility OK')
  for(const name of ['晨间简报','晚间简报']){
    await run(`[...document.querySelectorAll("button")].find(b=>b.innerText.trim()==="预览${name}").click()`)
    for(let i=0;i<30&&!await run(`document.querySelector(".brief-preview-box").innerText.includes("${name}预览")`);i++)await wait(100)
    assert.ok(await run(`document.querySelector(".brief-preview-box").innerText.includes("${name}预览")`))
  }
  assert.equal(settings.isVisible(),false)
  await run(`[...document.querySelectorAll(".settings-nav-item")].find(b=>b.innerText.trim()==="外观").click()`)
  const theme=initial.appearance.theme==='modern'?'slate':'modern'
  const selector=`[data-preview-theme="${theme}"]`
  for(let i=0;i<40&&!await run(`!!document.querySelector('${selector}')`);i++)await wait(100)
  await run(`document.querySelector('${selector}').click()`)
  for(const read of [global,compact]){
    const applied=`document.querySelector('main[data-theme]')?.dataset.theme==='${theme}'`
    for(let i=0;i<40&&!await read(applied);i++)await wait(100)
    assert.ok(await read(applied))
  }
  assert.equal((await readSettings()).appearance.theme,theme)
  console.log('TE8 C3 dual theme, reminder clock, privacy and both previews OK')
  await run(`[...document.querySelectorAll(".settings-nav-item")].find(b=>b.innerText.trim()==="日期").click()`)
  for(let i=0;i<40&&!await run('!!document.querySelector(".btn-date-leave")');i++)await wait(100)
  const status=()=>call(compact,'calendarSettings.dayStatus',{date:day})
  assert.equal((await status()).status,'normal')
  await run('document.querySelector(".btn-date-leave").click()')
  for(let i=0;i<40&&(await status()).status!=='leave';i++)await wait(100)
  const marked=await status()
  assert.equal(marked.status,'leave')
  // A date policy change is a history boundary, not an event command.
  const blocked=await call(global,'bridge.undo',{cursor:marked.cursor,operation:'te8-undo-date'})
  assert.equal(blocked.changed,false)
  assert.deepEqual(await status(),marked)
  assert.deepEqual((await call(global,'timeDesktop.read',{...legacy,cursor:marked.cursor})).draft,original.draft)
  for(let i=0;i<40&&!await run('!!document.querySelector(".date-action-bar button:last-child:enabled")');i++)await wait(100)
  await run('document.querySelector(".date-action-bar button:last-child").click()')
  for(let i=0;i<40&&(await status()).status!=='normal';i++)await wait(100)
  assert.equal((await status()).status,'normal')
  console.log('TE8 Settings leave marker/reset, Compact read and history boundary OK')
  const editor=(kind,id='new')=>call(compact,'bridge.editorRead',{kind,id,date:day,page:'0'})
  const change=async(method,id,data)=>call(global,'bridge.'+method,{id,payload:JSON.stringify(data),
    cursor:(await status()).cursor,operation:'te8-c1-'+method})
  const habit=await change('saveRoutine','new',{...(await editor('routine')).values,
    title:'C1 Reading',frequency:'daily',workdays_only:false})
  assert((await editor('routines')).rows.some(r=>r.id===habit.id))
  await change('completeRoutine',habit.id,{day,done:true})
  assert.deepEqual((await editor('completions',habit.id)).days,[day])
  const category=await change('saveCategory','new',{name:'C1 Lab',color:'#123456'})
  assert((await editor('event')).categories.some(c=>c.id===category.id))
  const batch=await change('bulkEvents','new',{action:'category',ids:[saved.eventId,legacy.eventId],category_id:category.id})
  assert.equal(batch.changed,true)
  await change('deleteCategory',category.id,{})
  await change('deleteRoutine',habit.id,{})
  assert(!(await editor('categories')).rows.some(r=>r.id===category.id))
  assert(!(await editor('routines')).rows.some(r=>r.id===habit.id))
  await call(compact,'bridge.create',{date:day,title:'C1 final',cursor:(await status()).cursor,operation:'te8-final-create'})
  await visible('C1 final')
  await until('document.querySelectorAll(".tg-day").length===7 && !document.body.innerText.includes("时间表暂不可用")')
  console.log('TE8 C1 habit, category and batch across both windows OK')
  const tomorrow=new Date(Date.parse(day+'T00:00:00Z')+86400000).toISOString().slice(0,10)
  const drag={id:saved.eventId,cursor:(await status()).cursor,
    payload:JSON.stringify({anchor:day,target:tomorrow,edge:'move'})}
  const preview=await call(global,'bridge.previewSchedule',drag)
  assert.equal(preview.startDate,tomorrow)
  assert.deepEqual((await status()).cursor,drag.cursor)
  const moved=await call(global,'bridge.commitSchedule',{...drag,operation:'te8-c2a-move'})
  const readDay=async cursor=>(await call(compact,'timeDesktop.read',{cursor,eventId:drag.id})).draft.placement.startDate
  assert.equal(await readDay(moved.cursor),tomorrow)
  const compactHasItem=()=>compact('document.body.innerText.includes("TE8验证")')
  for(let i=0;i<40&&await compactHasItem();i++)await wait(100)
  assert.equal(await compactHasItem(),false)
  const back=await call(compact,'bridge.undo',{cursor:moved.cursor,operation:'te8-c2a-undo'})
  assert.equal(await readDay(back.cursor),day)
  await visible('TE8验证')
  await until(`document.querySelectorAll('.time-grid[data-seq="${back.cursor.seq}"]:not([data-refreshing]) .tg-day').length===7 && document.body.innerText.includes("TE8验证")`)
  console.log('TE8 C2-A schedule preview, commit, cross-window read and undo OK')

  // Exercise the React form, preload and owner together. No real desktop input.
  const fields=await call(global,'timeDesktop.read',{cursor:back.cursor,eventId:null})
  const fieldCategory=fields.categories[0]
  assert.ok(fieldCategory)
  await global(`document.querySelector('[aria-label="完整新增事项"]').click()`)
  await until('!!document.querySelector("dialog[open] .te-extras")')
  const fill=async (selector,value)=>global(`(()=>{
    const field=document.querySelector('.te-editor '+${JSON.stringify(selector)})
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(field),'value').set.call(field,${JSON.stringify(value)})
    field.dispatchEvent(new Event(field.tagName==='SELECT'?'change':'input',{bubbles:true}))
  })()`)
  const title='C5C 合成工作日'
  await fill('.te-input-title',title)
  await global("document.querySelector('.te-editor [name=workdays]').click()")
  await fill('[name=workdayCount]','3')
  await global("document.querySelector('.te-editor [name=ddl]').click()")
  await global("document.querySelector('.te-extras summary').click()")
  await fill('[name=category]',fieldCategory.id)
  await fill('[name=notes]','A\nB')
  await fill('[name=reminder]','days')
  await fill('[name=reminderTime]','12:34')
  await until('!!document.querySelector(".te-workdays")?.innerText.includes("实际安排")')
  await global("document.querySelector('.te-editor .te-btn-primary').click()")
  await until('!document.querySelector(".te-desktop-dialog")')
  const found=await call(compact,'bridge.commandSearch',{group:'search',page:'0',text:title})
  const result=found.rows.find(row=>row.title===title)
  assert.ok(result)
  const current=await call(compact,'timeDesktop.read',{cursor:found.cursor,eventId:result.id})
  assert.equal(current.draft.placement.workdayCount,3)
  assert.deepEqual(current.draft.deadline,{mode:'linked_end'})
  assert.deepEqual(current.details,{categoryId:fieldCategory.id,colorMode:'inherit',color:fieldCategory.color,notes:'A\nB'})
  assert.deepEqual(current.reminder,{mode:'zoned',anchor:'deadline',days:0,time:'12:34',zone:hello.zone})
  const undone=await call(compact,'bridge.undo',{cursor:found.cursor,operation:'te8-fields-undo'})
  assert.equal(undone.changed,true)
  await assert.rejects(call(global,'timeDesktop.read',{cursor:undone.cursor,eventId:result.id}),/missing_event/)
  await until(`document.querySelectorAll('.time-grid[data-seq="${undone.cursor.seq}"]:not([data-refreshing]) .tg-day').length===7`)
  const check=await call(compact,'bridge.commandSearch',{group:'search',page:'0',text:title})
  assert.deepEqual(check.cursor,undone.cursor)
  assert.ok(!check.rows.some(row=>row.id===result.id))
  console.log('TE8 C5-C editor fields, workdays, reminder, cross-window read and undo OK')
}
