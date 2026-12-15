const test=require('node:test')
const assert=require('node:assert/strict')
const fs=require('node:fs/promises')
const os=require('node:os')
const path=require('node:path')
const {Bridge}=require('./bridge')

test('memo-only changes invalidate restore consent, not calendar cursor; epoch fences restored receipt',async t=>{
  const root=await fs.mkdtemp(path.join(os.tmpdir(),'memo-restore-'))
  const bridge=new Bridge(path.join(root,'profile'),{agentFixture:true})
  t.after(async()=>{await bridge.stop();await fs.rm(root,{recursive:true,force:true})})
  const call=(m,p)=>bridge.request(m,p)
  const backup=path.join(root,'saved.dcalbackup')
  await bridge.start()
  const {session,epoch}=await call('memoState')
  const before=(await call('health')).cursor
  const req={session,epoch,operation:'a'.repeat(32),expectedRevision:0,content:'保留我'}
  const {id}=await call('memoCreate',req)
  await call('backupTo',{path:backup})
  const review=()=>call('storageReview',{action:'restore',path:backup})
  await review()
  await call('memoDelete',{session,epoch,operation:'b'.repeat(32),expectedRevision:1,id})
  await assert.rejects(call('storageApply'),/备忘录已变化/)
  assert.deepEqual((await call('health')).cursor,before)
  assert.deepEqual((await call('memoState')).items,[])
  await review()
  assert.equal(await call('storageApply'),true)
  assert.equal(await bridge.closed,0)
  await bridge.start()
  const restored=await call('memoState')
  assert.notEqual(restored.epoch,epoch)
  assert.equal(restored.items[0].content,req.content)
  await assert.rejects(call('memoCreate',req),/memo_stale_session/)
  assert.equal((await call('memoReceipt',{session:restored.session,epoch:restored.epoch,operation:req.operation})).id,null)
})

test('SQLite backup restores under lease and retires previous agent and calendar state',async t=>{
  const root=await fs.mkdtemp(path.join(os.tmpdir(),'legacy-restore-'))
  const profile=path.join(root,'profile')
  await fs.mkdir(profile)
  const options={agentFixture:true,bundledBackend:process.env.CALENDAR_QA_BACKEND}
  const bridge=new Bridge(profile,options)
  const other=new Bridge(profile,options)
  t.after(async()=>{await Promise.all([bridge.stop(),other.stop()]);await fs.rm(root,{recursive:true,force:true})})
  const request=(name,p)=>bridge.request(name,p)
  const start=async()=>{await bridge.start();assert.equal((await request('settingsState')).storage,'SQLite')}
  const backup=path.join(root,'saved.dcalbackup')
  await start()
  await request('backupTo',{path:backup})
  await assert.rejects(other.start(),/directory_busy/)
  await request('create',{title:'验收会议',date:new Date().toLocaleDateString('sv-SE'),operation:'restore-test-create',cursor:(await request('health')).cursor})
  const before=await fs.readFile(path.join(profile,"storage-state.json"))
  const a=await request('agentState',{sid:'current',page:'0'})
  const pending=await request('agentSend',{sid:a.sid,version:a.version,request:'legacy-restore-delete',message:'删除今天的验收会议'})
  assert.equal(pending.card.status,'pending')
  const cursor=(await request('health')).cursor
  await request('storageReview',{action:'restore',path:backup})
  const archive=await fs.readFile(backup)
  await fs.appendFile(backup,'changed')
  await assert.rejects(request('storageApply'),/backup_changed_since_review/)
  assert.equal(await bridge.closed,0)
  assert.deepEqual(await fs.readFile(path.join(profile,"storage-state.json")),before)
  await fs.writeFile(backup,archive)
  await start()
  await request('storageReview',{action:'restore',path:backup})
  assert.equal(await request('storageApply'),true)
  assert.equal(await bridge.closed,0)
  await start()
  assert.deepEqual((await request('day',{date:new Date().toLocaleDateString('sv-SE')})).items,[])
  assert.ok((await fs.readdir(profile)).some(f=>f.startsWith('before-restore-')))
  assert.notEqual((await request('health')).cursor.epoch,cursor.epoch)
  await assert.rejects(request('create',{title:'stale',date:'2026-12-04',operation:'old-cursor-create',cursor}))
  const active=await request('agentState',{sid:pending.sid,page:'0'})
  assert.notEqual(active.sid,pending.sid)
  assert.equal(active.card,null)
  await assert.rejects(request('agentConfirm',{sid:pending.sid,version:pending.version,
    operation:pending.card.operation_id,revision:String(pending.card.revision)}))
})

