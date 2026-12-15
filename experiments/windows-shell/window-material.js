// One policy for both calendar HWNDs. Auxiliary dialogs retain solid surfaces.
function createMaterialController({theme, windows, background, verify, publish, log,
  platform=process.platform, release=require('node:os').release()}) {
  let state='solid', generation=0, current, group=[]
  function announce(next) {
    if(state===next)return
    state=next
    publish(next)
  }
  function solid(next) {
    ++generation
    for(const win of group){
      if(win.isDestroyed())continue
      try{win.setBackgroundMaterial('none')}catch{log('material-reset-failed')}
      background(win,current.bg)
      if(Math.abs(win.getOpacity()-current.opacity)>.005)win.setOpacity(current.opacity)
    }
    announce(next)
  }
  function apply(prefs,bg,refresh=false) {
    current={opacity:prefs.opacity,bg}
    const next=[...windows.values()].filter(w=>!w.isDestroyed())
    const changed=next.length!==group.length||next.some((w,i)=>group[i]!==w)
    group=next
    if(prefs.material!=='frosted')return solid('solid')
    if(platform!=='win32'||!(Number(release.split('.')[2])>=22621)||
       theme.shouldUseHighContrastColors||theme.prefersReducedTransparency||
       group.some(w=>typeof w.setBackgroundMaterial!=='function'))return solid('unsupported')
    if(!changed&&!refresh){
      if(state==='frosted')return
      if(state==='failed')return solid(state)
    }
    const id=++generation
    try{
      for(const win of group){
        if(win.getOpacity()!==1)win.setOpacity(1)
        win.setBackgroundMaterial('acrylic')
        background(win,'#00000000')
      }
      announce('frosted')
      // Ignore late probes after a newer selection or a window recreation.
      Promise.all(group.map(verify)).then(rows=>{
        if(id===generation&&rows.some(r=>r?.hr!==0||r.backdrop!==3))solid('failed')
      }).catch(()=>{if(id===generation)solid('failed')})
    }catch{solid('failed')}
  }
  return {apply,get state(){return state}}
}
module.exports={createMaterialController}
