import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {mkdtemp,readFile,rm} from 'node:fs/promises'
import http from 'node:http'
import os from 'node:os'
import {join} from 'node:path'
import test from 'node:test'
import {createElement} from 'react'
import {renderToStaticMarkup} from 'react-dom/server'
import {build,createServer} from 'vite'

const root = import.meta.dirname
const chromePath = process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const pause = ms => new Promise(resolve => setTimeout(resolve, ms))

test('elapsed duration helper formats minutes, hours, and DST 23h/25h accurately', async () => {
  const server = await createServer({
    root,
    server: {middlewareMode: true, hmr: false},
    optimizeDeps: {noDiscovery: true, include: []},
    appType: 'custom',
  })
  try {
    const {formatElapsedDuration} = await server.ssrLoadModule('/time-motion.ts')
    assert.equal(formatElapsedDuration(15), '15 分钟')
    assert.equal(formatElapsedDuration(60), '1 小时')
    assert.equal(formatElapsedDuration(90), '1 小时 30 分钟')
    assert.equal(formatElapsedDuration(23 * 60), '23 小时')
    assert.equal(formatElapsedDuration(25 * 60), '25 小时')
  } finally {
    await server.close()
  }
})

test('authoritative conflicts isolate exact blockId & occurrenceId and ignore incomplete or visual-only overlaps', async () => {
  const server = await createServer({
    root,
    server: {middlewareMode: true, hmr: false},
    optimizeDeps: {noDiscovery: true, include: []},
    appType: 'custom',
  })
  try {
    const {Grid} = await server.ssrLoadModule('/time-grid.tsx')
    const cursor = {session: 'c', seq: 1, epoch: 'e', revision: {session: 'r', generation: 1, epoch: 'e', handle: 'h'}}
    const orig = '2027-01-05T16:00:00+00:00'
    const at = m => new Date(Date.parse(orig) + m * 60000).toISOString().replace('.000Z', '+00:00')
    const baseData = {
      contract: 2,
      cursor,
      zone: 'Asia/Shanghai',
      incomplete: false,
      warnings: [],
      events: [
        {
          eventId: 'multi-blk', occurrenceId: null, title: '双块事项', color: '#467CD9', categoryId: null,
          done: false, eventType: 'general', anchorKind: null, anchorAvailability: null, floatingDate: null, floatingTime: null, deadline: null,
          blocks: [
            {blockId: 'b1', start: {instant: at(540), clock: '09:00'}, end: {instant: at(600), clock: '10:00'}},
            {blockId: 'b2', start: {instant: at(720), clock: '12:00'}, end: {instant: at(780), clock: '13:00'}},
          ],
        },
        {
          eventId: 'rec', occurrenceId: 'occ-1', title: '例会实例一', color: '#8961D2', categoryId: null,
          done: false, eventType: 'general', anchorKind: null, anchorAvailability: null, floatingDate: null, floatingTime: null, deadline: null,
          blocks: [{blockId: 'rb', start: {instant: at(720), clock: '12:00'}, end: {instant: at(780), clock: '13:00'}}],
        },
        {
          eventId: 'rec', occurrenceId: 'occ-2', title: '例会实例二', color: '#8961D2', categoryId: null,
          done: false, eventType: 'general', anchorKind: null, anchorAvailability: null, floatingDate: null, floatingTime: null, deadline: null,
          blocks: [{blockId: 'rb', start: {instant: at(840), clock: '14:00'}, end: {instant: at(900), clock: '15:00'}}],
        },
      ],
      days: [{
        date: '2027-01-06',
        minutes: 1440,
        origin: orig,
        ticks: Array.from({length: 24}, (_, i) => String(i).padStart(2, '0') + ':00'),
        items: [],
        anchors: [],
        deadlines: [],
        points: [],
        slices: [
          {eventId: 'multi-blk', occurrenceId: null, blockId: 'b1', start: at(540), end: at(600), availability: 'busy', startClock: '09:00', endClock: '10:00', startMinute: 540, endMinute: 600},
          {eventId: 'multi-blk', occurrenceId: null, blockId: 'b2', start: at(720), end: at(780), availability: 'busy', startClock: '12:00', endClock: '13:00', startMinute: 720, endMinute: 780},
          {eventId: 'rec', occurrenceId: 'occ-1', blockId: 'rb', start: at(720), end: at(780), availability: 'busy', startClock: '12:00', endClock: '13:00', startMinute: 720, endMinute: 780},
          {eventId: 'rec', occurrenceId: 'occ-2', blockId: 'rb', start: at(840), end: at(900), availability: 'busy', startClock: '14:00', endClock: '15:00', startMinute: 840, endMinute: 900},
        ],
      }],
      conflicts: [{
        first: {eventId: 'multi-blk', occurrenceId: null, blockId: 'b2'},
        second: {eventId: 'rec', occurrenceId: 'occ-1', blockId: 'rb'},
        start: at(720),
        end: at(780),
      }],
    }
    const html = renderToStaticMarkup(createElement(Grid, {
      data: baseData, date: '2027-01-06', today: '2027-01-06', single: true, filters: null, focus: '', select: () => {},
    }))
    // Exactly two cards flagged as conflicted (b2 and occ-1 rb); b1 and occ-2 stay clean!
    assert.equal((html.match(/data-conflict="true"/g) || []).length, 2)
    assert.match(html, /1 处时间冲突/)

    // Incomplete range suppresses authoritative conflict indicators
    const incompleteHtml = renderToStaticMarkup(createElement(Grid, {
      data: {...baseData, incomplete: true}, date: '2027-01-06', today: '2027-01-06', single: true, filters: null, focus: '', select: () => {},
    }))
    assert.equal((incompleteHtml.match(/data-conflict="true"/g) || []).length, 0)
  } finally {
    await server.close()
  }
})

