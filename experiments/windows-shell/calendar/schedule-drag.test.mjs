import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {mkdtemp,readFile,rm} from 'node:fs/promises'
import http from 'node:http'
import os from 'node:os'
import {join} from 'node:path'
import test from 'node:test'
import {build} from 'vite'

const root = import.meta.dirname
const chromePath = process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const pause = ms => new Promise(resolve => setTimeout(resolve, ms))

async function buildHarness() {
  const virtualEntry = join(root, '__schedule_drag_harness__.tsx')
  const cssFiles = [
    'tailwind.css',
    'tokens.css',
    'modern.css',
    'editor.css',
    'interaction.css',
    'workspace.css',
    'schedule.css',
    'time-grid.css',
    'time-desktop-grid.css',
    'time-editor.css',
  ].map(f => join(root, f).replace(/\\/g, '/'))

  const source = `
import {createElement} from 'react'
import {createRoot} from 'react-dom/client'
${cssFiles.map(p => `import ${JSON.stringify(p)}`).join('\n')}
import {shift} from './time-grid-model'

const session = 'sdrag', epoch = 'e1'
const makeCursor = seq => ({
  session, seq, epoch,
  revision: {session: 'r', generation: seq, epoch, handle: 'h'},
})

const days42 = date => {
  const first = date.slice(0, 7) + '-01'
  const dt = new Date(first + 'T12:00:00Z')
  const mon = (dt.getUTCDay() + 6) % 7
  return Array.from({length: 42}, (_, i) => shift(first, i - mon))
}

const monthDays = days42('2026-12-01')
const initialEvents = [
  {
    id: 'ev-flow-main',
    title: '月度核心排期',
    color: '#467CD9',
    kind: 'general',
    done: false,
    start: '2026-12-08',
    end: '2026-12-10',
    category: 'cat-1',
    ddl: '2026-12-10',
    notes: '常规双日加延排期',
    before: false,
    after: false,
  },
  {
    id: 'ev-flow-narrow',
    title: '单日短块',
    color: '#269780',
    kind: 'urgent',
    done: false,
    start: '2026-12-18',
    end: '2026-12-18',
    category: null,
    ddl: null,
    notes: '',
    before: false,
    after: false,
  },
  {
    id: 'ev-clipped-start',
    title: '月初延续块',
    color: '#8961D2',
    kind: 'general',
    done: false,
    start: '2026-12-01',
    end: '2026-12-03',
    category: 'cat-1',
    ddl: null,
    notes: '',
    before: true,
    after: false,
  },
  {
    id: 'ev-clipped-end',
    title: '月末延续块',
    color: '#CC8126',
    kind: 'general',
    done: false,
    start: '2026-12-29',
    end: '2026-12-31',
    category: 'cat-1',
    ddl: null,
    notes: '',
    before: false,
    after: true,
  },
]

const cloneEvents = list => list.map(e => ({...e}))

const state = window.__dragTest = {
  cursorSeq: 1,
  displayMode: 'flow',
  appearance: {
    theme: 'slate',
    appearance_mode: 'light',
    compact_density: 'standard',
    opacity: 1,
    agenda_open: true,
    show_holidays: true,
    window_mode: 'global',
    global_pinned: false,
    keyboard_hotkeys: {undo: 'Ctrl+Z', redo: 'Ctrl+Y, Ctrl+Shift+Z'},
    global_view_hotkey: '',
    assistant_hotkey: '',
  },
  material: 'frosted',
  appearanceListeners: new Set(),
  materialListeners: new Set(),
  events: cloneEvents(initialEvents),
  historyPast: [],
  historyFuture: [],
  previewCalls: [],
  commitCalls: [],
  undoCalls: 0,
  redoCalls: 0,
  nextPreviewError: null,
  nextPreviewNoop: false,
  nextPreviewCursorOffset: 0,
  holdCommit: false,
  pendingCommits: [],
  setAppearance(patch) {
    if (patch.theme) state.appearance.theme = patch.theme
    if (patch.appearance_mode) state.appearance.appearance_mode = patch.appearance_mode
    if (patch.material) {
      state.material = patch.material
      state.materialListeners.forEach(fn => fn())
    }
    state.appearanceListeners.forEach(fn => fn({...state.appearance}))
  },
  broadcastExternalUpdate(id, start, end) {
    state.cursorSeq++
    state.events = state.events.map(ev => ev.id === id ? {...ev, start, end} : ev)
    const cur = makeCursor(state.cursorSeq)
    listeners.forEach(fn => fn({cursor: cur, type: 'update', ids: [id]}))
  },
  bumpCursorOnly() {
    state.cursorSeq++
    const cur = makeCursor(state.cursorSeq)
    listeners.forEach(fn => fn({cursor: cur, type: 'update', ids: []}))
  },
  resolvePendingCommits() {
    state.holdCommit = false
    while (state.pendingCommits.length) state.pendingCommits.shift()()
  },
}

const listeners = new Set()

function diffDays(a, b) {
  return Math.round((Date.parse(b + 'T00:00:00Z') - Date.parse(a + 'T00:00:00Z')) / 86400000)
}

function enumerateDays(start, end) {
  const n = diffDays(start, end)
  return Array.from({length: Math.max(1, n + 1)}, (_, i) => shift(start, i))
}

function computeMove(ev, edge, anchor, target) {
  const delta = diffDays(anchor, target)
  let start = ev.start, end = ev.end
  if (edge === 'move') {
    start = shift(ev.start, delta)
    end = shift(ev.end, delta)
  } else if (edge === 'start') {
    start = shift(ev.start, delta)
  } else if (edge === 'end') {
    end = shift(ev.end, delta)
  }
  if (start > end) throw new Error('invalid_range')
  return {start, end, changed: start !== ev.start || end !== ev.end}
}

function buildSchedule(date, mode) {
  const cur = makeCursor(state.cursorSeq)
  const decDays = Array.from({length: 31}, (_, i) => shift('2026-12-01', i))
  const dayLabels = Object.fromEntries(monthDays.map(d => [d, '工作日']))
  const items = state.events.map(ev => ({
    id: ev.id,
    title: ev.title,
    color: ev.color,
    kind: ev.kind,
    done: ev.done,
    start: ev.start,
    end: ev.end,
    before: ev.before,
    after: ev.after,
    effectiveDays: enumerateDays(ev.start, ev.end).length,
    category: ev.category,
    ddl: ev.ddl,
    notes: ev.notes,
    segments: [[ev.start, ev.end]],
  }))

  const weeks = Array.from({length: 5}, (_, index) => {
    const wdays = monthDays.slice(index * 7, index * 7 + 7)
    const blocks = []
    state.events.forEach((ev, idx) => {
      const span = enumerateDays(ev.start, ev.end)
      const inWeek = span.filter(d => wdays.includes(d))
      if (!inWeek.length) return
      const bStart = inWeek[0]
      const bEnd = inWeek[inWeek.length - 1]
      const left = wdays.indexOf(bStart)
      const right = wdays.indexOf(bEnd)
      blocks.push({
        item: items[idx],
        left,
        right,
        lane: blocks.filter(b => !(b.right < left || b.left > right)).length,
        start: bStart,
        before: bStart !== ev.start || ev.before,
        after: bEnd !== ev.end || ev.after,
        ddl: ev.ddl && inWeek.includes(ev.ddl) ? ev.ddl : null,
      })
    })
    return {index, version: state.cursorSeq, days: wdays, hidden: [0,0,0,0,0,0,0], risk: [], blocks}
  })

  if (mode === 'timeline') {
    return {
      cursor: cur,
      days: decDays,
      dayLabels,
      total: items.length,
      unfinished: items.filter(i => !i.done).length,
      deadlines: items.filter(i => i.ddl).length,
      page: 0,
      rows: items,
    }
  }
  return {
    cursor: cur,
    days: decDays,
    dayLabels,
    total: items.length,
    unfinished: items.filter(i => !i.done).length,
    deadlines: items.filter(i => i.ddl).length,
    weeks,
  }
}

window.bridge = {
  fixtureDate: '2026-12-08',
  connect: async () => ({contract: 2}),
  changed: fn => { listeners.add(fn); return () => listeners.delete(fn) },
  offline: () => () => {},
  renderMonth: async () => {
    const days = monthDays
    const rows = state.events.map((ev, idx) => {
      const span = enumerateDays(ev.start, ev.end).map(d => days.indexOf(d)).filter(i => i >= 0)
      return {
        id: ev.id, title: ev.title, color: ev.color, kind: ev.kind, rank: 1, order: idx,
        days: span, done: [], span: span.length > 1, deadline: ev.ddl ? days.indexOf(ev.ddl) : -1,
      }
    })
    return {
      cursor: makeCursor(state.cursorSeq),
      days,
      rows,
      next: null,
      dots: days.map(() => []),
      dayStates: days.map(d => {
        const dow = new Date(d + 'T12:00:00Z').getUTCDay()
        return {custom: 'normal', weekend: dow === 0 || dow === 6, holidayKind: null, holidayLabel: ''}
      }),
      metrics: {scans: 0, expansions: 0, projections: 0, backendMs: 0},
    }
  },
  renderEvent: async () => ({cursor: makeCursor(state.cursorSeq), row: null, positions: {}, reload: true, metrics: {scans: 0, expansions: 0, projections: 0, backendMs: 0}}),
  workspaceState: async () => ({
    mode: state.displayMode,
    theme: state.appearance.theme,
    width: 260,
    opened: true,
    categories: [{id: 'cat-1', name: '科研', color: '#467CD9'}],
  }),
  workspace: async ({date, mode}) => buildSchedule(date, mode),
  timeRange: async () => ({contract: 2, cursor: makeCursor(state.cursorSeq), zone: 'Asia/Shanghai', days: [], events: [], incomplete: false, warnings: [], conflicts: []}),
  setDisplay: async ({mode}) => { state.displayMode = mode; return true },
  setSidebar: async () => true,
  commandSearch: async () => ({cursor: makeCursor(state.cursorSeq), rows: [], more: false}),
  compactInfo: async () => ({theme: state.appearance.theme, agendaOpen: true, pinned: {total: 0, rows: []}, regular: {total: 0, rows: []}, nextBoundary: null}),
  create: async () => true,
  edit: async () => true,
  delete: async () => true,
  undo: async () => {
    state.undoCalls++
    const prev = state.historyPast.pop()
    if (!prev) return {changed: false}
    state.historyFuture.push(cloneEvents(state.events))
    state.events = prev
    state.cursorSeq++
    const cur = makeCursor(state.cursorSeq)
    listeners.forEach(fn => fn({cursor: cur, type: 'undo', ids: prev.map(e => e.id)}))
    return {changed: true}
  },
  redo: async () => {
    state.redoCalls++
    const next = state.historyFuture.pop()
    if (!next) return {changed: false}
    state.historyPast.push(cloneEvents(state.events))
    state.events = next
    state.cursorSeq++
    const cur = makeCursor(state.cursorSeq)
    listeners.forEach(fn => fn({cursor: cur, type: 'redo', ids: next.map(e => e.id)}))
    return {changed: true}
  },
  editorRead: async ({date}) => ({
    cursor: makeCursor(state.cursorSeq),
    values: {title: '新建排期', kind: 'general', start_date: date},
    categories: [{id: 'cat-1', name: '科研'}],
    rows: [],
    total: 0,
  }),
  saveEvent: async () => ({changed: true}),
  saveRoutine: async () => ({changed: true}),
  bulkEvents: async () => ({changed: true}),
  previewSchedule: async p => {
    const parsed = JSON.parse(p.payload)
    state.previewCalls.push({id: p.id, cursor: p.cursor, payload: p.payload, parsed})
    if (state.nextPreviewError) {
      const err = state.nextPreviewError
      state.nextPreviewError = null
      throw new Error(err)
    }
    if (state.nextPreviewCursorOffset) {
      const offset = state.nextPreviewCursorOffset
      state.nextPreviewCursorOffset = 0
      return {changed: true, cursor: makeCursor(p.cursor.seq + offset)}
    }
    if (state.nextPreviewNoop) {
      state.nextPreviewNoop = false
      return {changed: false, cursor: p.cursor}
    }
    const ev = state.events.find(item => item.id === p.id)
    if (!ev) throw new Error('missing_event')
    const next = computeMove(ev, parsed.edge, parsed.anchor, parsed.target)
    return {
      changed: next.changed,
      cursor: makeCursor(state.cursorSeq),
      ids: [ev.id],
      startDate: next.start,
      endDate: next.end,
      deadlineDate: ev.ddl,
      effectiveDays: enumerateDays(next.start, next.end),
    }
  },
  commitSchedule: async p => {
    const parsed = JSON.parse(p.payload)
    state.commitCalls.push({id: p.id, cursor: p.cursor, payload: p.payload, parsed, operation: p.operation})
    if (state.holdCommit) {
      await new Promise(resolve => state.pendingCommits.push(resolve))
    }
    const ev = state.events.find(item => item.id === p.id)
    if (!ev) throw new Error('missing_event')
    const next = computeMove(ev, parsed.edge, parsed.anchor, parsed.target)
    state.historyPast.push(cloneEvents(state.events))
    state.historyFuture = []
    state.events = state.events.map(item => item.id === p.id ? {...item, start: next.start, end: next.end} : item)
    state.cursorSeq++
    const cur = makeCursor(state.cursorSeq)
    listeners.forEach(fn => fn({cursor: cur, type: 'update', ids: [p.id]}))
    return {changed: next.changed}
  },
  receipt: async () => ({committedRevision: state.cursorSeq}),
  health: async () => ({cursor: makeCursor(state.cursorSeq)}),
}

window.calendarSettings = {
  materialState: () => state.material,
  onMaterial: fn => { state.materialListeners.add(fn); return () => state.materialListeners.delete(fn) },
  onAppearance: fn => { state.appearanceListeners.add(fn); return () => state.appearanceListeners.delete(fn) },
  appearanceState: async () => ({...state.appearance}),
  systemColorMode: () => state.appearance.appearance_mode === 'dark' ? 'dark' : 'light',
  onSystemColorMode: () => () => {},
  currentAppearanceHint: () => ({theme: state.appearance.theme, appearance_mode: state.appearance.appearance_mode, color_mode: state.appearance.appearance_mode === 'dark' ? 'dark' : 'light'}),
  saveAppearance: async () => ({version: '1', appearance: state.appearance, provider: {}, remote: {}, reminders: {brief: {}}, storage: 'sqlite'}),
  holidayLabels: async () => ({}),
  onNotification: () => () => {},
}

window.compactShell = {act: () => {}, layer: () => ({pinned: false, maximized: false}), onLayer: () => () => {}}
window.calendarAgent = {standalone: false, changed: () => () => {}, open: async () => {}, agentState: async () => ({busy: false, sid: 's1', epoch, version: '1', page: 0, total: 0, status: 'ok', feedback: '', sessions: [], messages: [], candidates: [], card: null, result: {}}), agentSend: async () => ({}), agentNew: async () => ({}), agentClear: async () => ({}), agentSelect: async () => ({}), agentConfirm: async () => ({}), agentCancel: async () => ({}), agentResult: async () => ({known: true, status: 'ok'})}

const Workspace = (await import('./workspace')).default
createRoot(document.getElementById('root')!).render(createElement(Workspace))
`

  const res = await build({
    root,
    mode: 'te8',
    logLevel: 'error',
    plugins: [{
      name: 'schedule-drag-harness',
      enforce: 'pre',
      resolveId(id) { if (id === virtualEntry) return id },
      load(id) { if (id === virtualEntry) return source },
    }],
    build: {write: false, cssCodeSplit: false, rolldownOptions: {input: virtualEntry}},
  })
  const jsAsset = res.output.find(a => a.type === 'chunk' && a.isEntry)
  const cssAsset = res.output.find(a => a.type === 'asset' && a.fileName.endsWith('.css'))
  assert.ok(jsAsset && cssAsset)
  const chunks = new Map(res.output.filter(a => a.type === 'chunk').map(a => ['/' + a.fileName, a.code]))
  const extraCss = new Map(res.output.filter(a => a.type === 'asset' && a.fileName.endsWith('.css')).map(a => ['/' + a.fileName, a.source]))
  const html = `<!doctype html><html lang="zh-CN" data-theme="slate" data-color-mode="light"><head><meta charset="utf-8"><style>${cssAsset.source}</style></head><body><div id="root"></div><script type="module" src="/${jsAsset.fileName}"></script></body></html>`
  return {html, chunks, extraCss}
}

