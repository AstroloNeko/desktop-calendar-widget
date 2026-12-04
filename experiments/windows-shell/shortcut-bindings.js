// Hold the old registrations until Python accepts the preference update.
function shortcutBindings(globalShortcut,activate){
  const shortcuts=new Map()
  return {
  prepare(prefs){
    const wanted=new Map()
    for(const [field,action] of [['global_view_hotkey','global'],['assistant_hotkey','assistant']]){
      const accelerator=prefs[field]?.trim()
      if(!accelerator)continue
      if(wanted.has(accelerator))throw new Error('快捷键重复')
      wanted.set(accelerator,action)
    }
    const added=[]
    let committed=false
    const rollback=()=>{if(!committed)for(const k of added)globalShortcut.unregister(k)}
    try{
      for(const k of wanted.keys())if(!shortcuts.has(k)){
        if(globalShortcut.isRegistered(k)||!globalShortcut.register(k,()=>{
          activate(shortcuts.get(k))
        }))throw new Error('无法注册快捷键 '+k)
        added.push(k)
      }
    }catch(error){rollback();throw error}
    return {rollback,commit(){
      for(const k of shortcuts.keys())if(!wanted.has(k))globalShortcut.unregister(k)
      shortcuts.clear()
      for(const [k,v] of wanted)shortcuts.set(k,v)
      committed=true
    }}
  },
    current:()=>Object.fromEntries([...shortcuts].map(([key,action])=>[action,key]))
  }
}
module.exports={shortcutBindings}
