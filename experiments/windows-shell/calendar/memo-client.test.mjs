import test from 'node:test'
import assert from 'node:assert/strict'
import {createElement} from 'react'
import {renderToStaticMarkup} from 'react-dom/server'
import {createServer} from 'vite'
import {
  MemoController,
  countCodePoints,
  describeMemoError,
  generateMemoOperationId,
  parseMemoErrorCode,
  validateMemoContent,
} from './memo-client.ts'

function makeFakeTimers() {
  let nextId = 1
  const queue = new Map()
  let now = 0
  return {
    timers: {
      setTimer: (fn, ms) => {
        const id = nextId++
        queue.set(id, {fn, at: now + ms})
        return id
      },
      clearTimer: handle => {
        queue.delete(handle)
      },
    },
    pendingCount: () => queue.size,
    async advanceBy(ms) {
      now += ms
      const due = [...queue.entries()]
        .filter(([, entry]) => entry.at <= now)
        .sort((a, b) => a[1].at - b[1].at)
      for (const [id, entry] of due) {
        if (!queue.has(id)) continue
        queue.delete(id)
        entry.fn()
        await Promise.resolve()
        await Promise.resolve()
      }
    },
  }
}

function deferred() {
  let resolve
  let reject
  const promise = new Promise((res, rej) => {
    resolve = res
    reject = rej
  })
  return {promise, resolve, reject}
}

const SESSION_A = 'a'.repeat(32)
const EPOCH_1 = '1'.repeat(32)
const EPOCH_2 = '2'.repeat(32)
const ID_1 = 'b'.repeat(32)
const ID_2 = 'c'.repeat(32)

test('validation enforces 2000 Unicode code points, no blanks, no NUL/lone surrogate, and error redaction', () => {
  const emoji2000 = '🎉'.repeat(2000)
  assert.equal(countCodePoints(emoji2000), 2000)
  assert.equal(validateMemoContent(emoji2000).ok, true)

  const emoji2001 = '🎉'.repeat(2001)
  assert.equal(validateMemoContent(emoji2001).ok, false)

  assert.equal(validateMemoContent('   \n\t ').ok, false)
  assert.equal(validateMemoContent('abc\0def').ok, false)
  assert.equal(validateMemoContent('\uD800broken').ok, false)

  assert.match(generateMemoOperationId(), /^[0-9a-f]{32}$/)

  assert.equal(
    parseMemoErrorCode(new Error("Error invoking remote method 'bridge-memoUpdate': Error: memo_conflict")),
    'memo_conflict',
  )
  assert.equal(parseMemoErrorCode(new Error('Error: memo_operation_conflict')), 'memo_operation_conflict')
  assert.equal(parseMemoErrorCode(new Error('Error: execution_uncertain')), 'execution_uncertain')
  assert.equal(
    parseMemoErrorCode(new Error('SQLITE_CANTOPEN C:/Users/secret/user-memo-text')),
    'unknown',
  )
  assert.doesNotMatch(describeMemoError('unknown'), /secret|SQLITE|user-memo-text/)
})

test('on-demand initial load, out-of-order read drop, and document error preservation', async () => {
  const fake = makeFakeTimers()
  const r1 = deferred()
  const r2 = deferred()
  let reads = 0
  let failNextRead = false
  const api = {
    memoState: async () => {
      reads++
      if (failNextRead) throw new Error("Error invoking remote method 'bridge-memoState': Error: memo_invalid_document")
      return reads === 1 ? r1.promise : r2.promise
    },
    memoCreate: async () => { throw new Error('unused') },
    memoUpdate: async () => { throw new Error('unused') },
    memoDelete: async () => { throw new Error('unused') },
    memoReceipt: async () => { throw new Error('unused') },
  }
  const ctrl = new MemoController({api, timers: fake.timers})
  assert.equal(reads, 0)
  assert.equal(ctrl.getSnapshot().expanded, false)

  // Expanding fires read 1; explicit reload fires read 2; older response r1 is discarded
  const pExpand = ctrl.setExpanded(true)
  const pNewer = ctrl.loadState()
  r2.resolve({
    session: SESSION_A,
    epoch: EPOCH_1,
    revision: 3,
    items: [{id: ID_1, content: '最新内容', created_at: '2026-12-15T01:00:00+00:00', updated_at: '2026-12-15T01:00:00+00:00'}],
  })
  await pNewer
  r1.resolve({
    session: SESSION_A,
    epoch: EPOCH_1,
    revision: 1,
    items: [{id: ID_2, content: '旧乱序内容', created_at: '2026-12-15T00:00:00+00:00', updated_at: '2026-12-15T00:00:00+00:00'}],
  })
  await pExpand
  assert.equal(ctrl.getSnapshot().revision, 3)
  assert.equal(ctrl.getSnapshot().items[0].content, '最新内容')

  // memo_invalid_document preserves existing items without wiping with []
  failNextRead = true
  await ctrl.loadState()
  assert.equal(ctrl.getSnapshot().items.length, 1)
  assert.equal(ctrl.getSnapshot().items[0].content, '最新内容')
  assert.equal(ctrl.getSnapshot().feedback?.code, 'memo_invalid_document')
})

