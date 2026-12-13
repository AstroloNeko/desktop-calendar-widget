const {test} = require('node:test')
const assert = require('node:assert/strict')
const {readFileSync} = require('node:fs')
const {EventEmitter} = require('node:events')
const path = require('node:path')
const vm = require('node:vm')
const dir = process.env.RC_BRIDGE_TEST_DIR || __dirname
const read = file => readFileSync(path.join(dir,file),'utf8')
const diagnostics = ['disconnect','resources','day','month','edit','delete']

for(const consent of [false,true]) test('product startup before hello, consent='+consent,async()=>{
  const {Bridge}=require(path.join(dir,'bridge.js'))
  const source=path.resolve('fixture','calendar_data.json')
  const child=new EventEmitter(), frames=[]
  const reply=data=>child.stdout.emit('data',Buffer.from(JSON.stringify({jsonrpc:'2.0',...data})+'\n'))
  child.stdout=new EventEmitter()
  child.stderr=new EventEmitter()
  child.stdin=Object.assign(new EventEmitter(),{
    write(line){
      frames.push(line)
      if(line.startsWith('{')){
        const req=JSON.parse(line)
        reply({id:req.id,result:req.method==='hello'?{version:1,cursor:{session:'qa'}}:true})
      }
    },
    end(){child.emit('close',0)}
  })
  const client=new Bridge(null,{product:true,bundledBackend:'fixture',
    launch:(_file,args)=>{assert.deepEqual(args,['--desktop-stdio']);return child},
    confirmUpgrade:path=>{assert.equal(path,source);return consent}})
  const start=client.start()
  assert.deepEqual(frames,[])
  reply({method:'storage.review',params:{source}})
  assert.deepEqual(frames,[consent?'upgrade-sqlite\n':'cancel\n'])
  if(!consent){
    reply({id:0,error:{message:'migration_cancelled'}})
    await assert.rejects(start,/migration_cancelled/)
    assert.equal(frames.length,1)
  }else{
    assert.equal(client.storageReplacementChild,child)
    reply({id:0,result:true})
    await start
    assert.deepEqual(frames.slice(1).map(line=>JSON.parse(line).method),['hello','subscribe'])
    assert.equal(client.storageReplacementChild,null)
    await client.stop()
  }
  assert.equal(client.pending.size,0)
  assert.equal(client.child,null)
})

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

test('file operations require native consent, reviewed identity and a single apply',async()=>{
  const calls=[]
  const handlers=new Map()
  const profile=path.resolve('synthetic-profile'), source=path.resolve('backup.dcalbackup')
  let cancel=true, answer=0, verified=true, fail=false
  const owner={isDestroyed:()=>false,webContents:{
    mainFrame:{url:require('node:url').pathToFileURL(path.join(dir,'calendar','dist','index.html')).href},
    reload:()=>calls.push('reload')
  }}
  class Bridge extends EventEmitter {
    async request(method,p){
      calls.push(method)
      if(method==='storageReview')return {profile,source:verified?source:'',storage:'SQLite'}
      if(method==='storageApply'&&fail)throw Error('unknown result')
      if(method==='backupTo')assert.equal(p.path,source)
      return true
    }
    async stop(){calls.push('stop')}
  }
  const dialog={
    showSaveDialog:async()=>({canceled:cancel,filePath:source}),
    showOpenDialog:async()=>({canceled:cancel,filePaths:[source]}),
    async showMessageBox(parent,options){
      assert.equal(parent,owner)
      calls.push(options.type)
      if(options.type==='warning'){
        assert.equal(options.cancelId,0)
        assert.equal(options.defaultId,0)
        for(const text of [profile,source,'SQLite','保护副本','待确认'])assert.ok(options.detail.includes(text))
      }
      return {response:answer}
    }
  }
  const electron={app:{isPackaged:true},dialog,BrowserWindow:{fromWebContents:()=>owner},
    ipcMain:{handle:(name,handler)=>handlers.set(name,handler)}}
  const mod={exports:{}}
  vm.runInNewContext(read('bridge-panel.js'),{module:mod,__dirname:dir,process:{resourcesPath:dir},
    require:id=>id==='electron'?electron:id==='./bridge'?{Bridge}:id==='./package.json'?{main:'product-main.js'}:require(id)})
  mod.exports.bridgePanel(dir).attachCompact(owner)
  const invoke=action=>handlers.get('bridge-manageFile')({sender:owner.webContents,senderFrame:owner.webContents.mainFrame},{action})
  for(const action of ['restore','backup','import'])assert.equal(await invoke(action),false)
  assert.deepEqual(calls,[])
  cancel=false
  assert.equal(await invoke('backup'),true)
  assert.deepEqual(calls.splice(0),['backupTo'])
  assert.equal(await invoke('restore'),false)
  assert.deepEqual(calls.splice(0),['storageReview','warning'])
  verified=false
  await assert.rejects(invoke('restore'),/无法核实/)
  assert.deepEqual(calls.splice(0),['storageReview'])
  verified=true
  answer=1
  assert.equal(await invoke('restore'),true)
  assert.deepEqual(calls.splice(0),['storageReview','warning','storageApply','stop','reload'])
  fail=true
  await assert.rejects(invoke('restore'),/unknown result/)
  assert.deepEqual(calls,['storageReview','warning','storageApply','error','stop','reload'])
})
