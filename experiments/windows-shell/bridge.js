const { spawn } = require('node:child_process')
const { EventEmitter } = require('node:events')
const path = require('node:path')
const { existsSync } = require('node:fs')

// Only the source calendar backend needs the pinned IANA data. Keep the
// native probe on its own interpreter so its parent PID check stays valid.
function labPython() {
  if (process.env.SHELL_LAB_PYTHON) return process.env.SHELL_LAB_PYTHON
  const local = path.resolve(__dirname, '../../build/v011-rc-env/Scripts/python.exe')
  return existsSync(local) ? local : 'python.exe'
}

const limit = 1024 * 1024
const writes = new Set(['testDelivery','setDayStatus','cancelSnooze','clearProvider','saveAppearance','saveProvider','saveRemote','saveReminders','remoteBind','retryRemoteSave','remoteUnbind','storageApply','backupTo','agentNew','agentSend','agentSelect','agentConfirm','agentCancel','agentClear','create', 'edit', 'delete', 'undo','redo','saveEvent','saveCategory','saveRoutine','completeRoutine','deleteCategory','deleteRoutine','bulkEvents','commitSchedule'])

for (const method of ['timeEditorSave','timeUndo','timeRedo','timePatch','timeDelete','memoCreate','memoUpdate','memoDelete','saveWeather',
  'toolsGrant','toolsRevoke','toolsAgent','toolsDecision']) writes.add(method)

class Bridge extends EventEmitter {
  constructor(profile, { python, timeout = 10000,
    launch = spawn, agentFixture=false, bundledBackend, product=false, confirmUpgrade, confirmTimeUpgrade } = {}) {
    super()
    this.agentFixture=agentFixture
    this.profile = profile
    this.python = python || (bundledBackend ? undefined : labPython())
    this.bundledBackend = bundledBackend
    this.product = product
    this.confirmUpgrade = confirmUpgrade
    this.confirmTimeUpgrade = confirmTimeUpgrade
    if (product && (!bundledBackend || agentFixture || profile)) throw new Error('invalid_product_backend')
    this.timeout = timeout
    this.launch = launch
    this.pending = new Map()
    this.serial = 0
    this.wire = {requests:0, sent:0, received:0}
  }

