const { app, BrowserWindow, ipcMain } = require('electron')
const fs = require('node:fs')
const path = require('node:path')
const { pathToFileURL } = require('node:url')
const { Bridge } = require('./bridge')

function bridgePanel(root, onConnected, agentFixture=false, shellSettings, isolated) {
  if(isolated && app.isPackaged!==false)throw Error('development_only')
  const manifest = require('./package.json')
  const product = app?.isPackaged && manifest.main === 'product-main.js' && !manifest.phase5EntrySmoke
  const preloadMode = product ? '--calendar-product' : '--calendar-lab'
  const helper = product ? 'CalendarRuntime' : 'CalendarBackend'
  const bundledBackend = app?.isPackaged
    ? path.join(product?path.join(process.resourcesPath,'..','_internal'):path.join(process.resourcesPath,'helpers'),helper,helper+'.exe')
    : undefined
  const bridge = isolated?.bridge ?? new Bridge(product ? null : path.join(root,'bridge-profile'),{agentFixture,bundledBackend,product,
    confirmUpgrade:source=>require('electron').dialog.showMessageBoxSync({
      type:'warning',buttons:['退出','备份并升级到 SQLite'],defaultId:0,cancelId:0,
      message:'此版本需要先升级旧 JSON 档案',
      detail:`来源：${source}\n\n升级前将创建完整快照并保留原件。校验通过后只读写 SQLite，不再同步原 JSON。请勿用旧版直接打开升级后的档案。退出将取消本次升级。`
    })===1,
    confirmTimeUpgrade:(source,revision)=>require('electron').dialog.showMessageBoxSync({
      type:'warning',buttons:['退出','备份并升级时间格式'],defaultId:0,cancelId:0,
      message:'是否升级此 SQLite 档案以使用日周时间表？',
      detail:`当前档案（修订 ${revision}）\n${source}\n\n先创建并验证完整快照，再在新文件中转换。原数据库会保留。升级后旧版无法直接打开新档案，待审批操作和撤销历史失效，外部工具需要重新配对。\n\nQQ 保留提醒、早晚简报、/today 和 /brief。其他查询、引用和远程修改暂不可用，请在桌面端操作。\n\n选择退出将保留当前档案。`
    })===1
  })
  const file = path.join(__dirname, 'bridge.html')
  const url = pathToFileURL(file).href
  const calendarFile = isolated?.html ?? path.join(__dirname,'calendar','dist','index.html')
  const calendarUrl = pathToFileURL(calendarFile).href
  const iconFile = product && process.resourcesPath ? path.join(process.resourcesPath,'app','calendar.ico') : path.join(__dirname,'../../assets/calendar.ico')
  const windowIcon = fs.existsSync(iconFile) ? iconFile : undefined
  let calendar
  let compact
  let globalWindow
  let panel
  let chatWindow
  let settingsWindow
  let connecting
  let firstConnection
  let preloadedAppearance = null
  let cancelSettingsReveal = null
  let cancelChatReveal = null
  const bgCache = new WeakMap()
  let maintaining=false, settingsBusy=false
  function appearanceArgs(state) {
    if (!state) return []
    return [
      '--initial-theme=' + state.theme,
      '--initial-appearance-mode=' + state.appearanceMode,
      '--initial-color-mode=' + state.colorMode,
      '--initial-system-mode=' + state.systemColorMode,
      '--initial-material=' + (shellSettings?.materialState?.() ?? 'solid'),
    ]
  }
  function setChildBgIfChanged(win, bg) {
    if (!win || win.isDestroyed() || typeof win.setBackgroundColor !== 'function') return
    if (bgCache.get(win) === bg) return
    bgCache.set(win, bg)
    win.setBackgroundColor(bg)
  }
  function revealWhenReady(win) {
    let settled = false
    let timer = null
    const clear = () => {
      if (settled) return
      settled = true
      clearTimeout(timer)
      win.removeListener('ready-to-show', showNow)
      win.removeListener('show', clear)
      win.removeListener('hide', clear)
      win.removeListener('close', clear)
      win.removeListener('closed', clear)
      if (!win.isDestroyed()) win.webContents?.removeListener?.('did-fail-load', showNow)
    }
    const showNow = () => {
      if (settled || maintaining || shellSettings?.isClosing?.() || win.isDestroyed()) {
        clear()
        return
      }
      clear()
      win.show()
      win.focus()
    }
    win.once('ready-to-show', showNow)
    win.once('show', clear)
    win.once('hide', clear)
    win.once('close', clear)
    win.once('closed', clear)
    win.webContents?.on?.('did-fail-load', showNow)
    timer = setTimeout(showNow, 1500)
    timer.unref?.()
    return clear
  }
  function publish(channel, data) {
    if(chatWindow && !chatWindow.isDestroyed())chatWindow.webContents.send(channel,data)
    if(settingsWindow && !settingsWindow.isDestroyed())settingsWindow.webContents.send(channel,data)
    if(globalWindow && !globalWindow.isDestroyed())globalWindow.webContents.send(channel,data)
    if (compact && !compact.isDestroyed()) compact.webContents.send(channel,data)
    if (panel && !panel.isDestroyed()) panel.webContents.send(channel, data)
    if (calendar && !calendar.isDestroyed()) calendar.webContents.send(channel, data)
  }
  bridge.on('remote',data=>{shellSettings?.remoteStatus(data.status,data.badge);publish('remote-change',data)})
  bridge.on('agent',()=>publish('agent-change',{}))
  bridge.on('weather',()=>{
    for(const win of [compact,globalWindow,settingsWindow])
      if(win && !win.isDestroyed())win.webContents.send('weather-change')
  })
  bridge.on('update-progress',data=>publish('update-progress',data))
  bridge.on('open-notification',action=>{
    if (maintaining || !product) return
    if (action.kind==='event' && typeof action.id==='string' && /^\d{4}-\d{2}-\d{2}$/.test(action.date)) {
      shellSettings.revealGlobal()
      globalWindow?.webContents.send('notification-target',action)
    } else if (action.kind==='batch' && /^[a-f0-9]{64}$/.test(action.key)) {
      openSettings(undefined, action.key)
    }
  })
  bridge.on('tool-memo',()=>globalWindow?.webContents.send('memo-change'))
  // Private Main -> backend decision. No renderer or external approval method.
  let reviewing=false, activeReview
  bridge.on('tool-review',async review=>{
    const decide=(approve,warningsAccepted=false)=>bridge.request('toolsDecision',{ticket:review.ticket,approve,
      ...(review.summary?.contract===2?{warningsAccepted:approve && warningsAccepted}:{})}).catch(()=>{})
    if(reviewing)return decide(false)
    reviewing=true
    try {
      const {kind,label,client,target,patch}=review
      const detail=JSON.stringify({kind,label,client,target,patch},null,2)
      if(detail.length>1800 || /[\u202a-\u202e\u2066-\u2069]/u.test(detail))return decide(false)
      if(review.summary){
        if(maintaining || shellSettings?.isClosing?.())return decide(false)
        activeReview=require('./approval-window').openReview(BrowserWindow,review,shellSettings?.windowAppearance?.())
        const allow=await activeReview.result
        await decide(allow===true && !maintaining && !shellSettings?.isClosing?.(), activeReview.warningsAccepted)
        return
      }
      // Previous Runtime builds supplied only the target and raw patch.
      const answer=await require('electron').dialog.showMessageBox({
        type:'warning',buttons:['拒绝','允许本次修改'],defaultId:0,cancelId:0,
        message:'外部工具请求修改日程，请核对调用方、目标和修改字段',detail
      })
      await decide(answer.response===1)
    }catch{await decide(false)}finally{activeReview=null;reviewing=false}
  })
  bridge.on('tool-review-closed', ({ticket}) => {
    if (activeReview && activeReview.ticket === ticket) activeReview.cancel()
  })
  bridge.on('change', data => {
    // The backend binds every pending edit to the current calendar revision.
    activeReview?.cancel()
    publish('bridge-change', data)
  })
  bridge.on('offline', reason => {
    activeReview?.cancel()
    publish('bridge-offline', reason)
  })
  // Management is settings-only. Approval tickets never cross the renderer boundary.
  ipcMain.handle('bridge-windowControls',(event,action,value)=>{
    if(!settingsWindow||settingsWindow.isDestroyed()||event.sender!==settingsWindow.webContents||
       event.senderFrame!==event.sender.mainFrame||event.senderFrame?.url!==calendarUrl)
      throw Error('unauthorized_frame')
    return shellSettings.windowControls(action,value)
  })
  const controls = {toolsState:[],toolsGrant:['kind','label','scopes'],toolsRevoke:['id'],toolsAgent:['enabled']}
  const allowedScopes = new Set(['events.read','categories.read','events.create','events.update','events.complete','memos.create'])
  for (const [method,keys] of Object.entries(controls)) {
    ipcMain.handle('bridge-'+method, async (event,p) => {
      if (!settingsWindow || settingsWindow.isDestroyed() || event.sender!==settingsWindow.webContents ||
          event.senderFrame!==event.sender.mainFrame || event.senderFrame?.url!==calendarUrl)
        throw new Error('unauthorized_frame')
      if (!p || typeof p!=='object' || Array.isArray(p) || Object.keys(p).length!==keys.length ||
          !keys.every(k=>Object.hasOwn(p,k)) ||
          (method==='toolsAgent' && typeof p.enabled!=='boolean') ||
          (method==='toolsRevoke' && (typeof p.id!=='string'||!/^[a-f0-9]{32}$/.test(p.id))) ||
          (method==='toolsGrant' && (!['cli','mcp'].includes(p.kind) || typeof p.label!=='string' ||
            !/^[\p{L}\p{N}_ .-]{1,48}$/u.test(p.label) || !p.label.trim() ||
            !Array.isArray(p.scopes) || !p.scopes.length || p.scopes.length>allowedScopes.size ||
            new Set(p.scopes).size!==p.scopes.length || !p.scopes.every(s=>allowedScopes.has(s)) ||
            (p.scopes.some(s=>['events.update','events.complete'].includes(s))&&!p.scopes.includes('events.read')))))
        throw new Error('invalid_arguments')
      const development = !app.isPackaged && !!process.env?.LOCALAPPDATA &&
        root===path.join(process.env.LOCALAPPDATA,'DesktopCalendarDev')
      if (!product && !development) throw new Error('configuration_unavailable')
      const exe = product ? path.resolve(process.resourcesPath,'../dcal/dcal.exe')
        : path.resolve(__dirname,'../../build/oi5/dist/dcal/dcal.exe')
      const result = await bridge.request(method,p)
      if(method==='toolsRevoke' && activeReview?.client===p.id)activeReview.cancel()
      return method==='toolsState' ? {...result,development,dcalPath:fs.existsSync(exe)?exe:null} : result
    })
  }
  const shapes = {connect:[], health:[],
    workspaceSearch:['text'],
    workspace:['date','mode','page','filter'],workspaceState:[],setDisplay:['mode','cursor'],setSidebar:['width','open','cursor'],
    timeRange:['fromDate','toDateExclusive','zone','cursor'],
    timeViews:['cursor','zone','date','mode','page'],timeSearch:['cursor','zone','text','page'],
    renderMonth:['date','page'], renderEvent:['date','id'], compactInfo:[],
    create:['date','title','operation','cursor'],
    undo:['operation','cursor'], receipt:['operation']}
  for (const method of ['saveEvent','saveCategory','saveRoutine','completeRoutine','deleteCategory','deleteRoutine','bulkEvents','commitSchedule']) shapes[method]=['id','payload','operation','cursor']
  if (!product) Object.assign(shapes, {disconnect:[], resources:[], day:['date'], month:['date'],
    edit:['id','title','operation','cursor'], delete:['id','operation','cursor']})
  shapes.redo=['operation','cursor']
  shapes.editorRead=['kind','id','date','page']
  shapes.previewSchedule=['id','payload','cursor']
  Object.assign(shapes,{checkUpdate:[],releaseHistory:['version'],dayStatus:['date'],setDayStatus:['date','end','status','cursor'],commandSearch:['text','group','page'],appearanceState:[],settingsState:[],holidayLabels:['date'],reminderStatus:['page'],cancelSnooze:['id','plan','cursor'],remoteHistory:[],briefPreview:['slot','payload'],deliveryTests:[],testDelivery:['slot','payload','channel','version'],remoteHealth:['url'],copyLocalToken:[],clearProvider:['version'],providerCheck:[],remoteCheck:[],
    saveAppearance:['payload','version'],saveReminders:['payload','version'],saveProvider:['payload','version'],
    saveRemote:['payload','version'],remoteBind:['url','code','version'],retryRemoteSave:['ticket'],remoteUnbind:['version'],manageFile:['action']})
  if(product) Object.assign(shapes,{productUpdate:[],installUpdate:['tag'],projectHome:[]})
  const settingsActions = new Set(['checkUpdate','installUpdate','productUpdate','projectHome','saveAppearance','saveReminders','saveProvider','saveRemote','remoteBind',
    'remoteUnbind','retryRemoteSave','remoteHealth','remoteCheck','copyLocalToken','clearProvider','providerCheck','testDelivery','manageFile'])
  const settingsWindowMethods = new Set(['connect','appearanceState','settingsState','holidayLabels','releaseHistory',
    'dayStatus','setDayStatus','reminderStatus','cancelSnooze','remoteHistory','briefPreview','deliveryTests',...settingsActions])
  const weatherShapes={weatherState:[],weatherSearch:['version','query'],weatherRefresh:['version'],saveWeather:['version','choice']}
  Object.assign(shapes,weatherShapes)
  for(const key of Object.keys(weatherShapes))settingsWindowMethods.add(key)
  const memoWrite=['session','epoch','operation','expectedRevision']
  const memoShapes = {memoState:[],memoReceipt:['session','epoch','operation'],
    memoCreate:[...memoWrite,'content'],memoUpdate:[...memoWrite,'id','content'],memoDelete:[...memoWrite,'id']}
  Object.assign(shapes,memoShapes)
  function validCursor(c, allowTime) {
    const r=c?.revision
    if (!r || Object.keys(c).length!==4 || !/^[a-f0-9]{32}$/.test(c.session) ||
        !Number.isSafeInteger(c.seq) || c.seq<0 || !(c.epoch===null || /^[a-f0-9]{32}$/.test(c.epoch)) ||
        typeof r.session!=='string' || r.session.length>128 || !Number.isSafeInteger(r.generation)) return false
    if (Object.keys(r).length===2) return true
    return allowTime && Object.keys(r).length===4 && r.handle===c.session && c.epoch!==null && r.epoch===c.epoch
  }

  // Only the active desktop owner can advertise editing. A v1 timeRange result
  // also says contract:2, but conveys no authority to edit time blocks.
  const editorMethods={
    read:['timeEditorRead','eventId'], preview:['timeEditorPreview','eventId','draft'],
    save:['timeEditorSave','eventId','draft','operation'], grid:['timeGridDraft','target','start','end'],
    remove:['timeDelete','eventId','confirm','operation']
  }
  ipcMain.handle('bridge-timeEditor',async(event,name,p)=>{
    const trusted=win=>win && !win.isDestroyed() && win.webContents===event.sender &&
      event.senderFrame===event.sender.mainFrame && event.senderFrame?.url===calendarUrl
    if (!trusted(globalWindow) && !(name!=='grid' && trusted(compact))) throw Error('unauthorized_frame')
    const hello=bridge.hello
    if (maintaining || bridge.closing || !bridge.online || (isolated && !isolated.methods.has('timeEditor')) ||
        hello?.contract!==2 || hello.readOnly!==false || !hello.cursor) throw Error('time_edit_unavailable')
    if (typeof name!=='string' || !Object.hasOwn(editorMethods,name) ||
        !p || typeof p!=='object' || Array.isArray(p)) throw Error('invalid_params')
    const [method,...keys]=editorMethods[name]
    keys.push('cursor')
    if (name==='save' && p.convertLegacy===true) keys.push('convertLegacy')
    if (Object.keys(p).length!==keys.length || !keys.every(k=>Object.hasOwn(p,k)) ||
        (name==='remove' && p.confirm!==true) ||
        (keys.includes('operation') && (typeof p.operation!=='string'||!p.operation.trim()||p.operation.length>128)) ||
        Buffer.byteLength(JSON.stringify(p))>65536) throw Error('invalid_params')
    const c=p.cursor
    if (!validCursor(c,true) || c.revision.handle!==c.session || c.session!==hello.cursor.session ||
        c.epoch!==hello.cursor.epoch || c.revision.session!==hello.cursor.revision.session) throw Error('invalid_cursor')
    try { return {result:await bridge.request(method,p)} }
    catch(err){return {error:/^[a-z_]{1,64}$/.test(err.message)?err.message:'execution_uncertain'}}
  })
  const session=['sid','version']
  Object.assign(shapes,{settingsWindow:['date'],agentWindow:['sid'],agentState:['sid','page'],agentResult:['sid','epoch','kind','ref'],agentNew:session,agentClear:session,
    agentSend:[...session,'message','request'],agentSelect:[...session,'candidate'],
    agentConfirm:[...session,'operation','revision'],agentCancel:[...session,'operation','revision']})
  for (const [method, required] of Object.entries(shapes)) {
    ipcMain.handle('bridge-' + method, async (event, p = {}) => {
      if(isolated && !isolated.methods.has(method))throw Error('isolated_session')
      const trusted = (window, address) => window && event.sender === window.webContents &&
        event.senderFrame === window.webContents.mainFrame && event.senderFrame.url === address
      if (!trusted(panel,url) && !trusted(calendar,calendarUrl) && !trusted(compact,calendarUrl) &&
          !trusted(globalWindow,calendarUrl) &&
          !(trusted(chatWindow,calendarUrl) && (method.startsWith('agent')||method==='connect'||method==='appearanceState')) &&
          !(trusted(settingsWindow,calendarUrl) && settingsWindowMethods.has(method))) throw new Error('unauthorized_frame')
      if(settingsActions.has(method) && !trusted(compact,calendarUrl) && !trusted(globalWindow,calendarUrl) && !trusted(settingsWindow,calendarUrl))
        throw new Error('unauthorized_frame')
      if(Object.hasOwn(weatherShapes,method)){
        const settingsOnly=method==='saveWeather'||method==='weatherSearch'
        if(!trusted(settingsWindow,calendarUrl) && (settingsOnly ||
           !(trusted(compact,calendarUrl)||trusted(globalWindow,calendarUrl))))throw new Error('unauthorized_frame')
      }
      const memo=Object.hasOwn(memoShapes,method)
      const timedRead=['timeRange','timeViews','timeSearch'].includes(method)
      if((memo||timedRead) && !trusted(globalWindow,calendarUrl))throw new Error('unauthorized_frame')
      let keys=required
      if(method==='reminderStatus' && p && Object.hasOwn(p,'batch'))keys=[...required,'batch']
      if(method==='create' && p && typeof p==='object' && !Array.isArray(p)){
        for(const opt of ['kind','color','categoryId','colorMode'])if(Object.hasOwn(p,opt))keys=[...keys,opt]
      }
      if(method==='workspace' && p && Object.hasOwn(p,'focus'))keys=[...required,'focus']
      if (!p || typeof p !== 'object' || Array.isArray(p) || Object.keys(p).length !== keys.length ||
          keys.some(k => !Object.hasOwn(p,k))) throw new Error('invalid_params')
      for (const k of keys) {
        if(method==='saveWeather'&&k==='choice'&&p[k]==='')continue
        if(timedRead&&k==='page'){
          if(!Number.isSafeInteger(p.page)||p.page<0||p.page>1000000)throw new Error('invalid_page')
        }else if(memo){
          if(k==='expectedRevision'){
            if(!Number.isSafeInteger(p[k])||p[k]<0)throw new Error('invalid_params')
          }else if(k==='content'){
            if(typeof p[k]!=='string'||!p[k].trim()||p[k].length>4000||[...p[k]].length>2000||p[k].includes('\0'))throw new Error('invalid_params')
          }else if(typeof p[k]!=='string'||!/^[0-9a-f]{32}$/.test(p[k]))throw new Error('invalid_params')
        }else if (k === 'cursor') {
          const c = p.cursor
          if (!validCursor(c, timedRead || bridge.hello?.contract===2)) throw new Error('invalid_cursor')
        } else if (typeof p[k] !== 'string' || (!p[k].trim()&&!(method==='commandSearch'&&k==='text')) || p[k].length > (k==='message'?4000:k==='payload'?65536:k==='filter'?8192:200)) throw new Error('invalid_params')
      }
      if(Object.hasOwn(weatherShapes,method)){
        if(keys.includes('version')&&!/^[0-9a-f]{32}$/.test(p.version))throw new Error('invalid_params')
        if(method==='saveWeather'&&p.choice!==''&&!/^[0-9a-f]{32}$/.test(p.choice))throw new Error('invalid_params')
        if(method==='weatherSearch'&&(!p.query.trim()||[...p.query].length>64))throw new Error('invalid_params')
      }
      if(maintaining)throw new Error('档案操作进行中')
      if(method==='setDayStatus' && bridge.hello?.contract===2){
        const operation=require('node:crypto').randomUUID()
        const result=await bridge.request(method,{...p,operation})
        if(typeof result?.changed!=='boolean')throw new Error('execution_uncertain')
        return result.changed
      }
      if(method==='timeRange'){
        const days=(Date.parse(p.toDateExclusive)-Date.parse(p.fromDate))/86400000
        if(![p.fromDate,p.toDateExclusive].every(d=>/^\d{4}-\d\d-\d\d$/.test(d))||
           !(days>=1&&days<=7))throw new Error('invalid_range')
        return bridge.request(method,{...p,working:[]})
      }
      if(method==='productUpdate'){
        if(settingsBusy)throw new Error('已有设置操作进行中')
        return shellSettings.startUpdate()
      }
      if(method==='installUpdate'){
        if(settingsBusy)throw new Error('已有设置操作进行中')
        settingsBusy=true
        try{
          const staged=await bridge.request('stageUpdate',{tag:p.tag})
          return await shellSettings.installUpdate(staged)
        }finally{settingsBusy=false}
      }
      if(method==='projectHome')return require('electron').shell.openExternal('https://github.com/AstroloNeko/desktop-calendar-widget')
      if(method==='settingsState'){
        const state=await bridge.request(method)
        return {...state,registered:shellSettings?.registered()}
      }
      if(method==='copyLocalToken'){
        const token=await bridge.request('localToken')
        if(!token)throw new Error('请先保存本机 API 设置')
        require('electron').clipboard.writeText(token)
        return true
      }
      if(method==='manageFile'){
        if(settingsBusy)throw new Error('已有设置操作进行中')
        settingsBusy=true
        try{return await manageFile(BrowserWindow.fromWebContents(event.sender),p.action)}
        finally{settingsBusy=false}
      }
      if(method==='saveAppearance'){
        if(settingsBusy)throw new Error('已有设置操作进行中')
        settingsBusy=true
        let keys
        try{
          const values=JSON.parse(p.payload)
          if(shellSettings?.materialState?.()==='frosted'&&'opacity' in values)
            throw new Error('磨砂生效时无法更改透明度，请先切回纯色。')
          if(shellSettings&&('assistant_hotkey' in values||'global_view_hotkey' in values)){
            const current=await bridge.request('settingsState')
            if(['assistant_hotkey','global_view_hotkey'].some(k=>k in values&&values[k]!==current.appearance[k]))
              keys=shellSettings.prepare(await bridge.request('checkAppearance',p))
          }
          const result=await bridge.request(method,p)
          keys?.commit()
          shellSettings?.apply(result.appearance)
          publish('appearance-change',result.appearance)
          return result
        }finally{keys?.rollback();settingsBusy=false}
      }
      if(method==='settingsWindow'){
        if((!trusted(compact,calendarUrl)&&!trusted(globalWindow,calendarUrl))||!/^\d{4}-\d{2}-\d{2}$/.test(p.date))throw new Error('invalid_settings_window_request')
        openSettings(p.date)
        return true
      }
      if(method==='agentWindow'){
        if(!trusted(globalWindow,calendarUrl)||!/^[a-zA-Z0-9_-]{16,64}$/.test(p.sid))throw new Error('invalid_chat_window_request')
        openChat(p.sid)
        return
      }
      if (method === 'connect') {
        if (bridge.closing && bridge.child) throw new Error('backend_stopping')
        if (connecting) return connecting
        if (bridge.online && !firstConnection) return bridge.hello
        const start = firstConnection && bridge.online ? Promise.resolve(firstConnection) : bridge.start()
        firstConnection = undefined
        connecting = start.then(async hello=>{
          if(shellSettings){
            const appearance=preloadedAppearance ?? (await bridge.request('appearanceState'))
            preloadedAppearance=null
            shellSettings.apply(appearance)
            shellSettings.restore(await bridge.request('windowGeometry'))
            shellSettings.start(appearance)
          }else onConnected?.(hello.assistantHotkey)
          return hello}).finally(() => { connecting = null })
        return connecting
      }
      if (method === 'disconnect') return bridge.stop()
      if (!bridge.online) throw new Error('backend_offline')
      if (method === 'resources') return {electron:app.getAppMetrics().map(({pid,type,cpu,memory}) =>
        ({pid,type,cpu:cpu.percentCPUUsage,workingSetKiB:memory.workingSetSize})),
        python:await bridge.request('resources'), wire:{...bridge.wire}, mainUptimeMs:process.uptime()*1000}
      return bridge.request(method, p)
    })
  }
  async function manageFile(owner,action){
    const {dialog}=require('electron')
    if(!['backup','restore','import'].includes(action))throw new Error('无效操作')
    if(action==='backup'){
      const choice=await dialog.showSaveDialog(owner,{title:'创建新备份',defaultPath:'日历备份.dcalbackup',filters:[{name:'日历备份',extensions:['dcalbackup']}]})
      if(choice.canceled)return false
      return bridge.request('backupTo',{path:choice.filePath})
    }
    const choice=await dialog.showOpenDialog(owner,{properties:['openFile'],filters:[{name:'日历文件',extensions:[action==='import'?'json':'dcalbackup']}]})
    if(choice.canceled)return false
    const file=choice.filePaths[0]
    const review=await bridge.request('storageReview',{action,path:file})
    if(!review || review.storage!=='SQLite' || (review.timeSchema!==undefined && review.timeSchema!==2) ||
       typeof review.profile!=='string' || !path.isAbsolute(review.profile) ||
       typeof review.source!=='string' || !path.isAbsolute(review.source) ||
       path.resolve(file)!==path.resolve(review.source))throw new Error('无法核实数据来源或目标档案，请重新检查。')
    const label={restore:'恢复备份',import:'导入旧 JSON'}[action]
    const effect=(action==='import'?'将旧 JSON 导入当前空 SQLite 档案。':'将用所选备份替换当前日历数据和快捷备忘录，旧备份可能不含备忘录。')+
      '操作前将创建保护副本，历史提醒可能再次投递，原撤销历史及待确认的 AI 操作将失效。'+
      (review.timeSchema===2?'恢复后使用新的时间档案，原数据库保留，外部工具需要重新配对。':'')
    const confirm=await dialog.showMessageBox(owner,{type:'warning',buttons:['取消','继续'],defaultId:0,cancelId:0,
      message:`确认对当前${product?'正式':'实验'}档案执行“${label}”？`,
      detail:`目标档案（${review.storage}）：${review.profile}\n来源文件：${review.source}\n\n${effect}`})
    if(confirm.response!==1)return false
    maintaining=true
    try{return await bridge.request('storageApply')}
    catch(error){
      const detail={
        backup_changed_since_review:'所选文件已变动，未执行替换。请重新选择文件。',
        profile_changed_since_review:'确认期间当前档案有新变动，未执行替换。请重新核对。',
        delivery_review_required:'备份与当前提醒投递记录不一致，已停止恢复。请保留两个档案。',
        time_receipt_conflict:'操作记录存在冲突，已停止恢复。请保留两个档案。',
        execution_uncertain:'尚不能确认档案切换结果。请保留原件及快照，重新打开后核对，不要重复提交。'
      }[error.message] ?? error.message
      await dialog.showMessageBox(owner,{type:'error',message:'档案操作未确认完成',detail})
      throw new Error(detail)
    }
    finally{
      preloadedAppearance = null
      try{await bridge.stop()}finally{
        maintaining=false
        for(const win of [compact,globalWindow,chatWindow,settingsWindow,panel,calendar])if(win&&!win.isDestroyed())win.webContents.reload()
      }
    }
  }
  function openSettings(date,batch) {
    if(settingsWindow && !settingsWindow.isDestroyed()){
      cancelSettingsReveal?.()
      if(date)settingsWindow.webContents.send('settings-date',date)
      if(batch)settingsWindow.webContents.send('notification-target',{kind:'batch',key:batch})
      if(settingsWindow.isMinimized())settingsWindow.restore()
      if(!isolated?.offscreen){settingsWindow.show();settingsWindow.focus()}
      return
    }
    const appState = shellSettings?.windowAppearance?.()
    const bg = appState?.backgroundColor || '#f3f1ec'
    settingsWindow=new BrowserWindow({title:'设置中心 · 桌面月历',icon:windowIcon,width:820,height:640,minWidth:680,minHeight:500,frame:false,show:false,backgroundColor:bg,
      webPreferences:{preload:path.join(__dirname,'bridge-preload.js'),sandbox:true,
        ...(isolated?.offscreen?{offscreen:true,backgroundThrottling:false}:{}),
        contextIsolation:true,nodeIntegration:false,additionalArguments:[preloadMode,'--settings-client',...(date?['--settings-date='+date]:[]),...(batch?['--reminder-batch='+batch]:[]),...appearanceArgs(appState)]}})
    bgCache.set(settingsWindow,bg)
    shellSettings?.syncAuxiliaryMaterial?.()
    settingsWindow.webContents.on('did-finish-load',()=>{
      settingsWindow?.webContents.send('calendar-material',shellSettings?.materialState?.()??'solid')
    })
    settingsWindow.webContents.setWindowOpenHandler(()=>({action:'deny'}))
    settingsWindow.webContents.on('will-navigate',event=>event.preventDefault())
    settingsWindow.on('closed',()=>{cancelSettingsReveal?.();cancelSettingsReveal=null;settingsWindow=null;shellSettings?.syncAuxiliaryMaterial?.()})
    if(isolated?.offscreen)settingsWindow.webContents.on('paint',()=>{})
    else cancelSettingsReveal = revealWhenReady(settingsWindow)
    settingsWindow.loadFile(calendarFile)
  }
  function openChat(sid) {
      if(chatWindow && !chatWindow.isDestroyed()){cancelChatReveal?.();if(sid)chatWindow.webContents.send('agent-session',sid);if(chatWindow.isMinimized())chatWindow.restore();chatWindow.show();chatWindow.focus();return}
      const appState = shellSettings?.windowAppearance?.()
      const bg = appState?.backgroundColor || '#f3f1ec'
      chatWindow=new BrowserWindow({title:'日历 AI 助理 · 桌面月历',icon:windowIcon,width:600,height:720,minWidth:400,minHeight:480,frame:false,autoHideMenuBar:true,show:false,backgroundColor:bg,
        webPreferences:{preload:path.join(__dirname,'bridge-preload.js'),sandbox:true,
          contextIsolation:true,nodeIntegration:false,additionalArguments:[preloadMode,'--agent-client',...(sid?['--agent-session='+sid]:[]),...appearanceArgs(appState)]}})
      chatWindow.removeMenu?.()
      bgCache.set(chatWindow,bg)
      shellSettings?.syncAuxiliaryMaterial?.()
      chatWindow.webContents.on('did-finish-load',()=>{
        chatWindow?.webContents.send('calendar-material',shellSettings?.materialState?.()??'solid')
      })
      chatWindow.webContents.setWindowOpenHandler(()=>({action:'deny'}))
      chatWindow.webContents.on('will-navigate',event=>event.preventDefault())
      chatWindow.on('closed',()=>{cancelChatReveal?.();cancelChatReveal=null;chatWindow=null;shellSettings?.syncAuxiliaryMaterial?.()})
      cancelChatReveal = revealWhenReady(chatWindow)
      chatWindow.loadFile(calendarFile)
    }
  async function prepareStartup() {
    if (!bridge.online && !firstConnection) firstConnection = await bridge.start()
    preloadedAppearance = await bridge.request('appearanceState')
    if(product){
      preloadedAppearance=await shellSettings.applyInteractionDefaults(preloadedAppearance,async patch=>{
        const {version}=await bridge.request('settingsState')
        const result=await bridge.request('saveAppearance',{version,payload:JSON.stringify(patch)})
        return result.appearance
      })
    }
    shellSettings?.seedAppearance?.(preloadedAppearance)
    return preloadedAppearance
  }
  return {
    publishControls(data){
      if(settingsWindow&&!settingsWindow.isDestroyed())settingsWindow.webContents.send('window-controls',data)
    },
    prepareStartup,
    async prepareProduct() {
      if(product) await prepareStartup()
    },
    syncWindowBackgrounds(bg) {
      setChildBgIfChanged(settingsWindow, bg)
      setChildBgIfChanged(chatWindow, bg)
    },
    auxiliaryWindows() {
      return [settingsWindow, chatWindow].filter(w => w && !w.isDestroyed())
    },
    setChildBackground(win, bg) {
      setChildBgIfChanged(win, bg)
    },
    windowRole(win) {
      return win === settingsWindow ? 'settings' : win === chatWindow ? 'chat' : 'auxiliary'
    },
    publishMaterial(value) { publish('calendar-material',value) },
    publishSystemColorMode(mode) {
      publish('system-color-mode', mode)
    },
    openChat,
    openSettings,
    attachGlobal(win) { globalWindow=win },
    attachCompact(win) { compact = win },
    openCalendar() {
      if (calendar) { calendar.show(); return }
      calendar = new BrowserWindow({title:'月历 · 合成档案',width:1120,height:820,
        webPreferences:{preload:path.join(__dirname,'bridge-preload.js'),sandbox:true,
          additionalArguments: /^DesktopCalendarShellLab-Render-(100|300|1000|10000)$/.test(path.basename(root))
            ? [preloadMode,'--render-fixture'] : [preloadMode],
          contextIsolation:true,nodeIntegration:false}})
      calendar.webContents.setWindowOpenHandler(() => ({action:'deny'}))
      calendar.webContents.on('will-navigate', e => e.preventDefault())
      calendar.on('closed', () => { calendar = null })
      calendar.loadFile(calendarFile)
    },
    open() {
      if (panel) { panel.show(); return }
      panel = new BrowserWindow({title:'Backend Bridge · 合成档案', width:700, height:550,
        webPreferences:{preload:path.join(__dirname,'bridge-preload.js'), sandbox:true,
          additionalArguments:[preloadMode], contextIsolation:true, nodeIntegration:false}})
      panel.webContents.setWindowOpenHandler(() => ({action:'deny'}))
      panel.webContents.on('will-navigate', e => e.preventDefault())
      panel.on('closed', () => { panel = null })
      panel.loadFile(file)
    },
    get running() { return Boolean(bridge.child) },
    stop: async geometry => {
      activeReview?.cancel()
      cancelSettingsReveal?.();cancelSettingsReveal=null
      cancelChatReveal?.();cancelChatReveal=null
      preloadedAppearance = null
      try{if(geometry&&bridge.online)await bridge.request('saveGeometry',{geometry})}
      finally{await bridge.stop()}
    }
  }
}
module.exports = { bridgePanel }
