/** Isolated headless production React benchmark. CDP transport substitutes for Electron preload. */
import {spawn,execFileSync} from 'node:child_process'
import fs from 'node:fs/promises'
import path from 'node:path'
import os from 'node:os'
import http from 'node:http'
import {once} from 'node:events'
import assert from 'node:assert/strict'
import {Bridge} from '../bridge.js'

const cwd=import.meta.dirname
const dist=process.env.PERF002_RENDERER_DIR || path.join(cwd,'dist')
const pause=ms=>new Promise(r=>setTimeout(r,ms))
const chrome=process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const python=process.env.SHELL_LAB_PYTHON || 'python.exe'
async function one(count){
  const compact=process.argv.includes('--compact')
  const editor=process.argv.includes('--editor')
  const chat=process.argv.includes('--chat')
  const settings=process.argv.includes('--settings')
  const globalView=settings || chat || editor || process.argv.includes('--global')
  const dir=await fs.mkdtemp(path.join(os.tmpdir(),'render-bench-'))
  const bridge=new Bridge(path.join(dir,'bridge-profile'),{python,timeout:60000,agentFixture:chat})
  const calls=[]
  const staticFiles=new Map()
  for(const name of ['index.html',...(await fs.readdir(path.join(dist,'assets'))).map(n=>'assets/'+n)])
    staticFiles.set('/'+name,await fs.readFile(path.join(dist,name)))
  const server=http.createServer((req,res)=>{
    const data=staticFiles.get(req.url)
    res.writeHead(data?200:404,{'Content-Type':req.url.endsWith('.js')?'text/javascript':req.url.endsWith('.css')?'text/css':'text/html'})
    res.end(data)
  })
  let child,ws,send,closed,connecting
  try{
    execFileSync(python,['-I','-B',path.join(cwd,'seed.py'),String(count),'--temporary-parent',dir],{windowsHide:true})
    server.listen(0,'127.0.0.1');await once(server,'listening')
    const profile=path.join(dir,'browser')
    child=spawn(chrome,['--headless','--no-first-run','--disable-extensions','--disable-background-networking',
      '--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{windowsHide:true,stdio:'ignore'})
    closed=once(child,'close')
    let port
    for(let n=0;n<150&&!port;n++){
      try{port=Number((await fs.readFile(path.join(profile,'DevToolsActivePort'),'utf8')).split('\n')[0])}catch{await pause(100)}
    }
    assert.ok(port,'Headless DevTools port missing')
    const targets=await (await fetch('http://127.0.0.1:'+port+'/json/list')).json()
    ws=new WebSocket(targets.find(t=>t.type==='page').webSocketDebuggerUrl)
    await once(ws,'open')
    let serial=0
    const pending=new Map()
    send=(method,params={})=>new Promise((resolve,reject)=>{
      pending.set(++serial,{resolve,reject});ws.send(JSON.stringify({id:serial,method,params}))
    })
    const evaluate=async expression=>{
      const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true})
      if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text)
      return r.result.value
    }
    ws.addEventListener('message',async e=>{
      const msg=JSON.parse(e.data)
      if(msg.id){const p=pending.get(msg.id);pending.delete(msg.id);if(p)(msg.error?p.reject:p.resolve)(msg.error||msg.result);return}
      if(msg.method!=='Runtime.bindingCalled')return
      const {id,method,p}=JSON.parse(msg.params.payload)
      if(editor||chat||settings||compact)calls.push(method)
      let result,error
      try{
        if(method==='connect')result=bridge.online?bridge.hello:await (connecting??=bridge.start().finally(()=>{connecting=null}))
        else if(method==='resources')result={electron:[],python:await bridge.request('resources'),wire:{...bridge.wire}}
        else if((settings||compact)&&['settingsState','appearanceState','saveAppearance','saveReminders','holidayLabels','commandSearch'].includes(method))result=await bridge.request(method,p)
        else if(chat&&['agentNew','agentSend','agentState'].includes(method))result=await bridge.request(method,p)
        else if(['renderMonth','renderEvent','edit','create','delete','undo','compactInfo','workspace','workspaceState','setDisplay','setSidebar','editorRead','previewSchedule','commitSchedule','bulkEvents','saveEvent','redo'].includes(method))result=await bridge.request(method,p)
        else throw Error('unsupported')
      }catch(e){error=String(e)}
      await evaluate('reply('+JSON.stringify({id,result,error})+')')
    })
    bridge.on('change',data=>void evaluate('change('+JSON.stringify(data)+')'))
    await send('Runtime.enable');await send('Page.enable');await send('Runtime.addBinding',{name:'rpc'})
    await send('Page.addScriptToEvaluateOnNewDocument',{source:`
      let serial=0, pending=new Map(), subscribers=new Set()
      window.reply=({id,result,error})=>{let p=pending.get(id);pending.delete(id);error?p.reject(Error(error)):p.resolve(result)}
      window.change=c=>subscribers.forEach(f=>f(c))
      window.bridge={fixtureDate:'2026-08-01',changed:f=>{subscribers.add(f);return ()=>subscribers.delete(f)},offline:()=>()=>{}}
      for(const method of ['connect','renderMonth','renderEvent','edit','create','delete','undo','resources','compactInfo','workspace','workspaceState','setDisplay','setSidebar','editorRead','previewSchedule','commitSchedule','bulkEvents','saveEvent','redo'])
        bridge[method]=p=>new Promise((resolve,reject)=>{pending.set(++serial,{resolve,reject});rpc(JSON.stringify({id:serial,method,p}))})
    `})
    if(editor)await send('Page.addScriptToEvaluateOnNewDocument',{source:`
      window.calendarMemos={memoState:async()=>({session:'lab',epoch:'test',revision:0,items:[]})}
    `})
    if(settings||compact){
      await send('Page.addScriptToEvaluateOnNewDocument',{source:`
        const appearanceListeners=new Set(),remoteListeners=new Set(),systemColorListeners=new Set()
        let systemColor='light'
        window.calendarSettings={
          onAppearance:f=>{appearanceListeners.add(f);return ()=>appearanceListeners.delete(f)},
          onRemote:f=>{remoteListeners.add(f);return ()=>remoteListeners.delete(f)},
          systemColorMode:()=>systemColor,
          onSystemColorMode:f=>{systemColorListeners.add(f);return ()=>systemColorListeners.delete(f)}
        }
        for(const method of ['settingsState','appearanceState','saveAppearance','saveReminders','holidayLabels','commandSearch']){
          const call=p=>new Promise((resolve,reject)=>{pending.set(++serial,{resolve,reject});rpc(JSON.stringify({id:serial,method,p:p||{}}))})
          if(method==='commandSearch')window.bridge[method]=call
          else if(method==='saveAppearance')window.calendarSettings[method]=async p=>{
            const state=await call(p);appearanceListeners.forEach(f=>f(state.appearance));return state
          }
          else window.calendarSettings[method]=call
        }
        window.setMockSystemColor=mode=>{systemColor=mode;systemColorListeners.forEach(fn=>fn(mode))}
        window.remoteUpdate=()=>remoteListeners.forEach(fn=>fn({status:'离线检查完成'}))
        window.listenerSizes=()=>[appearanceListeners.size,remoteListeners.size,systemColorListeners.size]
      `})
    }
    if(chat){
      bridge.on('agent',()=>void evaluate('agentChanged()'))
      await send('Page.addScriptToEvaluateOnNewDocument',{source:`
        sessionStorage.setItem('global.sidebarTab','chat')
        const agentListeners=new Set()
        window.agentChanged=()=>agentListeners.forEach(f=>f())
        window.agentListenerCount=()=>agentListeners.size
        window.calendarAgent={standalone:false,changed:f=>{agentListeners.add(f);return ()=>agentListeners.delete(f)}}
        for(const method of ['agentState','agentNew','agentSend'])calendarAgent[method]=p=>new Promise((resolve,reject)=>{
          pending.set(++serial,{resolve,reject});rpc(JSON.stringify({id:serial,method,p}))})
      `})
    }
    if(compact){
      await send('Emulation.setDeviceMetricsOverride',{width:372,height:560,deviceScaleFactor:1.5,mobile:false})
      await send('Page.addScriptToEvaluateOnNewDocument',{source:'window.compactShell={act(){},onLayer(){return ()=>{}}}'})
    }
    if(globalView){
      await send('Emulation.setDeviceMetricsOverride',{width:1100,height:720,deviceScaleFactor:1,mobile:false})
      await send('Page.addScriptToEvaluateOnNewDocument',{source:`
        localStorage.setItem('compact.theme','slate')
        const visibilityListeners=new Set()
        window.toggleVisible=value=>visibilityListeners.forEach(f=>f(value))
        window.calendarHost={mode:'global',active:async()=>true,onActive(f){visibilityListeners.add(f);return ()=>visibilityListeners.delete(f)}}
        window.compactShell={act(){},onLayer(){return ()=>{}}}
        window.listenerCount=()=>subscribers.size`})
    }
    await send('Page.navigate',{url:'http://127.0.0.1:'+server.address().port+'/index.html'})
    async function until(expr,ms=60000){
      const start=Date.now()
      while(Date.now()-start<ms){if(await evaluate(expr))return;await pause(100)}
      throw Error('Timed out: '+expr+' '+await evaluate('document.body.innerText.slice(-500)'))
    }
    async function checkMonthSlide(){
      const heading=()=>evaluate("document.querySelector('h1').textContent")
      const original=await heading()
      const start=calls.length
      for(const [dir,label] of [['next',compact?'下个月':'下月'],['prev',compact?'上个月':'上月']]){
        await evaluate(`document.querySelector('button[aria-label="${label}"]').click()`)
        await until(`document.documentElement.dataset.scene==='month-${dir}'&&document.getAnimations().some(a=>a.animationName==='page-enter')`,2500)
        const sample=await evaluate(`(()=>{
          const names=document.getAnimations().map(a=>a.animationName)
          return [names.filter(n=>n==='page-enter').length,names.filter(n=>n==='page-leave').length,
            getComputedStyle(document.documentElement).getPropertyValue('--page-offset').trim(),document.querySelectorAll('.day').length]
        })()`)
        // Compact trims the last week in September 2026. Global keeps its full projection.
        assert.deepEqual(sample,[2,2,dir==='next'?'100%':'-100%',compact&&dir==='next'?35:42])
        await until('!document.documentElement.dataset.scene',2000)
        assert.equal(await evaluate("getComputedStyle(document.querySelector('h1')).animationName"),'none')
        assert.equal((await heading())===original,dir==='prev')
      }
      assert.equal(calls.slice(start).filter(x=>x==='renderMonth').length,2)
    }
    async function checkCompletion(){
      const selector='.agenda article[data-entity=event][data-done=false]'
      await until(`!!document.querySelector("${selector}")`,4000)
      const id=await evaluate(`document.querySelector("${selector}").dataset.record`)
      const nextTop=()=>evaluate(`document.querySelector('.agenda article')?.getBoundingClientRect().top`)
      const before=await evaluate(`document.querySelector("${selector}").nextElementSibling?.getBoundingClientRect().top`)
      const start=calls.length
      await evaluate(`document.querySelector("${selector} .agenda-check").click()`)
      await until("!!document.querySelector('.done-flight')",4000)
      assert.ok(await evaluate("document.querySelector('.done-flight').getAnimations()[0].effect.getTiming().duration>600"))
      assert.ok(await evaluate("document.querySelector('.done-flight i').getAnimations()[0].effect.getTiming().duration<180"))
      await pause(400)
      if(before){
        const during=await nextTop()
        assert.ok(Math.abs(during-before)<2,`row moved before collection finished: ${before} -> ${during}`)
      }
      await until("!document.querySelector('.done-flight')",3000)
      if(compact)await evaluate("document.querySelector('.completed-tab').click()")
      const restore=`.done-grid [data-record="${id}"] [role=checkbox]`
      await until(`!!document.querySelector('${restore}')`,4000)
      await until("!document.querySelector('.done-flight')",3000)
      await evaluate(`document.querySelector('${restore}').click()`)
      await until(`!document.querySelector('${restore}')`,4000)
      if(compact)await evaluate("document.querySelector('.agenda-tab').click()")
      await until(`!!document.querySelector('.agenda [data-record="${id}"][data-done=false]')`,4000)
      assert.equal(calls.slice(start).filter(x=>x==='bulkEvents').length,2)
      assert.equal(calls.slice(start).includes('renderMonth'),false)
    }
    // Start another completion during the first flight, then undo from the
    // shelf while the second flight is still active. Never replay a request.
    async function checkRapidCompletion(){
      const ids=await evaluate(`Array.from(document.querySelectorAll('.agenda article[data-entity=event][data-done=false]'),e=>e.dataset.record).slice(0,2)`)
      assert.equal(ids.length,2)
      const start=calls.length
      const row=id=>'.agenda article[data-record="'+id+'"] .agenda-check'
      const entry=id=>'.done-grid [data-record="'+id+'"] [role=checkbox]'
      for(const id of ids){
        await evaluate(`document.querySelector('${row(id)}').click()`)
        await until(`!!document.querySelector('${entry(id)}') && document.querySelectorAll('.done-flight').length===1`,2000)
      }
      for(const id of ids.reverse()){
        await evaluate(`document.querySelector('${entry(id)}').click()`)
        await until(`!!document.querySelector('${row(id)}')&&!document.querySelector('.done-flight')`,2000)
      }
      assert.equal(calls.slice(start).filter(m=>m==='bulkEvents').length,4)
      assert.equal(calls.slice(start).includes('renderMonth'),false)
    }
    if(globalView){
      const frame=()=>evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))")
      const press=label=>evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==="+JSON.stringify(label)+").click()")
      await until("document.querySelectorAll('.axis-row').length>0")
      const timelineRows=await evaluate("document.querySelectorAll('.axis-row').length")
      assert.ok(timelineRows<=32)
      if(settings){
        await press('设置');await until("!!document.querySelector('dialog select[name=appearance_mode]')")
        assert.equal(await evaluate("document.querySelector('dialog select[name=compact_density]')?.value"),'compact')
        assert.equal(await evaluate("document.documentElement.dataset.density"),undefined)
        await evaluate("window.calendarMutations=0;window.observer=new MutationObserver(rs=>calendarMutations+=rs.length);observer.observe(document.querySelector('.work-center'),{subtree:true,childList:true,characterData:true,attributes:true});true")
        const base=calls.length
        await evaluate("(()=>{const s=document.querySelector('dialog select[name=compact_density]');Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(s,'standard');s.dispatchEvent(new Event('change',{bubbles:true}))})()")
        await until("document.querySelector('dialog select[name=compact_density]')?.value==='standard'")
        assert.equal(await evaluate("document.documentElement.dataset.density"),undefined)
        assert.equal((await bridge.request('appearanceState')).compact_density,'standard')
        await evaluate("(()=>{const s=document.querySelector('dialog select[name=compact_density]');Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(s,'spacious');s.dispatchEvent(new Event('change',{bubbles:true}))})()")
        await until("document.querySelector('dialog select[name=compact_density]')?.value==='spacious'")
        await evaluate("(()=>{const s=document.querySelector('dialog select[name=appearance_mode]');Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(s,'dark');s.dispatchEvent(new Event('change',{bubbles:true}))})()")
        await until("document.documentElement.dataset.colorMode==='dark'")
        await evaluate("(()=>{const s=document.querySelector('dialog select[name=appearance_mode]');Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(s,'system');s.dispatchEvent(new Event('change',{bubbles:true}))})()")
        await until("document.querySelector('dialog select[name=appearance_mode]')?.value==='system' && document.documentElement.dataset.colorMode==='light'")
        await evaluate("setMockSystemColor('dark');true")
        await until("document.documentElement.dataset.colorMode==='dark'")
        await evaluate("setMockSystemColor('light');true")
        await until("document.documentElement.dataset.colorMode==='light'")
        await press('远程');await until('listenerSizes()[1]===1')
        await frame()
        await evaluate('remoteUpdate()');await frame()
        await press('提醒');await until("!!document.querySelector('input[name=time]')")
        await evaluate("document.querySelector('input[name=time]').value='11:22';document.querySelector('dialog form').requestSubmit()")
        await until("document.querySelector('dialog output')?.textContent==='已保存'")
        const changed=await bridge.request('settingsState')
        assert.equal(changed.reminders.time,'11:22')
        await frame()
        const requests=calls.slice(base).filter(x=>['workspace','renderMonth','renderEvent','workspaceState'].includes(x))
        assert.deepEqual(requests,[])
        assert.equal(await evaluate('observer.disconnect();calendarMutations'),0)
        await press('关闭')
        await press('搜索 / 命令');await until("!![...document.querySelectorAll('dialog button')].find(b=>b.textContent.includes('跳转到今天'))")
        await evaluate(`window.realSearch=bridge.commandSearch;window.releaseOld=null;
          bridge.commandSearch=p=>p.text==='older'?new Promise(r=>{window.releaseOld=r}):realSearch(p);
          window.searchFor=text=>{const input=document.querySelector('dialog input');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,text);input.dispatchEvent(new Event('input',{bubbles:true}))};
          searchFor('older');true`)
        await until("typeof releaseOld==='function'")
        await evaluate("searchFor('timeline');true")
        await until("document.querySelector('dialog').textContent.includes('打开任务时间轴')")
        const cursor=(await bridge.request('health')).cursor
        await evaluate("releaseOld("+JSON.stringify({cursor,more:false,rows:[{kind:'command',id:'new',title:'迟到的旧结果',date:''}]})+");true")
        await frame();assert.equal(await evaluate("document.querySelector('dialog').textContent.includes('迟到的旧结果')"),false)
        await press('关闭');await evaluate('toggleVisible(false)');await until('listenerSizes().every(n=>n===0) && listenerCount()===0')
        console.log(JSON.stringify({count,timelineRows,calendarRequests:0,calendarMutations:0,staleSearchIgnored:true,hiddenListeners:0}))
        return
      }
      if(chat){
        await until("agentListenerCount()===1 && !!document.querySelector('.agent-chat textarea:enabled')")
        for(const [index,scene] of [[0,'to-day'],[1,'to-chat']]){
          await evaluate(`document.querySelectorAll('.side-tabs button')[${index}].click()`)
          await until(`document.documentElement.dataset.scene==='${scene}'&&document.getAnimations().some(a=>a.animationName==='page-enter')`)
          await until(`!document.documentElement.dataset.scene&&agentListenerCount()===${index}`)
        }
        await until("!!document.querySelector('.agent-chat textarea:enabled')")
        await evaluate("window.calendarMutations=0;window.observer=new MutationObserver(rs=>calendarMutations+=rs.length);observer.observe(document.querySelector('.work-center'),{subtree:true,childList:true,characterData:true,attributes:true});true")
        const base=calls.length
        const snapshot=await bridge.request('agentState',{sid:'latest',page:'0'})
        const response=await bridge.request('agentSend',{sid:snapshot.sid,version:snapshot.version,request:'chat-layout-query',message:'查询今天的事项'})
        assert.ok(!response.errorCode,JSON.stringify(response))
        await until("document.querySelectorAll('.agent-log article').length===2")
        const observers=await evaluate("observer.disconnect();calendarMutations")
        assert.equal(observers,0)
        assert.deepEqual(calls.slice(base).filter(m=>!m.startsWith('agent')),[])
        await evaluate('toggleVisible(false)')
        await until('agentListenerCount()===0 && listenerCount()===0')
        console.log(JSON.stringify({count,timelineRows,calendarMutations:observers,calendarRequests:0,messages:2,hiddenChatListeners:0}))
        return
      }
      await press('月度排期');await until("!!document.querySelector('.flow-block')")
      if(editor){
        const open=()=>press('完整新增')
        await open();await until("!!document.querySelector('dialog[open] textarea')")
        await press('关闭');await until("!document.querySelector('dialog')")
        const gesture=async(cancel,resize=false)=>{
          const {x,y,to}=await evaluate(`(()=>{
            const el=[...document.querySelectorAll('.flow-block')].find(el=>{
              const box=el.getBoundingClientRect(),week=el.closest('.flow-week').getBoundingClientRect()
              return (!${resize}||el.dataset.end==='true') && box.width>12 && box.right <week.right-week.width/7
            })
            el.scrollIntoView({block:'center'})
            const box=el.getBoundingClientRect(),week=el.closest('.flow-week').getBoundingClientRect()
            const x=${resize}?box.right-3:box.x+box.width/2
            return {x,y:box.y+box.height/2,to:x+week.width/7}
          })()`)
          await frame()
          const start=calls.length
          await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',buttons:1,clickCount:1})
          for(let i=1;i<=16;i++)await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:x+(to-x)*i/16,y,buttons:1})
          await frame();assert.equal(calls.length,start)
          assert.ok(await evaluate("!!document.querySelector('[data-preview]')"),"Missing preview on "+await evaluate("document.elementFromPoint("+x+","+y+")?.outerHTML"))
          assert.ok(await evaluate("!!document.querySelector('.schedule-ghost[data-preview]') && !!document.querySelector('[data-drop-target]') && !!document.querySelector('[data-lifted]')"))
          assert.ok(await evaluate(`(()=>{
            const card=document.querySelector('.schedule-ghost[data-preview]')
            const animation=card.getAnimations()[0]
            if(!animation)return false
            animation.pause()
            const center=t=>{animation.currentTime=t;const r=card.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]}
            const first=center(0),last=center(300)
            animation.play()
            return Math.hypot(first[0]-last[0],first[1]-last[1])<1
          })()`),'lift shifted the pointer anchor')
          if(resize)assert.ok(await evaluate("document.querySelector('.schedule-ghost[data-preview]').offsetWidth > document.querySelector('[data-lifted]').offsetWidth"))
          if(cancel)await evaluate("window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))")
          await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:to,y,button:'left',clickCount:1})
          await frame()
          assert.equal(await evaluate("document.querySelectorAll('[data-drop-target],[data-lifted],.schedule-ghost[data-preview]').length"),0)
          if(cancel)assert.equal(calls.length,start)
          else {
            for(let n=0;n<100&&!calls.slice(start).includes('renderEvent');n++)await pause(30)
            for(const name of ['previewSchedule','commitSchedule','renderEvent'])
              assert.equal(calls.slice(start).filter(x=>x===name).length,1,name)
            assert.equal(calls.slice(start).includes('renderMonth'),false)
          }
        }
        const scene=async(action,name)=>{
          await action()
          await until(`document.getAnimations().some(a=>a.animationName==='${name}')`,2000)
          await until('!document.documentElement.dataset.scene',2000)
        }
        const side=()=>evaluate("document.querySelector('.side-toggle-btn').click()")
        await until('!document.documentElement.dataset.scene',2000)
        await press('月历')
        await until("document.getAnimations().some(a=>a.animationName==='page-leave')",2000)
        const timing=await evaluate(`(()=>{
          const page=document.getAnimations().find(a=>a.animationName==='page-enter')
          const slider=document.querySelector('.view-switch .selection-slide')?.getAnimations()[0]
          return [page?.effect.getTiming().duration,slider?.effect.getTiming().duration,
            Math.abs(page?.currentTime-slider?.currentTime)]
        })()`)
        assert.deepEqual(timing.slice(0,2),[165,660])
        assert.ok(timing[2]<=34,'page and slider clocks diverged: '+timing[2])
        await press('月度排期')
        assert.ok(await evaluate("parseFloat(document.documentElement.style.getPropertyValue('--page-delay'))<0"))
        await until("!!document.querySelector('.flow-block')&&!document.documentElement.dataset.scene",3000)
        await scene(()=>press('月历'),'page-leave')
        await checkMonthSlide()
        const titleBox=()=>evaluate(`(()=>{
          const h=document.querySelector('.month-trigger-btn h1'),s=getComputedStyle(h)
          return [h.offsetWidth,h.offsetHeight,s.fontSize,s.fontWeight,h.scrollWidth<=h.clientWidth]
        })()`)
        const title=await titleBox()
        assert.ok(title.at(-1))
        for(const month of ['2026-12','2027-01','2026-08']){
          await scene(()=>evaluate(`(()=>{
            const input=document.querySelector('.month-picker')
            Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,'${month}')
            input.dispatchEvent(new Event('input',{bubbles:true}))
          })()`),'page-enter')
          assert.equal(await evaluate("document.querySelector('.month-trigger-btn h1').textContent"),month.slice(0,4)+'年 '+Number(month.slice(5))+'月')
          assert.deepEqual(await titleBox(),title)
        }
        await scene(()=>press('时间轴'),'page-enter')
        await scene(()=>press('月度排期'),'page-leave')
        const left=()=>evaluate("document.querySelector('.cat-toggle-btn').click()")
        await scene(left,'panel-out')
        await scene(left,'panel-in')
        for(const expand of [true,false]){
          await evaluate("document.querySelector('.memo-head-toggle').click()")
          await until(`document.querySelector('.memo-panel[data-expanded="${expand}"]')?.getAnimations().length>0`)
          await until("!document.querySelector('.memo-panel').getAnimations().length")
        }
        await scene(side,'panel-out')
        await side()
        await until("document.getAnimations().some(a=>a.animationName==='panel-in')",2000)
        await evaluate("document.querySelector('.quick-add-global input').focus()")
        await send('Input.insertText',{text:'初'})
        await until('!document.documentElement.dataset.scene',2000)
        assert.equal(await evaluate("document.querySelector('.quick-add-global input').value"),'初')
        await checkCompletion()
        if(count===300)await checkRapidCompletion()
        await gesture(true,true);await gesture(true);await gesture(false)
        await until("!document.querySelector('.schedule-ghost')")
        await evaluate('toggleVisible(false)');await until("listenerCount()===0 && !document.querySelector('dialog')")
        console.log(JSON.stringify({count,pointerMovesPerGesture:16,moveIPC:0,cancelIPC:0,releasePreviews:1,releaseCommits:1,eventPatches:1,monthReloads:0,hiddenSubscribers:0}))
        return
      }
      // Measure steady Flow selection independently of the page transition.
      await until('!document.documentElement.dataset.scene',2000)
      const snapshot=bridge.wire.requests
      const times=[]
      for(let i=0;i<10;i++){
        const start=performance.now()
        await evaluate("document.querySelectorAll('.flow-block')["+i+"%document.querySelectorAll('.flow-block').length].click()")
        await frame();times.push(performance.now()-start)
      }
      assert.equal(bridge.wire.requests,snapshot)
      assert.ok(await evaluate("!!document.querySelector('.selected-item')"))
      await send('Emulation.setDeviceMetricsOverride',{width:1040,height:700,deviceScaleFactor:1,mobile:false})
      await frame();assert.equal(bridge.wire.requests,snapshot)
      const {x,y,target}=await evaluate("(()=>{const el=document.querySelector('.splitter');el.scrollIntoView({block:'nearest'});const r=el.getBoundingClientRect(),x=r.x+r.width/2,y=Math.max(0,r.y)+8;return {x,y,target:document.elementFromPoint(x,y)?.className}})()")
      assert.equal(target,'splitter')
      await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',buttons:1,clickCount:1})
      for(let i=1;i<=8;i++)await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:x-i*4,y,buttons:1})
      await frame();assert.equal(bridge.wire.requests,snapshot)
      await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:x-32,y,button:'left',clickCount:1})
      await pause(150);await frame();assert.equal(bridge.wire.requests,snapshot+1)
      assert.ok(await evaluate("Number(document.querySelector('.splitter').ariaValueNow)>280"))
      await press('月历');await until("document.querySelectorAll('.day').length===42");await pause(150)
      const before=bridge.wire.requests
      await evaluate("window.originalCells=[...document.querySelectorAll('.day')];window.changedCells=0;window.cellObserver=new MutationObserver(rs=>{changedCells+=rs.length});cellObserver.observe(document.querySelector('.grid'),{subtree:true,attributes:true,attributeFilter:['aria-pressed']});true")
      const initialDay=await evaluate("originalCells.findIndex(el=>el.getAttribute('aria-pressed')==='true')")
      for(let i=1;i<=10;i++){await evaluate("originalCells["+((initialDay+i)%42)+"].click()");await frame()}
      assert.equal(bridge.wire.requests,before)
      assert.ok(await evaluate("cellObserver.disconnect();originalCells.every((el,i)=>el===document.querySelectorAll('.day')[i]) && changedCells===20"))
      const pid=bridge.child.pid
      for(let i=0;i<3;i++){
        await evaluate('toggleVisible(false)');await until('listenerCount()===0')
        await evaluate('toggleVisible(true)');await until("document.querySelectorAll('.day').length===42 && listenerCount()===1")
      }
      assert.equal(bridge.child.pid,pid)
      times.sort((a,b)=>a-b)
      console.log(JSON.stringify({count,timelineRows,flowClicks:10,clickSamplesMs:times,clickP50Ms:times[4],clickP95Ms:times[9],
        clickQueries:0,resizeQueries:0,dragQueries:0,releasePreferenceWrites:1,dayQueries:0,visibilityCycles:3}))
      return
    }
    await until("document.querySelectorAll('.day').length===42")
    if(compact){
      const theme=()=>evaluate("getComputedStyle(document.querySelector('main')).getPropertyValue('--accent').trim()")
      const DENSITIES=[['compact',372],['standard',420],['spacious',460]]
      const checkSize=async (width,height)=>{
        for(const scale of [1,1.5,2]){
          await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:scale,mobile:false})
          const layout=await evaluate(`(()=>{
            const root=document.documentElement
            const toggle=document.querySelector('.agenda-toggle').getBoundingClientRect()
            const tab=document.querySelector('.completed-tab')?.getBoundingClientRect()
            const add=document.querySelector('.agenda-full-add').getBoundingClientRect()
            return {inner:innerWidth,width:root.scrollWidth,height:root.scrollHeight,bottom:toggle.bottom,overlap:!!tab&&tab.right>add.left+1}
          })()`)
          assert.ok(!layout.overlap && layout.inner===width && layout.width<=width && layout.height<=height && layout.bottom<=height,
            JSON.stringify({width,height,scale,layout}))
        }
      }
      const setDensity=async target=>{
        const beforeCalendarCalls=calls.filter(m=>['renderMonth','renderEvent','compactInfo','workspace'].includes(m)).length
        await evaluate(`(async()=>{
          const s=await window.calendarSettings.settingsState();
          await window.calendarSettings.saveAppearance({version:s.version,payload:JSON.stringify({compact_density:${JSON.stringify(target)}})});
        })()`)
        await until(`document.querySelector('main').dataset.density===${JSON.stringify(target)}`)
        const afterCalendarCalls=calls.filter(m=>['renderMonth','renderEvent','compactInfo','workspace'].includes(m)).length
        assert.equal(afterCalendarCalls,beforeCalendarCalls,`density switch ${target} triggered calendar IPC`)
      }
      assert.equal(await evaluate("document.querySelector('main').dataset.density"),'compact')
      for(const [density,width] of DENSITIES){
        await setDensity(density)
        await checkSize(width,756)
      }
      assert.equal(await theme(),'#4f46e5')
      await evaluate("document.querySelector('.window-menu summary').click(); document.querySelector('.window-menu button').click()")
      await until("document.querySelector('main').dataset.theme==='modern'")
      assert.equal(await theme(),'#4d5bce')
      await evaluate("document.querySelector('.window-menu summary').click();document.querySelector('.agenda-toggle').click()")
      await until("!!document.querySelector('.compact-agenda-card[data-folding=true]')")
      await send('Emulation.setDeviceMetricsOverride',{width:460,height:562,deviceScaleFactor:2,mobile:false})
      const rail=()=>evaluate("document.querySelector('.compact-agenda-card').getBoundingClientRect().height")
      const penultimate=await rail()
      assert.ok(await evaluate("!!document.querySelector('.compact-agenda-body')"))
      await send('Emulation.setDeviceMetricsOverride',{width:460,height:560,deviceScaleFactor:2,mobile:false})
      await until("!document.querySelector('.compact-agenda-body')")
      assert.ok(Math.abs(penultimate-await rail())<=3,'agenda must settle before unmount')
      for(const [density,width] of DENSITIES){
        await setDensity(density)
        await checkSize(width,560)
      }
      assert.ok(await evaluate("!!document.querySelector('form input')"))
      await evaluate("document.querySelector('.agenda-toggle').click()")
      await until("!!document.querySelector('.agenda')")
      await setDensity('compact')
      await checkSize(372,756)
      for(const [index,tab] of ['ddl','habits','done','agenda'].entries()){
        await evaluate("document.querySelector('.agenda-toggle').click()")
        await until("!document.querySelector('.compact-agenda-body')",3000)
        assert.equal(await evaluate("document.querySelectorAll('.agenda-tabs [role=tab]').length"),4)
        assert.ok(await evaluate("document.querySelector('.agenda-toggle').offsetWidth<=24"))
        await evaluate("document.querySelector('.agenda-header').click()")
        assert.equal(await evaluate("document.querySelector('.agenda-toggle').ariaExpanded"),'false')
        await evaluate(`document.querySelectorAll('.agenda-tab')[${(index+1)%4}].click()`)
        await until(`!!document.querySelector('.compact-agenda-card[data-tab="${tab}"][data-open=true] .compact-agenda-body')`,3000)
      }
      await checkCompletion()
      await checkMonthSlide()
      const gridBox=()=>evaluate(`(()=>{
        const grid=document.querySelector('.compact-calendar-card .grid')
        const cells=[...grid.children]
        const box=grid.getBoundingClientRect()
        return [box.height,document.querySelector('.agenda-toggle').getBoundingClientRect().top,
          cells.length,cells.at(-1).ariaLabel.slice(0,10),
          Math.abs(cells.at(-1).getBoundingClientRect().bottom-box.bottom)<1]
      })()`)
      const [height,top]=await gridBox()
      await send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]})
      for(const direction of [1,-1]){
        for(let i=0;i<6;i++){
          const month=direction===1?9+i:13-i
          const iso=month>12?'2027-0'+(month-12):'2026-'+String(month).padStart(2,'0')
          await evaluate(`document.querySelector('button[aria-label="${direction===1?'下个月':'上个月'}"]').click()`)
          await until(`!!document.querySelector('.grid .day[aria-label^="${iso}-01"]')&&!document.documentElement.dataset.scene`)
          if(month===12)assert.deepEqual(await gridBox(),[height,top,35,'2027-01-03',true])
          if(month===14)assert.deepEqual(await gridBox(),[height,top,28,'2027-02-28',true])
          if(month===8)assert.deepEqual(await gridBox(),[height,top,42,'2026-09-06',true])
        }
      }
      await send('Emulation.setEmulatedMedia',{features:[]})
      assert.ok(await evaluate("document.documentElement.scrollWidth<=innerWidth"))
    }else await evaluate(`(()=>{const el=document.querySelector('input[type=month]');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,'2026-08');el.dispatchEvent(new Event('input',{bubbles:true}));el.dispatchEvent(new Event('change',{bubbles:true}))})()`)
    await until("document.querySelector('h1').textContent.includes('08') && document.querySelectorAll('.day').length===42")
    await evaluate("document.querySelector('main > footer button:last-of-type').click()")
    await until("Boolean(document.querySelector('pre'))",120000)
    const report=JSON.parse(await evaluate("document.querySelector('pre').textContent"))
    assert.equal(report.selection.projectionRequests,0)
    assert.equal(report.afterSelection.wire.requests-report.initial.wire.requests,1) // resource sample only
    assert.equal(report.selection.cells,60);assert.equal(report.selection.agenda,30)
    assert.equal(report.editDelta.cells,6);assert.equal(report.editDelta.agenda,6)
    console.log(JSON.stringify({count,...report}))
  }finally{
    if(ws?.readyState===1){ws.send(JSON.stringify({id:100000,method:'Browser.close'}))}
    if(child && child.exitCode===null){const timer=setTimeout(()=>child.kill(),5000);await closed;clearTimeout(timer)}
    ws?.close();await bridge.stop();server.close()
    await fs.rm(dir,{recursive:true,force:true,maxRetries:5,retryDelay:300})
  }
}
const counts=process.argv.slice(2).filter(x=>!['--compact','--global','--editor','--chat','--settings'].includes(x)).map(Number)
for(const count of counts.length?counts:[100,300,1000,10000])await one(count)

