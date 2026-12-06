const {test} = require('node:test')
const assert = require('node:assert/strict')
const {readFileSync} = require('node:fs')
const {EventEmitter} = require('node:events')
const path = require('node:path')
const vm = require('node:vm')
const dir = process.env.RC_BRIDGE_TEST_DIR || __dirname
const read = file => readFileSync(path.join(dir,file),'utf8')
const diagnostics = ['disconnect','resources','day','month','edit','delete']

for (const product of [true,false]) test(product ? 'production bridge' : 'laboratory bridge', () => {
  const handlers = new Map(), worlds = {}
  const electron = {
    app:{isPackaged:product}, ipcMain:{handle:(name,handler)=>handlers.set(name,handler)},
    ipcRenderer:new EventEmitter(), contextBridge:{exposeInMainWorld:(name,value)=>{worlds[name]=value}}
  }
  const manifest = product && process.env.RC_BRIDGE_TEST_DIR ? JSON.parse(read('package.json')) :
    {main:product?'product-main.js':'main.js'}
  const mod = {exports:{}}
  const context = {module:mod,__dirname:dir,process:{resourcesPath:dir,argv:product?
    ['--calendar-product','--calendar-lab','--compact-client']:['--calendar-lab','--compact-client']},
    require:name=>name==='electron'?electron:name==='./package.json'?manifest:
      name==='./bridge'?{Bridge:EventEmitter}:require(name)}
  vm.runInNewContext(read('bridge-panel.js'),context)
  mod.exports.bridgePanel(dir)
  vm.runInNewContext(read('bridge-preload.js'),context)
  for (const method of diagnostics) {
    assert.equal(handlers.has('bridge-'+method),!product,method)
    assert.equal(method in worlds.bridge,!product,method)
  }
  assert.equal('fixtureDate' in worlds.bridge,!product)
  for (const method of ['connect','health','receipt','saveEvent']) {
    assert.ok(handlers.has('bridge-'+method),method)
    assert.equal(typeof worlds.bridge[method],'function',method)
  }
})
