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

function parseCssColor(value) {
  if (!value) return null
  const match = value.match(/rgba?\(\s*([-0-9.e]+),\s*([-0-9.e]+),\s*([-0-9.e]+)(?:,\s*([0-9.e]+))?\s*\)/i)
  if (match) {
    return {
      r: Number(match[1]),
      g: Number(match[2]),
      b: Number(match[3]),
      a: match[4] === undefined ? 1 : Number(match[4]),
    }
  }
  const srgb = value.match(/color\(srgb\s+([-0-9.e]+)\s+([-0-9.e]+)\s+([-0-9.e]+)(?:\s*\/\s*([0-9.e]+))?\s*\)/i)
  if (srgb) {
    return {
      r: Math.max(0, Math.min(255, Math.round(Number(srgb[1]) * 255))),
      g: Math.max(0, Math.min(255, Math.round(Number(srgb[2]) * 255))),
      b: Math.max(0, Math.min(255, Math.round(Number(srgb[3]) * 255))),
      a: srgb[4] === undefined ? 1 : Number(srgb[4]),
    }
  }
  const oklab = value.match(/oklab\(\s*([-0-9.e]+)\s+([-0-9.e]+)\s+([-0-9.e]+)(?:\s*\/\s*([0-9.e]+))?\s*\)/i)
  if (!oklab) return null
  const L = Number(oklab[1]), a = Number(oklab[2]), b = Number(oklab[3])
  const l_ = L + 0.3963377774 * a + 0.2158037573 * b
  const m_ = L - 0.1055613458 * a - 0.0638541728 * b
  const s_ = L - 0.0894841775 * a - 1.2914855480 * b
  const l = l_ * l_ * l_, m = m_ * m_ * m_, s = s_ * s_ * s_
  const toSrgb = c => {
    const clamped = Math.max(0, Math.min(1, c))
    const encoded = clamped <= 0.0031308 ? 12.92 * clamped : 1.055 * (clamped ** (1 / 2.4)) - 0.055
    return Math.round(encoded * 255)
  }
  return {
    r: toSrgb(+4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s),
    g: toSrgb(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s),
    b: toSrgb(-0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s),
    a: oklab[4] === undefined ? 1 : Number(oklab[4]),
  }
}

function blendOver(fg, bg, label = '') {
  assert.ok(fg && bg, `Expected valid RGB colors for ${label}, got fg=${JSON.stringify(fg)} bg=${JSON.stringify(bg)}`)
  const a = fg.a
  return {
    r: Math.round(fg.r * a + bg.r * (1 - a)),
    g: Math.round(fg.g * a + bg.g * (1 - a)),
    b: Math.round(fg.b * a + bg.b * (1 - a)),
    a: 1,
  }
}