test('1s debounce, IME composition guard, blank non-delete, exact keys, and explicit delete', async () => {
  const fake = makeFakeTimers()
  let rev = 0
  const calls = []
  let items = []
  const api = {
    memoState: async () => {
      calls.push({method: 'memoState', p: {}})
      return {session: SESSION_A, epoch: EPOCH_1, revision: rev, items}
    },
    memoCreate: async p => {
      calls.push({method: 'memoCreate', p})
      rev++
      items = [{id: ID_1, content: p.content, created_at: '2026-12-15T01:00:00+00:00', updated_at: '2026-12-15T01:00:00+00:00'}]
      return {id: ID_1, committedRevision: rev, revision: rev, replayed: false}
    },
    memoUpdate: async p => {
      calls.push({method: 'memoUpdate', p})
      rev++
      items = items.map(m => (m.id === p.id ? {...m, content: p.content, updated_at: '2026-12-15T01:05:00+00:00'} : m))
      return {id: p.id, committedRevision: rev, revision: rev, replayed: false}
    },
    memoDelete: async p => {
      calls.push({method: 'memoDelete', p})
      rev++
      items = items.filter(m => m.id !== p.id)
      return {id: p.id, committedRevision: rev, revision: rev, replayed: false}
    },
    memoReceipt: async () => { throw new Error('unused') },
  }

  const ctrl = new MemoController({api, timers: fake.timers})
  await ctrl.startNew()
  ctrl.setComposing(true)
  ctrl.updateDraft('正在输入拼音')
  await fake.advanceBy(2000)
  assert.equal(calls.filter(c => c.method === 'memoCreate').length, 0)

  ctrl.setComposing(false)
  await fake.advanceBy(999)
  assert.equal(calls.filter(c => c.method === 'memoCreate').length, 0)
  await fake.advanceBy(1)
  const createCall = calls.find(c => c.method === 'memoCreate')
  assert.ok(createCall)
  assert.deepEqual(
    Object.keys(createCall.p).sort(),
    ['content', 'epoch', 'expectedRevision', 'operation', 'session'],
  )
  assert.equal(ctrl.getSnapshot().saveStatus, 'saved')
  assert.equal(ctrl.getSnapshot().items.length, 1)

  // Blank edit does NOT delete or call memoUpdate
  ctrl.updateDraft('   \n ')
  await fake.advanceBy(2000)
  assert.equal(ctrl.getSnapshot().saveStatus, 'blank')
  assert.equal(calls.filter(c => c.method === 'memoDelete' || c.method === 'memoUpdate').length, 0)

  // Restore draft back to server baseContent -> idle
  ctrl.discardDraftToServer()
  assert.equal(ctrl.getSnapshot().draft?.text, '正在输入拼音')

  // Explicit two-step delete
  ctrl.requestDelete(ID_1)
  assert.equal(ctrl.getSnapshot().confirmDeleteId, ID_1)
  await ctrl.confirmDelete(ID_1)
  const delCall = calls.find(c => c.method === 'memoDelete')
  assert.deepEqual(
    Object.keys(delCall.p).sort(),
    ['epoch', 'expectedRevision', 'id', 'operation', 'session'],
  )
  assert.equal(ctrl.getSnapshot().items.length, 0)
})

