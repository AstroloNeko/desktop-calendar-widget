// Compact stays at canonical, visible coordinates even while hidden.
// No transparent overlay. Sample the cursor only while automatically hidden.
function inside(p,b){
  return p.x>=b.x&&p.x<b.x+b.width&&p.y>=b.y&&p.y<b.y+b.height
}
function dock(bounds,display,displays,preferred){
  const {workArea:a,bounds:m}=display
  const {width:w,height:h}=bounds
  if(w>a.width||h>a.height)return null
  const right=a.x+a.width-w
  const x=Math.max(a.x,Math.min(bounds.x,right))
  const y=Math.max(a.y,Math.min(bounds.y,a.y+a.height-h))
  const choices=[
    ['top',bounds.y-a.y,x,a.y,a.y===m.y],
    ['left',bounds.x-a.x,a.x,y,a.x===m.x],
    ['right',right-bounds.x,right,y,right+w===m.x+m.width]
  ].filter(([side,d,,,outer])=>outer&&(preferred?side===preferred:Math.abs(d)<=16))
  // Nearest edge wins, with top taking an exact corner tie.
  for(const [side,,sx,sy] of choices.sort((l,r)=>Math.abs(l[1])-Math.abs(r[1]))){
    const top=side==='top',left=side==='left'
    const band={x:sx+(top||left?0:w-4),y:sy,width:top?w:4,height:top?4:h}
    const outside={...band,x:band.x+(top?0:left?-4:4),y:band.y-(top?4:0)}
    if(displays.some(({id,bounds:b})=>id!==display.id&&outside.x<b.x+b.width&&
      outside.x+outside.width>b.x&&outside.y<b.y+b.height&&outside.y+outside.height>b.y))continue
    return {side,bounds:{x:sx,y:sy,width:w,height:h},band}
  }
  return null
}

