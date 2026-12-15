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