test('single-flight write coalesces continued typing without clobbering newer draft', async () => {
  const fake = makeFakeTimers()
  const createGate = deferred()
  const updates = []
  let serverItems = []
  let rev = 0
  const api = {
    memoState: async () => ({session: SESSION_A, epoch: EPOCH_1, revision: rev, items: serverItems}),
    memoCreate: async p => {
      serverItems = [{id: ID_1, content: p.content, created_at: '2026-12-15T01:00:00+00:00', updated_at: '2026-12-15T01:00:00+00:00'}]
      return createGate.promise
    },
    memoUpdate: async p => {
      updates.push({content: p.content, expectedRevision: p.expectedRevision, id: p.id})
      rev++
      serverItems = [{id: p.id, content: p.content, created_at: '2026-12-15T01:00:00+00:00', updated_at: '2026-12-15T01:02:00+00:00'}]
      return {id: p.id, committedRevision: rev, revision: rev, replayed: false}
    },
    memoDelete: async () => { throw new Error('unused') },
    memoReceipt: async () => { throw new Error('unused') },
  }

  const ctrl = new MemoController({api, timers: fake.timers})
  await ctrl.startNew()
  ctrl.updateDraft('初稿')
  const pFlush = ctrl.flushNow()
  await Promise.resolve()

  // Keep typing while memoCreate is in flight + trigger flushNow coalescing
  ctrl.updateDraft('初稿+续写1')
  ctrl.updateDraft('初稿+续写2')
  const pQueued = ctrl.flushNow()
  assert.equal(updates.length, 0, 'Must never run second write while first is in flight')

  rev = 1
  createGate.resolve({id: ID_1, committedRevision: 1, revision: 1, replayed: false})
  await pFlush
  await pQueued
  await fake.advanceBy(1000)

  assert.equal(updates.length, 1)
  assert.deepEqual(updates[0], {id: ID_1, content: '初稿+续写2', expectedRevision: 1})
  assert.equal(ctrl.getSnapshot().draft?.text, '初稿+续写2')
  assert.equal(ctrl.getSnapshot().items[0].content, '初稿+续写2')
})

test('replayed/older receipt re-reads state and flags conflict if server diverged', async () => {
  const fake = makeFakeTimers()
  const api = {
    memoState: async () => ({
      session: SESSION_A,
      epoch: EPOCH_1,
      revision: 6,
      items: [{id: ID_1, content: '别人改写的内容', created_at: '2026-12-15T01:00:00+00:00', updated_at: '2026-12-15T01:04:00+00:00'}],
    }),
    memoCreate: async () => { throw new Error('unused') },
    memoUpdate: async p => ({id: p.id, committedRevision: 5, revision: 6, replayed: true}),
    memoDelete: async () => { throw new Error('unused') },
    memoReceipt: async () => { throw new Error('unused') },
  }
  const ctrl = new MemoController({api, timers: fake.timers})
  await ctrl.setExpanded(true)
  await ctrl.openMemo(ID_1)
  ctrl.updateDraft('本地待确认改动')
  await ctrl.flushNow()
  assert.equal(ctrl.getSnapshot().saveStatus, 'conflict')
  assert.equal(ctrl.getSnapshot().draft?.text, '本地待确认改动')
  assert.equal(ctrl.getSnapshot().revision, 6)
})

