// Matched geometry and foreground. DWM is session-wide; GPU counters are engine peaks, not frame times.
const {app}=require('electron')
const {execFile}=require('node:child_process')
const path=require('node:path')
const {promisify}=require('node:util')
const exec=promisify(execFile)
module.exports=async({wins,show,paint,log,snap,wait,resizeCompact})=>{
  for(const [kind,w] of wins){
    const compact=kind==='compact'
    show(kind,true)
    await wait(1250)
    const start=w.getBounds()
    for(const acrylic of compact?[false,true]:[true,false]){
      const label=kind+(acrylic?'-glass':'-solid')
      await paint(wins,acrylic)
      const state=await snap(w,label)
      if(process.argv.includes('--formal-material')&&
         (state.dom.material!==(acrylic?'frosted':'solid')||state.opacity!==1||state.hr!==0||
          (acrylic?state.backdrop!==3:![0,1].includes(state.backdrop))))throw Error('invalid formal baseline')
      if(!state.dom.ready||!state.focused||(!process.argv.includes('--formal-material')&&state.backdrop!==(acrylic?3:1)))throw Error('invalid baseline')
      const ids=app.getAppMetrics().map(m=>m.pid)
      const python=await exec('powershell.exe',['-NoProfile','-Command',
        `Get-CimInstance Win32_Process -Filter "ParentProcessId=${process.pid}" | Where-Object Name -like 'python*.exe' | Select-Object -ExpandProperty ProcessId`],
        {windowsHide:true,timeout:6000})
      for(const id of python.stdout.trim().split(/\s+/))if(Number(id))ids.push(Number(id))
      log('idle',{label,ids})
      const samples=exec('powershell.exe',['-NoProfile','-File',path.join(__dirname,'gpu.ps1'),
        String(process.pid),[...new Set(ids)].join(',')],{windowsHide:true,timeout:24500}).catch(error=>({error}))
      await wait(9000)
      log('motion',{label})
      let steps=0
      let focusLost=false
      const end=Date.now()+8500
      while(Date.now()<end){
        if(!w.isFocused()){
          focusLost=true
          break
        }
        const d=Math.round(15-15*Math.cos(steps/6))
        if(compact)resizeCompact(w,true,{...start,x:start.x+d})
        else w.setBounds({...start,x:start.x+d,width:start.width-d})
        steps++
        await wait(45)
      }
      log('rest',{label,steps,focus:w.isFocused(),focusLost})
      if(compact)resizeCompact(w,true,start)
      else w.setBounds(start)
      const result=await samples
      if(result.error)throw result.error
      if(focusLost||!w.isFocused())throw Error('invalid focus')
      const rows=result.stdout.trim().split(/\r?\n/).map(JSON.parse)
      if(!rows.some(r=>r.app3d!=null&&r.dwm3d!=null))throw Error('missing GPU counters')
      log('counters',{label,rows})
    }
  }
}