test('isolated settings, model, binding, commands and restore use the same runtime',async t=>{
  const root=await fs.mkdtemp(path.join(os.tmpdir(),'settings-4e-'))
  const bridge=new Bridge(path.join(root,'profile'),{agentFixture:true})
  t.after(async()=>{await bridge.stop();await fs.rm(root,{recursive:true,force:true})})
  await bridge.start()
  const request=(method,p)=>bridge.request(method,p)
  const state=()=>request('settingsState')
  const save=async(method,patch)=>request(method,{version:(await state()).version,payload:JSON.stringify(patch)})
  const events=[]
  bridge.on('change',e=>events.push(e))
  let prefs=await state()
  assert.equal(prefs.appearance.theme,'slate')
  assert.equal(prefs.appearance.material,'frosted')
  assert.equal(prefs.appearance.appearance_mode,'light')
  assert.equal(prefs.appearance.compact_density,'compact')
  await save('saveAppearance',{theme:'modern',material:'solid',show_holidays:false,appearance_mode:'dark',compact_density:'spacious'})
  await assert.rejects(request('saveAppearance',{version:prefs.version,payload:'{"theme":"slate"}'}))
  await assert.rejects(save('saveAppearance',{appearance_mode:'auto'}))
  await assert.rejects(save('saveAppearance',{compact_density:'wide'}))
  assert.equal((await request('appearanceState')).theme,'modern')
  assert.equal((await request('appearanceState')).material,'solid')
  assert.equal((await request('appearanceState')).appearance_mode,'dark')
  assert.equal((await request('appearanceState')).compact_density,'spacious')
  await save('saveAppearance',{theme:'slate',material:'frosted',appearance_mode:'system',compact_density:'standard'})
  await assert.rejects(save('saveAppearance',{assistant_hotkey:'Ctrl+Alt+D'}))
  assert.equal((await request('appearanceState')).theme,'slate')
  assert.equal((await request('appearanceState')).material,'frosted')
  assert.equal((await request('appearanceState')).appearance_mode,'system')
  assert.equal((await request('appearanceState')).compact_density,'standard')
  const secret='offline-fixture-string'
  prefs=await save('saveProvider',{api_key:secret})
  assert.equal(prefs.provider.hasKey,true)
  assert.ok(!JSON.stringify(prefs).includes(secret))
  assert.equal(await request('providerCheck'),true)
  await assert.rejects(save('saveProvider',{endpoint:'https://different.invalid'}))
  assert.ok(!(await fs.readFile(path.join(root,'profile','ai-assistant','configuration.dpapi'))).includes(Buffer.from(secret)))
  await save('saveReminders',{time:'10:30',enabled:true})
  await assert.rejects(save('saveReminders',{qq:true}))
  assert.deepEqual((await request('reminderStatus',{page:'0'})).rows,[])
  assert.equal((await state()).reminders.time,'10:30')
  prefs=await request('remoteBind',{url:'https://offline.invalid',code:'LAB-4E',version:(await state()).version})
  assert.equal(prefs.remote.bound,true)
  await save('saveRemote',{remote_enabled:true})
  assert.equal((await state()).remote.remote_enabled,true)
  await request('remoteCheck')
  assert.equal(await request('remoteHealth',{url:'https://offline.invalid'}),true)
  assert.deepEqual(await request('remoteHistory'),[])
  for(const channel of ['windows','qq']){
    const s=await state()
    const payload=JSON.stringify({brief:s.reminders.brief,private:true})
    await request('testDelivery',{channel,slot:'test',version:s.version,payload})
    const until=Date.now()+6000
    let row
    do{
      await new Promise(resolve=>setTimeout(resolve,100))
      row=(await request('deliveryTests')).find(r=>r.channel===channel)
    }while(row?.status==='pending'&&Date.now()<until)
    assert.equal(row?.status,channel==='qq'?'sent':'submitted',JSON.stringify(row))
  }
  await request('remoteUnbind',{version:(await state()).version})
  await new Promise(resolve=>setImmediate(resolve))
  assert.ok(events.length>0)
  assert.ok(events.every(e=>e.type==='presentation'))
  const day='2026-12-04'
  const create=async(title,operation)=>request('create',{title,date:day,operation,cursor:(await request('health')).cursor})
  const localDay=await request('dayStatus',{date:day})
  assert.equal(await request('setDayStatus',{date:day,end:day,status:'leave',cursor:localDay.cursor}),true)
  assert.equal((await request('holidayLabels',{date:day}))[day],'请假')
  await create('搜索验收会议','fixture-create-one')
  const commands=await request('commandSearch',{text:'',group:'search',page:'0'})
  assert.ok(commands.rows.some(r=>r.kind==='command'&&r.id==='today'))
  const found=await request('commandSearch',{text:'搜索验收',group:'search',page:'0'})
  assert.equal(found.rows[0].date,day)
  const file=path.join(root,'example.dcalbackup')
  await request('backupTo',{path:file})
  await create('在备份之后','fixture-create-two')
  await request('storageReview',{action:'restore',path:file})
  const stale=(await request('health')).cursor
  await request('storageApply')
  await bridge.closed
  await bridge.start()
  assert.notEqual((await request('health')).cursor.epoch,stale.epoch)
  await assert.rejects(request('create',{title:'旧窗口写入',date:day,operation:'stale-create',cursor:stale}))
  assert.deepEqual((await request('day',{date:day})).items.map(r=>r.title),['搜索验收会议'])
  assert.equal((await request('appearanceState')).theme,'slate')
  assert.equal((await request('appearanceState')).material,'frosted')
  assert.equal((await request('appearanceState')).appearance_mode,'system')
  assert.equal((await request('appearanceState')).compact_density,'standard')
  assert.equal((await state()).provider.hasKey,true)
})