test('conflict, not_found, stale_session, execution_uncertain receipt recovery, and epoch isolation', async () => {
  const fake = makeFakeTimers()
  let session = SESSION_A
  let epoch = EPOCH_1
  let revision = 2
  let items = [
    {id: ID_1, content: '初始备忘', created_at: '2026-12-15T01:00:00+00:00', updated_at: '2026-12-15T01:00:00+00:00'},
  ]
  let mode = 'ok'
  let receiptReply = {revision: 3, committedRevision: 3, id: ID_1}
  const receiptCalls = []

  const api = {
    memoState: async () => ({session, epoch, revision, items}),
    memoCreate: async p => {
      revision++
      items = [{id: ID_2, content: p.content, created_at: '2026-12-15T01:10:00+00:00', updated_at: '2026-12-15T01:10:00+00:00'}, ...items]
      return {id: ID_2, committedRevision: revision, revision, replayed: false}
    },
    memoUpdate: async p => {
      if (mode === 'conflict') throw new Error('Error: memo_conflict')
      if (mode === 'not_found') throw new Error('Error: memo_not_found')
      if (mode === 'stale') throw new Error('Error: memo_stale_session')
      if (mode === 'uncertain') throw new Error('Error: execution_uncertain')
      revision++
      items = items.map(m => (m.id === p.id ? {...m, content: p.content} : m))
      return {id: p.id, committedRevision: revision, revision, replayed: false}
    },
    memoDelete: async () => { throw new Error('unused') },
    memoReceipt: async p => {
      receiptCalls.push(p)
      return receiptReply
    },
  }

  const ctrl = new MemoController({api, timers: fake.timers})
  await ctrl.setExpanded(true)
  await ctrl.openMemo(ID_1)
  ctrl.updateDraft('草稿 A')

  // Conflict keeps draft and refreshes revision, then overwrite succeeds
  mode = 'conflict'
  revision = 3
  items = [{id: ID_1, content: '外部修改', created_at: '2026-12-15T01:00:00+00:00', updated_at: '2026-12-15T01:01:00+00:00'}]
  await ctrl.flushNow()
  assert.equal(ctrl.getSnapshot().saveStatus, 'conflict')
  assert.equal(ctrl.getSnapshot().draft?.text, '草稿 A')
  assert.equal(ctrl.getSnapshot().revision, 3)

  mode = 'ok'
  assert.equal(await ctrl.overwriteAfterConflict(), true)
  assert.equal(ctrl.getSnapshot().items[0].content, '草稿 A')

  // memo_not_found allows saving as new memo cleanly
  ctrl.updateDraft('草稿 B')
  mode = 'not_found'
  await ctrl.flushNow()
  assert.equal(ctrl.getSnapshot().feedback?.code, 'memo_not_found')
  mode = 'ok'
  assert.equal(await ctrl.saveAsNewAfterNotFound(), true)
  assert.equal(ctrl.getSnapshot().items.some(m => m.id === ID_2 && m.content === '草稿 B'), true)

  // memo_stale_session halts queue, refreshes session, never auto-submits
  ctrl.updateDraft('草稿 C')
  mode = 'stale'
  session = 'd'.repeat(32)
  await ctrl.flushNow()
  assert.equal(ctrl.getSnapshot().session, 'd'.repeat(32))
  assert.equal(ctrl.getSnapshot().saveStatus, 'conflict')
  assert.equal(ctrl.getSnapshot().draft?.text, '草稿 C')

  // execution_uncertain checks memoReceipt on same epoch with refreshed session + original operation
  mode = 'uncertain'
  assert.equal(await ctrl.overwriteAfterConflict(), false)
  assert.equal(ctrl.getSnapshot().saveStatus, 'uncertain')
  const opId = ctrl.getSnapshot().uncertainOp.operation
  session = 'e'.repeat(32)
  revision = 6
  items = [{id: ID_2, content: '草稿 C', created_at: '2026-12-15T01:10:00+00:00', updated_at: '2026-12-15T01:15:00+00:00'}]
  receiptReply = {revision: 6, committedRevision: 6, id: ID_2}
  await ctrl.verifyUncertain()
  assert.deepEqual(receiptCalls[0], {session: 'e'.repeat(32), epoch: EPOCH_1, operation: opId})
  assert.equal(ctrl.getSnapshot().saveStatus, 'saved')
  assert.equal(ctrl.getSnapshot().uncertainOp, null)

  // Evicted or null receipt keeps draft in conflict state for manual verification
  ctrl.updateDraft('草稿 D')
  mode = 'uncertain'
  await ctrl.flushNow()
  receiptReply = {revision: 8, committedRevision: null, id: null}
  revision = 8
  await ctrl.verifyUncertain()
  assert.equal(ctrl.getSnapshot().saveStatus, 'conflict')
  assert.equal(ctrl.getSnapshot().draft?.text, '草稿 D')

  // Epoch change (restore/archive switch): NEVER calls memoReceipt across epochs, isolates old draft
  const receiptCountBeforeEpochSwitch = receiptCalls.length
  await ctrl.flushNow() // uncertain mode still mocked -> stores uncertainOp for EPOCH_1? Note saveStatus is conflict so clear via overwrite
  await ctrl.overwriteAfterConflict() // sets uncertainOp under EPOCH_1
  epoch = EPOCH_2
  revision = 1
  items = []
  await ctrl.activate()
  assert.equal(receiptCalls.length, receiptCountBeforeEpochSwitch, 'Must never query memoReceipt after epoch switch')
  assert.equal(ctrl.getSnapshot().epoch, EPOCH_2)
  assert.equal(ctrl.getSnapshot().isolatedDraft?.text, '草稿 D')
  assert.equal(ctrl.getSnapshot().draft, null)
  assert.equal(ctrl.getSnapshot().uncertainOp, null)
})