async function buildHarness() {
  const virtualEntry = join(root, '__te_ui_2_interaction__.tsx')
  const cssFiles = [
    'tailwind.css', 'tokens.css', 'modern.css', 'workspace.css', 'editor.css',
    'interaction.css', 'time-grid.css', 'time-desktop-grid.css', 'time-editor.css',
  ].map(f => join(root, f).replace(/\\/g, '/'))

  const source = `
import {useEffect, useMemo, useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
${cssFiles.map(p => `import ${JSON.stringify(p)}`).join('\n')}
import {TimeGrid} from './time-grid'
import {monday, shift} from './time-grid-model'

const session = 'te2', epoch = 'e1'
const makeCursor = seq => ({session, seq, epoch, revision: {session: 'r', generation: seq, epoch, handle: 'h'}})
const zone = 'Asia/Shanghai'
const ticks = Array.from({length: 24}, (_, i) => String(i).padStart(2, '0') + ':00')
const originFor = d => new Date(Date.parse(d + 'T00:00:00+08:00')).toISOString().replace('.000Z', '+08:00')
const instAt = (d, mins) => new Date(Date.parse(d + 'T00:00:00+08:00') + mins * 60000).toISOString().replace('.000Z', '+08:00')

function buildWeekData(first, cur, opts = {}) {
  const days = Array.from({length: 7}, (_, i) => {
    const date = shift(first, i)
    return {
      date,
      minutes: 1440,
      origin: new Date(Date.parse(date + 'T00:00:00+08:00')).toISOString(),
      ticks,
      items: [],
      anchors: [],
      deadlines: [],
      points: [],
      slices: [],
    }
  })
  const d0 = days[0].date, d1 = days[1].date, d2 = days[2].date, d5 = days[5].date, d6 = days[6].date
  const events = [
    {
      eventId: 'ev-a', occurrenceId: null, title: '上午方案讨论', color: '#467CD9', categoryId: null,
      done: false, eventType: 'general', anchorKind: null, anchorAvailability: null, floatingDate: null, floatingTime: null, deadline: null,
      blocks: [{blockId: 'b-a', start: {instant: instAt(d2, 540), clock: '09:00'}, end: {instant: instAt(d2, 645), clock: '10:45'}}],
    },
    {
      eventId: 'ev-b', occurrenceId: null, title: '并发实验校准', color: '#269780', categoryId: null,
      done: false, eventType: 'urgent', anchorKind: null, anchorAvailability: null, floatingDate: null, floatingTime: null, deadline: null,
      blocks: [{blockId: 'b-b', start: {instant: instAt(d2, 570), clock: '09:30'}, end: {instant: instAt(d2, 630), clock: '10:30'}}],
    },
    {
      eventId: 'ev-night', occurrenceId: null, title: '跨夜连续实验', color: '#8961D2', categoryId: null,
      done: false, eventType: 'general', anchorKind: null, anchorAvailability: null, floatingDate: null, floatingTime: null, deadline: null,
      blocks: [{blockId: 'b-n', start: {instant: instAt(d5, 1380), clock: '23:00'}, end: {instant: instAt(d6, 90), clock: '01:30'}}],
    },
  ]
  days[2].slices.push(
    {eventId: 'ev-a', occurrenceId: null, blockId: 'b-a', start: instAt(d2, 540), end: instAt(d2, 645), availability: 'busy', startClock: '09:00', endClock: '10:45', startMinute: 540, endMinute: 645},
    {eventId: 'ev-b', occurrenceId: null, blockId: 'b-b', start: instAt(d2, 570), end: instAt(d2, 630), availability: 'busy', startClock: '09:30', endClock: '10:30', startMinute: 570, endMinute: 630},
  )
  days[5].slices.push(
    {eventId: 'ev-night', occurrenceId: null, blockId: 'b-n', start: instAt(d5, 1380), end: instAt(d6, 0), availability: 'busy', startClock: '23:00', endClock: '00:00', startMinute: 1380, endMinute: 1440},
  )
  days[6].slices.push(
    {eventId: 'ev-night', occurrenceId: null, blockId: 'b-n', start: instAt(d6, 0), end: instAt(d6, 90), availability: 'busy', startClock: '00:00', endClock: '01:30', startMinute: 0, endMinute: 90},
  )
  for (let i = 0; i < 4; i++) {
    const id = 'all-' + i
    events.push({
      eventId: id, occurrenceId: null, title: '全天任务 ' + (i + 1), color: '#CC8126', categoryId: null,
      done: i === 3, eventType: 'general', anchorKind: 'date', anchorAvailability: 'free', floatingDate: d0, floatingTime: null, deadline: null, blocks: [],
    })
    days[0].anchors.push({eventId: id, occurrenceId: null})
  }
  return {
    contract: 2, cursor: cur, zone, days, events, incomplete: false, warnings: [],
    conflicts: opts.withConflicts ? [{
      first: {eventId: 'ev-a', occurrenceId: null, blockId: 'b-a'},
      second: {eventId: 'ev-b', occurrenceId: null, blockId: 'b-b'},
      start: instAt(d2, 570), end: instAt(d2, 630),
    }] : [],
  }
}

window.__testState = {delayMs: 0, failNext: false, previewOutcome: 'clean', saveCount: 0, cursorSeq: 1}
const drafts = new Map()

function App() {
  const [date, setDate] = useState('2027-01-06')
  const [single, setSingle] = useState(false)
  const [seq, setSeq] = useState(1)
  const cursor = useMemo(() => makeCursor(seq), [seq])

  window.timeDesktop = {
    read: async ({eventId}) => ({cursor: makeCursor(window.__testState.cursorSeq), eventId, draft: drafts.get(eventId) || {
      title: '日程', priority: 'general',
      placement: {kind: 'timed', availability: 'busy', start: {local: '2027-01-06T09:00', zone}, end: {local: '2027-01-06T10:45', zone}},
      deadline: {mode: 'none'}, estimateMinutes: null,
    }}),
    preview: async () => {
      const m = window.__testState.previewOutcome
      return {
        cursor,
        late: m === 'late',
        incomplete: false,
        conflicts: m === 'conflict' ? ['并发实验校准'] : [],
        count: m === 'conflict' ? 1 : 0,
      }
    },
    save: async ({eventId, draft}) => {
      window.__testState.saveCount++
      const nextSeq = ++window.__testState.cursorSeq
      const nextCur = makeCursor(nextSeq)
      drafts.set(eventId || 'new-1', draft)
      setSeq(nextSeq)
      return {cursor: nextCur, eventId: eventId || 'new-1', committedRevision: nextSeq, changed: true, replayed: false}
    },
    grid: async ({start, end, target}) => {
      const fmt = ms => {
        const d = new Date(ms + 8 * 3600000)
        return d.toISOString().slice(0, 16)
      }
      const d = {
        title: target?.eventId === 'ev-b' ? '并发实验校准' : target ? '上午方案讨论' : '新安排',
        priority: target?.eventId === 'ev-b' ? 'urgent' : 'general',
        placement: {kind: 'timed', availability: 'busy', start: {local: fmt(start), zone}, end: {local: fmt(end), zone}},
        deadline: {mode: 'none'},
        estimateMinutes: null,
      }
      if (target) drafts.set(target.eventId, d)
      return {cursor, draft: d}
    },
    remove: async () => ({cursor, changed: false, replayed: false, committedRevision: seq}),
  }

  const api = useMemo(() => ({
    timeRange: async ({fromDate, cursor: c}) => {
      if (window.__testState.delayMs > 0) await new Promise(r => setTimeout(r, window.__testState.delayMs))
      if (window.__testState.failNext) {
        window.__testState.failNext = false
        throw Error('network_error')
      }
      return buildWeekData(fromDate, c, {withConflicts: true})
    },
  }), [])

  useEffect(() => {
    window.__nav = {
      nextWeek: () => setDate(d => shift(d, 7)),
      prevWeek: () => setDate(d => shift(d, -7)),
      setDate,
      setSingle,
    }
  }, [])

  return <main className="workspace" data-theme="slate" data-color-mode="light" data-material="frosted">
    <div className="work-layout"><div className="work-main"><section className="work-center">
      <TimeGrid api={api} cursor={cursor} date={date} today="2027-01-06" single={single}
        filters={null} focus="" select={(d, s) => { setDate(d); setSingle(s) }}/>
    </section></div></div>
  </main>
}

createRoot(document.getElementById('root')!).render(<App />)
`
  const res = await build({
    root,
    mode: 'te8',
    logLevel: 'error',
    plugins: [{
      name: 'te-ui-2-harness',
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
  const html = `<!doctype html><html lang="zh-CN" data-theme="slate" data-color-mode="light" data-material="frosted"><head><meta charset="utf-8"><style>${cssAsset.source}</style></head><body><div id="root"></div><script type="module" src="/${jsAsset.fileName}"></script></body></html>`
  return {html, chunks}
}

test('TE-UI-2 spatial continuity, gesture anchors/HUD, midnight linking, banners & bounded rAF perf', async t => {
  const {html, chunks} = await buildHarness()
  const tempDir = await mkdtemp(join(os.tmpdir(), 'te-ui-2-chrome-'))
  const server = http.createServer((req, res) => {
    const code = chunks.get(req.url)
    if (code !== undefined) {
      res.writeHead(200, {'Content-Type': 'application/javascript; charset=utf-8'})
      res.end(code)
      return
    }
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
    catch { await pause(100) }
  }
  assert.ok(devPort, 'Headless Chrome DevTools port unavailable')
  const targets = await (await fetch(`http://127.0.0.1:${devPort}/json/list`)).json()
  ws = new WebSocket(targets.find(item => item.type === 'page').webSocketDebuggerUrl)
  await once(ws, 'open')
  let serial = 0
  const pending = new Map()
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++serial
    pending.set(id, {resolve, reject})
    ws.send(JSON.stringify({id, method, params}))
  })
  ws.addEventListener('message', ev => {
    const msg = JSON.parse(ev.data)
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

  await send('Page.enable')
  await send('Emulation.setDeviceMetricsOverride', {width: 1200, height: 800, deviceScaleFactor: 1, mobile: false})
  await send('Page.navigate', {url: `http://127.0.0.1:${port}/`})
  let mounted = false
  for (let i = 0; i < 80; i++) {
    if (await evaluate('!!document.querySelector(".tg-card[data-event=ev-a]")')) {
      mounted = true
      break
    }
    await pause(50)
  }
  assert.equal(mounted, true, 'TimeGrid did not mount interactive cards in time')

  // 1. Scroll preservation + retained non-interactive refreshing grid + real error/retry
  const navCheck = await evaluate(`(async () => {
    const sc = document.querySelector('.tg-scroll');
    sc.scrollTop = 510;
    window.__testState.delayMs = 140;
    window.__nav.nextWeek();
    await new Promise(r => setTimeout(r, 40));
    const refreshing = document.querySelector('.time-grid')?.getAttribute('data-refreshing');
    const keptCards = document.querySelectorAll('.tg-card').length;
    const interactiveEvents = document.querySelectorAll('.tg-card[data-event]').length;
    const scrollPointer = getComputedStyle(document.querySelector('.tg-scroll')).pointerEvents;
    // Rapid second switch before first resolves
    window.__nav.nextWeek();
    await new Promise(r => setTimeout(r, 260));
    window.__testState.delayMs = 0;
    const settledScroll = document.querySelector('.tg-scroll').scrollTop;
    const overflowX = sc.scrollWidth > sc.clientWidth;
    // Error fallback check
    window.__testState.failNext = true;
    window.__nav.prevWeek();
    await new Promise(r => setTimeout(r, 80));
    const hasAlert = !!document.querySelector('[role="alert"] button');
    document.querySelector('[role="alert"] button')?.click();
    await new Promise(r => setTimeout(r, 80));
    const recovered = !!document.querySelector('.tg-card[data-event="ev-a"]');
    return {refreshing, keptCards, interactiveEvents, scrollPointer, settledScroll, overflowX, hasAlert, recovered};
  })()`)
  assert.equal(navCheck.refreshing, 'true')
  assert.ok(navCheck.keptCards > 0, 'Retained previous grid during async week transition')
  assert.equal(navCheck.interactiveEvents, 0, 'Retained snapshot must disable interactive drag attributes')
  assert.equal(navCheck.scrollPointer, 'none', 'Retained viewport must block scroll/canvas input while allowing nav')
  assert.equal(navCheck.settledScroll, 510, 'Vertical scrollTop must be preserved across week switches')
  assert.equal(navCheck.overflowX, false, 'Sliding grid must not expand scrollWidth')
  assert.equal(navCheck.hasAlert, true, 'Real failure must show alert and retry button')
  assert.equal(navCheck.recovered, true, 'Retry recovers grid cleanly')

  // 2. Narrow lane drag anchor stability (zero jump left) + Escape cancel + resize HUD
  await evaluate(`document.querySelector('.tg-scroll').scrollTop = 480; true`)
  await pause(40)
  const cardRect = await evaluate(`(() => {
    const b = document.querySelector('.tg-card[data-event="ev-b"]');
    const r = b.getBoundingClientRect();
    const g = b.querySelector('[data-grip="end"]').getBoundingClientRect();
    return {
      cx: r.left + r.width / 2, cy: r.top + r.height / 2,
      left: r.left, width: r.width,
      gx: g.left + g.width / 2, gy: g.top + g.height / 2,
    };
  })()`)

  // Short click (<4px) must not flash preview; move (>4px) inside lane keeps exact left & width
  await send('Input.dispatchMouseEvent', {type: 'mousePressed', x: cardRect.cx, y: cardRect.cy, button: 'left', clickCount: 1})
  await send('Input.dispatchMouseEvent', {type: 'mouseMoved', x: cardRect.cx + 1, y: cardRect.cy + 1, button: 'left'})
  await pause(30)
  const preMovePreview = await evaluate(`document.querySelectorAll('.te-preview:not([hidden])').length`)
  assert.equal(preMovePreview, 0, 'Tiny pointer jitter <= 4px must not flash drag preview')

  await send('Input.dispatchMouseEvent', {type: 'mouseMoved', x: cardRect.cx, y: cardRect.cy + 30, button: 'left'})
  await pause(40)
  const dragMetrics = await evaluate(`(() => {
    const preview = document.querySelector('.te-preview:not([hidden])');
    const origin = document.querySelector('.tg-card[data-drag-origin="true"]');
    const pr = preview.getBoundingClientRect();
    return {
      left: pr.left, width: pr.width,
      text: preview.textContent,
      hasOrigin: !!origin,
      grabbed: origin?.getAttribute('data-grabbed'),
    };
  })()`)
  assert.ok(Math.abs(dragMetrics.left - cardRect.left) <= 2, `Preview left ${dragMetrics.left} drifted from lane ${cardRect.left}`)
  assert.ok(Math.abs(dragMetrics.width - cardRect.width) <= 2, `Preview width ${dragMetrics.width} drifted from lane ${cardRect.width}`)
  assert.equal(dragMetrics.hasOrigin, true)
  assert.equal(dragMetrics.grabbed, 'true')
  assert.match(dragMetrics.text, /1 小时/)

  // Escape cleanly cancels drag with zero save
  await send('Input.dispatchKeyEvent', {type: 'keyDown', key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27})
  await send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27})
  await pause(40)
  const afterEsc = await evaluate(`({
    previews: document.querySelectorAll('.te-preview').length,
    grabbed: document.querySelectorAll('[data-grabbed]').length,
    saves: window.__testState.saveCount,
  })`)
  assert.equal(afterEsc.previews, 0)
  assert.equal(afterEsc.grabbed, 0)
  assert.equal(afterEsc.saves, 0)

  // Resize bottom grip shows non-occluding .te-drag-tip HUD below block
  await send('Input.dispatchMouseEvent', {type: 'mousePressed', x: cardRect.gx, y: cardRect.gy, button: 'left', clickCount: 1})
  await send('Input.dispatchMouseEvent', {type: 'mouseMoved', x: cardRect.gx, y: cardRect.gy + 30, button: 'left'})
  await pause(40)
  const resizeHud = await evaluate(`(() => {
    const pv = document.querySelector('.te-preview:not([hidden])')?.getBoundingClientRect();
    const tip = document.querySelector('.te-drag-tip:not([hidden])');
    const tr = tip?.getBoundingClientRect();
    return {
      text: tip?.textContent || '',
      nonOccluding: !!pv && !!tr && tr.top >= pv.bottom - 1,
    };
  })()`)
  assert.match(resizeHud.text, /1 小时 30 分钟/)
  assert.equal(resizeHud.nonOccluding, true, 'Resize HUD tip must sit cleanly outside resized edge')

  // Drop triggers auto-dismissing success banner (3s)
  await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: cardRect.gx, y: cardRect.gy + 30, button: 'left', clickCount: 1})
  await pause(120)
  const bannerSuccess = await evaluate(`document.querySelector('.te-grid-banner')?.getAttribute('data-tone')`)
  assert.equal(bannerSuccess, 'success')
  await pause(3200)
  const bannerDismissed = await evaluate(`document.querySelector('.te-grid-banner')`)
  assert.equal(bannerDismissed, null, 'Pure success banner auto-dismisses after ~3s')

  // Rapid banner race: success followed quickly by persistent warning must NOT be killed by old 3s timer
  await evaluate(`document.querySelector('.tg-scroll').scrollTop = 480; true`)
  await pause(30)
  const moveA = await evaluate(`(() => {
    const r = document.querySelector('.tg-card[data-event="ev-a"]').getBoundingClientRect();
    return {x: r.left + r.width / 2, y: r.top + r.height / 2};
  })()`)
  await send('Input.dispatchMouseEvent', {type: 'mousePressed', x: moveA.x, y: moveA.y, button: 'left', clickCount: 1})
  await send('Input.dispatchMouseEvent', {type: 'mouseMoved', x: moveA.x, y: moveA.y + 15, button: 'left'})
  await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: moveA.x, y: moveA.y + 15, button: 'left', clickCount: 1})
  await pause(250)
  await evaluate(`window.__testState.previewOutcome = 'conflict'; true`)
  await send('Input.dispatchMouseEvent', {type: 'mousePressed', x: moveA.x, y: moveA.y + 15, button: 'left', clickCount: 1})
  await send('Input.dispatchMouseEvent', {type: 'mouseMoved', x: moveA.x, y: moveA.y + 30, button: 'left'})
  await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: moveA.x, y: moveA.y + 30, button: 'left', clickCount: 1})
  await pause(3100)
  const warningKept = await evaluate(`document.querySelector('.te-grid-banner')?.getAttribute('data-tone')`)
  assert.equal(warningKept, 'warning', 'Warning banner must persist and ignore stale success timer')
  await evaluate(`document.querySelector('.te-grid-banner-close')?.click(); true`)
  await pause(40)
  assert.equal(await evaluate(`document.querySelector('.te-grid-banner')`), null, 'Manual close dismisses persistent warning')

  // Blank-track drag-create opens TimeDialog smoothly and cancels cleanly
  const createPos = await evaluate(`(() => {
    const rail = document.querySelector('.tg-rail').getBoundingClientRect();
    const sc = document.querySelector('.tg-scroll').getBoundingClientRect();
    const t = document.querySelectorAll('.tg-track')[0].getBoundingClientRect();
    return {x: t.left + t.width / 2, y: Math.max(rail.bottom, sc.top + 48) + 40};
  })()`)
  await send('Input.dispatchMouseEvent', {type: 'mousePressed', x: createPos.x, y: createPos.y, button: 'left', clickCount: 1})
  await send('Input.dispatchMouseEvent', {type: 'mouseMoved', x: createPos.x, y: createPos.y + 45, button: 'left'})
  await pause(30)
  const createHud = await evaluate(`document.querySelector('.te-drag-tip:not([hidden])')?.textContent || ''`)
  assert.match(createHud, /分钟|小时/)
  await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: createPos.x, y: createPos.y + 45, button: 'left', clickCount: 1})
  await pause(160)
  const dialogOpened = await evaluate(`!!document.querySelector('dialog[open].te-desktop-dialog .te-editor')`)
  assert.equal(dialogOpened, true, 'Create drag release opens TimeDialog')
  await evaluate(`document.querySelector('.te-editor footer button')?.click(); true`)
  await pause(60)

  // 3. Cross-midnight linked hover + Day/Week morph + bounded animation rAF perf sample
  await evaluate(`document.querySelector('.tg-scroll').scrollTop = 1200; true`)
  await pause(40)
  const nightPt = await evaluate(`(() => {
    const el = document.querySelector('.tg-card[data-after="true"]');
    const r = el.getBoundingClientRect();
    return {x: r.left + r.width / 2, y: r.top + r.height / 2};
  })()`)
  await send('Input.dispatchMouseEvent', {type: 'mouseMoved', x: nightPt.x, y: nightPt.y})
  await pause(40)
  const linkedCount = await evaluate(`document.querySelectorAll('.tg-card[data-linked-hover="true"]').length`)
  assert.equal(linkedCount, 2, 'Hovering midnight split highlights both before & after slices')

  const perfSample = await evaluate(`(async () => {
    let frames = 0, maxGap = 0, last = performance.now(), running = true;
    function tick(now) {
      frames++;
      maxGap = Math.max(maxGap, now - last);
      last = now;
      if (running) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
    document.querySelectorAll('.tg-toggle button')[1].click();
    await new Promise(r => setTimeout(r, 380));
    document.querySelectorAll('.tg-toggle button')[0].click();
    await new Promise(r => setTimeout(r, 420));
    running = false;
    await new Promise(r => setTimeout(r, 40));
    return {frames, maxGap: Math.round(maxGap), remainingAnims: document.getAnimations().length};
  })()`)
  assert.ok(perfSample.frames >= 10, `Expected smooth rAF progression, got ${perfSample.frames} frames`)

  // 4. Reduced Motion + Narrow viewport
  await send('Emulation.setDeviceMetricsOverride', {width: 440, height: 780, deviceScaleFactor: 2, mobile: false})
  await send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-reduced-motion', value: 'reduce'}]})
  await evaluate(`document.querySelectorAll('.tg-toggle button')[1].click(); true`)
  await pause(50)
  const reducedAnims = await evaluate(`document.getAnimations().length`)
  assert.equal(reducedAnims, 0, 'prefers-reduced-motion must run zero animations')
  console.log('TE-UI-2 perf sample:', JSON.stringify(perfSample))
})
