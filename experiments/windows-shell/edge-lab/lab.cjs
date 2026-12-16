const {app,BrowserWindow,screen} = require('electron')
const fs = require('node:fs'), path = require('node:path')
const {spawn} = require('node:child_process')
const wait = require('node:timers/promises').setTimeout
const assert = require('node:assert/strict')
const out = app.getPath('userData')
if(path.dirname(path.resolve(out))!==path.resolve(__dirname,'../../../build/ie1'))throw Error('Use isolated build/ie1/<run>')
const log = (event, data={}) => fs.appendFileSync(path.join(out,'trace.jsonl'),
  JSON.stringify({ms:Math.round(performance.now()),event,...data})+'\n')
let probe, timer, strip, panel, bg, state='free', locked=false, frame, side, rect
const id = w => w.getNativeWindowHandle().readUInt32LE()
const stop = code => {
  clearTimeout(timer)
  clearTimeout(frame)
  probe?.stdin.end()
  setTimeout(()=>app.exit(code),200)
}
const fail = err => { log('failure',{error:String(err),stack:err.stack});stop(1) }
process.on('uncaughtException',fail)
setTimeout(()=>fail(Error('deadline')),35000)
function place(bounds){
  panel.setResizable(true)
  try {panel.setBounds(bounds)} finally {panel.setResizable(false)}
  const actual=panel.getBounds()
  assert.deepEqual(actual,bounds)
  log('bounds',actual)
}
function hide(){
  panel.hide()
  panel.setAlwaysOnTop(false)
  strip.showInactive()
  state='hidden'
  log(state)
}
function reveal(){
  state='revealing'
  panel.setAlwaysOnTop(true)
  const start=performance.now()
  // Short in-work-area approach; never persist or move beyond the work area.
  function step(){
    const t=Math.min(1,(performance.now()-start)/220)
    place({...rect,x:rect.x+side*Math.round(24*(1-t)**3)})
    if(!panel.isVisible())panel.showInactive()
    if(t<1)frame=setTimeout(step,16)
    else {
      strip.hide()
      state='open'
      log(state)
    }
  }
  step()
}
function hover(source,inside){
  log('hover',{source,inside,state,locked})
  if(source==='strip' && state==='hidden'){
    clearTimeout(timer)
    if(inside)timer=setTimeout(reveal,150)
  }
  if(source==='panel' && state==='open'){
    clearTimeout(timer)
    if(!inside && !locked)timer=setTimeout(hide,500)
  }
}
async function windowFor(name,opts){
  const w=new BrowserWindow({show:false,skipTaskbar:true,frame:false,...opts})
  w.webContents.on('page-title-updated',(_,title)=>hover(name,title==='in'))
  const html='<style>body{margin:0;height:100vh;background:#28436799;color:white;font:22px sans-serif}</style>IE-1 · '+name+
    '<script>onmouseenter=()=>document.title="in";onmouseleave=()=>document.title="out";document.documentElement.onmouseenter=onmouseenter;document.documentElement.onmouseleave=onmouseleave</script>'
  await w.loadURL('data:text/html;charset=utf-8,'+encodeURIComponent(html))
  return w
}
app.whenReady().then(async()=>{
  const {workArea:a,scaleFactor}=screen.getPrimaryDisplay()
  log('start',{a,scaleFactor,electron:process.versions.electron})
  assert(a.width>960 && a.height>=560)
  bg=await windowFor('background',{frame:true,x:a.x+20,y:a.y+20})
  strip=await windowFor('strip',{thickFrame:false,transparent:true,resizable:false,focusable:false,alwaysOnTop:true,width:4,height:500})
  strip.setMinimumSize(1,1)
  panel=await windowFor('panel',{resizable:false,backgroundColor:'#233349'})
  for(const [i,w] of [bg,strip,panel].entries())for(const e of ['focus','blur'])w.on(e,()=>log(e,{i}))
  bg.show()
  bg.maximize()
  bg.focus()
  await wait(600)
  assert(bg.isMaximized() && bg.isFocused())
  probe=spawn(process.argv.at(-1),[path.join(__dirname,'probe.py')],{windowsHide:true})
  probe.stderr.on('data',b=>log('probe-stderr',{message:String(b)}))
  const lines=require('node:readline').createInterface({input:probe.stdout})[Symbol.asyncIterator]()
  async function move(dest,expected){
    probe.stdin.write(JSON.stringify([id(bg),id(strip),id(panel),dest])+'\n')
    const row=JSON.parse((await lines.next()).value)
    log('sample',{dest,expected,state,...row})
    assert.equal(row.samples.at(-1),expected)
  }
  for(const [width,expanded,dir] of [[372,false,1],[420,true,-1],[460,false,-1],[460,true,1]]){
    strip.hide()
    side=dir
    const height=Math.min(expanded?756:560,a.height)
    const x=side===1?a.x:a.x+a.width-width
    const y=a.y+Math.floor((a.height-height)/2)
    rect={x,y,width,height}
    state='free'
    if(expanded){
      panel.setBackgroundColor('#00000000')
      panel.setBackgroundMaterial('acrylic')
    }else{
      panel.setBackgroundMaterial('none')
      panel.setBackgroundColor('#233349')
    }
    const near={...rect,x:x+side*12}
    place(near)
    panel.showInactive()
    if(width===372)bg.focus()
    await wait(250)
    await move('center',0)
    if(Math.abs(panel.getBounds().x-x)<=16)place(rect)
    strip.setBounds({x:side===1?x:x+width-64,y,width:64,height})
    strip.setShape([{x:side===1?0:60,y:0,width:4,height}])
    hide()
    await wait(120)
    await move('edge',2)
    assert.equal(state,'open')
    if(width===372){
      locked=true
      await move('center',2)
      locked=false
      // Re-enter panel before testing the unlocked leave event.

      await move('return',2)
    }
    await move('center',1)
    assert.equal(state,'hidden')
    log('pass',{width,expanded,side})
  }
  log('done')
  stop(0)
}).catch(fail)