test('QuickMemoPanel SSR escapes plain text and renders all interaction states cleanly', async t => {
  const server = await createServer({
    root: import.meta.dirname,
    server: {middlewareMode: true, hmr: false},
    optimizeDeps: {noDiscovery: true, include: []},
    appType: 'custom',
  })
  t.after(() => server.close())
  const {QuickMemoPanel} = await server.ssrLoadModule('/memo-panel.tsx')

  const xssContent = '<script>alert(1)</script><img src=x onerror=alert(1)>'
  const api = {
    memoState: async () => ({
      session: SESSION_A,
      epoch: EPOCH_1,
      revision: 1,
      items: [{id: ID_1, content: xssContent, created_at: '2026-12-15T01:00:00+00:00', updated_at: '2026-12-15T01:00:00+00:00'}],
    }),
    memoCreate: async () => { throw new Error('unused') },
    memoUpdate: async () => { throw new Error('unused') },
    memoDelete: async () => { throw new Error('unused') },
    memoReceipt: async () => { throw new Error('unused') },
  }
  const ctrl = new MemoController({api})

  // Collapsed cold state
  const collapsedHtml = renderToStaticMarkup(createElement(QuickMemoPanel, {controller: ctrl}))
  assert.match(collapsedHtml, /aria-expanded="false"/)
  assert.doesNotMatch(collapsedHtml, /memo-list/)

  // Expanded plain-text escaped state
  await ctrl.loadState()
  await ctrl.setExpanded(true)
  const listHtml = renderToStaticMarkup(createElement(QuickMemoPanel, {controller: ctrl}))
  assert.doesNotMatch(listHtml, /<script>alert/)
  assert.doesNotMatch(listHtml, /<img src=x/)
  assert.match(listHtml, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/)

  // Editor state shows counter & save button
  await ctrl.openMemo(ID_1)
  const editHtml = renderToStaticMarkup(createElement(QuickMemoPanel, {controller: ctrl}))
  assert.match(editHtml, /class="memo-textarea"/)
  assert.match(editHtml, /\/2000/)
})

test('activate loads collapsed preview (up to 3 plain-text escaped items) without auto-expanding, and openMemo expands into editor', async t => {
  const server = await createServer({
    root: import.meta.dirname,
    server: {middlewareMode: true, hmr: false},
    optimizeDeps: {noDiscovery: true, include: []},
    appType: 'custom',
  })
  t.after(() => server.close())
  const {QuickMemoPanel} = await server.ssrLoadModule('/memo-panel.tsx')

  let stateCalls = 0
  const items = [
    {id: '1'.repeat(32), content: '确认 Q4 回归测试名单\n包含<script>xss</script>', created_at: '2026-12-15T04:00:00+00:00', updated_at: '2026-12-15T04:00:00+00:00'},
    {id: '2'.repeat(32), content: '同步 Win11 材质参数给客户端', created_at: '2026-12-15T03:00:00+00:00', updated_at: '2026-12-15T03:00:00+00:00'},
    {id: '3'.repeat(32), content: '第三条：周四下午沟通视觉走查', created_at: '2026-12-15T02:00:00+00:00', updated_at: '2026-12-15T02:00:00+00:00'},
    {id: '4'.repeat(32), content: '第四条不应出现在折叠预览中', created_at: '2026-12-15T01:00:00+00:00', updated_at: '2026-12-15T01:00:00+00:00'},
  ]
  const api = {
    memoState: async () => {
      stateCalls++
      return {session: SESSION_A, epoch: EPOCH_1, revision: 4, items}
    },
    memoCreate: async () => { throw new Error('unused') },
    memoUpdate: async () => { throw new Error('unused') },
    memoDelete: async () => { throw new Error('unused') },
    memoReceipt: async () => { throw new Error('unused') },
  }
  const ctrl = new MemoController({api})
  await ctrl.activate()
  assert.equal(stateCalls, 1)
  assert.equal(ctrl.getSnapshot().expanded, false)
  assert.equal(ctrl.getSnapshot().items.length, 4)

  const previewHtml = renderToStaticMarkup(createElement(QuickMemoPanel, {controller: ctrl}))
  assert.match(previewHtml, /aria-expanded="false"/)
  assert.match(previewHtml, /class="memo-collapsed-preview"/)
  assert.equal((previewHtml.match(/class="memo-preview-row"/g) ?? []).length, 3)
  assert.match(previewHtml, /展开全部 4 条/)
  assert.doesNotMatch(previewHtml, /第四条不应出现在折叠预览中/)
  assert.doesNotMatch(previewHtml, /<script>xss/)
  assert.match(previewHtml, /&lt;script&gt;xss&lt;\/script&gt;/)

  // Clicking a collapsed preview row opens that memo in expanded editor mode
  await ctrl.openMemo('2'.repeat(32))
  assert.equal(ctrl.getSnapshot().expanded, true)
  assert.equal(ctrl.getSnapshot().mode, 'edit')
  assert.equal(ctrl.getSnapshot().draft?.text, '同步 Win11 材质参数给客户端')
})
