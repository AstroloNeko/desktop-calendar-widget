const api = window.bridge
const el = id => document.getElementById(id)
let cursor, wanted = 0, online = false, refreshing = false, writing = false, operation
function note(message) {
  el('events').textContent = (message + '\n' + el('events').textContent).slice(0, 4000)
}
function invalidate() {
  wanted++
  cursor = null
  if (!refreshing && online) refresh()
}
async function refresh() {
  refreshing = true
  try {
    while (online) {
      const token = wanted
      const date = el('day').value
      let month, day
      try { [month, day] = await Promise.all([api.month({date}), api.day({date})]) }
      catch (error) {
        if (online && token !== wanted) continue
        throw error
      }
      if (!online || token !== wanted || JSON.stringify(month.cursor) !== JSON.stringify(day.cursor)) continue
      cursor = day.cursor
      const previous = el('items').value
      el('items').replaceChildren(...day.items.filter(x => x.type !== 'habit').map(x => new Option(x.title,x.id)))
      if (day.items.some(x => x.id === previous)) el('items').value = previous
      el('summary').textContent = '六周可见事项 ' + Object.keys(month.events).length + ' · 当天 ' +
        day.items.length + ' · 修订 ' + cursor.revision.generation + ' · 序号 ' + cursor.seq
      break
    }
  } catch (e) { cursor = null; note(e.message) }
  finally { refreshing = false }
}
api.changed(change => { note('变更 ' + JSON.stringify(change)); invalidate() })
api.offline(reason => {
  online = false; cursor = null; wanted++
  el('items').replaceChildren()
  el('summary').textContent = ''
  el('status').textContent = reason
})
async function connect() {
  const hello = await api.connect()
  online = true
  el('status').textContent = '在线 · 协议 ' + hello.version + ' · ' + hello.storage + ' · ' + hello.cursor.session
  invalidate()
}
el('connect').onclick = () => connect().catch(e => note(e.message))
el('disconnect').onclick = () => api.disconnect().catch(e => note(e.message))
el('refresh').onclick = el('day').onchange = invalidate
window.addEventListener('focus', invalidate)
el('receipt').onclick = () => operation && api.receipt({operation}).then(r => note(JSON.stringify(r))).catch(e => note(e.message))
for (const method of ['create','edit','delete','undo']) {
  el(method).onclick = async () => {
    if (writing || !cursor) return note('请等待当前查询完成')
    writing = true
    operation = crypto.randomUUID()
    const p = {cursor, operation}
    if (method === 'create') p.date = el('day').value
    if (method === 'create' || method === 'edit') p.title = el('title').value
    if (method === 'edit' || method === 'delete') p.id = el('items').value
    try { note(JSON.stringify(await api[method](p))) }
    catch (e) { note(e.message + ' · ' + operation) }
    finally { writing = false; invalidate() }
  }
}
connect().catch(e => note(e.message))
