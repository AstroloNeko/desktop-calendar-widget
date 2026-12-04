const { app, BrowserWindow, ipcMain } = require('electron')
const path = require('node:path')
const { pathToFileURL } = require('node:url')
const { Bridge } = require('./bridge')

function bridgePanel(root, onConnected, agentFixture=false) {
  const bridge = new Bridge(path.join(root, 'bridge-profile'),{agentFixture})
  const file = path.join(__dirname, 'bridge.html')
  const url = pathToFileURL(file).href
  const calendarFile = path.join(__dirname,'calendar','dist','index.html')
  const calendarUrl = pathToFileURL(calendarFile).href
  let calendar
  let compact
  let globalWindow
  let panel
  let chatWindow
  let connecting
  function publish(channel, data) {
    if(chatWindow && !chatWindow.isDestroyed())chatWindow.webContents.send(channel,data)
    if(globalWindow && !globalWindow.isDestroyed())globalWindow.webContents.send(channel,data)
    if (compact && !compact.isDestroyed()) compact.webContents.send(channel,data)
    if (panel && !panel.isDestroyed()) panel.webContents.send(channel, data)
    if (calendar && !calendar.isDestroyed()) calendar.webContents.send(channel, data)
  }
  bridge.on('agent',()=>publish('agent-change',{}))
  bridge.on('change', data => publish('bridge-change', data))
  bridge.on('offline', reason => publish('bridge-offline', reason))
  const shapes = {connect:[], disconnect:[], health:[], day:['date'], month:['date'],
    workspaceSearch:['text'],
    workspace:['date','mode','page','filter'],workspaceState:[],setDisplay:['mode','cursor'],setSidebar:['width','open','cursor'],
    renderMonth:['date','page'], renderEvent:['date','id'], resources:[], compactInfo:[],
    create:['date','title','operation','cursor'], edit:['id','title','operation','cursor'],
    delete:['id','operation','cursor'], undo:['operation','cursor'], receipt:['operation']}
  for (const method of ['saveEvent','saveCategory','saveRoutine','completeRoutine','deleteCategory','deleteRoutine','bulkEvents','commitSchedule']) shapes[method]=['id','payload','operation','cursor']
  shapes.redo=['operation','cursor']
  shapes.editorRead=['kind','id','date','page']
  shapes.previewSchedule=['id','payload','cursor']
  const session=['sid','version']
  Object.assign(shapes,{agentWindow:['sid'],agentState:['sid','page'],agentResult:['sid','epoch','kind','ref'],agentNew:session,agentClear:session,
    agentSend:[...session,'message','request'],agentSelect:[...session,'candidate'],
    agentConfirm:[...session,'operation','revision'],agentCancel:[...session,'operation','revision']})
  for (const [method, required] of Object.entries(shapes)) {
    ipcMain.handle('bridge-' + method, async (event, p = {}) => {
      const trusted = (window, address) => window && event.sender === window.webContents &&
        event.senderFrame === window.webContents.mainFrame && event.senderFrame.url === address
      if (!trusted(panel,url) && !trusted(calendar,calendarUrl) && !trusted(compact,calendarUrl) &&
          !trusted(globalWindow,calendarUrl) && !(trusted(chatWindow,calendarUrl) && (method.startsWith('agent')||method==='connect'))) throw new Error('unauthorized_frame')
      let keys=required
      if(method==='create' && p && Object.hasOwn(p,'kind'))keys=[...required,'kind','color']
      if(method==='workspace' && p && Object.hasOwn(p,'focus'))keys=[...required,'focus']
      if (!p || typeof p !== 'object' || Array.isArray(p) || Object.keys(p).length !== keys.length ||
          keys.some(k => !Object.hasOwn(p,k))) throw new Error('invalid_params')
      for (const k of keys) {
        if (k === 'cursor') {
          const c = p.cursor
          if (!c || Object.keys(c).length !== 4 || !/^[a-f0-9]{32}$/.test(c.session) ||
              !Number.isSafeInteger(c.seq) || c.seq < 0 || !(c.epoch === null || /^[a-f0-9]{32}$/.test(c.epoch)) ||
              !c.revision || Object.keys(c.revision).length !== 2 || typeof c.revision.session !== 'string' ||
              c.revision.session.length > 128 || !Number.isSafeInteger(c.revision.generation)) throw new Error('invalid_cursor')
        } else if (typeof p[k] !== 'string' || !p[k].trim() || p[k].length > (k==='message'?4000:k==='payload'?65536:k==='filter'?8192:200)) throw new Error('invalid_params')
      }
      if(method==='agentWindow'){
        if(!trusted(globalWindow,calendarUrl)||!/^[a-zA-Z0-9_-]{16,64}$/.test(p.sid))throw new Error('invalid_chat_window_request')
        openChat(p.sid)
        return
      }
      if (method === 'connect') {
        if (bridge.closing && bridge.child) throw new Error('backend_stopping')
        if (bridge.online) return bridge.hello
        connecting ??= bridge.start().then(hello=>{onConnected?.(hello.assistantHotkey);return hello}).finally(() => { connecting = null })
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
  function openChat(sid) {
      if(chatWindow){if(sid)chatWindow.webContents.send('agent-session',sid);if(chatWindow.isMinimized())chatWindow.restore();chatWindow.show();chatWindow.focus();return}
      chatWindow=new BrowserWindow({title:'日历 AI 助理 · 实验档案',width:600,height:720,
        webPreferences:{preload:path.join(__dirname,'bridge-preload.js'),sandbox:true,
          contextIsolation:true,nodeIntegration:false,additionalArguments:['--agent-client',...(sid?['--agent-session='+sid]:[])]}})
      chatWindow.webContents.setWindowOpenHandler(()=>({action:'deny'}))
      chatWindow.webContents.on('will-navigate',event=>event.preventDefault())
      chatWindow.on('closed',()=>{chatWindow=null})
      chatWindow.loadFile(calendarFile)
    }
  return {
    openChat,
    attachGlobal(win) { globalWindow=win },
    attachCompact(win) { compact = win },
    openCalendar() {
      if (calendar) { calendar.show(); return }
      calendar = new BrowserWindow({title:'月历 · 合成档案',width:1120,height:820,
        webPreferences:{preload:path.join(__dirname,'bridge-preload.js'),sandbox:true,
          additionalArguments: /^DesktopCalendarShellLab-Render-(100|300|1000|10000)$/.test(path.basename(root))
            ? ['--render-fixture'] : [],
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
          contextIsolation:true, nodeIntegration:false}})
      panel.webContents.setWindowOpenHandler(() => ({action:'deny'}))
      panel.webContents.on('will-navigate', e => e.preventDefault())
      panel.on('closed', () => { panel = null })
      panel.loadFile(file)
    },
    get running() { return Boolean(bridge.child) },
    stop: () => bridge.stop()
  }
}
module.exports = { bridgePanel }
