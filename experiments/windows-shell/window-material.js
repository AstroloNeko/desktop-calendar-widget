// Shared Acrylic policy for managed calendar, settings, and standalone AI HWNDs.
function createMaterialController({theme, windows, background, opacityFor=(_win, opacity)=>opacity, verify, publish, log,
  platform=process.platform, release=require('node:os').release()}) {
  let state='solid', generation=0, current, group=[], applied=new WeakSet()
  function announce(next) {
    if(state===next)return
    state=next
    publish(next)
  }
  function solid(next) {
    ++generation
    applied=new WeakSet()
    for(const win of group){
      if(win.isDestroyed())continue
      try{win.setBackgroundMaterial('none')}catch{log('material-reset-failed')}
      background(win,current.bg)
      const targetOpacity=opacityFor(win,current.opacity)
      if(Math.abs(win.getOpacity()-targetOpacity)>.005)win.setOpacity(targetOpacity)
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
    if(!changed&&!refresh&&state==='failed')return solid(state)
    const targets=refresh||state!=='frosted'?next:next.filter(w=>!applied.has(w))
    if(!targets.length)return
    // Attaching an HWND extends the current request. Only reapplying the
    // material to all live windows supersedes their outstanding probes.
    if(refresh||state!=='frosted')++generation
    const id=generation
    try{
      for(const win of targets){
        if(win.getOpacity()!==1)win.setOpacity(1)
        win.setBackgroundMaterial('acrylic')
        background(win,'#00000000')
        applied.add(win)
      }
      announce('frosted')
      const safeVerify=w=>{
        try{return Promise.resolve(verify(w)).then(r=>({w,r}),()=>({w,err:true}))}
        catch{return Promise.resolve({w,err:true})}
      }
      // Ignore late probes after a newer selection or a destroyed window.
      Promise.all(targets.map(safeVerify)).then(rows=>{
        if(id===generation&&rows.some(({w,r,err})=>group.includes(w)&&!w.isDestroyed()&&(err||r?.hr!==0||r.backdrop!==3)))solid('failed')
      })
    }catch{solid('failed')}
  }
  return {apply,get state(){return state}}
}
module.exports={createMaterialController}
