const {contextBridge, ipcRenderer} = require('electron')
const api = { fixtureDate:process.argv.includes('--render-fixture') ? '2026-08-01' : null }
for (const method of ['connect','disconnect','health','day','month','renderMonth','renderEvent','resources','create','edit','delete','undo','receipt'])
  api[method] = params => ipcRenderer.invoke('bridge-' + method, params)
for (const [name,channel] of [['changed','bridge-change'],['offline','bridge-offline']]) {
  api[name] = callback => {
    const listener = (_event, data) => callback(data)
    ipcRenderer.on(channel, listener)
    return () => ipcRenderer.removeListener(channel, listener)
  }
}
contextBridge.exposeInMainWorld('bridge', api)