async function openChrome(t, html, chunks, extraCss) {
  const tempDir = await mkdtemp(join(os.tmpdir(), 'sdrag-chrome-'))
  const server = http.createServer((req, res) => {
    const code = chunks.get(req.url)
    if (code !== undefined) { res.writeHead(200, {'Content-Type': 'application/javascript; charset=utf-8'}); res.end(code); return }
    const css = extraCss.get(req.url)
    if (css !== undefined) { res.writeHead(200, {'Content-Type': 'text/css; charset=utf-8'}); res.end(css); return }
    res.writeHead(200, {'Content-Type': 'text/html; charset=utf-8'})
    res.end(html)
  })
  let child, ws, closed
  t.after(async () => {
    try { if (ws?.readyState === 1) ws.send(JSON.stringify({id: 99999, method: 'Browser.close'})) } catch {}
    if (child && child.exitCode === null) {
      const k = setTimeout(() => child.kill(), 4000)
      await closed?.catch(() => {})
      clearTimeout(k)
    }
    ws?.close()
    await new Promise(r => server.close(r))
    await rm(tempDir, {recursive: true, force: true, maxRetries: 5, retryDelay: 200}).catch(() => {})
  })
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  const port = server.address().port
  child = spawn(chromePath, [
    '--headless', '--no-first-run', '--disable-extensions', '--disable-background-networking',
    '--remote-debugging-port=0', '--user-data-dir=' + tempDir, 'about:blank',
  ], {windowsHide: true, stdio: 'ignore'})
  closed = once(child, 'close')
  let devPort
  for (let n = 0; n < 150 && !devPort; n++) {
    try { devPort = Number((await readFile(join(tempDir, 'DevToolsActivePort'), 'utf8')).split('\n')[0]) }
    catch { await pause(80) }
  }
  assert.ok(devPort, 'Headless Chrome DevTools port unavailable')
  const targets = await (await fetch(`http://127.0.0.1:${devPort}/json/list`)).json()
  ws = new WebSocket(targets.find(item => item.type === 'page').webSocketDebuggerUrl)
  await once(ws, 'open')
  let serial = 0
  const pending = new Map()
  const pageErrors = []
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++serial
    pending.set(id, {resolve, reject})
    ws.send(JSON.stringify({id, method, params}))
  })
  ws.addEventListener('message', ev => {
    const msg = JSON.parse(ev.data)
    if (msg.method === 'Runtime.exceptionThrown') {
      pageErrors.push(msg.params?.exceptionDetails?.exception?.description || msg.params?.exceptionDetails?.text || 'exception')
      return
    }
    if (!msg.id) return
    const slot = pending.get(msg.id)
    if (!slot) return
    pending.delete(msg.id)
    if (msg.error) slot.reject(new Error(`${msg.error.message} (${msg.error.code})`))
    else slot.resolve(msg.result)
  })
  const evaluate = async expression => {
    const out = await send('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true})
    if (out.exceptionDetails) throw new Error(out.exceptionDetails.exception?.description || out.exceptionDetails.text)
    return out.result.value
  }
  const waitFor = async (predicateExpr, timeoutMs = 4000) => {
    const start = Date.now()
    while (Date.now() - start < timeoutMs) {
      if (await evaluate(`Boolean(${predicateExpr})`)) return true
      await pause(25)
    }
    return false
  }
  const frame = () => evaluate('new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')
  const drag = async (sx, sy, ex, ey, opts = {}) => {
    const steps = opts.steps ?? 10
    await send('Input.dispatchMouseEvent', {type: 'mouseMoved', x: sx, y: sy, button: 'none', buttons: 0})
    await send('Input.dispatchMouseEvent', {type: 'mousePressed', x: sx, y: sy, button: 'left', buttons: 1, clickCount: 1})
    for (let i = 1; i <= steps; i++) {
      await send('Input.dispatchMouseEvent', {
        type: 'mouseMoved',
        x: sx + (ex - sx) * i / steps,
        y: sy + (ey - sy) * i / steps,
        button: 'left',
        buttons: 1,
      })
      await pause(8)
    }
    await frame()
    if (opts.onHeld) await opts.onHeld()
    if (!opts.skipRelease) {
      await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: ex, y: ey, button: 'left', clickCount: 1})
      await frame()
    }
  }

  await send('Page.enable')
  await send('Runtime.enable')
  await send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 820, deviceScaleFactor: 1, mobile: false})
  await send('Page.navigate', {url: `http://127.0.0.1:${port}/`})
  assert.equal(await waitFor('document.querySelector(".flow-block") && !document.querySelector(".view-switch button")?.disabled'), true, 'Flow view failed to mount')
  await waitFor('!document.documentElement.dataset.scene', 2000)
  return {send, evaluate, waitFor, frame, drag, pageErrors}
}

