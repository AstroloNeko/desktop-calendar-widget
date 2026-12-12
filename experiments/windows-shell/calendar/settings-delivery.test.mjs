import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs/promises'
import path from 'node:path'
import {createServer} from 'vite'

test('delivery receipt labels and tones strictly follow structured status codes without lab copy leftover',async t=>{
  const source=await fs.readFile(path.join(import.meta.dirname,'settings.tsx'),'utf8')
  assert.doesNotMatch(source,/Windows 替身通知/)
  assert.match(source,/Windows 通知/)
  assert.match(source,/QQ 通知/)

  const server=await createServer({root:import.meta.dirname,server:{middlewareMode:true,hmr:false},
    optimizeDeps:{noDiscovery:true,include:[]},appType:'custom'})
  t.after(()=>server.close())
  const {
    deliveryChannelLabel,deliveryStatusLabel,deliveryStatusTone,deliverySummaryTone,
  }=await server.ssrLoadModule('/settings.tsx')

  assert.equal(deliveryChannelLabel('windows'),'Windows 通知')
  assert.equal(deliveryChannelLabel('qq'),'QQ 通知')

  // Strictly distinguish submitted (OS accepted), sent (channel delivered), failed, unknown, and pending
  assert.equal(deliveryStatusTone('submitted'),'accent')
  assert.equal(deliveryStatusLabel('submitted'),'Windows 已提交')

  assert.equal(deliveryStatusTone('sent'),'ok')
  assert.equal(deliveryStatusLabel('sent'),'QQ 发送成功')

  for(const code of ['failed','rate_limited','user_opt_out']){
    assert.equal(deliveryStatusTone(code),'danger',code)
  }
  for(const code of ['unknown','expired']){
    assert.equal(deliveryStatusTone(code),'warn',code)
  }
  for(const code of ['pending','dispatching','cancelled','skipped']){
    assert.equal(deliveryStatusTone(code),'neutral',code)
  }

  for(const detail of ['发送成功','sent','Error: failed','已提交']){
    assert.equal(deliverySummaryTone([{status:'unknown',detail}]),'warn')
    assert.equal(deliverySummaryTone([{status:'failed',detail}]),'danger')
  }
  assert.equal(deliveryStatusLabel('unknown'),'发送结果不确定')
  assert.equal(deliveryStatusLabel('failed'),'明确发送失败')
  assert.equal(deliveryStatusLabel('rate_limited'),'发送频率受限')
  assert.equal(deliveryStatusLabel('new_status'),'new_status')
  assert.equal(deliveryStatusTone('new_status'),'neutral')

  // Summary tone aggregates structured codes cleanly
  assert.equal(deliverySummaryTone([]),undefined)
  assert.equal(deliverySummaryTone([{status:'submitted'}]),'accent')
  assert.equal(deliverySummaryTone([{status:'sent'}]),'ok')
  assert.equal(deliverySummaryTone([{status:'submitted'},{status:'sent'}]),'accent')
  assert.equal(deliverySummaryTone([{status:'sent'},{status:'unknown'}]),'warn')
  assert.equal(deliverySummaryTone([{status:'sent'},{status:'unknown'},{status:'failed'}]),'danger')
})
