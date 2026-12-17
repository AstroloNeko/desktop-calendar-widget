import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {springCurve,softPlus,chosenSpring,motionMs,slideFrames} from './motion.ts'
test('selection uses the gutter on impact without crossing either edge',()=>{
  const rect=(left,width)=>({left,right:left+width,width,top:4,bottom:36,height:32})
  const track=rect(0,300), left=rect(4,52), right=rect(210,86)
  for(const [from,to] of [[left,right],[right,left]]){
    const [,brake]=slideFrames(from,to,track)
    const [x,,scale]=brake.transform.match(/-?[\d.]+/g).map(Number)
    const extra=.1261/(1-brake.offset)
    const l=to.left-x*extra,r=l+to.width*(1+(1-scale)*extra)
    assert.ok(l>=track.left && r<=track.right)
    assert.ok((to===left?l-track.left:track.right-r)<.1)
    assert.ok(r-l<to.width && r-l>to.width*.9)
  }
})
test('selection travel keeps millisecond timing after CSS minification',()=>{
  for(const css of ['660ms',' .66s ','0.66s'])assert.equal(motionMs(css),660)
  for(const invalid of ['','660','-1s','0ms','var(--missing)'])assert.equal(motionMs(invalid),0)
})
test('bounded easing, exact endpoints and critical damping',()=>{
  for(const z of [.55,.74,.95,1]){
    const {duration,easing,overshoot}=springCurve(1100,z)
    const samples=easing.slice(7,-1).split(',').map(Number)
    assert.equal(samples[0],0)
    assert.equal(samples.at(-1),1)
    assert.ok(samples.every(x=>x>=0&&x<1.13))
    assert.ok(duration>0&&duration<500)
    if(z===1)assert.equal(overshoot,0)
  }
})
test('mass slows motion and invalid inputs are rejected',()=>{
  assert.ok(springCurve(800,.8,2).duration>springCurve(800,.8,1).duration)
  for(const args of [[0,.8],[800,0],[NaN,1],[800,1,0]])assert.throws(()=>springCurve(...args),RangeError)
})

test('Approved spring matches the lab and dialog tokens',()=>{
  const {k,z,mass,shift,scale}=softPlus
  const {easing,duration,overshoot}=springCurve(k,z,mass)
  assert.deepEqual([duration,overshoot,shift,scale],[630,12.6,24,95])
  const {k:stiffness,z:ratio,mass:weight}=chosenSpring
  assert.deepEqual([stiffness,ratio,weight,chosenSpring.shift,chosenSpring.scale],[200,.55,2,24,95])
  const slower=springCurve(stiffness,ratio,weight)
  assert.deepEqual([slower.duration,slower.overshoot],[1091,overshoot])
  const css=readFileSync(new URL('./interaction.css',import.meta.url),'utf8')
  for(const declaration of [
    '--motion-soft: '+slower.easing,'--motion-dialog: '+slower.duration+'ms',
    '--motion-lift: '+shift+'px','--motion-pop: '+String(scale/100).slice(1)
  ])assert.ok(css.includes(declaration))
})
