const test=require('node:test')
const assert=require('node:assert/strict')
const {supports,accepted}=require('./policy.cjs')
test('platform and accessibility veto',()=>{
  const current='10.0.22621'
  assert.equal(supports('win32',current,{}),true)
  assert.equal(supports('win32','10.0.22000',{}),false)
  assert.equal(supports('linux',current,{}),false)
  for(const key of ['prefersReducedTransparency','shouldUseHighContrastColors'])
    assert.equal(supports('win32',current,{[key]:true}),false)
})
test('only a successful transient backdrop read permits glass',()=>{
  for(const state of [null,{}, {hr:-1,backdrop:3},{hr:0,backdrop:1},{hr:0,backdrop:2}])
    assert.equal(accepted(state),false)
  assert.equal(accepted({hr:0,backdrop:3}),true)
})