test('TE-8C-C2-C Flow & Timeline drag, validation, cancel, undo/redo, appearance matrix and reduced motion', {timeout: 120000}, async t => {
  const {html, chunks, extraCss} = await buildHarness()
  const {send, evaluate, waitFor, frame, drag, pageErrors} = await openChrome(t, html, chunks, extraCss)

  // 1. Clipped cross-month Flow blocks hide fake resize handles
  const clippedAttrs = await evaluate(`(() => {
    const startClip = document.querySelector('.flow-block[data-record="ev-clipped-start"]');
    const endClip = document.querySelector('.flow-block[data-record="ev-clipped-end"]');
    return {
      startClipIsStart: startClip?.dataset.start,
      startClipIsEnd: startClip?.dataset.end,
      startClipHasStartEdge: !!startClip?.querySelector('.flow-resize-edge.is-start'),
      endClipIsStart: endClip?.dataset.start,
      endClipIsEnd: endClip?.dataset.end,
      endClipHasEndEdge: !!endClip?.querySelector('.flow-resize-edge.is-end'),
    };
  })()`)
  assert.deepEqual(clippedAttrs, {
    startClipIsStart: 'false',
    startClipIsEnd: 'true',
    startClipHasStartEdge: false,
    endClipIsStart: 'true',
    endClipIsEnd: 'false',
    endClipHasEndEdge: false,
  })

  // 2. Flow move across days + direct release commit (zero confirmation modal)
  const flowPts = await evaluate(`(() => {
    const b = document.querySelector('.flow-block[data-record="ev-flow-main"]');
    const r = b.getBoundingClientRect();
    const targetCell = document.querySelector('.flow-date[data-axis-day="2026-12-09"]').getBoundingClientRect();
    const nextWeekCell = document.querySelector('.flow-date[data-axis-day="2026-12-16"]').getBoundingClientRect();
    return {
      cx: r.left + r.width / 2,
      cy: r.top + r.height / 2,
      dx9: targetCell.left + targetCell.width / 2,
      dy9: targetCell.top + targetCell.height / 2,
      dx16: nextWeekCell.left + nextWeekCell.width / 2,
      dy16: nextWeekCell.top + nextWeekCell.height / 2,
    };
  })()`)

  await drag(flowPts.cx, flowPts.cy, flowPts.dx16, flowPts.dy16, {
    onHeld: async () => {
      const held = await evaluate(`(() => {
        const g = document.querySelector('.schedule-ghost[data-preview]');
        return {
          schedule: g?.dataset.schedule,
          preview: g?.dataset.preview,
          color: g?.style.getPropertyValue('--item-color'),
          liftedCount: document.querySelectorAll('[data-lifted]').length,
          dropTarget: document.querySelector('[data-drop-target]')?.dataset.axisDay,
          previewsDuringMove: window.__dragTest.previewCalls.length,
          commitsDuringMove: window.__dragTest.commitCalls.length,
        };
      })()`)
      assert.equal(held.schedule, 'flow')
      assert.equal(held.preview, '2026-12-16')
      assert.equal(held.color.trim(), '#467CD9')
      assert.equal(held.liftedCount, 1)
      assert.equal(held.dropTarget, '2026-12-16')
      assert.equal(held.previewsDuringMove, 0)
      assert.equal(held.commitsDuringMove, 0)
    },
  })
  assert.equal(await waitFor('!document.querySelector(".schedule-ghost") && window.__dragTest.commitCalls.length === 1'), true)
  const afterCrossWeek = await evaluate(`(() => {
    const p = window.__dragTest.previewCalls.at(-1);
    const c = window.__dragTest.commitCalls.at(-1);
    const ev = window.__dragTest.events.find(e => e.id === 'ev-flow-main');
    return {
      dialogOpen: !!document.querySelector('dialog[open]'),
      previewId: p.id, commitId: c.id,
      samePayload: p.payload === c.payload,
      sameCursor: p.cursor.seq === c.cursor.seq && p.cursor.revision.generation === c.cursor.revision.generation,
      operation: c.operation,
      parsed: p.parsed,
      start: ev.start, end: ev.end,
      alertText: document.querySelector('.statusbar-alert')?.textContent || '',
    };
  })()`)
  assert.equal(afterCrossWeek.dialogOpen, false)
  assert.equal(afterCrossWeek.previewId, 'ev-flow-main')
  assert.equal(afterCrossWeek.commitId, 'ev-flow-main')
  assert.equal(afterCrossWeek.samePayload, true)
  assert.equal(afterCrossWeek.sameCursor, true)
  assert.match(afterCrossWeek.operation, /^[0-9a-f-]{36}$/i)
  assert.equal(afterCrossWeek.parsed.edge, 'move')
  assert.equal(afterCrossWeek.start, '2026-12-15')
  assert.equal(afterCrossWeek.end, '2026-12-17')
  assert.equal(afterCrossWeek.alertText, '')

  // 3. Flow right-edge resize widens ghost & extends end date
  const resizePts = await evaluate(`(() => {
    const b = document.querySelector('.flow-block[data-record="ev-flow-main"]');
    const r = b.getBoundingClientRect();
    const cell18 = document.querySelector('.flow-date[data-axis-day="2026-12-18"]').getBoundingClientRect();
    return {sx: r.right - 3, sy: r.top + r.height / 2, ex: cell18.left + cell18.width / 2, ey: cell18.top + cell18.height / 2};
  })()`)
  await drag(resizePts.sx, resizePts.sy, resizePts.ex, resizePts.ey, {
    onHeld: async () => {
      const wide = await evaluate(`document.querySelector('.schedule-ghost[data-preview]').offsetWidth > document.querySelector('[data-lifted]').offsetWidth`)
      assert.equal(wide, true)
    },
  })
  assert.equal(await waitFor('!document.querySelector(".schedule-ghost") && window.__dragTest.commitCalls.length === 2'), true)
  assert.equal(await evaluate(`window.__dragTest.events.find(e => e.id === 'ev-flow-main').end`), '2026-12-18')

  // 4. Undo (Ctrl+Z) & Redo (Ctrl+Y) + dual-window changed refresh
  await send('Input.dispatchKeyEvent', {type: 'keyDown', key: 'z', code: 'KeyZ', modifiers: 2})
  await send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'z', code: 'KeyZ', modifiers: 2})
  assert.equal(await waitFor('window.__dragTest.undoCalls === 1 && window.__dragTest.events.find(e => e.id === "ev-flow-main").end === "2026-12-17"'), true)
  await send('Input.dispatchKeyEvent', {type: 'keyDown', key: 'y', code: 'KeyY', modifiers: 2})
  await send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'y', code: 'KeyY', modifiers: 2})
  assert.equal(await waitFor('window.__dragTest.redoCalls === 1 && window.__dragTest.events.find(e => e.id === "ev-flow-main").end === "2026-12-18"'), true)
  await evaluate(`window.__dragTest.broadcastExternalUpdate('ev-flow-narrow', '2026-12-19', '2026-12-19')`)
  assert.equal(await waitFor('document.querySelector(".flow-block[data-record=\\"ev-flow-narrow\\"]") && document.querySelector(".flow-block[data-record=\\"ev-flow-narrow\\"]").getBoundingClientRect().left > 0'), true)

  // 5. Invalid drop outside grid -> bounce back + Chinese error + clean removal
  const outsidePts = await evaluate(`(() => {
    const r = document.querySelector('.flow-block[data-record="ev-flow-main"]').getBoundingClientRect();
    return {sx: r.left + r.width / 2, sy: r.top + r.height / 2, ex: 12, ey: 12};
  })()`)
  const prevBeforeOut = await evaluate('window.__dragTest.previewCalls.length')
  await drag(outsidePts.sx, outsidePts.sy, outsidePts.ex, outsidePts.ey, {
    onHeld: async () => {
      assert.equal(await evaluate(`document.querySelector('.schedule-ghost')?.dataset.preview`), '移出区域')
    },
  })
  assert.equal(await waitFor('!document.querySelector(".schedule-ghost") && !!document.querySelector(".statusbar-alert")'), true)
  assert.equal(await evaluate('window.__dragTest.previewCalls.length'), prevBeforeOut)
  assert.match(await evaluate('document.querySelector(".statusbar-alert .status-msg").textContent'), /已移出可放置区域/)

  // 6. C2-A error codes & preview cursor mismatch & noop
  const rejectionCases = [
    ["Error invoking remote method 'bridge': ValueError: ambiguous_schedule", /多个时间块/],
    ["Error: deadline_only", /固定截止/],
    ["Error: invalid_schedule_anchor", /有效排期日期/],
    ["Error: clipped_schedule_edge", /跨月被截断/],
    ["Error: point_move_only", /单一时间点/],
    ["Error: snooze_review_required", /暂缓提醒/],
    ["Error: display_day_mismatch", /时区偏移/],
    ["Error: start_ambiguous_time", /夏令时重复时刻/],
    ["Error: nonexistent_time", /夏令时跳过时刻/],
  ]
  const commitBaseline = await evaluate('window.__dragTest.commitCalls.length')
  const pts2 = await evaluate(`(() => {
    const r = document.querySelector('.flow-block[data-record="ev-flow-main"]').getBoundingClientRect();
    const cell = document.querySelector('.flow-date[data-axis-day="2026-12-19"]').getBoundingClientRect();
    return {sx: r.left + r.width / 2, sy: r.top + r.height / 2, ex: cell.left + cell.width / 2, ey: cell.top + cell.height / 2};
  })()`)
  for (const [errStr, expectedRe] of rejectionCases) {
    const prevCount = await evaluate('window.__dragTest.previewCalls.length')
    await evaluate(`window.__dragTest.nextPreviewError = ${JSON.stringify(errStr)}`)
    await drag(pts2.sx, pts2.sy, pts2.ex, pts2.ey)
    assert.equal(await waitFor(`window.__dragTest.previewCalls.length === ${prevCount + 1} && !document.querySelector(".schedule-ghost") && !!document.querySelector(".statusbar-alert")`), true, errStr)
    const msg = await evaluate('document.querySelector(".statusbar-alert .status-msg")?.textContent || ""')
    assert.match(msg, expectedRe, errStr)
    assert.doesNotMatch(msg, /Error invoking remote method/i)
  }
  const prevMismatch = await evaluate('window.__dragTest.previewCalls.length')
  await evaluate(`window.__dragTest.nextPreviewCursorOffset = 5`)
  await drag(pts2.sx, pts2.sy, pts2.ex, pts2.ey)
  assert.equal(await waitFor(`window.__dragTest.previewCalls.length === ${prevMismatch + 1} && !document.querySelector(".schedule-ghost") && !!document.querySelector(".statusbar-alert")`), true)
  assert.match(await evaluate('document.querySelector(".statusbar-alert .status-msg").textContent'), /日程数据已更新/)

  const prevNoop = await evaluate('window.__dragTest.previewCalls.length')
  await evaluate(`window.__dragTest.nextPreviewNoop = true`)
  await drag(pts2.sx, pts2.sy, pts2.ex, pts2.ey)
  assert.equal(await waitFor(`window.__dragTest.previewCalls.length === ${prevNoop + 1} && !document.querySelector(".schedule-ghost") && !!document.querySelector(".statusbar-alert")`), true)
  assert.match(await evaluate('document.querySelector(".statusbar-alert .status-msg").textContent'), /排期未发生变化/)
  assert.equal(await evaluate('window.__dragTest.commitCalls.length'), commitBaseline)

  // Clicking a date clears transient alert banner
  await evaluate('document.querySelector(\'.flow-date[data-axis-day="2026-12-20"]\').click()')
  assert.equal(await waitFor('!document.querySelector(".statusbar-alert")'), true)

  // 7. Escape / blur / visibilitychange cancel + post-cancel click NOT swallowed
  await drag(pts2.sx, pts2.sy, pts2.ex, pts2.ey, {
    skipRelease: true,
    onHeld: async () => {
      await send('Input.dispatchKeyEvent', {type: 'keyDown', key: 'Escape', code: 'Escape'})
      await send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Escape', code: 'Escape'})
    },
  })
  await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: pts2.ex, y: pts2.ey, button: 'left', clickCount: 1})
  assert.equal(await waitFor('!document.querySelector(".schedule-ghost")'), true)
  await evaluate(`(() => {
    const r = document.querySelector('.flow-block[data-record="ev-flow-narrow"]').getBoundingClientRect();
    window.__clickProbe = {x: r.left + r.width / 2, y: r.top + r.height / 2};
  })()`)
  const probe = await evaluate('window.__clickProbe')
  await send('Input.dispatchMouseEvent', {type: 'mousePressed', x: probe.x, y: probe.y, button: 'left', buttons: 1, clickCount: 1})
  await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: probe.x, y: probe.y, button: 'left', clickCount: 1})
  assert.equal(await waitFor('document.querySelector(".selected-item h2")?.textContent?.includes("单日短块")'), true, 'Post-Escape click must NOT be swallowed')

  // Mid-drag cursor bump aborts cleanly with stale message & bounce back
  await drag(pts2.sx, pts2.sy, pts2.ex, pts2.ey, {
    skipRelease: true,
    onHeld: async () => {
      await evaluate('window.__dragTest.bumpCursorOnly()')
    },
  })
  await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: pts2.ex, y: pts2.ey, button: 'left', clickCount: 1})
  assert.equal(await waitFor('!document.querySelector(".schedule-ghost") && /已更新/.test(document.querySelector(".statusbar-alert .status-msg")?.textContent || "")'), true)

  // Blur cancel also leaves next click intact
  await drag(pts2.sx, pts2.sy, pts2.ex, pts2.ey, {
    skipRelease: true,
    onHeld: async () => {
      await evaluate('window.dispatchEvent(new Event("blur"))')
    },
  })
  await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: pts2.ex, y: pts2.ey, button: 'left', clickCount: 1})
  assert.equal(await waitFor('!document.querySelector(".schedule-ghost")'), true)
  const dayClick = await evaluate(`(() => {
    const r = document.querySelector('.flow-date[data-axis-day="2026-12-22"]').getBoundingClientRect();
    return {x: r.left + r.width / 2, y: r.top + r.height / 2};
  })()`)
  await send('Input.dispatchMouseEvent', {type: 'mousePressed', x: dayClick.x, y: dayClick.y, button: 'left', buttons: 1, clickCount: 1})
  await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: dayClick.x, y: dayClick.y, button: 'left', clickCount: 1})
  assert.equal(await waitFor('document.querySelector(\'.flow-date[data-axis-day="2026-12-22"]\')?.getAttribute("aria-pressed") === "true"'), true, 'Post-blur click must NOT be swallowed')

  // visibilitychange cancel clears ghost synchronously without committing
  const prevVis = await evaluate('window.__dragTest.previewCalls.length')
  await drag(pts2.sx, pts2.sy, pts2.ex, pts2.ey, {
    skipRelease: true,
    onHeld: async () => {
      await evaluate(`(() => {
        Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
        document.dispatchEvent(new Event('visibilitychange'));
      })()`)
    },
  })
  await evaluate(`delete Object.getPrototypeOf(document).hidden; delete document.hidden;`)
  await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: pts2.ex, y: pts2.ey, button: 'left', clickCount: 1})
  assert.equal(await waitFor('!document.querySelector(".schedule-ghost")'), true)
  assert.equal(await evaluate('window.__dragTest.previewCalls.length'), prevVis)

  // Rapid consecutive drag lock while first commit is in flight
  await evaluate('window.__dragTest.holdCommit = true')
  const countBeforeLock = await evaluate('window.__dragTest.previewCalls.length')
  await drag(pts2.sx, pts2.sy, pts2.ex, pts2.ey)
  await pause(40)
  await drag(probe.x, probe.y, pts2.ex, pts2.ey)
  assert.equal(await evaluate('window.__dragTest.previewCalls.length'), countBeforeLock + 1, 'Second drag during pending commit must be ignored')
  await evaluate('window.__dragTest.resolvePendingCommits()')
  assert.equal(await waitFor('!document.querySelector(".schedule-ghost")'), true)

  // 8. Timeline view: clipped cross-month segments hide fake handles + rail-locked ghost + resize + direct commit
  await evaluate(`Array.from(document.querySelectorAll('.view-switch button')).find(b => b.textContent.includes('时间轴')).click()`)
  assert.equal(await waitFor('!!document.querySelector(".axis-segment[data-record=\\"ev-flow-main\\"]") && !document.documentElement.dataset.scene'), true)
  const timelineClippedAttrs = await evaluate(`(() => {
    const startClip = document.querySelector('.axis-segment[data-record="ev-clipped-start"]');
    const endClip = document.querySelector('.axis-segment[data-record="ev-clipped-end"]');
    return {
      startClipIsStart: startClip?.dataset.start,
      startClipIsEnd: startClip?.dataset.end,
      startClipHasStartEdge: !!startClip?.querySelector('.axis-resize-edge.is-start'),
      endClipIsStart: endClip?.dataset.start,
      endClipIsEnd: endClip?.dataset.end,
      endClipHasEndEdge: !!endClip?.querySelector('.axis-resize-edge.is-end'),
    };
  })()`)
  assert.deepEqual(timelineClippedAttrs, {
    startClipIsStart: 'false',
    startClipIsEnd: 'true',
    startClipHasStartEdge: false,
    endClipIsStart: 'true',
    endClipIsEnd: 'false',
    endClipHasEndEdge: false,
  })
  await evaluate(`document.querySelector('.axis-segment[data-record="ev-flow-main"]').scrollIntoView({inline: 'center', block: 'center'})`)
  await frame()
  const axisPts = await evaluate(`(() => {
    const seg = document.querySelector('.axis-segment[data-record="ev-flow-main"]');
    const r = seg.getBoundingClientRect();
    const dayCell = document.querySelector('.axis-day[data-axis-day="2026-12-16"]').getBoundingClientRect();
    return {
      cx: r.left + r.width / 2,
      cy: r.top + r.height / 2,
      boxTop: r.top,
      ex: dayCell.left + dayCell.width / 2,
      ey: r.top + r.height / 2 + 60,
    };
  })()`)
  const axisCommitsBefore = await evaluate('window.__dragTest.commitCalls.length')
  await drag(axisPts.cx, axisPts.cy, axisPts.ex, axisPts.ey, {
    onHeld: async () => {
      const held = await evaluate(`(() => {
        const g = document.querySelector('.schedule-ghost[data-preview]');
        return {
          schedule: g?.dataset.schedule,
          ink: g?.dataset.ink,
          top: g?.getBoundingClientRect().top,
        };
      })()`)
      assert.equal(held.schedule, 'timeline')
      assert.equal(held.ink, 'light')
      assert.ok(Math.abs(held.top - axisPts.boxTop) <= 5, `Timeline ghost vertical wobble exceeded rail limit: ${held.top} vs ${axisPts.boxTop}`)
    },
  })
  assert.equal(await waitFor(`!document.querySelector(".schedule-ghost") && window.__dragTest.commitCalls.length === ${axisCommitsBefore + 1}`), true)

  // Timeline right-edge resize widens ghost & commits +1 day without dialog
  await evaluate(`document.querySelector('.axis-segment[data-record="ev-flow-main"]').scrollIntoView({inline: 'center', block: 'center'})`)
  await frame()
  const axisResizePts = await evaluate(`(() => {
    const ev = window.__dragTest.events.find(e => e.id === 'ev-flow-main');
    const seg = document.querySelector('.axis-segment[data-record="ev-flow-main"]');
    const r = seg.getBoundingClientRect();
    const endCell = document.querySelector('.axis-day[data-axis-day="' + ev.end + '"]').getBoundingClientRect();
    return {
      oldEnd: ev.end,
      sx: r.right - 2,
      sy: r.top + r.height / 2,
      ex: endCell.left + endCell.width * 1.5,
      ey: r.top + r.height / 2,
    };
  })()`)
  await drag(axisResizePts.sx, axisResizePts.sy, axisResizePts.ex, axisResizePts.ey, {
    onHeld: async () => {
      const wide = await evaluate(`document.querySelector('.schedule-ghost[data-preview]').offsetWidth > document.querySelector('[data-lifted]').offsetWidth`)
      assert.equal(wide, true, 'Timeline right-edge resize must widen ghost')
    },
  })
  assert.equal(await waitFor(`!document.querySelector(".schedule-ghost") && window.__dragTest.commitCalls.length === ${axisCommitsBefore + 2}`), true)
  const resizedEnd = await evaluate(`({end: window.__dragTest.events.find(e => e.id === 'ev-flow-main').end, dialogOpen: !!document.querySelector('dialog[open]')})`)
  assert.ok(resizedEnd.end > axisResizePts.oldEnd, `Timeline resize must extend end date beyond ${axisResizePts.oldEnd}, got ${resizedEnd.end}`)
  assert.equal(resizedEnd.dialogOpen, false)

  // 9. Appearance matrix across Modern/Slate x Light/Dark x Solid/Frosted (zero backdrop-filter)
  for (const [theme, appearance_mode, material] of [
    ['modern', 'light', 'solid'],
    ['modern', 'dark', 'frosted'],
    ['slate', 'light', 'frosted'],
    ['slate', 'dark', 'solid'],
  ]) {
    await evaluate(`window.__dragTest.setAppearance(${JSON.stringify({theme, appearance_mode, material})})`)
    await frame()
    await evaluate(`document.querySelector('.axis-segment[data-record="ev-flow-main"]').scrollIntoView({inline: 'center', block: 'center'})`)
    await frame()
    const segPts = await evaluate(`(() => {
      const r = document.querySelector('.axis-segment[data-record="ev-flow-main"]').getBoundingClientRect();
      return {sx: r.left + r.width / 2, sy: r.top + r.height / 2, ex: r.left + r.width / 2 + 45, ey: r.top + r.height / 2};
    })()`)
    await drag(segPts.sx, segPts.sy, segPts.ex, segPts.ey, {
      skipRelease: true,
      onHeld: async () => {
        const style = await evaluate(`(() => {
          const g = document.querySelector('.schedule-ghost[data-preview]');
          const cs = getComputedStyle(g);
          const root = document.querySelector('main.workspace');
          return {
            theme: root.dataset.theme,
            colorMode: root.dataset.colorMode,
            material: root.dataset.material,
            backdrop: cs.backdropFilter,
            bg: cs.backgroundColor,
            fg: cs.color,
          };
        })()`)
        assert.equal(style.theme, theme)
        assert.equal(style.colorMode, appearance_mode)
        assert.equal(style.material, material)
        assert.equal(style.backdrop, 'none')
        assert.notEqual(style.bg, 'rgba(0, 0, 0, 0)')
      },
    })
    await evaluate('window.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape"}))')
    await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: segPts.ex, y: segPts.ey, button: 'left', clickCount: 1})
    await waitFor('!document.querySelector(".schedule-ghost")')
  }

  // 10. Reduced motion: zero ghost animations & synchronous removal on release
  await send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-reduced-motion', value: 'reduce'}]})
  await frame()
  await evaluate(`document.querySelector('.axis-segment[data-record="ev-flow-main"]').scrollIntoView({inline: 'center', block: 'center'})`)
  await frame()
  const rmPts = await evaluate(`(() => {
    const r = document.querySelector('.axis-segment[data-record="ev-flow-main"]').getBoundingClientRect();
    const cell = document.querySelector('.axis-day[data-axis-day="2026-12-20"]').getBoundingClientRect();
    return {sx: r.left + r.width / 2, sy: r.top + r.height / 2, ex: cell.left + cell.width / 2, ey: r.top + r.height / 2};
  })()`)
  await drag(rmPts.sx, rmPts.sy, rmPts.ex, rmPts.ey, {
    onHeld: async () => {
      assert.equal(await evaluate(`document.querySelector('.schedule-ghost')?.getAnimations().length`), 0)
    },
  })
  assert.equal(await evaluate(`document.querySelector('.schedule-ghost')`), null, 'Reduced motion must remove ghost synchronously')
  assert.deepEqual(pageErrors, [])
})