test('reviewed JSON import and refusal of implicit upgrade preserve source and require exclusive access',async t=>{
  const root=await fs.mkdtemp(path.join(os.tmpdir(),'settings-legacy-'))
  const profile=path.join(root,'profile')
  const legacyProfile=path.join(root,'legacy')
  const input=path.join(root,'original.json')
  const fixture=JSON.parse(await fs.readFile(path.join(__dirname,'../../tests/fixtures/schema8_v0102.json'),'utf8')).document
  const bytes=JSON.stringify(fixture)
  await fs.writeFile(input,bytes)
  const bridge=new Bridge(profile,{agentFixture:true})
  const legacy=new Bridge(legacyProfile,{agentFixture:true})
  t.after(async()=>{await Promise.all([bridge.stop(),legacy.stop()]);await fs.rm(root,{recursive:true,force:true})})
  await bridge.start()
  await bridge.request('storageReview',{action:'import',path:input})
  await bridge.request('storageApply')
  await bridge.closed
  await bridge.start()
  const imported=await bridge.request('appearanceState')
  assert.equal(imported.theme,'modern')
  assert.equal(imported.material,'solid')
  assert.equal(imported.compact_density,'compact')
  await assert.rejects(bridge.request('storageReview',{action:'import',path:input}))
  assert.equal(await fs.readFile(input,'utf8'),bytes)
  await fs.mkdir(legacyProfile)
  await fs.writeFile(path.join(legacyProfile,'calendar_data.json'),bytes)
  await assert.rejects(legacy.start(),/backend_exited/)
  await assert.rejects(fs.access(path.join(legacyProfile,'storage-state.json')), {code:'ENOENT'})
  assert.equal(await fs.readFile(path.join(legacyProfile,'calendar_data.json'),'utf8'),bytes)
  await assert.rejects(bridge.request('storageReview',{action:'upgrade',path:input}))
})

test('shortcut reservation collision releases only new keys and keeps old callbacks',()=>{
  const {shortcutBindings}=require('./shortcut-bindings')
  const osKeys=new Map(), dispatched=[]
  const manager=shortcutBindings({isRegistered:k=>osKeys.has(k),
    register(k,f){if(osKeys.has(k))return false;osKeys.set(k,f);return true},unregister:k=>osKeys.delete(k)},role=>dispatched.push(role))
  manager.prepare({global_view_hotkey:'Ctrl+Alt+D',assistant_hotkey:'Ctrl+Alt+J'}).commit()
  osKeys.set('Alt+F9',()=>{})
  assert.throws(()=>manager.prepare({global_view_hotkey:'Alt+F8',assistant_hotkey:'Alt+F9'}))
  assert.equal(osKeys.has('Alt+F8'),false)
  osKeys.get('Ctrl+Alt+J')()
  assert.deepEqual(dispatched,['assistant'])
  const swap=manager.prepare({global_view_hotkey:'Ctrl+Alt+J',assistant_hotkey:'Ctrl+Alt+D'})
  swap.commit();swap.rollback()
  osKeys.get('Ctrl+Alt+J')()
  assert.deepEqual(dispatched,['assistant','global'])
})

