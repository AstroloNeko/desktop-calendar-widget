const { contextBridge, ipcRenderer } = require('electron')
contextBridge.exposeInMainWorld('lab', {
  act: action => ipcRenderer.send('lab-action', action),
  onLayer: listener => ipcRenderer.on('lab-layer', (_event, state) => listener(state)),
  onState: listener => ipcRenderer.on('lab-state', (_event, state) => listener(state))
})
