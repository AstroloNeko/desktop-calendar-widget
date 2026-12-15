const test=require('node:test')
const assert=require('node:assert/strict')
const {createMaterialController}=require('./window-material')
const tick=()=>new Promise(resolve=>setImmediate(resolve))
const ok={hr:0,backdrop:3}
const prefs={material:'frosted',opacity:.92}
function fixture(options={}){
  const pair=[0,1].map(()=>({
    opacity:.92,isDestroyed:()=>false,getOpacity(){return this.opacity},
    setOpacity(v){this.opacity=v},setBackgroundMaterial(v){this.native=v}
  }))
  const states=[]
  const controller=createMaterialController({windows:new Set(pair),platform:'win32',release:'10.0.22621',
    theme:{},log(){},background:(win,bg)=>win.bg=bg,publish:v=>states.push(v),verify:()=>ok,...options})
  return {pair,states,controller}
}
test('no reapply on unrelated settings, recovery refresh and preference round trip',async()=>{
  let checks=0
  const {controller,pair,states}=fixture({verify:()=>{checks++;return ok}})
  controller.apply(prefs,'white')
  controller.apply(prefs,'black')
  assert.equal(checks,2)
  controller.apply(prefs,'black',true)
  assert.equal(checks,4)
  await tick()
  assert.ok(pair.every(w=>w.opacity===1&&w.native==='acrylic'))
  controller.apply({...prefs,material:'solid'},'black')
  assert.deepEqual(states,['frosted','solid'])
  assert.ok(pair.every(w=>w.opacity===.92&&w.native==='none'&&w.bg==='black'))
})
test('unsupported OS, accessibility and live preference changes fail closed',()=>{
  for(const options of [{release:'10.0.22000'},{platform:'linux'},{theme:{prefersReducedTransparency:true}}]){
    const {controller,pair}=fixture(options)
    controller.apply(prefs,'white')
    assert.equal(controller.state,'unsupported')
    assert.ok(pair.every(w=>w.opacity===.92&&w.bg==='white'))
  }
  const theme={}
  const {controller}=fixture({theme})
  controller.apply(prefs,'white')
  theme.shouldUseHighContrastColors=true
  controller.apply(prefs,'white')
  assert.equal(controller.state,'unsupported')
  theme.shouldUseHighContrastColors=false
  controller.apply(prefs,'white')
  assert.equal(controller.state,'frosted')
})
test('one HWND failure rolls both back, stale probe cannot undo newer choice',async()=>{
  for(const mode of ['native','probe','timeout']){
    const {controller,pair}=fixture({verify:w=>w===pair[0]?ok:mode==='timeout'?Promise.reject(Error()):{hr:0,backdrop:1}})
    if(mode==='native')pair[1].setBackgroundMaterial=()=>{throw Error()}
    controller.apply(prefs,'white')
    await tick()
    assert.equal(controller.state,'failed')
    assert.ok(pair.every(w=>w.opacity===.92&&w.bg==='white'))
  }
  let valid=false
  const {controller}=fixture({verify:()=>valid?ok:null})
  controller.apply(prefs,'white')
  valid=true
  controller.apply(prefs,'black',true)
  await tick()
  assert.equal(controller.state,'frosted')
})
test('auxiliary windows attach/close dynamically without re-probing main windows and restore opacity 1',async()=>{
  const mk=opacity=>({
    opacity,destroyed:false,
    isDestroyed(){return this.destroyed},
    getOpacity(){return this.opacity},
    setOpacity(v){this.opacity=v},
    setBackgroundMaterial(v){this.native=v}
  })
  const main=[mk(.92),mk(.92)], aux=mk(1), aux2=mk(1)
  const set=new Set(main)
  const probed=[], states=[]
  let failAux2=false
  const controller=createMaterialController({
    windows:set, platform:'win32', release:'10.0.22621', theme:{}, log(){},
    background:(w,bg)=>{w.bg=bg},
    opacityFor:(w,opacity)=>main.includes(w)?opacity:1,
    publish:v=>states.push(v),
    verify:w=>{probed.push(w);return w===aux2&&failAux2?Promise.reject(Error('gone')):ok}
  })

  controller.apply(prefs,'white')
  await tick()
  assert.equal(probed.length,2)
  assert.equal(controller.state,'frosted')

  // Opening Settings/AI while Frosted is active probes ONLY the new window and restores opacity=1 on Solid
  set.add(aux)
  controller.apply(prefs,'white')
  await tick()
  assert.deepEqual(probed,[main[0],main[1],aux])
  assert.equal(aux.native,'acrylic')
  assert.equal(aux.bg,'#00000000')
  assert.equal(controller.state,'frosted')

  // Closing aux does not re-probe main pair; toggling back to Solid restores main=.92 and aux=1
  set.delete(aux)
  aux.destroyed=true
  controller.apply(prefs,'white')
  await tick()
  assert.equal(probed.length,3)

  set.add(aux2)
  controller.apply(prefs,'black')
  await tick()
  assert.equal(probed.length,4)
  controller.apply({...prefs,material:'solid'},'black')
  assert.equal(main[0].opacity,.92)
  assert.equal(aux2.opacity,1)
  assert.equal(aux2.native,'none')
  assert.equal(aux2.bg,'black')

  // Destroyed auxiliary window mid-probe never rolls back healthy main windows
  failAux2=true
  controller.apply(prefs,'black',true)
  aux2.destroyed=true
  await tick()
  assert.equal(controller.state,'frosted')
})

test('new auxiliary probes cannot invalidate a live failure in either completion order',async()=>{
  for(const first of [true,false]){
    const make=()=>({isDestroyed:()=>false,getOpacity:()=>1,setOpacity(){},setBackgroundMaterial(v){this.native=v}})
    const main=make(),aux=make(),windows=new Set([main]),pending=new Map()
    const ctrl=createMaterialController({windows,platform:'win32',release:'10.0.22621',theme:{},
      log(){},publish(){},background(){},verify:w=>new Promise(resolve=>pending.set(w,resolve))})
    ctrl.apply(prefs,'white')
    windows.add(aux)
    ctrl.apply(prefs,'white')
    const failed={hr:0,backdrop:1}
    pending.get(first?main:aux)(first?failed:ok)
    await tick()
    pending.get(first?aux:main)(first?ok:failed)
    await tick()
    assert.equal(ctrl.state,'failed')
    assert.ok([...windows].every(w=>w.native==='none'))
  }
})
