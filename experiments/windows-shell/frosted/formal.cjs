// Isolated source-only acceptance. No CSS injection or native material overrides.
const {app,BrowserWindow}=require('electron')
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const wait=require('node:timers/promises').setTimeout
module.exports=async({wins,show,tray,backendPanel,root,resizeCompact})=>{
  if(process.argv.includes('--gpu-test'))return require('./client.cjs').run({wins,show,tray,backendPanel,resizeCompact})
  const log=data=>{
    fs.appendFileSync(path.join(root,'formal.jsonl'),JSON.stringify(data)+'\n')
    console.log(data.step)
  }
  const c=wins.get('compact'),g=wins.get('global')
  const js=(w,s)=>w.webContents.executeJavaScript(s)
  async function check(step,expected,settings){
    await wait(1200)
    const rows=[]
    for(const w of [c,g]){
      const row=await js(w,`(()=>{
        const m=document.querySelector('main.workspace,main.compact')
        const ctx=document.createElement('canvas').getContext('2d')
        if(m){ctx.fillStyle=getComputedStyle(m).backgroundColor;ctx.fillRect(0,0,1,1)}
        return [window.calendarSettings.materialState(),document.documentElement.dataset.material,
          m?.dataset.material,ctx.getImageData(0,0,1,1).data[3]]
      })()`)
      rows.push([...row,w.getOpacity(),w.isVisible(),w.isFocused()])
    }
    const saved=await js(g,'window.calendarSettings.appearanceState().then(a=>[a.material,a.opacity])')
    const controls=settings&&await js(settings,`(()=>{
      const e=document.querySelector('select[name=opacity]')
      return [e?.disabled,e?.value,document.querySelector('select[name=material]')?.value]
    })()`)
    log({step,rows,saved,controls})
    const glass=expected==='frosted'
    assert.deepEqual(saved,[expected,.92])
    assert.ok(rows.some(row=>row[5]))
    for(const row of rows){
      assert.deepEqual(row.slice(0,3),[expected,expected,row[5]?expected:undefined])
      assert.ok(Math.abs(row[4]-(glass?1:.92))<.005)
      if(row[5])assert.ok(glass?row[3]>0&&row[3]<255:row[3]===255)
    }
    if(settings)assert.deepEqual(controls,[glass,glass?'1':'0.92',expected])
  }
  try{
    await wait(1100)
    await js(g,`(async()=>{const s=window.calendarSettings;const a=await s.settingsState()
      const p=a.appearance;if(p.material!=='frosted'||p.theme!=='slate'||p.appearance_mode!=='light'||p.compact_density!=='compact')throw Error('unclean fixture')
      await s.saveAppearance({version:a.version,payload:'{"material":"solid"}' });const b=await s.settingsState();await s.saveAppearance({version:b.version,payload:'{"opacity":0.92}'});return true})()`)
    backendPanel.openSettings()
    await wait(900)
    const settings=BrowserWindow.getAllWindows().find(w=>w!==c&&w!==g)
    const select=value=>js(settings,`(()=>{
      const el=document.querySelector('select[name=material]')
      el.value='${value}';el.dispatchEvent(new Event('change',{bubbles:true}));return true
    })()`)
    await check('default','solid',settings)
    await select('frosted')
    await check('enabled','frosted',settings)
    await js(settings,`document.querySelector('#settings-form').requestSubmit();true`)
    await check('full-save','frosted',settings)
    assert.equal(await js(settings,"document.querySelector('.settings-status').textContent"),'已保存')
    assert.equal(await js(g,`(async()=>{const s=window.calendarSettings;const a=await s.settingsState()
      try{await s.saveAppearance({version:a.version,payload:'{"opacity":1}'});return false}
      catch(e){return String(e).includes('磨砂生效')}})()`),true)
    show('global',true)
    await check('global','frosted')
    backendPanel.openChat()
    await wait(1400)
    const chat=BrowserWindow.getAllWindows().find(w=>![c,g,settings].includes(w))
    const verifyAux=async expected=>{
      for(const w of [settings,chat]){
        assert.equal(w.getOpacity(),1)
        assert.equal(await js(w,'document.documentElement.dataset.material'),expected)
      }
      log({step:'aux-'+expected})
    }
    await verifyAux('frosted')
    show('compact',true)
    await check('compact','frosted')
    c.hide();await wait(300);tray.emit('double-click')
    await check('tray-event','frosted')
    settings.show()
    settings.focus()
    await wait(850)
    await select('solid')
    await check('restored','solid',settings)
    await verifyAux('solid')
    log({step:'complete'})
  }catch(e){log({step:'failed',error:e.stack})}
  finally{app.quit()}
}
