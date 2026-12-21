const {contextBridge,ipcRenderer}=require('electron')
const editor={}
for(const method of ['subscribe','timeRange','timeViews','timeSearch','timeBrief','timeEditorRead','timeEditorSave','timeGridDraft','timeEditorPreview','timeUndo','timeRedo','timePatch','timeDelete']){
  editor[method]=p=>ipcRenderer.invoke('te6',method,p).then(reply=>{
    if(reply.error)throw Error(reply.error)
    return reply.result
  })
}
contextBridge.exposeInMainWorld('editorLab',editor)
