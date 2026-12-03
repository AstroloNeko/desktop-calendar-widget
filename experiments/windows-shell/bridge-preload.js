const {contextBridge, ipcRenderer} = require('electron')
const api = { fixtureDate:process.argv.includes('--render-fixture') ? '2026-08-01' : null }
api.setSidebar=params=>ipcRenderer.invoke('bridge-setSidebar',params)
api.workspaceSearch=params=>ipcRenderer.invoke('bridge-workspaceSearch',params)
for (const method of ['connect','disconnect','health','day','month','renderMonth','renderEvent','resources','compactInfo','create','edit','delete','undo','redo','editorRead','previewSchedule','saveEvent','saveCategory','saveRoutine','completeRoutine','deleteCategory','deleteRoutine','bulkEvents','commitSchedule','receipt','workspace','workspaceState','setDisplay'])
  api[method] = params => ipcRenderer.invoke('bridge-' + method, params)
for (const [name,channel] of [['changed','bridge-change'],['offline','bridge-offline']]) {
  api[name] = callback => {
    const listener = (_event, data) => callback(data)
    ipcRenderer.on(channel, listener)
    return () => ipcRenderer.removeListener(channel, listener)
  }
}
contextBridge.exposeInMainWorld('bridge', api)
if (process.argv.some(arg=>arg==='--compact-client'||arg==='--global-client')) {
  contextBridge.exposeInMainWorld('calendarHost',{
    mode:process.argv.includes('--global-client')?'global':'compact',
    active:()=>ipcRenderer.invoke('lab-active'),
    onActive(callback){
      const fn=(_event,value)=>callback(value)
      ipcRenderer.on('lab-active',fn)
      return ()=>ipcRenderer.removeListener('lab-active',fn)
    }
  })
  contextBridge.exposeInMainWorld('compactShell', {
    act(action) {
      if (['switch','pin','auto-lower','opacity','hide','backend','quit','expand-agenda','collapse-agenda'].includes(action)) ipcRenderer.send('lab-action',action)
    },
    onLayer(callback) {
      const fn=(_event,state)=>callback(state)
      ipcRenderer.on('lab-layer',fn)
      ipcRenderer.send('lab-action','layer-state')
      return ()=>ipcRenderer.removeListener('lab-layer',fn)
    }
  })
}