function luminance(rgb) {
  const channels = [rgb.r, rgb.g, rgb.b].map(v => {
    const s = v / 255
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
}

function contrastRatio(fg, bg) {
  const l1 = luminance(fg)
  const l2 = luminance(bg)
  return Number(((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)).toFixed(2))
}

async function compileBundle() {
  const virtualEntry = join(root, '__te_ui_1_visual_test__.tsx')
  const cssFiles = [
    'tailwind.css',
    'tokens.css',
    'modern.css',
    'workspace.css',
    'compact.css',
    'editor.css',
    'interaction.css',
    'time-grid.css',
    'time-desktop-grid.css',
    'time-editor.css',
  ].map(f => join(root, f).replace(/\\/g, '/'))

  const source = `
import {createElement, useEffect, useState} from 'react'
import {createRoot} from 'react-dom/client'
${cssFiles.map(p => `import ${JSON.stringify(p)}`).join('\n')}
import Interactive from './time-desktop-grid'
import TimeDialog from './time-desktop-editor'

const cursor = {session: 'v', seq: 1, epoch: 'v', revision: {session: 'r', generation: 1, epoch: 'v', handle: 'v'}}
const zone = 'Asia/Shanghai'
const iso = d => '2027-01-' + String(d).padStart(2, '0')
const orig = d => new Date(Date.UTC(2027, 0, d - 1, 16, 0, 0)).toISOString().replace('.000Z', '+00:00')
const inst = (d, h, m) => new Date(Date.parse(orig(d)) + (h * 60 + m) * 60000).toISOString().replace('.000Z', '+00:00')
const ticks = Array.from({length: 24}, (_, i) => String(i).padStart(2, '0') + ':00')

const data = {
  contract: 2,
  cursor,
  zone,
  incomplete: false,
  warnings: [],
  events: [
    {
      eventId: 'allday-busy', occurrenceId: null, title: '全天忙碌验证', color: '#467CD9',
      categoryId: null, done: false, eventType: 'general', anchorKind: 'allDay',
      anchorAvailability: 'busy', floatingDate: '2027-01-06', floatingTime: null,
      deadline: null, blocks: [],
    },
    {
      eventId: 'allday-multi', occurrenceId: null, title: '跨日实测排期', color: '#39886A',
      categoryId: null, done: false, eventType: 'general', anchorKind: 'date',
      anchorAvailability: 'free', floatingDate: '2027-01-05', floatingTime: null,
      deadline: {instant: inst(8, 23, 59), clock: null}, blocks: [],
    },
    {
      eventId: 'timed-urgent', occurrenceId: null, title: '核心会议', color: '#8961D2',
      categoryId: null, done: false, eventType: 'urgent', anchorKind: null,
      anchorAvailability: null, floatingDate: null, floatingTime: null,
      deadline: null, blocks: [{blockId: 'b1', start: {instant: inst(6, 9, 0), clock: '09:00'}, end: {instant: inst(6, 10, 30), clock: '10:30'}}],
    },
    {
      eventId: 'timed-overlap', occurrenceId: null, title: '并发实验校准', color: '#D25B83',
      categoryId: null, done: false, eventType: 'general', anchorKind: null,
      anchorAvailability: null, floatingDate: null, floatingTime: null,
      deadline: null, blocks: [{blockId: 'b3', start: {instant: inst(6, 9, 30), clock: '09:30'}, end: {instant: inst(6, 10, 45), clock: '10:45'}}],
    },
    {
      eventId: 'ddl-node', occurrenceId: null, title: '提交终稿', color: '#D25B83',
      categoryId: null, done: false, eventType: 'urgent', anchorKind: null,
      anchorAvailability: null, floatingDate: null, floatingTime: null,
      deadline: {instant: inst(6, 15, 0), clock: '15:00'}, blocks: [],
    },
    {
      eventId: 'night-cross', occurrenceId: null, title: '跨午夜联调', color: '#269780',
      categoryId: null, done: false, eventType: 'general', anchorKind: null,
      anchorAvailability: null, floatingDate: null, floatingTime: null,
      deadline: null, blocks: [{blockId: 'b2', start: {instant: inst(6, 22, 30), clock: '22:30'}, end: {instant: inst(7, 1, 30), clock: '01:30'}}],
    },
  ],
  conflicts: [
    {
      first: {eventId: 'timed-urgent', occurrenceId: null, blockId: 'b1'},
      second: {eventId: 'timed-overlap', occurrenceId: null, blockId: 'b3'},
      start: inst(6, 9, 30),
      end: inst(6, 10, 30),
    },
  ],
  days: [4, 5, 6, 7, 8, 9, 10].map(d => ({
    date: iso(d),
    minutes: 1440,
    origin: orig(d),
    ticks,
    items: [],
    anchors: [
      ...(d === 6 ? [{eventId: 'allday-busy', occurrenceId: null}] : []),
      ...(d >= 5 && d <= 8 ? [{eventId: 'allday-multi', occurrenceId: null}] : []),
    ],
    deadlines: d === 6 ? [{eventId: 'ddl-node', occurrenceId: null}] : d === 8 ? [{eventId: 'allday-multi', occurrenceId: null}] : [],
    points: [],
    slices: d === 6 ? [
      {
        eventId: 'timed-urgent', occurrenceId: null, blockId: 'b1',
        start: inst(6, 9, 0), end: inst(6, 10, 30), availability: 'busy',
        startClock: '09:00', endClock: '10:30', startMinute: 540, endMinute: 630,
      },
      {
        eventId: 'timed-overlap', occurrenceId: null, blockId: 'b3',
        start: inst(6, 9, 30), end: inst(6, 10, 45), availability: 'busy',
        startClock: '09:30', endClock: '10:45', startMinute: 570, endMinute: 645,
      },
      {
        eventId: 'night-cross', occurrenceId: null, blockId: 'b2',
        start: inst(6, 22, 30), end: orig(7), availability: 'busy',
        startClock: '22:30', endClock: '00:00', startMinute: 1350, endMinute: 1440,
      },
    ] : d === 7 ? [
      {
        eventId: 'night-cross', occurrenceId: null, blockId: 'b2',
        start: orig(7), end: inst(7, 1, 30), availability: 'busy',
        startClock: '00:00', endClock: '01:30', startMinute: 0, endMinute: 90,
      },
    ] : [],
  })),
}

const initialDraft = {
  title: '时间块交互验收',
  priority: 'urgent',
  placement: {
    kind: 'timed',
    availability: 'busy',
    start: {local: '2027-01-06T09:00', zone},
    end: {local: '2027-01-06T10:30', zone},
  },
  deadline: {mode: 'linked_end', source: 'blockEnd'},
  estimateMinutes: 90,
}

window.timeDesktop = {
  read: async ({eventId}) => ({cursor, eventId: eventId || 'timed-urgent', draft: initialDraft}),
  preview: async () => ({cursor, late: true, incomplete: false, conflicts: ['另一安排'], count: 1}),
  save: async () => { throw Error('stale_cursor') },
  grid: async () => ({cursor, draft: initialDraft}),
  remove: async () => ({cursor, changed: false, replayed: false, committedRevision: 1}),
}

function Harness() {
  const [cfg, setCfg] = useState({theme: 'slate', colorMode: 'light', material: 'frosted', showDialog: false, single: false})
  useEffect(() => { window.__setCfg = next => setCfg(next) }, [])
  useEffect(() => {
    document.documentElement.dataset.theme = cfg.theme
    document.documentElement.dataset.colorMode = cfg.colorMode
    document.documentElement.dataset.material = cfg.material
  }, [cfg])
  return createElement('main', {
    className: 'workspace',
    'data-theme': cfg.theme,
    'data-color-mode': cfg.colorMode,
    'data-material': cfg.material,
  },
    createElement('div', {className: 'work-layout'},
      createElement('div', {className: 'work-main'},
        createElement('section', {className: 'work-center'},
          createElement(Interactive, {
            refreshing: false, data, date: '2027-01-06', today: '2027-01-06',
            single: cfg.single, filters: null, focus: '', select: () => {},
          }),
          cfg.showDialog && createElement(TimeDialog, {
            request: {kind: 'event', id: 'timed-urgent', day: '2027-01-06', cursor},
            initial: initialDraft,
            close: () => {},
          }),
        )
      )
    )
  )
}

createRoot(document.getElementById('root')).render(createElement(Harness))
`

  const res = await build({
    root,
    mode: 'te8',
    logLevel: 'error',
    plugins: [{
      name: 'te-ui-1-visual-suite',
      enforce: 'pre',
      resolveId(id) { if (id === virtualEntry) return id },
      load(id) { if (id === virtualEntry) return source },
    }],
    build: {write: false, cssCodeSplit: false, rolldownOptions: {input: virtualEntry}},
  })
  const jsAsset = res.output.find(a => a.type === 'chunk' && a.isEntry)
  const cssAsset = res.output.find(a => a.type === 'asset' && a.fileName.endsWith('.css'))
  assert.ok(jsAsset && cssAsset)
  return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><style>${cssAsset.source}</style></head><body><div id="root"></div><script type="module">${jsAsset.code}</script></body></html>`
}

test('CSS and layout invariants hold across Modern/Slate, Light/Dark, Solid/Frosted, narrow 2x DPI and reduced motion', async t => {
  const html = await compileBundle()
  const tempDir = await mkdtemp(join(os.tmpdir(), 'te-ui-1-test-'))
  const server = http.createServer((req, res) => {
    res.writeHead(200, {'Content-Type': 'text/html; charset=utf-8'})
    res.end(html)
  })
  let child, ws, closed
  t.after(async () => {
    try { if (ws?.readyState === 1) ws.send(JSON.stringify({id: 99999, method: 'Browser.close'})) } catch {}
    if (child && child.exitCode === null) {
      const killTimer = setTimeout(() => child.kill(), 4000)
      await closed?.catch(() => {})
      clearTimeout(killTimer)
    }
    ws?.close()
    await new Promise(resolve => server.close(resolve))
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
  await send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 820, deviceScaleFactor: 1, mobile: false})
  await send('Page.navigate', {url: `http://127.0.0.1:${port}/`})
  for (let i = 0; i < 60; i++) {
    if (await evaluate('document.readyState==="complete" && typeof window.__setCfg==="function"')) break
    await pause(50)
  }

  const waitTransitions = async () => {
    await evaluate(`new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(async () => {
      const anims = document.getAnimations();
      if (anims.length) await Promise.allSettled(anims.map(a => a.finished));
      requestAnimationFrame(() => resolve(true));
    })))`)
  }

  for (const theme of ['modern', 'slate']) {
    for (const colorMode of ['light', 'dark']) {
      for (const material of ['solid', 'frosted']) {
        await evaluate(`window.__setCfg({theme:${JSON.stringify(theme)},colorMode:${JSON.stringify(colorMode)},material:${JSON.stringify(material)},showDialog:true,single:false}); true`)
        await pause(280)
        await waitTransitions()
        // Trigger submit once on timed-urgent would save, so we check dialog & grid metrics before closing
        const metrics = await evaluate(`(() => {
          const dlg = document.querySelector('dialog.te-desktop-dialog');
          const day = document.querySelector('.tg-day');
          const rail = document.querySelector('.tg-rail');
          const axis = document.querySelector('.tg-axis');
          const sheet = document.querySelector('.tg-sheet');
          const card = document.querySelector('.tg-card[data-event="timed-urgent"]');
          const cardTitle = card?.querySelector('b');
          const chip = document.querySelector('.tg-chip');
          const chipName = chip?.querySelector('.tg-name');
          const notice = document.querySelector('.te-notice');
          const beforeCard = document.querySelector('.tg-card[data-before="true"]');
          const afterCard = document.querySelector('.tg-card[data-after="true"]');
          const scrollBox = document.querySelector('.te-editor .te-scroll');
          const primaryBtn = document.querySelector('.te-editor footer button[type="submit"]');
          const overlapCard = document.querySelector('.tg-card[data-event="timed-overlap"]');
          const conflictPill = document.querySelector('.tg-conflict-summary');
          const ddlCard = document.querySelector('.tg-card[data-kind="ddl"]');
          const ddlTime = ddlCard?.querySelector('time');
          const scrollViewport = document.querySelector('.tg-scroll');
          const railRect = rail.getBoundingClientRect();
          const axisRect = axis.getBoundingClientRect();
          const scrollRect = scrollViewport.getBoundingClientRect();
          const stripes = ['workspace','compact'].map(mode => {
            const host = document.createElement('div');
            Object.assign(host.dataset, document.documentElement.dataset);
            host.className = mode;
            host.hidden = true;
            host.innerHTML = '<div class="agenda"><article style="--item-color:#467cd9"></article></div>';
            document.body.append(host);
            const article = host.querySelector('article');
            const style = getComputedStyle(article, mode === 'compact' ? '::before' : null);
            const stripe = mode === 'compact' ? [style.width,style.backgroundColor] : [style.borderLeftWidth,style.borderLeftColor];
            host.remove();
            return stripe;
          });
          const probe = document.createElement('div');
          sheet.append(probe);
          const layerColors = ['surface-shell-effective','frosted-chrome','frosted-sidebar','frosted-card'].map(token => {
            probe.style.backgroundColor = 'var(--' + token + ')';
            return getComputedStyle(probe).backgroundColor;
          });
          probe.remove();
          return {
            stripes, layerColors,
            backdropValues: [dlg, day, rail, axis, sheet, card, overlapCard, chip, ddlCard].map(el => el ? getComputedStyle(el).backdropFilter : 'missing'),
            dlgBg: getComputedStyle(dlg).backgroundColor,
            dayBg: getComputedStyle(day).backgroundColor,
            railBg: getComputedStyle(rail).backgroundColor,
            axisBg: getComputedStyle(axis).backgroundColor,
            sheetBg: getComputedStyle(sheet).backgroundColor,
            cardBg: getComputedStyle(card).backgroundColor,
            cardBgImage: getComputedStyle(card).backgroundImage,
            cardBorderTopColor: getComputedStyle(card).borderTopColor,
            cardBorderLeftColor: getComputedStyle(card).borderLeftColor,
            cardBorderLeftWidth: getComputedStyle(card).borderLeftWidth,
            cardRadius: getComputedStyle(card).borderTopLeftRadius,
            cardTitleFg: getComputedStyle(cardTitle).color,
            overlapBg: getComputedStyle(overlapCard).backgroundColor,
            overlapBorderTopColor: getComputedStyle(overlapCard).borderTopColor,
            overlapBorderLeftColor: getComputedStyle(overlapCard).borderLeftColor,
            overlapBorderLeftWidth: getComputedStyle(overlapCard).borderLeftWidth,
            overlapRadius: getComputedStyle(overlapCard).borderTopLeftRadius,
            overlapFg: getComputedStyle(overlapCard.querySelector('b')).color,
            conflictCount: document.querySelectorAll('.tg-card[data-conflict="true"]').length,
            conflictPillText: conflictPill?.textContent || '',
            ddlBg: getComputedStyle(ddlCard).backgroundColor,
            ddlFg: getComputedStyle(ddlTime).color,
            chipBg: getComputedStyle(chip).backgroundColor,
            chipFg: getComputedStyle(chipName).color,
            noticeBg: notice ? getComputedStyle(notice).backgroundColor : null,
            noticeFg: notice ? getComputedStyle(notice).color : null,
            primaryBg: getComputedStyle(primaryBtn).backgroundColor,
            primaryFg: getComputedStyle(primaryBtn).color,
            beforeTopRadius: getComputedStyle(beforeCard).borderTopLeftRadius,
            afterBottomRadius: getComputedStyle(afterCard).borderBottomLeftRadius,
            overflowX: scrollBox ? scrollBox.scrollWidth > scrollBox.clientWidth : false,
            tracksBelowRail: scrollRect.top >= railRect.bottom - 1,
            tracksRightOfAxis: scrollRect.left >= axisRect.right - 1,
          };
        })()`)

        for (const bf of metrics.backdropValues) {
          assert.equal(bf, 'none', `${theme}/${colorMode}/${material} must have zero backdrop-filter`)
        }
        assert.equal(metrics.conflictCount, 2, `${theme}/${colorMode}/${material} both overlapping cards must show conflict indicator`)
        assert.ok(metrics.conflictPillText.includes('1 处时间冲突'), `${theme}/${colorMode}/${material} missing conflict summary pill`)
        assert.equal(parseCssColor(metrics.dlgBg)?.a, 1, `${theme}/${colorMode}/${material} modal dialog must be opaque`)
        assert.equal(metrics.tracksBelowRail, true, `${theme}/${colorMode}/${material} scroll tracks must stay below all-day rail`)
        assert.equal(metrics.tracksRightOfAxis, true, `${theme}/${colorMode}/${material} scroll tracks must stay right of time axis`)
        if (material === 'frosted') {
          // Both themes use independent translucent surfaces. Only Slate uses tonal grid cards.
          const expected = colorMode === 'dark'
            ? {day: 0.48, rail: 0.42, axis: 0.38, sheet: 0.38, cardSurface: 0.486, cardBorder: 0.2304}
            : {day: 0.52, rail: 0.45, axis: 0.45, sheet: 0.50, cardSurface: 0.63, cardBorder: 0.2016}
          assert.ok(Math.abs(parseCssColor(metrics.dayBg).a - expected.day) < 0.02, `${theme}/${colorMode}/frosted day header alpha ${metrics.dayBg}`)
          assert.ok(Math.abs(parseCssColor(metrics.railBg).a - expected.rail) < 0.02, `${theme}/${colorMode}/frosted all-day rail alpha ${metrics.railBg}`)
          assert.ok(Math.abs(parseCssColor(metrics.axisBg).a - expected.axis) < 0.02, `${theme}/${colorMode}/frosted left axis alpha ${metrics.axisBg}`)
          assert.ok(Math.abs(parseCssColor(metrics.sheetBg).a - expected.sheet) < 0.02, `${theme}/${colorMode}/frosted grid canvas alpha ${metrics.sheetBg}`)
          assert.deepEqual(metrics.layerColors.map(value => Math.round(parseCssColor(value).a * 100)), colorMode === 'dark' ? [34,18,28,54] : [42,26,38,70])
          if (theme === 'slate') {
            assert.ok(Math.abs(parseCssColor(metrics.overlapBg).a - expected.cardSurface) < 0.015, `${theme}/${colorMode}/frosted static card surface alpha ${metrics.overlapBg}`)
            assert.ok(Math.abs(parseCssColor(metrics.overlapBorderTopColor).a - expected.cardBorder) < 0.02, `${theme}/${colorMode}/frosted static card border alpha ${metrics.overlapBorderTopColor}`)
            assert.equal(parseCssColor(metrics.overlapBorderLeftColor).a, 0, `${theme}/${colorMode}/frosted left bar must melt visually`)
            assert.equal(metrics.overlapBorderLeftWidth, '3px', `${theme}/${colorMode}/frosted left border geometry width must stay 3px`)
            assert.equal(metrics.overlapRadius, '6px', `${theme}/${colorMode}/frosted card border-radius must stay 6px`)
            assert.ok(parseCssColor(metrics.cardBorderTopColor).a > 0.7, `${theme}/${colorMode}/frosted urgent card must preserve urgent border highlight`)
          } else {
            assert.equal(parseCssColor(metrics.overlapBorderLeftColor).a, 1)
          }
        } else {
          assert.equal(parseCssColor(metrics.dayBg)?.a, 1, `${theme}/${colorMode}/${material} sticky day header must be opaque`)
          assert.equal(parseCssColor(metrics.railBg)?.a, 1, `${theme}/${colorMode}/${material} sticky all-day rail must be opaque`)
          assert.equal(parseCssColor(metrics.axisBg)?.a, 1, `${theme}/${colorMode}/${material} sticky axis must be opaque`)
          assert.equal(parseCssColor(metrics.sheetBg)?.a, 1, 'solid grid sheet must be opaque')
        }
        assert.deepEqual(metrics.stripes, [['3px', 'rgb(70, 124, 217)'], ['3px', 'rgb(70, 124, 217)']])
        assert.equal(metrics.beforeTopRadius, '1px', 'cross-midnight continuation top corner stays flat')
        assert.equal(metrics.afterBottomRadius, '1px', 'cross-midnight split bottom corner stays flat')
        assert.equal(metrics.overflowX, false, `${theme}/${colorMode}/${material} editor scroll body must not overflow horizontally`)

        const backdropBase = colorMode === 'dark' ? {r: 18, g: 24, b: 36, a: 1} : {r: 236, g: 242, b: 250, a: 1}
        const sheetEff = blendOver(parseCssColor(metrics.sheetBg), backdropBase, `sheet:${metrics.sheetBg}`)
        const railEff = blendOver(parseCssColor(metrics.railBg), backdropBase, `rail:${metrics.railBg}`)
        const cardEff = blendOver(parseCssColor(metrics.cardBg), sheetEff, `card:${metrics.cardBg}`)
        const overlapEff = blendOver(parseCssColor(metrics.overlapBg), sheetEff, `overlap:${metrics.overlapBg}`)
        const ddlEff = blendOver(parseCssColor(metrics.ddlBg), sheetEff, `ddl:${metrics.ddlBg}`)
        const chipEff = blendOver(parseCssColor(metrics.chipBg), railEff, `chip:${metrics.chipBg}/${metrics.railBg}`)
        const cardCR = contrastRatio(parseCssColor(metrics.cardTitleFg), cardEff)
        const overlapCR = contrastRatio(parseCssColor(metrics.overlapFg), overlapEff)
        const ddlCR = contrastRatio(parseCssColor(metrics.ddlFg), ddlEff)
        const chipCR = contrastRatio(parseCssColor(metrics.chipFg), chipEff)
        const btnCR = contrastRatio(parseCssColor(metrics.primaryFg), parseCssColor(metrics.primaryBg))
        assert.ok(cardCR >= 4.5, `${theme}/${colorMode}/${material} card contrast ${cardCR} < 4.5`)
        assert.ok(overlapCR >= 4.5, `${theme}/${colorMode}/${material} overlapping card contrast ${overlapCR} < 4.5`)
        assert.ok(ddlCR >= 4.5, `${theme}/${colorMode}/${material} ddl card contrast ${ddlCR} < 4.5`)
        assert.ok(chipCR >= 4.5, `${theme}/${colorMode}/${material} chip contrast ${chipCR} < 4.5`)
        assert.ok(btnCR >= 4.5, `${theme}/${colorMode}/${material} primary CTA contrast ${btnCR} < 4.5`)
        if (metrics.noticeBg && metrics.noticeFg) {
          const noticeEff = blendOver(parseCssColor(metrics.noticeBg), parseCssColor(metrics.dlgBg), `notice:${metrics.noticeBg}/${metrics.dlgBg}`)
          const nCR = contrastRatio(parseCssColor(metrics.noticeFg), noticeEff)
          assert.ok(nCR >= 4.5, `${theme}/${colorMode}/${material} notice contrast ${nCR} < 4.5`)
        }
      }
    }
  }

  // Active drag preview + non-truncating floating HUD audit across Slate Light/Dark Frosted
  for (const colorMode of ['light', 'dark']) {
    await evaluate(`window.__setCfg({theme:"slate",colorMode:${JSON.stringify(colorMode)},material:"frosted",showDialog:false,single:false}); true`)
    await pause(200)
    await evaluate(`document.querySelector('.tg-scroll').scrollTop = 480; true`)
    await pause(60)
    const grip = await evaluate(`(() => {
      const r = document.querySelector('.tg-card[data-event="timed-overlap"] [data-grip="end"]').getBoundingClientRect();
      return {x: r.left + r.width / 2, y: r.top + r.height / 2};
    })()`)
    await send('Input.dispatchMouseEvent', {type: 'mousePressed', x: grip.x, y: grip.y, button: 'left', clickCount: 1})
    await send('Input.dispatchMouseEvent', {type: 'mouseMoved', x: grip.x, y: grip.y + 45, button: 'left'})
    await pause(60)
    const dragUi = await evaluate(`(() => {
      const preview = document.querySelector('.te-preview:not([hidden])');
      const tip = document.querySelector('.te-drag-tip:not([hidden])');
      const sheet = document.querySelector('.tg-sheet');
      const pt = preview?.querySelector('.te-preview-time');
      const ptitle = preview?.querySelector('.te-preview-title');
      return {
        previewBf: preview ? getComputedStyle(preview).backdropFilter : 'missing',
        tipBf: tip ? getComputedStyle(tip).backdropFilter : 'missing',
        previewBg: preview ? getComputedStyle(preview).backgroundColor : '',
        ptFg: pt ? getComputedStyle(pt).color : '',
        ptitleFg: ptitle ? getComputedStyle(ptitle).color : '',
        sheetBg: sheet ? getComputedStyle(sheet).backgroundColor : '',
        tipBg: tip ? getComputedStyle(tip).backgroundColor : '',
        tipFg: tip ? getComputedStyle(tip).color : '',
        tipText: tip?.textContent || '',
        tipTruncated: tip ? tip.scrollWidth > tip.clientWidth + 1 : true,
      };
    })()`)
    assert.equal(dragUi.previewBf, 'none')
    assert.equal(dragUi.tipBf, 'none')
    assert.equal(dragUi.tipTruncated, false, `slate/${colorMode}/frosted drag HUD truncated: ${dragUi.tipText}`)
    const base = colorMode === 'dark' ? {r: 18, g: 24, b: 36, a: 1} : {r: 236, g: 242, b: 250, a: 1}
    const sheetEff = blendOver(parseCssColor(dragUi.sheetBg), base, 'sheet-drag')
    const prevEff = blendOver(parseCssColor(dragUi.previewBg), sheetEff, 'preview-drag')
    assert.ok(contrastRatio(parseCssColor(dragUi.ptFg), prevEff) >= 4.5, `slate/${colorMode}/frosted preview time contrast < 4.5`)
    assert.ok(contrastRatio(parseCssColor(dragUi.ptitleFg), prevEff) >= 4.5, `slate/${colorMode}/frosted preview title contrast < 4.5`)
    const tipBgCol = parseCssColor(dragUi.tipBg)
    const tipEff = tipBgCol.a < 1 ? blendOver(tipBgCol, sheetEff, 'tip-drag') : tipBgCol
    assert.ok(contrastRatio(parseCssColor(dragUi.tipFg), tipEff) >= 4.5, `slate/${colorMode}/frosted drag HUD contrast < 4.5`)
    await send('Input.dispatchKeyEvent', {type: 'keyDown', key: 'Escape', code: 'Escape'})
    await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: grip.x, y: grip.y + 45, button: 'left', clickCount: 1})
    await pause(40)
  }

  // Narrow viewport + 2x DPI overflow & visible sticky footer check
  await send('Emulation.setDeviceMetricsOverride', {width: 440, height: 780, deviceScaleFactor: 2, mobile: false})
  await evaluate('window.__setCfg({theme:"slate",colorMode:"dark",material:"frosted",showDialog:true,single:true}); true')
  await pause(260)
  const narrow = await evaluate(`(() => {
    const dlg = document.querySelector('dialog.te-desktop-dialog');
    const scrollBox = document.querySelector('.te-editor .te-scroll');
    const footer = document.querySelector('.te-editor footer');
    const fr = footer.getBoundingClientRect();
    const dr = dlg.getBoundingClientRect();
    return {
      dlgFitsWidth: dr.right <= window.innerWidth + 0.5 && dr.left >= -0.5,
      overflowX: scrollBox.scrollWidth > scrollBox.clientWidth,
      footerVisibleInDialog: fr.bottom <= dr.bottom + 1 && fr.height > 20,
      firstFooterBtnText: footer.querySelector('button').textContent,
    };
  })()`)
  assert.equal(narrow.dlgFitsWidth, true, 'Narrow 440px dialog must fit viewport horizontally')
  assert.equal(narrow.overflowX, false, 'Narrow 440px editor must not scroll horizontally')
  assert.equal(narrow.footerVisibleInDialog, true, 'Sticky footer must remain pinned & visible in narrow modal')
  assert.equal(narrow.firstFooterBtnText, '取消')

  // Reduced motion compliance
  await send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-reduced-motion', value: 'reduce'}]})
  await pause(50)
  const reduced = await evaluate(`(() => {
    const dlg = document.querySelector('dialog.te-desktop-dialog');
    const dayB = document.querySelector('.tg-day[aria-current="date"] b');
    return {
      dlgAnim: getComputedStyle(dlg).animationName,
      dayAnim: getComputedStyle(dayB).animationName,
    };
  })()`)
  assert.equal(reduced.dlgAnim, 'none')
  assert.equal(reduced.dayAnim, 'none')
})
