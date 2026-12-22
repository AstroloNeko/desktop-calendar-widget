const {ipcRenderer} = require('electron')
const byId = id => document.getElementById(id)
function add(parent, tag, value) {
  const el = document.createElement(tag)
  el.textContent = value
  parent.append(el)
  return el
}

ipcRenderer.once('review-data', (_, data) => {
  const {target,summary,expiresAt} = data
  const root = document.documentElement
  root.dataset.theme = data.theme === 'slate' ? 'slate' : 'modern'
  root.dataset.colorMode = data.colorMode === 'dark' ? 'dark' : 'light'
  const timed = summary.contract === 2
  const complete = summary.scope === 'events.complete'
  root.dataset.action = complete ? 'complete' : 'update'
  byId('source').textContent = data.kind.toUpperCase() + '  ·  ' + data.label + '  ·  ' + data.client.slice(0,8)
  byId('action').textContent = timed ? (summary.scope==='events.create'?'新增 1 个时段？':'移动 1 个时段？') : complete ? '将 1 条日程标为完成？' : '修改 1 条日程？'
  add(byId('subject'),'strong',target.title)
  if(timed) add(byId('subject'),'small','仅本事项 · 单个时段')
  else add(byId('subject'),'small',[target.date, target.end !== target.date && '至 '+target.end,
    target.time, target.event_type === 'ddl' && 'DDL'].filter(Boolean).join('  '))
  const meta = byId('meta')
  let count = 0
  for (const {field,before,after} of summary.rows) {
    if (before === after && !timed) {
      add(meta,'p',field+' · '+before)
      continue
    }
    if(before!==after) count++
    const card = add(byId('diff'),'article','')
    add(card,'strong',field)
    add(card,'p','原值　'+before)
    add(card,'p','改为　'+after)
  }
  byId('count').textContent = count ? count+' 项变化' : '与当前显示值相同，请核对原始请求'
  for (const [key,value] of Object.entries({
    调用方:data.client,权限:summary.scope,事项:target.id,版本:target.revision,
    操作:summary.operation,原始请求:JSON.stringify(data.patch,null,2)
  })) add(meta,'p',key+' · '+value)
  byId('expiry').textContent = '仅限本次请求 · '+new Date(expiresAt).toLocaleTimeString('zh-CN')+' 到期'
  const warning = timed && summary.warnings.length>0
  let acknowledged = false
  if(warning){
    const label = add(byId('subject'),'label','')
    const input = add(label,'input','')
    input.type = 'checkbox'
    input.autocomplete = 'off'
    add(label,'strong',summary.warnings.join('。')+'。我已了解并确认以上风险。')
    input.addEventListener('click',e=>{
      acknowledged = e.isTrusted && document.hasFocus() && input.checked
      byId('allow').disabled = !acknowledged
    })
  }
  const choose = allow => {
    byId('allow').disabled = byId('deny').disabled = true
    ipcRenderer.send('review-choice',allow,acknowledged)
  }
  byId('deny').onclick = () => choose(false)
  byId('allow').onclick = e => {
    if (e.isTrusted && document.hasFocus() && (!warning || acknowledged)) choose(true)
  }
  document.addEventListener('keydown',e => {
    if (e.key === 'Escape') choose(false)
    if (e.repeat && (e.key === 'Enter' || e.key === ' ')) e.preventDefault()
  })
  // Never leave the action enabled on a broken or unstyled document.
  if (!Array.from(document.querySelectorAll('link[rel=stylesheet]')).every(link => link.sheet)) {
    choose(false)
    return
  }
  byId('allow').disabled = !!warning
  byId('deny').focus()
  ipcRenderer.send('review-ready')
})
