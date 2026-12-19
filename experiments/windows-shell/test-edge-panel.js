const test=require('node:test')
const assert=require('node:assert/strict')
const {dock,edgePanel}=require('./edge-panel')
const bounds={x:-1392,y:0,width:1392,height:850}
const display={id:1,bounds,workArea:{...bounds,height:810}}
const normal={x:-900,y:12,width:420,height:756}

test('three outer edges, top corner tie, seams, taskbar and detached bounds',()=>{
  for(const width of [372,420,460]){
    for(const height of [560,756]){
      const b={...normal,width,height}
      const top=dock(b,display,[])
      assert.equal(top.side,'top')
      assert.deepEqual(top.band,{x:b.x,y:0,width,height:4})
      assert.deepEqual(top.bounds,{...b,y:0})
      assert.equal(dock({...b,x:-1392,y:0},display,[]).side,'top')
      assert.equal(dock({...b,x:-1391},display,[]).side,'left')
      const right=dock({...b,x:-width},display,[])
      assert.deepEqual(right.band,{x:-4,y:12,width:4,height})
    }
  }
  assert.equal(dock({...normal,y:40},display,[]),null)
  assert.equal(dock(normal,display,[{id:2,bounds:{...bounds,y:-850}}]),null)
  assert.equal(dock({...normal,y:40},{...display,workArea:{...bounds,y:40,height:810}},[]),null)
  assert.equal(dock({...normal,height:900},display,[]),null)
})

function fixture(t){
  t.mock.timers.enable({apis:['setTimeout','Date']})
  const ctx={bounds:normal,visible:true,pinned:false,point:{x:-80,y:500},allow:true,throttle:true,repaints:0}
  const win={isDestroyed:()=>false,isMinimized:()=>false,isVisible:()=>ctx.visible,
    webContents:{isDestroyed:()=>false,getBackgroundThrottling:()=>ctx.throttle,
      setBackgroundThrottling:value=>ctx.throttle=value,invalidate:()=>ctx.repaints++},
    getBounds:()=>ctx.bounds,setResizable(value){ctx.resizable=value},setBounds(b){ctx.bounds=b},
    showInactive(){ctx.visible=true},
    hide(){ctx.visible=false;ctx.edge.manualHide()},setAlwaysOnTop(p){ctx.top=p}}
  ctx.edge=edgePanel({motion:()=>ctx.animate,win,screen:{getCursorScreenPoint:()=>ctx.point,
    getDisplayMatching:()=>display,getAllDisplays:()=>[display]},
    active:()=>true,pinned:()=>ctx.pinned,place:b=>ctx.bounds=b,allowed:async()=>ctx.allow,
    report:msg=>ctx.error=msg})
  ctx.tick=async ms=>{t.mock.timers.tick(ms);await Promise.resolve()}
  ctx.hover=()=>{ctx.point={x:-800,y:1};t.mock.timers.tick(100)}
  t.after(()=>ctx.edge.dispose())
  return ctx
}
test('hold while editing, hide, reject fullscreen, hover without focus, release topmost, drag away',async t=>{
  const f=fixture(t)
  f.edge.align()
  f.edge.protect(true)
  await f.tick(600)
  assert.ok(f.visible)
  f.edge.protect(false)
  await f.tick(500)
  assert.ok(!f.visible)
  f.allow=false
  f.hover()
  await f.tick(150)
  assert.ok(!f.visible)
  f.allow=true
  f.point={x:-80,y:500}
  await f.tick(1500)
  f.hover()
  await f.tick(74)
  assert.ok(!f.visible)
  await f.tick(1)
  assert.ok(f.visible&&f.top)
  f.edge.startDrag()
  f.bounds={...normal,y:46}
  f.edge.moved()
  await f.tick(600)
  assert.ok(f.visible&&!f.top)
})
test('only a permitted wake gets a bounded paint interval, even without animation',async t=>{
  const f=fixture(t)
  f.edge.align()
  await f.tick(500)
  f.hover()
  await f.tick(75)
  assert.equal(f.repaints,1)
  assert.equal(f.throttle,false)
  await f.tick(550)
  assert.equal(f.throttle,true)
  f.point={x:-80,y:500}
  f.edge.leave()
  await f.tick(500)
  f.hover()
  await f.tick(75)
  assert.equal(f.repaints,2)
  f.edge.dispose()
  assert.equal(f.throttle,true)
})
test('brief edge contact and leaving during the native check cannot raise Compact',async t=>{
  const f=fixture(t)
  f.edge.align()
  await f.tick(500)
  f.hover()
  await f.tick(74)
  f.point={x:-80,y:500}
  await f.tick(1)
  assert.ok(!f.visible&&!f.top)
  f.hover()
  t.mock.timers.tick(75)
  f.point={x:-80,y:500}
  await Promise.resolve()
  assert.ok(!f.visible&&!f.top)
  assert.equal(f.repaints,0)
})
test('pin, tray recovery and delayed wake after switching to Global',async t=>{
  const f=fixture(t)
  f.pinned=true
  f.edge.align()
  await f.tick(600)
  assert.ok(f.visible)
  f.pinned=false
  f.edge.align()
  await f.tick(500)
  f.edge.reset(true)
  assert.ok(f.visible)
  f.edge.align()
  await f.tick(500)
  f.hover()
  t.mock.timers.tick(150)
  f.edge.reset()
  await f.tick(600)
  assert.ok(!f.visible&&!f.top)
})
test('interrupt slide and dispose during reveal always restore on-screen locked geometry',async t=>{
  const f=fixture(t)
  f.animate=true
  f.edge.align()
  const initial=f.bounds
  await f.tick(500)
  await f.tick(96)
  assert.ok(f.bounds.y<0)
  f.edge.enter()
  assert.deepEqual(f.bounds,initial)
  f.edge.leave()
  await f.tick(500)
  await f.tick(224)
  assert.ok(!f.visible)
  assert.deepEqual(f.bounds,initial)
  f.hover()
  await f.tick(150)
  await f.tick(80)
  assert.ok(f.visible&&f.bounds.y<0)
  f.edge.dispose()
  await f.tick(300)
  assert.deepEqual(f.bounds,initial)
  assert.equal(f.resizable,false)
  assert.equal(f.top,false)
})

test('drag snap approaches the edge without overshooting and cancels on a new drag',async t=>{
  const f=fixture(t)
  f.animate=true
  f.point={x:-800,y:35}
  f.edge.startDrag();f.edge.moved()
  await f.tick(48)
  assert.ok(f.bounds.y>0&&f.bounds.y<normal.y)
  f.edge.startDrag()
  f.bounds={...normal,y:100}
  f.edge.moved()
  await f.tick(600)
  assert.equal(f.bounds.y,100)
  assert.equal(f.resizable,false)
  assert.ok(f.visible)
  f.animate=false
  f.edge.startDrag();f.bounds=normal;f.edge.moved()
  assert.equal(f.bounds.y,0)
})
