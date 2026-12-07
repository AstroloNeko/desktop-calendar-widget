const {spawn} = require('node:child_process')
const {createInterface} = require('node:readline')

function reserveApplication(executable, onLost) {
  const child = spawn(executable, ['--instance-guard'], {windowsHide:true, stdio:['pipe','pipe','ignore']})
  const lines = createInterface({input:child.stdout})
  let ready = false
  let releasing = false
  const closed = new Promise(done => child.once('close', () => done()))
  return new Promise((resolve,reject)=>{
    const timer = setTimeout(()=>{reject(new Error('月历实例保护启动超时。'));child.kill()},10000)
    child.once('error',error=>{clearTimeout(timer);reject(error)})
    child.once('close',()=>{
      clearTimeout(timer)
      lines.close()
      if (!ready) reject(new Error('无法取得月历实例保护。'))
      else if (!releasing) onLost()
    })
    lines.once('line',line=>{
      clearTimeout(timer)
      try {
        const message = JSON.parse(line)
        if (message.ready !== true) throw new Error(message.error || '无法取得月历实例保护。')
        ready = true
        resolve(()=>{
          if (child.exitCode !== null) return Promise.resolve()
          releasing = true
          child.stdin.end()
          return closed
        })
      } catch(error) {
        child.stdin.end()
        reject(error)
      }
    })
    child.stdin.on('error',()=>{}) // Child exit is handled by close.
  })
}

module.exports = {reserveApplication}
