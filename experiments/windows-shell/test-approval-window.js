const test = require('node:test')
const assert = require('node:assert/strict')
const {EventEmitter} = require('node:events')
const {pathToFileURL} = require('node:url')
const {openReview} = require('./approval-window')

async function fixture(extra={}) {
  let win
  class Window extends EventEmitter {
    constructor(options) {
      super()
      win = this
      this.options = options
      this.webContents = Object.assign(new EventEmitter(),{
        ipc:new EventEmitter(), mainFrame:{}, setWindowOpenHandler(){},
        getURL:()=>this.webContents.mainFrame.url,
        send:(channel,data)=>{this.payload = data}
      })
    }
    async loadFile(file){this.webContents.mainFrame.url = pathToFileURL(file).href}
    isDestroyed(){return !!this.closed}
    destroy(){this.closed = true;this.emit('closed')}
    removeMenu(){}
    show(){this.visible = true}
  }
  const review = openReview(Window,{
    client:'demo',ticket:'private',expiresAt:Date.now()+120000,
    summary:{scope:'events.update',rows:[{field:'标题',before:'a',after:'b'}],...extra}
  })
  await Promise.resolve()
  const wc = win.webContents
  const event = {sender:wc,senderFrame:wc.mainFrame}
  return {win,wc,event,review,ready:()=>wc.ipc.emit('review-ready',event)}
}

test('isolated approval is private, single-use and shown after rendering',async()=>{
  const {win,wc,event,review,ready} = await fixture()
  assert.equal(win.options.show,false)
  const p = win.options.webPreferences
  assert.ok(p.contextIsolation && p.sandbox && !p.nodeIntegration && !p.devTools)
  assert.ok(!JSON.stringify(win.payload).includes('private'))
  ready()
  assert.ok(win.visible)
  wc.ipc.emit('review-choice',event,true)
  wc.ipc.emit('review-choice',event,false)
  assert.equal(await review.result,true)
  assert.ok(win.closed)
})

test('wrong sender, frame, URL, malformed choice, early action and lifecycle failures deny',async()=>{
  for(const mode of ['sender','frame','url','string','early','closed','crash','revoke','escape','navigation']){
    const {win,wc,event,review,ready} = await fixture()
    if(mode!=='early') ready()
    if(mode==='sender')event.sender={}
    if(mode==='frame')event.senderFrame={url:wc.getURL()}
    if(mode==='url')wc.mainFrame.url='about:blank'
    if(mode==='closed')win.destroy()
    if(mode==='crash')wc.emit('render-process-gone')
    if(mode==='revoke')review.cancel()
    if(mode==='navigation')wc.emit('will-navigate',{preventDefault(){}})
    wc.ipc.emit('review-choice',event,mode==='string'?'true':mode!=='escape')
    assert.equal(await review.result,false,mode)
    assert.ok(win.closed)
  }
})

test('stale, ambiguous and unsupported summaries never open a window',()=>{
  const summary = {scope:'events.update',rows:[{}]}
  for(const review of [{expiresAt:0,summary},
      {expiresAt:Date.now()+5000,summary:{...summary,rows:['\u202e']}},
      {expiresAt:Date.now()+5000,summary:{...summary,scope:'memos.create'}}])
    assert.throws(()=>openReview(null,review),/invalid_review/)
})

test('timed creation needs a distinct conflict acknowledgement',async()=>{
  for(const acknowledged of [false,true]){
    const {wc,event,review,ready}=await fixture({contract:2,scope:'events.create',warnings:['重叠']})
    ready()
    wc.ipc.emit('review-choice',event,true,acknowledged)
    assert.equal(await review.result,acknowledged)
    assert.equal(review.warningsAccepted,acknowledged)
  }
})