test('multi-DPI tray status badge preserves top artwork, renders white ring, and coalesces updates',()=>{
  const fsSync=require('node:fs')
  const {
    BADGE_COLORS,TRAY_SCALES,extractIcoPngFrames,decodeRgbaPng,overlayDotRgba,createTrayBadgeController,
  }=require('./tray-badge')
  const icoPath=path.join(__dirname,'../../assets/calendar.ico')
  const frames=extractIcoPngFrames(fsSync.readFileSync(icoPath))
  for(const [size] of TRAY_SCALES){
    assert.equal(frames.has(size),true,`missing ${size}px PNG frame in calendar.ico`)
    for(const [name,rgb] of Object.entries(BADGE_COLORS)){
      const pixels=Buffer.alloc(size*size*4)
      for(let i=0;i<size*size;i++){
        pixels[i*4]=0x0F;pixels[i*4+1]=0x17;pixels[i*4+2]=0x2A;pixels[i*4+3]=0xFF
      }
      overlayDotRgba(pixels,size,rgb)
      // Top half of artwork is untouched
      for(let i=0;i<size*Math.floor(size/2);i++){
        assert.deepEqual([...pixels.subarray(i*4,i*4+4)],[0x0F,0x17,0x2A,0xFF],`${name}@${size}`)
      }
      let hasCenter=false,hasWhiteRing=false
      const r=(rgb>>16)&0xFF,g=(rgb>>8)&0xFF,b=rgb&0xFF
      for(let i=size*Math.floor(size/2);i<size*size;i++){
        const [pr,pg,pb,pa]=pixels.subarray(i*4,i*4+4)
        if(pr===r&&pg===g&&pb===b&&pa===0xFF)hasCenter=true
        if(pr===0xFF&&pg===0xFF&&pb===0xFF&&pa===0xFF)hasWhiteRing=true
      }
      assert.equal(hasCenter,true,`missing badge fill for ${name}@${size}`)
      assert.equal(hasWhiteRing,true,`missing white outline for ${name}@${size}`)
    }
  }

  let createdImages=0
  const fakeNativeImage={
    createEmpty(){
      createdImages++
      const reps=[]
      return {
        reps,
        addRepresentation(rep){
          const png=Buffer.from(rep.dataURL.slice('data:image/png;base64,'.length),'base64')
          const decoded=decodeRgbaPng(png)
          assert.equal(decoded.width,rep.width)
          assert.equal(decoded.height,rep.height)
          reps.push(rep)
        },
      }
    },
  }
  const controller=createTrayBadgeController({
    nativeImage:fakeNativeImage,
    iconPath:icoPath,
    fallbackImage:()=>'fallback',
  })
  const imageCalls=[],tipCalls=[]
  const tray={setImage:img=>imageCalls.push(img),setToolTip:tip=>tipCalls.push(tip)}
  controller.attachTray(tray,'DesktopCalendar')
  assert.deepEqual(tipCalls,['DesktopCalendar'])
  assert.equal(imageCalls.length,0)

  controller.update(tray,'DesktopCalendar','远程服务：实时在线','green')
  controller.update(tray,'DesktopCalendar','远程服务：实时在线\n最近处理：10:00','green')
  assert.equal(imageCalls.length,1)
  assert.equal(imageCalls[0].reps.length,TRAY_SCALES.length)
  assert.equal(tipCalls.length,3)

  controller.update(tray,'DesktopCalendar','远程服务：正在重新连接','yellow')
  controller.update(tray,'DesktopCalendar','远程服务：实时在线','green')
  controller.update(tray,'DesktopCalendar','','')
  assert.equal(imageCalls.length,4)
  assert.equal(imageCalls[3],icoPath)
  assert.equal(createdImages,2) // cached green & yellow multi-DPI images

  // Recreated tray (e.g. Explorer restart) inherits active badge and tooltip immediately
  controller.update(tray,'DesktopCalendar','远程服务：绑定已失效，请重新绑定','red')
  const recreatedTips=[]
  const recreatedTray={setImage(){},setToolTip:t=>recreatedTips.push(t)}
  const initialImg=controller.initialIcon()
  assert.equal(initialImg.reps.length,TRAY_SCALES.length)
  controller.attachTray(recreatedTray,'DesktopCalendar')
  assert.deepEqual(recreatedTips,['DesktopCalendar\n远程服务：绑定已失效，请重新绑定'])
})

test('tray falls back to product artwork on composition or Shell errors',()=>{
  const {createTrayBadgeController}=require('./tray-badge')
  const iconPath=path.join(__dirname,'../../assets/calendar.ico')
  const create=options=>createTrayBadgeController({iconPath,fallbackImage:()=>null,...options})
  for(const nativeImage of [
    {createEmpty(){throw Error('decode failed')}},
    {createEmpty:()=>({addRepresentation(){},isEmpty:()=>true})},
  ]){
    const controller=create({nativeImage})
    controller.update(null,'Calendar','offline','gray')
    assert.equal(controller.initialIcon(),iconPath)
  }
  const controller=create({nativeImage:{createEmpty:()=>({addRepresentation(){}})}})
  const images=[]
  const tray={setToolTip(){},setImage(image){
    if (!images.length && image!==iconPath)throw Error('Shell rejected native image')
    images.push(image)
  }}
  controller.update(tray,'Calendar','disabled','gray')
  assert.equal(images[0],iconPath)
  controller.update(tray,'Calendar','disabled','gray')
  assert.equal(typeof images[1],'object')
  controller.update(tray,'Calendar','','unknown-value')
  assert.equal(images[2],iconPath)
})