  async start() {
    if (this.child) throw new Error('backend_already_started')
    this.closing = false
    const entryArgs = this.bundledBackend ? [] : ['-I', '-B', path.join(__dirname, 'backend.py')]
    const args = this.product ? ['--desktop-stdio'] : [...entryArgs, '--profile', this.profile,...(this.agentFixture?['--agent-fixture']:[])]
    const child = this.launch(this.bundledBackend || this.python, args,
      { windowsHide: true, stdio: ['pipe','pipe','pipe'],
        env: {...process.env, DESKTOP_CALENDAR_BRIEF_ZONE: Intl.DateTimeFormat().resolvedOptions().timeZone} })
    this.child = child
    this.closed = new Promise(resolve => child.once('close', resolve))
    // ID zero belongs to the packaged startup gate only. User consent and a
    // snapshot in progress must never race the ordinary hello timeout.
    let reviewed = false, timeReviewed = false, declined = false
    const admission = this.product && new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(new Error('storage_review_timeout')),Math.max(this.timeout,120000))
      this.pending.set(0,{method:'startup',resolve,reject,timer})
    })
    let buffer = Buffer.alloc(0)
    let diagnostic = ''
    const failed = reason => {
      this.online = false
      for (const [id, entry] of this.pending) {
        clearTimeout(entry.timer)
        entry.reject(new Error(writes.has(entry.method) ? 'execution_uncertain' : reason))
        this.pending.delete(id)
      }
    }
    child.stderr.on('data', chunk => { diagnostic = (diagnostic + chunk.toString()).slice(-2000) })
    child.stdin.on('error', () => failed('pipe_closed'))
    child.on('error', () => failed('spawn_failed'))
    child.once('close', () => {
      failed('backend_exited')
      this.storageReplacementChild = null
      this.child = null
      this.emit('offline', diagnostic.includes('directory_busy') ? 'directory_busy' : 'offline')
    })
    child.stdout.on('data', chunk => {
      this.wire.received += chunk.length
      try {
        buffer = Buffer.concat([buffer, chunk])
        let end
        while ((end = buffer.indexOf(10)) >= 0) {
          if (end > limit) throw new Error('oversize')
          const msg = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(buffer.subarray(0, end)))
          buffer = buffer.subarray(end + 1)
          if (msg.jsonrpc !== '2.0') throw new Error('invalid_protocol')
          if (msg.method === 'storage.review' || msg.method === 'storage.timeReview') {
            const source=msg.params?.source
            const time=msg.method==='storage.timeReview'
            const revision=msg.params?.revision
            if(!this.product || declined || timeReviewed || !this.pending.has(0) || 'id' in msg ||
                typeof source!=='string' || !path.isAbsolute(source) || /[\x00-\x1f]/.test(source) ||
                (time ? !/^calendar-[0-9a-f]{32}\.sqlite3$/.test(path.basename(source)) ||
                        !Number.isSafeInteger(revision) || revision<0
                      : reviewed || path.basename(source)!=='calendar_data.json'))
              throw new Error('invalid_storage_review')
            if(time)timeReviewed=true
            else reviewed=true
            clearTimeout(this.pending.get(0).timer)
            const allow=!this.closing && (time ? this.confirmTimeUpgrade?.(source,revision)
                                             : this.confirmUpgrade?.(source))===true && !this.closing
            if(allow)this.storageReplacementChild=child
            else declined=true
            if(!this.closing)child.stdin.write(!allow?'cancel\n':time?'upgrade-time-v2\n':'upgrade-sqlite\n')
          }
          else if (msg.method === 'calendar.changed' && !('id' in msg)) this.emit('change', msg.params)
          else if (msg.method === 'remote.changed' && !('id' in msg)) this.emit('remote',msg.params)
          else if (msg.method === 'tools.review' && !('id' in msg)) this.emit('tool-review',msg.params)
          else if (msg.method === 'tools.reviewClosed' && !('id' in msg)) this.emit('tool-review-closed',msg.params)
          else if (msg.method === 'tools.memo' && !('id' in msg)) this.emit('tool-memo')
          else if (msg.method === 'agent.changed' && !('id' in msg)) this.emit('agent')
          else if (msg.method === 'weather.changed' && !('id' in msg)) this.emit('weather')
          else if (msg.method === 'update.progress' && !('id' in msg)) this.emit('update-progress',msg.params)
          else if (msg.method === 'notification.open' && !('id' in msg)) this.emit('open-notification',msg.params)
          else {
            if (!Number.isSafeInteger(msg.id) || ('error' in msg) === ('result' in msg))
              throw new Error('invalid_response')
            const entry = this.pending.get(msg.id)
            if (!entry) continue // Timed-out request. Never replay.
            this.pending.delete(msg.id)
            clearTimeout(entry.timer)
            if (msg.error) {
              const uncertain = writes.has(entry.method) && msg.error.code === -32603
              entry.reject(new Error(uncertain ? 'execution_uncertain' : msg.error.message))
            }
            else entry.resolve(msg.result)
          }
        }
        if (buffer.length > limit) throw new Error('oversize')
      } catch {
        failed('invalid_protocol')
        child.stdin.end()
      }
    })
    try {
      if(this.product){
        if(await admission!==true||declined)throw new Error('invalid_storage_admission')
        this.storageReplacementChild=null
      }
      this.hello = await this.request('hello', {version:1})
      if (this.hello.version !== 1 || !this.hello.cursor?.session) throw new Error('incompatible_protocol')
      await this.request('subscribe')
      this.online = true
      return this.hello
    } catch (error) {
      // Keep the startup error (e.g. missing interpreter). No writes were admitted.
      try { await this.stop() } catch { /* Child already exited unsuccessfully. */ }
      throw new Error(diagnostic.includes('directory_busy') ? 'directory_busy' : error.message)
    }
  }

  request(method, params = {}) {
    if (!this.child || this.closing) return Promise.reject(new Error('backend_offline'))
    if (this.pending.size >= 32 || this.child.stdin.writableLength > limit)
      return Promise.reject(new Error('backend_busy'))
    const id = ++this.serial
    const data = JSON.stringify({jsonrpc:'2.0', id, method, params}) + '\n'
    if (Buffer.byteLength(data) > limit) return Promise.reject(new Error('oversize'))
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id)
        reject(new Error(writes.has(method) ? 'execution_uncertain' : 'request_timeout'))
      }, method==='weatherSearch'?Math.max(this.timeout,12000):method==='stageUpdate'?Math.max(this.timeout,600000):['agentSend','agentSelect','storageApply','backupTo','remoteBind','providerCheck','checkUpdate'].includes(method)?Math.max(this.timeout,120000):this.timeout)
      this.pending.set(id, {method, timer, resolve, reject})
      this.wire.requests++
      this.wire.sent += Buffer.byteLength(data)
      // This process exits after replacement. A timeout cannot prove its lease was released.
      if (method === 'storageApply') this.storageReplacementChild = this.child
      this.child.stdin.write(data)
    })
  }

  async stop() {
    const child = this.child
    if (!child) return
    this.closing = true
    child.stdin.end() // Drain accepted frames, then Python closes producers, repository and lease on EOF.
    const timer = child === this.storageReplacementChild ? null : setTimeout(() => child.kill(), 15000)
    try {
      const code = await this.closed
      if (code !== 0) throw new Error('backend_exit_uncertain')
    } finally { clearTimeout(timer) }
  }
}
module.exports = { Bridge }
