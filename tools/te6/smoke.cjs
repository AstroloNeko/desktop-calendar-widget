const assert=require('node:assert/strict')
module.exports=async (win,narrow)=>{
  const run=code=>win.webContents.executeJavaScript(code)
  const wait=async code=>{
    for(let i=0;i<60;i++){
      if(await run(code))return
      await new Promise(r=>setTimeout(r,75))
    }
    throw Error(code+' '+await run("document.querySelector('[role=alert]')?.textContent"))
  }
  win.webContents.on('console-message',e=>console.log(e.message.slice(0,120)))
  await wait("document.querySelectorAll('.tg-day').length===7")
  const total=await run("document.querySelectorAll('aside button').length")
  assert.equal(total,18)
  assert.equal(await run("document.querySelectorAll('.tg-stripes').length"),3)
  assert.equal(await run("document.querySelectorAll('.tg-chip[data-busy=true]').length"),2)
  await run("document.querySelector('.tg-more').click()")
  await wait("document.querySelectorAll('.tg-chip').length===7")
  await run("document.querySelector('.tg-label button').click()")
  await wait("!!document.querySelector('.tg-more')")
  await run(`Object.assign(document.documentElement.dataset,{theme:'${narrow?'modern':'slate'}',colorMode:'${narrow?'dark':'light'}'})
    true`)
  await new Promise(resolve=>setTimeout(resolve,250))
  const grid=await new Promise(resolve=>{
    win.webContents.once('paint',(_,rect,image)=>resolve(image))
    win.webContents.invalidate()
  })
  require('node:fs').writeFileSync(require('node:path').resolve(__dirname,'../../build/te6/week-'+(narrow?'dark':'light')+'.png'),
    grid.resize({width:narrow?540:1210}).toPNG())
  if(!narrow){
    // Chromium offscreen input, never move the Windows cursor.
    const xy=await run(`(()=>{
      const r=document.querySelector('.tg-track').getBoundingClientRect()
      return {x:Math.round(r.left+45),y:Math.round(r.top+9*60+30)}
    })()`)
    const drag=(y,delta)=>{
      const send=(type,offset)=>win.webContents.sendInputEvent({type,x:xy.x,y:xy.y+y+offset,
        button:'left',clickCount:1,modifiers:type==='mouseMove'?['leftButtonDown']:[]})
      send('mouseDown',0)
      send('mouseMove',delta)
      send('mouseUp',delta)
    }
    const close=()=>run("document.querySelector('dialog footer button').click()")
    drag(0,30)
    const saved=async label=>{
      await wait(`document.querySelector('.tg-card time')?.textContent.includes('${label}') && !document.querySelector('[data-history]').disabled`)
      assert.equal(await run("!!document.querySelector('dialog')"),false)
    }
    await saved('09:30–10:45')
    await run("document.querySelector('[data-history]').click()")
    await wait("document.querySelector('.tg-card time')?.textContent.includes('09:00')")
    await run("document.querySelector('[data-history]').click()")
    await wait("document.querySelector('.tg-card time')?.textContent.includes('09:30')")
    const offset=await run("Math.round(document.querySelector('.tg-track').getBoundingClientRect().top+570)")-xy.y
    drag(offset+2,15)
    await saved('09:45–10:45')
    drag(offset+71,15)
    await saved('09:45–11:00')
    drag(offset+30,0)
    await wait("document.querySelector('[name=start]')?.value==='09:45'")
    assert.equal(await run("document.querySelector('[name=end]').value"),'11:00')
    await close()
    drag(offset+120,60)
    await wait("document.querySelector('[name=start]')?.value==='11:30'")
    await close()
    await run("document.querySelector('.tg-card').focus()")
    win.webContents.sendInputEvent({type:'keyDown',keyCode:'Down'})
    win.webContents.sendInputEvent({type:'keyUp',keyCode:'Down'})
    await wait("document.querySelector('[name=start]')?.value==='10:00'")
    await close()
    const x=xy.x,y=xy.y+offset+120
    win.webContents.sendInputEvent({type:'mouseDown',x,y,button:'left',clickCount:1})
    win.webContents.sendInputEvent({type:'mouseMove',x,y:y+45,modifiers:['leftButtonDown']})
    await wait("!!document.querySelector('.te-preview:not([hidden])')")
    win.webContents.sendInputEvent({type:'keyDown',keyCode:'Escape'})
    win.webContents.sendInputEvent({type:'keyUp',keyCode:'Escape'})
    win.webContents.sendInputEvent({type:'mouseUp',x,y:y+45,button:'left',clickCount:1})
    await wait("!document.querySelector('.te-preview')")
    assert.equal(await run("document.querySelectorAll('aside button').length"),total)
    console.log('PASS: offscreen move, undo/redo, resize both ends and cancel new selection')
  }
  await run(`window.fill=(selector,value)=>{
    const el=document.querySelector(selector)
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el),'value').set.call(el,value)
    el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}))
  };document.querySelector('header button:last-child').click()`)
  await wait("!!document.querySelector('dialog[open] input')")
  await run("fill('dialog input','TE6 Test')")
  const click=selector=>run(`document.querySelector('${selector}').click()`)
  const fill=(name,value)=>run(`fill('[name=${name}]','${value}')`)
  await click('[name=ddl]')
  await wait("document.querySelector('.te-deadline')?.textContent.includes('24:00')")
  await fill('availability','busy')
  await wait("document.querySelector('fieldset small').textContent.includes('全天忙碌')")
  await fill('start','09:00')
  assert.equal(await run("document.querySelector('[name=availability]').disabled"),true)
  await wait("document.querySelector('.te-deadline')?.textContent.includes('09:00')")
  await fill('end','11:15')
  await wait("document.querySelector('.te-deadline')?.textContent.includes('11:15')")
  await wait("document.querySelector('.te-notice')?.textContent.includes('项目周会')")
  await click('.te-kinds button:last-child')
  {
    const [theme,mode,width]=narrow?['modern','dark',540]:['slate','light',1210]
    assert.equal(await run('innerWidth<=560'),narrow)
    await run(`Object.assign(document.documentElement.dataset,{theme:'${theme}',colorMode:'${mode}'});true`)
    await wait(`Math.abs(innerWidth-${win.getContentSize()[0]})<=2 && document.querySelector('dialog').scrollWidth<=document.querySelector('dialog').clientWidth`)
    await run("new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))")
    await new Promise(r=>setTimeout(r,500))
    const shot=await new Promise(resolve=>{
      win.webContents.once('paint',(_,rect,image)=>resolve(image))
      win.webContents.invalidate()
    })
    require('node:fs').writeFileSync(require('node:path').resolve(__dirname,'../../build/te6/'+theme+'.png'),
      shot.resize({width:Math.min(width,1000)}).toPNG())
  }
  await run("document.querySelector('[type=submit]').click()")
  await wait("[...document.querySelectorAll('aside button')].some(b=>b.textContent==='TE6 Test')")
  await run("[...document.querySelectorAll('aside button')].find(b=>b.textContent.startsWith('TE6 ')).click()")
  await wait("document.querySelector('dialog input')?.value==='TE6 Test'")
  await wait("document.querySelector('.te-deadline')?.textContent.includes('11:15')")
  await fill('end','')
  await fill('start','')
  await fill('availability','busy')
  await wait("document.querySelector('.te-deadline')?.textContent.includes('24:00')")
  await click('.te-toggle input')
  await fill('cutoff','18:05')
  await run("fill('dialog input','TE6 All Day')")
  await run("document.querySelector('[type=submit]').click()")
  await wait("[...document.querySelectorAll('aside button')].some(b=>b.textContent==='TE6 All Day')")
  await run("[...document.querySelectorAll('aside button')].find(b=>b.textContent.startsWith('TE6 ')).click()")
  await wait("document.querySelector('[name=cutoff]')?.value==='18:05'")
  assert.equal(await run("document.querySelectorAll('aside button').length"),total+1)
  assert.equal(await run("document.querySelector('.te-kinds button:last-child').getAttribute('aria-pressed')==='true'"),true)
  console.log('PASS: native create, verified read, timed -> allDay, linked deadline, stable event count')
}
