import test from 'node:test'
import assert from 'node:assert/strict'
import {springCurve} from './motion.ts'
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
