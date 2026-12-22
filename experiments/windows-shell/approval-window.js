const path = require('node:path')
const {pathToFileURL} = require('node:url')

// One disposable webContents per request. No shared ipcMain listener, ticket,
// calendar preload, page scripts or navigation. Python revalidates on commit.
function openReview(BrowserWindow, review, appearance = {}) {
  const {client, kind, label, target, patch, summary, expiresAt} = review
  const timed = summary?.contract === 2
  const remaining = expiresAt - Date.now()
  if (!Number.isSafeInteger(expiresAt) || remaining <= 0 ||
      !(timed ? ['events.update','events.create'] : ['events.update','events.complete']).includes(summary.scope) ||
      (timed && !Array.isArray(summary.warnings)) ||
      !summary.rows?.length || /[\u202a-\u202e\u2066-\u2069]/u.test(JSON.stringify(summary))) {
    throw Error('invalid_review')
  }
  const file = path.join(__dirname,'approval.html')
  const url = pathToFileURL(file).href
  const win = new BrowserWindow({
    title:'桌面月历 · 外部操作审批', show:false, width:560, height:620,
    minWidth:340, minHeight:360, autoHideMenuBar:true,
    backgroundColor:appearance.backgroundColor ?? '#ffffff',
    webPreferences:{preload:path.join(__dirname,'approval-preload.js'),
      sandbox:true, contextIsolation:true, nodeIntegration:false, devTools:false}
  })
  const wc = win.webContents
  let settle, ready = false, closed = false, warningsAccepted = false
  const result = new Promise(resolve => {settle = resolve})
  function finish(allowed) {
    if (closed) return
    closed = true
    clearTimeout(timer)
    settle(allowed === true && ready && Date.now() < expiresAt)
    if (!win.isDestroyed()) win.destroy()
  }
  const cancel = () => finish(false)
  const timer = setTimeout(cancel, Math.min(remaining,120000))
  try {
    win.removeMenu()
    win.once('closed', cancel)
    wc.once('render-process-gone', cancel)
    wc.once('unresponsive', cancel)
    wc.once('did-fail-load', cancel)
    wc.on('will-navigate', e => {e.preventDefault(); cancel()})
    wc.setWindowOpenHandler(() => ({action:'deny'}))
    const trusted = e => !closed && e.sender === wc && e.senderFrame === wc.mainFrame &&
      e.senderFrame?.url === url
    wc.ipc.once('review-ready', e => {
      if (!trusted(e) || Date.now() >= expiresAt) return cancel()
      ready = true
      win.show()
    })
    wc.ipc.once('review-choice', (e, allow, acknowledged) => {
      if (!trusted(e) || !ready || allow !== true) return cancel()
      warningsAccepted = timed && summary.warnings.length > 0 && acknowledged === true
      finish(!timed || !summary.warnings.length || warningsAccepted)
    })
    win.loadFile(file).then(() => {
      if (closed) return
      if (wc.getURL() !== url) return cancel()
      wc.send('review-data',{client,kind,label,target,patch,summary,expiresAt,
        theme:appearance.theme, colorMode:appearance.colorMode})
    }).catch(cancel)
  } catch { cancel() }
  return {client,result,cancel,ticket:review.ticket,get warningsAccepted(){return warningsAccepted}}
}

module.exports = {openReview}
