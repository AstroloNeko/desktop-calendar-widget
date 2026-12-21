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
  await fill('start','09:00')
  await wait("document.querySelector('.te-deadline')?.textContent.includes('09:00')")
  await fill('end','11:15')
  await wait("document.querySelector('.te-deadline')?.textContent.includes('11:15')")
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
  await wait("document.querySelector('aside button')?.textContent==='TE6 Test'")
  await run("document.querySelector('aside button').click()")
  await wait("document.querySelector('dialog input')?.value==='TE6 Test'")
  await wait("document.querySelector('.te-deadline')?.textContent.includes('11:15')")
  await click('[name=all]')
  await wait("document.querySelector('.te-deadline')?.textContent.includes('24:00')")
  await click('.te-toggle input')
  await fill('cutoff','18:05')
  await run("fill('dialog input','TE6 All Day')")
  await run("document.querySelector('[type=submit]').click()")
  await wait("document.querySelector('.tg-chip')?.textContent.includes('TE6 All Day')")
  await run("document.querySelector('aside button').click()")
  await wait("document.querySelector('[name=cutoff]')?.value==='18:05'")
  assert.equal(await run("document.querySelectorAll('aside button').length"),1)
  assert.equal(await run("document.querySelector('.te-kinds button:last-child').getAttribute('aria-pressed')==='true'"),true)
  console.log('PASS: native create, verified read, timed -> allDay, linked deadline, stable event count')
}