// Native positions must never overshoot the monitor edge. Renderer springs are independent.
// Dwell precedes a fresh native foreground check, which also costs a process launch.
const edgeTiming={slide:200,snap:140,hover:75,leave:500,observe:100}
// Both window motions budget native work inside the frame, without a permanent timer.
function frameBudget(screen,bounds){
  const hz=screen.getDisplayMatching(bounds).displayFrequency||60
  return 1000/Math.min(120,Math.max(60,hz))
}
function edgePanel({win,screen,place,active,pinned,allowed,report,motion=()=>false}){
  let anchor,watch,hidden=false,raised=false,blocked=false,dragging=false
  let retryAfter=0,timer,sequence=0,checking=false,disposed=false
  let slide,paintTimer
  function endPaint(){
    if(!paintTimer)return
    clearTimeout(paintTimer)
    paintTimer=null
    if(!win.isDestroyed()&&!win.webContents.isDestroyed())win.webContents.setBackgroundThrottling(true)
  }
  function reveal(){
    // A non-activating show can leave Chromium occluded while the calendar
    // remounts. Allow a short paint window, never a permanent background loop.
    const contents=win.webContents
    if(contents?.getBackgroundThrottling()){
      contents.setBackgroundThrottling(false)
      paintTimer=setTimeout(endPaint,edgeTiming.slide+350)
    }
    win.showInactive()
    contents?.invalidate()
  }
  function settle(){
    if(!slide)return
    clearTimeout(slide.frame)
    const original=slide.bounds
    slide=null
    if(!win.isDestroyed())place(original)
  }
  function cancel(){
    clearTimeout(timer)
    timer=null
    sequence++
    checking=false
    settle()
  }
  // Only travel into unoccupied desktop space. The normal bounds always
  // remain the docked rectangle, including on quit, resize or mode switch.
  function animate(opening,done,snapFrom){
    const {bounds:b,side}=anchor
    const dx=snapFrom?snapFrom.x-b.x:side==='top'?0:side==='left'?-b.width:b.width
    const dy=snapFrom?snapFrom.y-b.y:side==='top'?-b.height:0
    const end={x:b.x+dx,y:b.y+dy}
    const obstructed=!snapFrom&&screen.getAllDisplays().some(({bounds:r})=>
      end.x<r.x+r.width&&end.x+b.width>r.x&&end.y<r.y+r.height&&end.y+b.height>r.y)
    if(obstructed||!motion()){
      if(snapFrom)place(b)
      else if(opening)reveal()
      done()
      return
    }
    const interval=frameBudget(screen,b)
    const duration=snapFrom?edgeTiming.snap:edgeTiming.slide
    const run=slide={bounds:b,opening,start:Date.now()}
    function step(){
      if(run!==slide)return
      try{
        if(!usable()||(!opening&&(blocked||inside(screen.getCursorScreenPoint(),b)))){
          settle()
          return
        }
        const now=Date.now()
        const t=Math.min(1,Math.max(0,(now-run.start)/duration))
        // Ease at both edges so showInactive and hide do not coincide with peak speed.
        const distance=t*t*(3-2*t)
        const fraction=snapFrom?(1-t)**3:opening?1-distance:distance
        const pos={...b,x:b.x+Math.round(dx*fraction),y:b.y+Math.round(dy*fraction)}
        win.setResizable(true)
        try{win.setBounds(pos)}finally{win.setResizable(false)}
        if(opening&&!snapFrom&&!win.isVisible())reveal()
        const actual=win.getBounds()
        if(t===1||Object.keys(pos).some(k=>pos[k]!==actual[k])){
          if(!opening)done()
          settle()
          if(opening)done()
          return
        }
        run.frame=setTimeout(step,Math.max(1,Math.floor(interval-(Date.now()-now))))
      }catch(error){fault(error)}
    }
    step()
  }
  const usable=()=>!disposed&&!win.isDestroyed()&&active()&&!pinned()&&!win.isMinimized()
  const contains=()=>inside(screen.getCursorScreenPoint(),slide?.bounds??win.getBounds())
  function release(){
    if(raised&&!win.isDestroyed())win.setAlwaysOnTop(pinned())
    raised=false
  }
  function reset(reopen=false){
    endPaint()
    dragging=false
    cancel()
    anchor=null
    clearTimeout(watch)
    release()
    const restore=hidden&&reopen
    hidden=false
    if(restore&&!win.isDestroyed())win.showInactive()
  }
  function fault(error){
    report(String(error))
    const lost=raised&&!win.isDestroyed()&&!win.isVisible()
    reset(true)
    if(lost&&!win.isVisible())win.showInactive()
  }
  function wake(){
    const seq=sequence
    if(disposed||!anchor||Date.now()<retryAfter||!hidden||checking||timer||!usable()||!inside(screen.getCursorScreenPoint(),anchor.band))return
    checking=true
    timer=setTimeout(async()=>{
      timer=null
      try{
        if(seq!==sequence||!hidden||!inside(screen.getCursorScreenPoint(),anchor.band))return
        const ok=await allowed()
        if(!ok&&seq===sequence)retryAfter=Date.now()+1500
        if(seq!==sequence||!hidden||!usable()||!ok||!inside(screen.getCursorScreenPoint(),anchor.bounds))return
        raised=true
        win.setAlwaysOnTop(true)
        clearTimeout(watch)
        hidden=false
        animate(true,leave)
      }catch(error){if(seq===sequence)fault(error)}
      finally{if(seq===sequence)checking=false}
    },edgeTiming.hover)
  }
  function observe(){
    if(!hidden||disposed)return
    if(usable())wake()
    watch=setTimeout(observe,edgeTiming.observe)
  }
  function conceal(seq){
    if(seq!==sequence||!anchor||!usable()||blocked||dragging||contains()||!win.isVisible())return
    try{
      animate(false,()=>{
        endPaint()
        hidden=true
        win.hide()
        release()
        observe()
      })
    }catch(error){fault(error)}
  }
  function leave(){
    if(hidden||!anchor||disposed||slide?.opening)return
    cancel()
    if(usable()&&!blocked&&!dragging&&!contains()){
      const seq=sequence
      timer=setTimeout(()=>{timer=null;void conceal(seq)},edgeTiming.leave)
    }
  }
  function align(keep=false,afterDrag=false){
    const prior=keep?anchor?.side:undefined
    reset(true)
    if(!active()||disposed||win.isDestroyed()||!win.isVisible())return
    const bounds=place(win.getBounds())
    anchor=dock(bounds,screen.getDisplayMatching(bounds),screen.getAllDisplays(),prior)
    if(!anchor)return
    if(bounds.x!==anchor.bounds.x||bounds.y!==anchor.bounds.y){
      if(afterDrag&&usable()&&!blocked)return animate(true,leave,bounds)
      place(anchor.bounds)
    }
    leave()
  }
  return {
    align,reset,settle,
    startDrag(){dragging=true;cancel();release()},
    moved(){if(dragging){dragging=false;align(false,true)}},
    protect(value){blocked=value;if(blocked)settle();leave()},
    enter(){if(!hidden&&!slide?.opening)cancel()},leave,
    manualHide(){if(!hidden)reset()},
    dispose(){disposed=true;reset()}
  }
}
module.exports={dock,edgePanel,frameBudget}
