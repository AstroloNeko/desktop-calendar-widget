import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {mkdir,mkdtemp,readFile,rm,writeFile} from 'node:fs/promises'
import http from 'node:http'
import os from 'node:os'
import {join} from 'node:path'
import test from 'node:test'
import {build} from 'vite'

const root = import.meta.dirname
const repoRoot = join(root, '..', '..', '..')
const shotDir = join(repoRoot, 'build', 'te-ui-4')
const wantShots = process.env.TE_UI_4_SHOTS === '1'
const chromePath = process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const pause = ms => new Promise(resolve => setTimeout(resolve, ms))

async function buildTeUi4Harness() {
  const virtualEntry = join(root, '__te_ui_4_harness__.tsx')
  const cssFiles = [
    'tailwind.css',
    'tokens.css',
    'modern.css',
    'editor.css',
    'interaction.css',
    'workspace.css',
    'time-grid.css',
    'time-desktop-grid.css',
    'time-editor.css',
  ].map(f => join(root, f).replace(/\\/g, '/'))

  const source = `
import {createElement} from 'react'
import {createRoot} from 'react-dom/client'
${cssFiles.map(p => `import ${JSON.stringify(p)}`).join('\n')}
import {shift} from './time-grid-model'

const session = 'te4', epoch = 'e4'
const makeCursor = seq => ({
  session, seq, epoch,
  revision: {session: 'r', generation: seq, epoch, handle: 'h'},
})
const zone = 'Asia/Shanghai'
const ticks = Array.from({length: 24}, (_, i) => String(i).padStart(2, '0') + ':00')
const instAt = (d, mins) => new Date(Date.parse(d + 'T00:00:00+08:00') + mins * 60000).toISOString()

const days42 = date => {
  const first = date.slice(0, 7) + '-01'
  const dt = new Date(first + 'T12:00:00Z')
  const mon = (dt.getUTCDay() + 6) % 7
  return Array.from({length: 42}, (_, i) => shift(first, i - mon))
}

const LONG_CN = '超长中文标题用于验证极端文本换行截断与容器溢出控制是否可靠不会撑破侧栏与网格按钮区域测试'
const LONG_EN = 'ExtremelyLongEnglishTitleForBoundaryTestingLayoutWrappingAndTruncationBehaviorWithoutOverflow'
const LONG_UNSPACED = 'WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWhttps://example.invalid/very/long/unbroken/path/segment/alpha/beta/gamma/delta/epsilon/zeta'
const EMOJI_TITLE = '🚀🔥🧪👨‍👩‍👧‍👦📅 极端表情符号与多语混排 Mixed Title 🏁'

const state = window.__te4 = {
  cursorSeq: 1,
  scenario: 'normal',
  appearance: {
    theme: 'slate',
    appearance_mode: 'light',
    compact_density: 'standard',
    opacity: 1,
    agenda_open: true,
    show_holidays: true,
    window_mode: 'global',
    global_pinned: false,
    keyboard_hotkeys: {primary:'Enter',up_week:'Up',down_week:'Down',save_editor:'Ctrl+Enter',save_event:'Ctrl+S'},
    global_view_hotkey: '',
    assistant_hotkey: '',
  },
  material: 'frosted',
  appearanceListeners: new Set(),
  materialListeners: new Set(),
  delayTimeRangeMs: 0,
  delayTimeRangeByWeek: {},
  delayWorkspaceByMonth: {},
  delayRenderMonthByMonth: {},
  delayGridMs: 0,
  holdTimeRange: false,
  holdWorkspace: false,
  pendingTimeRange: [],
  pendingWorkspace: [],
  calls: {
    grid: 0, save: 0, remove: 0, preview: 0,
    edit: 0, create: 0, delete: 0, undo: 0, redo: 0,
    commitSchedule: 0, bulkEvents: 0, saveEvent: 0, saveRoutine: 0,
  },
  memos: [
    {id: 'memo-1', content: '核对实验室低温冰箱液位与值班表', created_at: '2026-12-28T08:00:00Z', updated_at: '2026-12-28T09:00:00Z'},
    {id: 'memo-2', content: LONG_UNSPACED, created_at: '2026-12-28T08:30:00Z', updated_at: '2026-12-28T09:30:00Z'},
  ],
  memoRev: 1,
  chatState: {
    busy: false, sid: 's1', epoch, version: '1', page: 0, total: 2, status: 'ok',
    feedback: '', sessions: [{session_id: 's1', label: '当前对话'}],
    messages: [
      {message_id: 'm1', role: 'user', content: '查看今天安排'},
      {message_id: 'm2', role: 'assistant', content: '已加载今天日程。'},
    ],
    candidates: [], card: null, result: {},
  },
  drafts: new Map(),
  setAppearance(patch) {
    if (patch.theme) state.appearance.theme = patch.theme
    if (patch.appearance_mode) state.appearance.appearance_mode = patch.appearance_mode
    if (patch.material) {
      state.material = patch.material
      state.materialListeners.forEach(fn => fn())
    }
    state.appearanceListeners.forEach(fn => fn({...state.appearance}))
  },
  resetCalls() {
    for (const k of Object.keys(state.calls)) state.calls[k] = 0
  },
  resolvePendingTimeRange() {
    state.holdTimeRange = false
    while (state.pendingTimeRange.length) state.pendingTimeRange.shift()()
  },
  resolvePendingWorkspace() {
    state.holdWorkspace = false
    while (state.pendingWorkspace.length) state.pendingWorkspace.shift()()
  },
  makeMonthRows(days, scenario) {
    if (scenario === 'empty') return []
    if (scenario === 'extreme') {
      const i28 = days.indexOf('2026-12-28')
      const i29 = days.indexOf('2026-12-29')
      const targetDays = [i28, i29].filter(n => n >= 0)
      const doneDays = targetDays.length ? targetDays : [27]
      const longItem = {
        id: 'ev-long-flow', title: EMOJI_TITLE + ' ' + LONG_UNSPACED,
        color: '#467CD9', kind: 'urgent', rank: 1, order: 1,
        days: [8, 9, 10, 11, 12], done: [], span: true, deadline: 12,
        timeLabel: '09:00', times: {8: '09:00'}, progress: {8: '第 1/5 天'},
      }
      const shortDone = Array.from({length: 40}, (_, idx) => ({
        id: 'done-item-' + idx,
        title: idx === 0 ? LONG_CN : idx === 1 ? LONG_UNSPACED : '已完成事项 #' + (idx + 1) + ' — 完成归纳与归档确认',
        color: '#269780', kind: idx % 3 === 0 ? 'urgent' : 'general', rank: 2, order: idx + 2,
        days: doneDays, done: doneDays, span: false, deadline: -1,
      }))
      return [longItem, ...shortDone]
    }
    return [
      {
        id: 'ev-month-1', title: '一月重点排期', color: '#467CD9', kind: 'general', rank: 1, order: 1,
        days: [8, 9, 10], done: [], span: true, deadline: 10,
      },
      {
        id: 'routine-1', title: '每日仪器校准', color: '#269780', kind: 'habit', rank: 2, order: 2,
        days: [27], done: [], span: false, deadline: -1,
      },
    ]
  },
  makeSchedule(date, mode) {
    const first = date.slice(0, 7) + '-01'
    const days = days42(first)
    const cur = makeCursor(state.cursorSeq)
    if (state.scenario === 'empty') {
      const emptyWeeks = Array.from({length: 5}, (_, index) => ({
        index, version: state.cursorSeq, days: days.slice(index * 7, index * 7 + 7),
        hidden: [0,0,0,0,0,0,0], risk: [], blocks: [],
      }))
      return {
        cursor: cur, days: days.slice(0, 28), dayLabels: {},
        total: 0, unfinished: 0, deadlines: 0, page: 0,
        weeks: emptyWeeks,
        rows: [],
      }
    }
    const isExtreme = state.scenario === 'extreme'
    const label = first.slice(0, 7)
    const items = isExtreme ? [
      {
        id: 'ev-ext-1', title: EMOJI_TITLE + ' ' + LONG_UNSPACED,
        color: '#467CD9', kind: 'urgent', done: false, start: days[8], end: days[11],
        effectiveDays: 4, category: 'cat-1', ddl: days[11],
        notes: LONG_CN + '\\n' + LONG_UNSPACED, segments: [[days[8], days[11]]],
      },
      ...Array.from({length: 12}, (_, k) => ({
        id: 'ev-ext-dense-' + k,
        title: (k % 2 === 0 ? LONG_CN : LONG_EN) + ' #' + (k + 1),
        color: k % 3 === 0 ? '#D9515D' : '#269780',
        kind: k % 4 === 0 ? 'urgent' : 'general',
        done: k >= 9,
        start: days[15], end: days[16], effectiveDays: 2, category: null, ddl: k === 0 ? days[16] : null,
        notes: '', segments: [[days[15], days[16]]],
      })),
    ] : [
      {
        id: 'ev-sched-' + label,
        title: label + ' 重点工作安排',
        color: '#467CD9', kind: 'general', done: false,
        start: days[8], end: days[10], effectiveDays: 3, category: null, ddl: days[10],
        notes: '合成日程备注', segments: [[days[8], days[10]]],
      },
    ]
    const weeks = Array.from({length: 5}, (_, index) => {
      const wdays = days.slice(index * 7, index * 7 + 7)
      const blocks = index === 1 ? [{
        item: items[0], left: 1, right: Math.min(6, items[0].segments[0][1] === wdays[4] ? 4 : 3),
        lane: 0, start: items[0].start, before: false, after: false, ddl: items[0].ddl,
      }] : isExtreme && index === 2 ? items.slice(1, 7).map((it, lane) => ({
        item: it, left: 1, right: 2, lane, start: wdays[1], before: false, after: false, ddl: it.ddl,
      })) : []
      const hidden = isExtreme && index === 2 ? [0, 6, 6, 0, 0, 0, 0] : [0,0,0,0,0,0,0]
      return {index, version: state.cursorSeq, days: wdays, hidden, risk: isExtreme && index === 2 ? [wdays[2]] : [], blocks}
    })
    return {
      cursor: cur,
      days: days.slice(0, 28),
      dayLabels: {},
      total: items.length,
      unfinished: items.filter(x => !x.done).length,
      deadlines: items.filter(x => x.ddl).length,
      page: 0,
      weeks,
      rows: mode === 'timeline' ? items : undefined,
    }
  },
  makeRangeData(fromDate, cur) {
    const days = Array.from({length: 7}, (_, i) => {
      const date = shift(fromDate, i)
      return {
        date, minutes: 1440,
        origin: new Date(Date.parse(date + 'T00:00:00+08:00')).toISOString(),
        ticks, items: [], anchors: [], deadlines: [], points: [], slices: [],
      }
    })
    if (state.scenario === 'empty') {
      return {contract: 2, cursor: cur, zone, days, events: [], incomplete: false, warnings: [], conflicts: []}
    }
    const d0 = days[0].date, d1 = days[1].date, d2 = days[2].date, d3 = days[3].date, d5 = days[5].date, d6 = days[6].date
    if (state.scenario === 'normal') {
      const events = [
        {
          eventId: 'ev-a', occurrenceId: null, title: '周 ' + fromDate + ' 方案讨论', color: '#467CD9', categoryId: null,
          done: false, eventType: 'general', anchorKind: null, anchorAvailability: null, floatingDate: null, floatingTime: null, deadline: null,
          blocks: [{blockId: 'b-a', start: {instant: instAt(d0, 540), clock: '09:00'}, end: {instant: instAt(d0, 645), clock: '10:45'}}],
        },
        {
          eventId: 'ev-b', occurrenceId: null, title: '并发实验校准', color: '#269780', categoryId: null,
          done: false, eventType: 'urgent', anchorKind: null, anchorAvailability: null, floatingDate: null, floatingTime: null, deadline: null,
          blocks: [{blockId: 'b-b', start: {instant: instAt(d0, 570), clock: '09:30'}, end: {instant: instAt(d0, 630), clock: '10:30'}}],
        },
        {
          eventId: 'ev-night', occurrenceId: null, title: '跨夜连续测试', color: '#8961D2', categoryId: null,
          done: false, eventType: 'general', anchorKind: null, anchorAvailability: null, floatingDate: null, floatingTime: null, deadline: null,
          blocks: [{blockId: 'b-n', start: {instant: instAt(d5, 1380), clock: '23:00'}, end: {instant: instAt(d6, 90), clock: '01:30'}}],
        },
      ]
      days[0].slices.push(
        {eventId: 'ev-a', occurrenceId: null, blockId: 'b-a', start: instAt(d0, 540), end: instAt(d0, 645), availability: 'busy', startClock: '09:00', endClock: '10:45', startMinute: 540, endMinute: 645},
        {eventId: 'ev-b', occurrenceId: null, blockId: 'b-b', start: instAt(d0, 570), end: instAt(d0, 630), availability: 'busy', startClock: '09:30', endClock: '10:30', startMinute: 570, endMinute: 630},
      )
      days[5].slices.push(
        {eventId: 'ev-night', occurrenceId: null, blockId: 'b-n', start: instAt(d5, 1380), end: instAt(d6, 0), availability: 'busy', startClock: '23:00', endClock: '00:00', startMinute: 1380, endMinute: 1440},
      )
      days[6].slices.push(
        {eventId: 'ev-night', occurrenceId: null, blockId: 'b-n', start: instAt(d6, 0), end: instAt(d6, 90), availability: 'busy', startClock: '00:00', endClock: '01:30', startMinute: 0, endMinute: 90},
      )
      for (let i = 0; i < 4; i++) {
        events.push({
          eventId: 'all-' + i, occurrenceId: null, title: '全天任务 ' + (i + 1), color: '#CC8126', categoryId: null,
          done: i === 2, eventType: 'general', anchorKind: 'date', anchorAvailability: 'free', floatingDate: d0, floatingTime: null, deadline: null, blocks: [],
        })
        days[0].anchors.push({eventId: 'all-' + i, occurrenceId: null})
      }
      return {contract: 2, cursor: cur, zone, days, events, incomplete: false, warnings: [], conflicts: []}
    }

    // Extreme stress fixture:
    // - d0: 20 overlapping events in 09:00-10:30 (with conflicts, urgent, long CN/EN/Emoji/unspaced strings)
    // - d1: 1m (09:00-09:01), 5m (09:05-09:10), 15m (09:15-09:30), 2x concurrent 5m (10:00-10:05), points, DDLs
    // - d2: 5 overlapping events + done + free block
    // - d3: 10 overlapping events
    // - d5->d6: cross-midnight + multi-day continuous + all-day busy & free + 16 all-day + multiple DDLs on same day
    const events = []
    const conflicts = []
    const palette = ['#467CD9', '#269780', '#CC8126', '#8961D2', '#D9515D']

    // 20 overlapping events on d0
    for (let i = 0; i < 20; i++) {
      const id = 'ov20-' + i
      const startM = 540 + (i % 3) * 10
      const endM = startM + 85
      const title = i === 0 ? LONG_CN : i === 1 ? LONG_UNSPACED : i === 2 ? EMOJI_TITLE : '并发 #' + (i + 1) + ' ' + LONG_EN.slice(0, 18)
      events.push({
        eventId: id, occurrenceId: null, title, color: palette[i % palette.length], categoryId: 'cat-1',
        done: i === 19, eventType: i % 5 === 0 ? 'urgent' : 'general',
        anchorKind: null, anchorAvailability: null, floatingDate: null, floatingTime: null, deadline: null,
        blocks: [{blockId: 'b-' + id, start: {instant: instAt(d0, startM), clock: '09:00'}, end: {instant: instAt(d0, endM), clock: '10:25'}}],
      })
      days[0].slices.push({
        eventId: id, occurrenceId: null, blockId: 'b-' + id,
        start: instAt(d0, startM), end: instAt(d0, endM), availability: 'busy',
        startClock: String(Math.floor(startM / 60)).padStart(2, '0') + ':' + String(startM % 60).padStart(2, '0'),
        endClock: String(Math.floor(endM / 60)).padStart(2, '0') + ':' + String(endM % 60).padStart(2, '0'),
        startMinute: startM, endMinute: endM,
      })
      if (i > 0 && i < 4) {
        conflicts.push({
          first: {eventId: 'ov20-0', occurrenceId: null, blockId: 'b-ov20-0'},
          second: {eventId: id, occurrenceId: null, blockId: 'b-' + id},
          start: instAt(d0, startM), end: instAt(d0, endM),
        })
      }
    }

    // Ultra-short 1m, 5m, 15m + point + DDL on d1
    const shorts = [
      {id: 'short-1m', title: '1分钟打卡', s: 540, e: 541, clockS: '09:00', clockE: '09:01'},
      {id: 'short-5m', title: '5分钟快会 ' + LONG_UNSPACED.slice(0, 24), s: 570, e: 575, clockS: '09:30', clockE: '09:35'},
      {id: 'short-15m', title: '15分钟同步', s: 600, e: 615, clockS: '10:00', clockE: '10:15'},
      {id: 'short-5m-ov1', title: '短重叠A', s: 660, e: 665, clockS: '11:00', clockE: '11:05'},
      {id: 'short-5m-ov2', title: '短重叠B', s: 662, e: 667, clockS: '11:02', clockE: '11:07'},
    ]
    for (const sh of shorts) {
      events.push({
        eventId: sh.id, occurrenceId: null, title: sh.title, color: '#467CD9', categoryId: null,
        done: false, eventType: 'general', anchorKind: null, anchorAvailability: null, floatingDate: null, floatingTime: null, deadline: null,
        blocks: [{blockId: 'b-' + sh.id, start: {instant: instAt(d1, sh.s), clock: sh.clockS}, end: {instant: instAt(d1, sh.e), clock: sh.clockE}}],
      })
      days[1].slices.push({
        eventId: sh.id, occurrenceId: null, blockId: 'b-' + sh.id,
        start: instAt(d1, sh.s), end: instAt(d1, sh.e), availability: 'busy',
        startClock: sh.clockS, endClock: sh.clockE, startMinute: sh.s, endMinute: sh.e,
      })
    }

    // 5 overlaps on d2 (including free + done)
    for (let i = 0; i < 5; i++) {
      const id = 'ov5-' + i
      events.push({
        eventId: id, occurrenceId: null, title: '五重 #' + (i + 1) + ' ' + EMOJI_TITLE.slice(0, 12),
        color: palette[i % palette.length], categoryId: null,
        done: i === 4, eventType: 'general', anchorKind: null, anchorAvailability: null, floatingDate: null, floatingTime: null, deadline: null,
        blocks: [{blockId: 'b-' + id, start: {instant: instAt(d2, 780), clock: '13:00'}, end: {instant: instAt(d2, 870), clock: '14:30'}}],
      })
      days[2].slices.push({
        eventId: id, occurrenceId: null, blockId: 'b-' + id,
        start: instAt(d2, 780), end: instAt(d2, 870), availability: i === 3 ? 'free' : 'busy',
        startClock: '13:00', endClock: '14:30', startMinute: 780, endMinute: 870,
      })
    }

    // 10 overlaps on d3
    for (let i = 0; i < 10; i++) {
      const id = 'ov10-' + i
      events.push({
        eventId: id, occurrenceId: null, title: '十重 #' + (i + 1), color: palette[i % palette.length], categoryId: null,
        done: false, eventType: 'general', anchorKind: null, anchorAvailability: null, floatingDate: null, floatingTime: null, deadline: null,
        blocks: [{blockId: 'b-' + id, start: {instant: instAt(d3, 600), clock: '10:00'}, end: {instant: instAt(d3, 720), clock: '12:00'}}],
      })
      days[3].slices.push({
        eventId: id, occurrenceId: null, blockId: 'b-' + id,
        start: instAt(d3, 600), end: instAt(d3, 720), availability: 'busy',
        startClock: '10:00', endClock: '12:00', startMinute: 600, endMinute: 720,
      })
    }

    // Cross-midnight d5 -> d6
    events.push({
      eventId: 'ev-night', occurrenceId: null, title: '跨夜持续任务 ' + LONG_CN.slice(0, 14), color: '#8961D2', categoryId: null,
      done: false, eventType: 'general', anchorKind: null, anchorAvailability: null, floatingDate: null, floatingTime: null, deadline: null,
      blocks: [{blockId: 'b-night', start: {instant: instAt(d5, 1380), clock: '23:00'}, end: {instant: instAt(d6, 90), clock: '01:30'}}],
    })
    days[5].slices.push({
      eventId: 'ev-night', occurrenceId: null, blockId: 'b-night',
      start: instAt(d5, 1380), end: instAt(d6, 0), availability: 'busy',
      startClock: '23:00', endClock: '00:00', startMinute: 1380, endMinute: 1440,
    })
    days[6].slices.push({
      eventId: 'ev-night', occurrenceId: null, blockId: 'b-night',
      start: instAt(d6, 0), end: instAt(d6, 90), availability: 'busy',
      startClock: '00:00', endClock: '01:30', startMinute: 0, endMinute: 90,
    })

    // 16 all-day items + multi-day continuous + multiple DDLs on same day (d0/d1/d2) + all-day busy on d2 & free on d3
    for (let i = 0; i < 16; i++) {
      const id = 'ext-all-' + i
      const busy = i === 0
      const multi = i < 3
      const ddl = i >= 11 ? {instant: instAt(d0, 1440), clock: '24:00'} : null
      events.push({
        eventId: id, occurrenceId: null,
        title: i === 0 ? '全天忙碌 · ' + LONG_UNSPACED.slice(0, 32) : i === 1 ? EMOJI_TITLE : '全天/DDL事项 #' + (i + 1),
        color: palette[i % palette.length], categoryId: null,
        done: i === 15, eventType: i === 2 || i === 12 ? 'urgent' : 'general',
        anchorKind: busy ? 'allDay' : 'date', anchorAvailability: busy ? 'busy' : 'free',
        floatingDate: d0, floatingTime: i === 3 ? '08:30' : null, deadline: ddl, blocks: [],
      })
      days[0].anchors.push({eventId: id, occurrenceId: null})
      if (multi) {
        days[1].anchors.push({eventId: id, occurrenceId: null})
        days[2].anchors.push({eventId: id, occurrenceId: null})
      }
      if (ddl) days[0].deadlines.push({eventId: id, occurrenceId: null})
    }

    // All-day free only on d4 (must NOT render .tg-stripes)
    events.push({
      eventId: 'ext-free-d4', occurrenceId: null, title: '全天空闲事项', color: '#269780', categoryId: null,
      done: false, eventType: 'general', anchorKind: 'allDay', anchorAvailability: 'free',
      floatingDate: d4Date(), floatingTime: null, deadline: null, blocks: [],
    })
    function d4Date() { return days[4].date }
    days[4].anchors.push({eventId: 'ext-free-d4', occurrenceId: null})

    return {contract: 2, cursor: cur, zone, days, events, incomplete: false, warnings: [], conflicts}
  },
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

window.compactShell = {
  act: () => {},
  layer: () => ({pinned: false, maximized: false}),
  onLayer: () => () => {},
}

window.calendarMemos = {
  memoState: async () => ({session, epoch, revision: state.memoRev, items: state.memos}),
  memoCreate: async ({content}) => {
    state.memoRev++
    const item = {id: 'memo-' + state.memoRev, content, created_at: '2026-12-28T11:00:00Z', updated_at: '2026-12-28T11:00:00Z'}
    state.memos = [item, ...state.memos]
    return {id: item.id, committedRevision: state.memoRev, revision: state.memoRev, replayed: false}
  },
  memoUpdate: async ({id, content}) => {
    state.memoRev++
    state.memos = state.memos.map(m => m.id === id ? {...m, content} : m)
    return {id, committedRevision: state.memoRev, revision: state.memoRev, replayed: false}
  },
  memoDelete: async ({id}) => {
    state.memoRev++
    state.memos = state.memos.filter(m => m.id !== id)
    return {id, committedRevision: state.memoRev, revision: state.memoRev, replayed: false}
  },
  memoReceipt: async () => ({revision: state.memoRev, id: null, committedRevision: null}),
}

window.calendarAgent = {
  standalone: false,
  changed: () => () => {},
  open: async () => {},
  agentState: async () => state.chatState,
  agentSend: async ({message}) => {
    state.chatState.messages = [
      ...state.chatState.messages,
      {message_id: 'mu-' + Date.now(), role: 'user', content: message},
      {message_id: 'ma-' + Date.now(), role: 'assistant', content: '已收到：' + message},
    ]
    return state.chatState
  },
  agentNew: async () => state.chatState,
  agentClear: async () => state.chatState,
  agentSelect: async () => state.chatState,
  agentConfirm: async () => state.chatState,
  agentCancel: async () => state.chatState,
  agentResult: async () => ({known: true, status: 'ok'}),
}

window.timeDesktop = {
  read: async ({eventId}) => ({
    cursor: makeCursor(state.cursorSeq),
    eventId,
    draft: state.drafts.get(eventId) || {
      title: '读取事项 ' + eventId,
      priority: 'general',
      placement: {kind: 'timed', availability: 'busy', start: {local: '2026-12-28T09:00', zone}, end: {local: '2026-12-28T10:30', zone}},
      deadline: {mode: 'none'},
      estimateMinutes: null,
    },
  }),
  preview: async () => {
    state.calls.preview++
    return {cursor: makeCursor(state.cursorSeq), late: false, incomplete: false, conflicts: [], count: 0}
  },
  save: async ({eventId, draft}) => {
    state.calls.save++
    const seq = ++state.cursorSeq
    const cur = makeCursor(seq)
    state.drafts.set(eventId || 'new-ev', draft)
    return {cursor: cur, eventId: eventId || 'new-ev', committedRevision: seq, changed: true, replayed: false}
  },
  grid: async ({start, end, target, cursor}) => {
    state.calls.grid++
    if (state.delayGridMs > 0) await new Promise(r => setTimeout(r, state.delayGridMs))
    const fmt = ms => new Date(ms + 8 * 3600000).toISOString().slice(0, 16)
    const existing = target ? state.drafts.get(target.eventId) : undefined
    const draft = {
      title: existing?.title || (target ? ('日程 ' + target.eventId) : '新建日程'),
      priority: existing?.priority || 'general',
      placement: {kind: 'timed', availability: 'busy', start: {local: fmt(start), zone}, end: {local: fmt(end), zone}},
      deadline: existing?.deadline || {mode: 'none'},
      estimateMinutes: existing?.estimateMinutes ?? null,
    }
    if (target) state.drafts.set(target.eventId, draft)
    return {cursor, draft}
  },
  remove: async ({eventId}) => {
    state.calls.remove++
    return {cursor: makeCursor(state.cursorSeq), changed: false, replayed: false, committedRevision: state.cursorSeq}
  },
}

const listeners = new Set()
window.bridge = {
  fixtureDate: '2026-12-28',
  connect: async () => ({contract: 2}),
  changed: fn => { listeners.add(fn); return () => listeners.delete(fn) },
  offline: () => () => {},
  renderMonth: async ({date}) => {
    const key = date.slice(0, 7)
    const delay = state.delayRenderMonthByMonth[key] || 0
    if (delay > 0) await new Promise(r => setTimeout(r, delay))
    const days = days42(date)
    const rows = state.makeMonthRows(days, state.scenario)
    return {
      cursor: makeCursor(state.cursorSeq),
      days,
      rows,
      next: null,
      dots: days.map((_, idx) => rows.filter(r => r.days.includes(idx)).map(r => r.color).slice(0, 3)),
      dayStates: days.map(d => {
        const dow = new Date(d + 'T12:00:00Z').getUTCDay()
        return {custom: 'normal', weekend: dow === 0 || dow === 6, holidayKind: null, holidayLabel: ''}
      }),
      metrics: {scans: 0, expansions: 0, projections: 0, backendMs: 0},
    }
  },
  renderEvent: async () => ({cursor: makeCursor(state.cursorSeq), row: null, positions: {}, metrics: {scans: 0, expansions: 0, projections: 0, backendMs: 0}}),
  workspaceState: async () => ({
    mode: state.displayMode || 'flow',
    theme: state.appearance.theme,
    width: 280,
    opened: true,
    categories: state.scenario === 'extreme' ? [
      {id: 'cat-1', name: LONG_CN, color: '#467CD9'},
      {id: 'cat-2', name: LONG_UNSPACED, color: '#269780'},
    ] : [{id: 'cat-1', name: '科研', color: '#467CD9'}],
  }),
  workspace: async ({date, mode}) => {
    const key = date.slice(0, 7)
    const delay = state.delayWorkspaceByMonth[key] || 0
    if (delay > 0) await new Promise(r => setTimeout(r, delay))
    if (state.holdWorkspace) {
      await new Promise(resolve => state.pendingWorkspace.push(resolve))
    }
    return state.makeSchedule(date, mode)
  },
  timeRange: async ({fromDate, cursor}) => {
    const delay = state.delayTimeRangeByWeek[fromDate] ?? state.delayTimeRangeMs
    if (delay > 0) await new Promise(r => setTimeout(r, delay))
    if (state.holdTimeRange) {
      await new Promise(resolve => state.pendingTimeRange.push(resolve))
    }
    return state.makeRangeData(fromDate, cursor)
  },
  setDisplay: async ({mode}) => { state.displayMode = mode; return true },
  setSidebar: async () => true,
  commandSearch: async () => ({cursor: makeCursor(state.cursorSeq), rows: [], more: false}),
  compactInfo: async () => ({theme: state.appearance.theme, agendaOpen: true, pinned: {total: 0, rows: []}, regular: {total: 0, rows: []}, nextBoundary: null}),
  create: async () => { state.calls.create++; return true },
  edit: async () => { state.calls.edit++; return true },
  delete: async () => { state.calls.delete++; return true },
  undo: async () => { state.calls.undo++; return {changed: false} },
  redo: async () => { state.calls.redo++; return {changed: false} },
  editorRead: async ({kind, id, date}) => ({
    cursor: makeCursor(state.cursorSeq),
    values: {
      title: kind === 'routine' ? LONG_CN : '测试事项',
      kind: 'todo',
      frequency: 'daily',
      target: 1,
      days: [0, 1, 2, 3, 4],
      start_date: date,
      notes: LONG_UNSPACED,
    },
    categories: [{id: 'cat-1', name: LONG_CN}],
    rows: [{id: 'routine-1', title: '每日仪器校准'}],
    total: 1,
  }),
  saveEvent: async () => { state.calls.saveEvent++; return {changed: true} },
  saveRoutine: async () => { state.calls.saveRoutine++; return {changed: true} },
  bulkEvents: async () => { state.calls.bulkEvents++; return {changed: true} },
  previewSchedule: async () => ({changed: true}),
  commitSchedule: async () => { state.calls.commitSchedule++; return {changed: true} },
  receipt: async () => ({committedRevision: state.cursorSeq}),
  health: async () => ({cursor: makeCursor(state.cursorSeq)}),
}

window.__te4.triggerChanged = () => {
  state.cursorSeq++
  const cur = makeCursor(state.cursorSeq)
  listeners.forEach(fn => fn({cursor: cur, type: 'invalidate', ids: []}))
}

const Workspace = (await import('./workspace')).default
createRoot(document.getElementById('root')!).render(createElement(Workspace))
`

  const res = await build({
    root,
    mode: 'te8',
    logLevel: 'error',
    plugins: [{
      name: 'te-ui-4-harness',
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
  const tempDir = await mkdtemp(join(os.tmpdir(), 'te-ui-4-chrome-'))
  const server = http.createServer((req, res) => {
    const code = chunks.get(req.url)
    if (code !== undefined) {
      res.writeHead(200, {'Content-Type': 'application/javascript; charset=utf-8'})
      res.end(code)
      return
    }
    const css = extraCss.get(req.url)
    if (css !== undefined) {
      res.writeHead(200, {'Content-Type': 'text/css; charset=utf-8'})
      res.end(css)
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
  const shot = async name => {
    if (!wantShots) return
    await mkdir(shotDir, {recursive: true})
    const {data} = await send('Page.captureScreenshot', {format: 'png'})
    await writeFile(join(shotDir, name + '.png'), Buffer.from(data, 'base64'))
  }

  await send('Page.enable')
  await send('Runtime.enable')
  await send('Performance.enable')
  await send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 820, deviceScaleFactor: 1, mobile: false})
  await send('Page.navigate', {url: `http://127.0.0.1:${port}/`})
  const flowReady = await waitFor('!!document.querySelector(".flow-block") && !document.querySelector(".view-switch button")?.disabled')
  if (!flowReady) {
    const diag = await evaluate('({text: document.body.innerText.slice(0, 300), html: document.body.innerHTML.slice(0, 400)})')
    assert.fail('Workspace initial Flow failed: ' + JSON.stringify({diag, pageErrors}))
  }
  await evaluate(`document.querySelector('.view-switch button:nth-child(1)')?.click(); true`)
  const gridReady = await waitFor('!!document.querySelector(".time-grid .tg-card")')
  if (!gridReady) {
    const diag = await evaluate('({text: document.body.innerText.slice(0, 300), html: document.body.innerHTML.slice(0, 400)})')
    assert.fail('Initial TimeGrid failed to mount: ' + JSON.stringify({diag, pageErrors}))
  }
  await pause(120)
  return {send, evaluate, waitFor, shot, pageErrors}
}

let cachedBundle
async function getBundle() {
  if (!cachedBundle) cachedBundle = await buildTeUi4Harness()
  return cachedBundle
}

test('Time grid inspection, dialog dismissal and pending writes stay independent', async t => {
  const {html, chunks, extraCss} = await getBundle()
  const {send, evaluate, waitFor, pageErrors} = await openChrome(t, html, chunks, extraCss)
  const key = async (name, code) => {
    for (const type of ['keyDown','keyUp']) {
      await send('Input.dispatchKeyEvent', {type, key:name, code:name, windowsVirtualKeyCode:code})
    }
  }
  const esc = () => key('Escape', 27)
  const saveKey = async name => {
    for(const type of ['keyDown','keyUp']){
      await send('Input.dispatchKeyEvent', {type, key:name, code:name==='s'?'KeyS':'Enter',
        windowsVirtualKeyCode:name==='s'?83:13, modifiers:2})
    }
  }
  const dialog = 'dialog.te-desktop-dialog'
  const mounted = '!!document.querySelector("'+dialog+'")'
  const opened = '!!document.querySelector("'+dialog+'[open]")'
  const click = selector => evaluate('document.querySelector('+JSON.stringify(selector)+').click(); true')
  const chip = '.tg-chip[data-inspect="all-0"]'
  await evaluate(`(() => {
    const fixture=window.__te4, range=fixture.makeRangeData.bind(fixture)
    fixture.makeMonthRows=days=>[{
      id:'all-0',title:'全天任务 1',kind:'urgent',category:'cat-1',color:'#467CD9',rank:1,order:0,
      days:[days.indexOf('2026-12-28')],done:[],span:false,deadline:-1,timeLabel:'全天',
    }]
    fixture.makeRangeData=(...args)=>{
      const data=range(...args),first=data.days[0], base=data.events[0], slice=first.slices[0]
      const ref=(eventId,occurrenceId=null)=>({eventId,occurrenceId})
      const point=ref('point'),ddl=ref('deadline'),multi=ref('multi'),repeat=ref('repeat','one')
      const at={instant:slice.start,clock:'09:00'}
      data.events.push({...base,...point,title:'单点',blocks:[],anchorKind:'point'},
        {...base,...ddl,title:'交稿',blocks:[],anchorKind:'date',deadline:at},
        {...base,...multi,title:'分段',blocks:[...base.blocks,...data.events[1].blocks]},
        {...base,...repeat,title:'循环实例'})
      first.points.push({...point,at})
      first.deadlines.push(ddl)
      first.slices.push({...slice,...multi},{...slice,...repeat})
      for(const day of data.days.slice(1,4))day.anchors.push(ref('all-0'))
      return data
    }
    fixture.triggerChanged()
  })()`)
  assert.ok(await waitFor('!!document.querySelector(".tg-card[data-inspect=repeat]")'))
  assert.ok(await waitFor('!!document.querySelector(\''+chip+'\')'))
  for (const id of ['point','deadline','multi','repeat']) {
    const selector='.tg-card[data-inspect='+id+']'
    assert.ok(await evaluate('document.querySelector("'+selector+'").matches(\'[tabindex="0"]:not([data-event])\')'))
    await evaluate('document.querySelector("'+selector+'").focus(); true')
    await key('Enter',13)
    if(id==='point'||id==='deadline'){
      assert.ok(await waitFor(opened))
      await esc()
      assert.ok(await waitFor('!'+mounted))
    }else{
      assert.ok(await waitFor('document.querySelector(".selected-item")?.innerText.includes("仅查看")'))
      assert.equal(await evaluate(mounted),false)
    }
  }
  await click(chip)
  assert.ok(await waitFor('document.querySelector(".selected-item")?.textContent.includes("全天任务 1")'))
  assert.match(await evaluate('document.querySelector(".selected-item").textContent'), /科研.*紧急/)
  assert.equal(await evaluate(mounted), false)
  await evaluate('document.querySelector(\''+chip+'\').focus(); true')
  await key('Enter', 13)
  assert.ok(await waitFor(opened+' && !!document.querySelector(".te-input-title")'))
  assert.equal(await evaluate('document.querySelector(".te-input-title").value'), '读取事项 all-0')
  await esc()
  assert.ok(await waitFor('!'+mounted))
  assert.equal(await evaluate('window.__te4.calls.grid'), 0)

  const timed = '.tg-card[data-event="ev-a"]'
  for (const [name, code] of [['Enter',13], ['ArrowDown',40], ['ArrowUp',38]]) {
    await evaluate('document.querySelector(\''+timed+'\').focus(); true')
    await key(name,code)
    assert.ok(await waitFor('document.querySelector(".te-input-title")?.value==="日程 ev-a"'), name)
    await esc()
    assert.ok(await waitFor('!'+mounted))
  }
  assert.equal(await evaluate('window.__te4.calls.save'),0)
  assert.equal(await evaluate('window.__te4.calls.grid'),3)
  await send('Emulation.setDeviceMetricsOverride',{width:960,height:720,deviceScaleFactor:1,mobile:false})
  assert.ok(await waitFor('document.querySelector(".tg-scroll").scrollWidth > document.querySelector(".tg-scroll").clientWidth + 65'))
  // Wait for the resize observer's initial centering before simulating a user scroll.
  await evaluate('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))')
  await evaluate('document.querySelector(".tg-scroll").scrollLeft=65;true')
  assert.ok(await waitFor(`document.querySelector('.tg-scroll').scrollLeft >= 64 &&
    document.querySelector('${chip} .tg-name').getBoundingClientRect().left >= document.querySelector('.tg-label').getBoundingClientRect().right`))
  assert.ok(await waitFor(`document.querySelector('.tg-chip[data-inspect="all-1"] .tg-name').getBoundingClientRect().left >=
    document.querySelector('.tg-label').getBoundingClientRect().right`))
  await send('Emulation.setDeviceMetricsOverride',{width:1280,height:820,deviceScaleFactor:1,mobile:false})

  const del = '.work-side .agenda-list .icon-act.danger'
  await click(del)
  assert.ok(await waitFor('!!document.querySelector("dialog[open] .te-btn-danger")'))
  await esc()
  assert.ok(await waitFor('!'+mounted))
  await esc()
  assert.equal(await evaluate(mounted), false)
  assert.equal(await evaluate('window.__te4.calls.remove'), 0)
  await click(del)
  assert.ok(await waitFor(opened))
  await evaluate('document.querySelector("dialog[open]").close(); true')
  assert.ok(await waitFor('!'+mounted))

  await evaluate(`window.__read=window.timeDesktop.read
    window.timeDesktop.read=()=>new Promise(resolve=>window.__finishRead=resolve); true`)
  await click(del)
  assert.ok(await waitFor('!!document.querySelector(".te-loading-text")'))
  await esc()
  assert.ok(await waitFor('!'+mounted))
  await evaluate(`window.__finishRead(null); window.timeDesktop.read=async()=>{throw Error('unavailable')}; true`)
  await click(del)
  assert.ok(await waitFor('!!document.querySelector("dialog[open] .te-alert")'))
  assert.match(await evaluate('document.querySelector(".te-alert").innerText'), /刷新后重试/)
  await esc()
  assert.ok(await waitFor('!'+mounted))
  await evaluate("window.timeDesktop.read=async()=>{throw Error('workday_edit_required')}; true")
  await click('.work-side .agenda-list .icon-act:not(.danger)')
  assert.ok(await waitFor('document.querySelector("dialog[open] .te-alert")?.textContent.includes("跳过非工作日")'))
  await esc()
  assert.ok(await waitFor('!'+mounted))

  await evaluate(`window.timeDesktop.read=window.__read
    window.timeDesktop.remove=()=>{window.__te4.calls.remove++;return new Promise(resolve=>window.__finishRemove=resolve)}
    window.timeDesktop.save=()=>{window.__te4.calls.save++;return new Promise(resolve=>window.__finishSave=resolve)}
    true`)
  for(const [op, button, finish] of [['remove','.te-btn-danger','__finishRemove'], ['save','.te-btn-primary','__finishSave']]){
    await click(op==='remove'?del:'.work-side .agenda-list .icon-act:not(.danger)')
    assert.ok(await waitFor('!!document.querySelector("dialog[open] '+button+'")'))
    if(op==='remove'){
      await saveKey('s')
      await saveKey('Enter')
      assert.equal(await evaluate('window.__te4.calls.remove'),0)
    }
    await click('dialog[open] '+button)
    assert.ok(await waitFor('!!window.'+finish))
    await saveKey('s')
    await saveKey('Enter')
    // Disabling the submitting control may move focus outside the form.
    // Reopening from "close" must not mask an intervening loss of modality.
    await evaluate(`(() => {
      const d=document.querySelector("dialog[open]")
      document.activeElement.blur()
      window.__openChanges=0
      new MutationObserver(entries=>{window.__openChanges+=entries.length})
        .observe(d,{attributes:true,attributeFilter:['open']})
      return true
    })()`)
    await esc()
    await esc()
    assert.equal(await evaluate(opened), true, op+' should stay open')
    assert.equal(await evaluate('window.__openChanges'),0,op+' must never briefly close')
    await click('dialog[open] '+button)
    assert.equal(await evaluate('window.__te4.calls.'+op), 1)
    await evaluate('window.'+finish+'(null); true')
    assert.ok(await waitFor('!!document.querySelector("dialog[open] .te-close-btn:not(:disabled)")'))
    await saveKey('Enter')
    assert.equal(await evaluate('window.__te4.calls.'+op), 1)
    await esc()
    assert.ok(await waitFor('!'+mounted))
  }
  for(const [i,name] of ['s','Enter'].entries()){
    await click('.work-side .agenda-list .icon-act:not(.danger)')
    assert.ok(await waitFor('!!document.querySelector("dialog[open] .te-btn-primary:not(:disabled)")'))
    await evaluate('document.querySelector(".te-input-title").focus();true')
    await saveKey(name)
    assert.equal(await evaluate('window.__te4.calls.save'),i+2, 'Ctrl+'+name)
    await saveKey(name)
    assert.equal(await evaluate('window.__te4.calls.save'),i+2)
    await evaluate('window.__finishSave(null);true')
    assert.ok(await waitFor('!!document.querySelector("dialog[open] .te-close-btn:not(:disabled)")'))
    await esc()
    assert.ok(await waitFor('!'+mounted))
  }
  assert.deepEqual(pageErrors, [])
})

test('TE-UI-4 Part 1: interactive continuity stress, retained frame guard, drag cancel, focus restore & out-of-order async', async t => {
  const {html, chunks, extraCss} = await getBundle()
  const {send, evaluate, waitFor, pageErrors} = await openChrome(t, html, chunks, extraCss)

  // 1. Rapid continuous switching: Week -> Day -> Flow -> Timeline -> Week -> Flow -> Day -> Timeline -> Week
  await evaluate(`(async () => {
    const click = sel => document.querySelector(sel)?.click();
    const wait = ms => new Promise(r => setTimeout(r, ms));
    click('.tg-toggle button:nth-child(2)'); await wait(30); // Day
    click('.view-switch button:nth-child(2)'); await wait(35); // Flow
    click('.view-switch button:nth-child(3)'); await wait(35); // Timeline
    click('.view-switch button:nth-child(1)'); await wait(30); // Week
    click('.view-switch button:nth-child(2)'); await wait(25); // Flow
    click('.view-switch button:nth-child(3)'); await wait(25); // Timeline
    click('.view-switch button:nth-child(1)'); // Back to TimeGrid (preserves Day!)
  })()`)
  const dayOk = await waitFor('!!document.querySelector(".time-grid[data-mode=\\"day\\"] .tg-card")')
  if (!dayOk) {
    const diag = await evaluate('({mode: document.querySelector(".view-switch button[aria-pressed=\\"true\\"]")?.textContent, tgMode: document.querySelector(".time-grid")?.getAttribute("data-mode"), loading: document.querySelector(".work-loading")?.textContent, body: document.body.innerText.slice(0, 300), pageErrors: []})')
    assert.equal(dayOk, true, 'Loop did not land on TimeGrid day mode: ' + JSON.stringify({diag, pageErrors}))
  }
  await evaluate(`document.querySelector('.tg-toggle button:nth-child(1)')?.click(); true`)
  assert.equal(await waitFor('!!document.querySelector(".time-grid[data-mode=\\"week\\"] .tg-card")'), true)
  await pause(800)
  const afterLoop = await evaluate(`({
    scene: document.documentElement.dataset.scene ?? null,
    pageDelay: document.documentElement.style.getPropertyValue('--page-delay'),
    weekPressed: document.querySelector('.view-switch button:nth-child(1)')?.getAttribute('aria-pressed'),
  })`)
  assert.equal(afterLoop.scene, null, 'ViewTransition scene attribute must clear after settle')
  assert.equal(afterLoop.pageDelay, '')
  assert.equal(afterLoop.weekPressed, 'true')

  // 2. Rapid cross-month & cross-year switching (2026-12 -> 2027-01 -> 2027-02 -> 2026-12 -> 2026-11 -> 2027-01)
  await evaluate(`document.querySelector('[aria-label="下周"]')?.click(); true`)
  await pause(30)
  await evaluate(`document.querySelector('[aria-label="下周"]')?.click(); true`)
  await pause(30)
  await evaluate(`document.querySelector('[aria-label="下周"]')?.click(); true`)
  await pause(30)
  await evaluate(`document.querySelector('[aria-label="上周"]')?.click(); true`)
  await pause(30)
  await evaluate(`document.querySelector('[aria-label="上周"]')?.click(); true`)
  await pause(200)
  const yearNav = await evaluate(`({
    heading: document.querySelector('.month-trigger-btn h1')?.textContent,
    span: document.querySelector('.tg-tools-meta strong')?.textContent,
    cols: document.querySelectorAll('.tg-track').length,
  })`)
  assert.match(yearNav.heading, /2027年 1月|2026年 12月/)
  assert.equal(yearNav.cols, 7)

  // Return via month picker or today button, then verify today nav explicitly
  const todayYm = await evaluate('new Date().toISOString().slice(0, 7)')
  const todayLabel = Number(todayYm.slice(0, 4)) + '年 ' + Number(todayYm.slice(5, 7)) + '月'
  await evaluate(`document.querySelector('.nav-today-btn')?.click(); true`)
  assert.equal(await waitFor(`document.querySelector(".month-trigger-btn h1")?.textContent === ${JSON.stringify(todayLabel)}`), true)
  // Reset back to deterministic fixture month 2026-12 via month-picker
  await evaluate(`(() => {
    const inp = document.querySelector('.month-picker');
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    setter.call(inp, '2026-12');
    inp.dispatchEvent(new Event('change', {bubbles: true}));
  })(); true`)
  assert.equal(await waitFor('document.querySelector(".month-trigger-btn h1")?.textContent === "2026年 12月"'), true)
  await pause(120)

  // 3. Rapid reverse actions & sidebar/tab cancellation
  await evaluate(`(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    document.querySelector('.tg-toggle button:nth-child(2)')?.click(); await wait(20);
    document.querySelector('.tg-toggle button:nth-child(1)')?.click(); await wait(20);
    document.querySelector('.tg-toggle button:nth-child(2)')?.click(); await wait(20);
    document.querySelector('.cat-toggle-btn')?.click(); await wait(20);
    document.querySelector('.cat-toggle-btn')?.click(); await wait(20);
    document.querySelector('.side-toggle-btn')?.click(); await wait(20);
    document.querySelector('.side-toggle-btn')?.click(); await wait(20);
    document.querySelector('.tg-toggle button:nth-child(1)')?.click();
  })()`)
  await pause(800)
  assert.equal(await evaluate('!!document.querySelector(".time-grid[data-mode=\\"week\\"] .tg-card")'), true)

  // 4. Stale / retained frame mutation guard during refresh (TimeGrid + Flow + Timeline)
  await evaluate(`window.__te4.resetCalls(); window.__te4.holdTimeRange = true; document.querySelector('[aria-label="下周"]')?.click(); true`)
  assert.equal(await waitFor('document.querySelector(".time-grid")?.getAttribute("data-refreshing") === "true"'), true)
  const tgStaleCard = await evaluate(`(() => {
    const c = document.querySelector('.tg-card');
    const r = c.getBoundingClientRect();
    return {
      x: r.left + r.width / 2, y: r.top + r.height / 2,
      tabIndex: c.getAttribute('tabindex'), dataEvent: c.getAttribute('data-event'),
      pointerEvents: getComputedStyle(document.querySelector('.tg-scroll')).pointerEvents,
    };
  })()`)
  assert.equal(tgStaleCard.pointerEvents, 'none')
  assert.equal(tgStaleCard.tabIndex, null)
  assert.equal(tgStaleCard.dataEvent, null)
  await send('Input.dispatchMouseEvent', {type: 'mousePressed', x: tgStaleCard.x, y: tgStaleCard.y, button: 'left', clickCount: 1})
  await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: tgStaleCard.x, y: tgStaleCard.y, button: 'left', clickCount: 1})
  // Ctrl+N and Ctrl+Z must also do nothing while refreshing
  await evaluate(`(() => {
    window.dispatchEvent(new KeyboardEvent('keydown', {key: 'n', ctrlKey: true, bubbles: true}));
    window.dispatchEvent(new KeyboardEvent('keydown', {key: 'z', ctrlKey: true, bubbles: true}));
  })(); true`)
  await pause(60)
  const tgStaleCalls = await evaluate('({...window.__te4.calls, hasDialog: !!document.querySelector("dialog[open]")})')
  assert.equal(tgStaleCalls.grid, 0)
  assert.equal(tgStaleCalls.save, 0)
  assert.equal(tgStaleCalls.undo, 0)
  assert.equal(tgStaleCalls.hasDialog, false, 'Retained TimeGrid frame must not allow shortcuts or clicks to open editor')
  await evaluate('window.__te4.resolvePendingTimeRange(); true')
  assert.equal(await waitFor('document.querySelector(".time-grid")?.getAttribute("data-refreshing") === null'), true)

  // Now check Flow & Timeline retained refreshing guard + keyboard/shortcut resistance
  await evaluate(`document.querySelector('.view-switch button:nth-child(2)')?.click(); true`)
  assert.equal(await waitFor('!!document.querySelector(".flow-block")'), true)
  await evaluate(`window.__te4.resetCalls(); window.__te4.holdWorkspace = true; document.querySelector('[aria-label="下月"]')?.click(); true`)
  assert.equal(await waitFor('document.querySelector(".work-center")?.getAttribute("data-refreshing") === "true"'), true)
  await evaluate(`(() => {
    document.querySelector('.flow-block')?.click();
    document.querySelector('.flow-date')?.click();
    window.dispatchEvent(new KeyboardEvent('keydown', {key: 'n', ctrlKey: true, bubbles: true}));
    window.dispatchEvent(new KeyboardEvent('keydown', {key: 'z', ctrlKey: true, bubbles: true}));
  })(); true`)
  await pause(60)
  const flowStaleCalls = await evaluate('({...window.__te4.calls, hasDialog: !!document.querySelector("dialog[open]"), selected: document.querySelector(".selected-item")?.textContent || ""})')
  assert.equal(flowStaleCalls.hasDialog, false, 'Retained Flow frame must not open dialog')
  assert.equal(flowStaleCalls.undo, 0)
  assert.equal(flowStaleCalls.selected, '')
  await evaluate('window.__te4.resolvePendingWorkspace(); true')
  assert.equal(await waitFor('document.querySelector(".work-center")?.getAttribute("data-refreshing") === null'), true)

  // Return to Today Week view
  await evaluate(`document.querySelector('.view-switch button:nth-child(1)')?.click(); true`)
  assert.equal(await waitFor('!!document.querySelector(".time-grid .tg-card[data-event]")'), true)
  await evaluate(`document.querySelector('.nav-today-btn')?.click(); true`)
  assert.equal(await waitFor('document.querySelector(".month-trigger-btn h1")?.textContent === "2026年 12月"'), true)
  await pause(120)

  // 5. Drag interruption: Escape, window blur, view switch mid-drag, AND slow grid() across week switch
  await evaluate(`(() => {
    document.querySelector('.tg-scroll').scrollTop = 480;
    const c = document.querySelector('.tg-card[data-event="ev-a"]');
    c.scrollIntoView({block: 'center', inline: 'center'});
  })(); true`)
  await pause(40)
  const dragPt = await evaluate(`(() => {
    const c = document.querySelector('.tg-card[data-event="ev-a"]');
    const r = c.getBoundingClientRect();
    return {x: r.left + r.width / 2, y: r.top + r.height / 2};
  })()`)

  // 5a: Escape mid-drag
  await send('Input.dispatchMouseEvent', {type: 'mousePressed', x: dragPt.x, y: dragPt.y, button: 'left', clickCount: 1})
  await send('Input.dispatchMouseEvent', {type: 'mouseMoved', x: dragPt.x, y: dragPt.y + 45, button: 'left'})
  await pause(30)
  assert.equal(await evaluate('!!document.querySelector(".te-preview:not([hidden])")'), true)
  await send('Input.dispatchKeyEvent', {type: 'keyDown', key: 'Escape', code: 'Escape'})
  await pause(40)
  await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: dragPt.x, y: dragPt.y + 45, button: 'left', clickCount: 1})
  const afterEsc = await evaluate('({previews: document.querySelectorAll(".te-preview:not([hidden])").length, grabbed: document.querySelectorAll("[data-grabbed]").length, tip: document.querySelectorAll(".te-drag-tip:not([hidden])").length})')
  assert.deepEqual(afterEsc, {previews: 0, grabbed: 0, tip: 0}, 'Escape mid-drag must clean all drag artifacts')

  // 5b: Window blur mid-drag
  await send('Input.dispatchMouseEvent', {type: 'mousePressed', x: dragPt.x, y: dragPt.y, button: 'left', clickCount: 1})
  await send('Input.dispatchMouseEvent', {type: 'mouseMoved', x: dragPt.x, y: dragPt.y + 45, button: 'left'})
  await pause(30)
  await evaluate(`window.dispatchEvent(new Event('blur')); true`)
  await pause(30)
  await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: dragPt.x, y: dragPt.y + 45, button: 'left', clickCount: 1})
  const afterBlur = await evaluate('({previews: document.querySelectorAll(".te-preview:not([hidden])").length, grabbed: document.querySelectorAll("[data-grabbed]").length})')
  assert.deepEqual(afterBlur, {previews: 0, grabbed: 0}, 'Blur mid-drag must clean all drag artifacts')

  // 5c: View switch mid-drag
  await send('Input.dispatchMouseEvent', {type: 'mousePressed', x: dragPt.x, y: dragPt.y, button: 'left', clickCount: 1})
  await send('Input.dispatchMouseEvent', {type: 'mouseMoved', x: dragPt.x, y: dragPt.y + 45, button: 'left'})
  await pause(30)
  await evaluate(`document.querySelector('.tg-toggle button:nth-child(2)')?.click(); true`)
  await pause(60)
  await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: dragPt.x, y: dragPt.y + 45, button: 'left', clickCount: 1})
  const afterSwitch = await evaluate('({previews: document.querySelectorAll(".te-preview").length, grabbed: document.querySelectorAll("[data-grabbed]").length, mode: document.querySelector(".time-grid")?.getAttribute("data-mode")})')
  assert.equal(afterSwitch.mode, 'day')
  assert.equal(afterSwitch.previews, 0)
  assert.equal(afterSwitch.grabbed, 0)
  await evaluate(`document.querySelector('.tg-toggle button:nth-child(1)')?.click(); true`)
  assert.equal(await waitFor('document.querySelector(".time-grid")?.getAttribute("data-mode") === "week"'), true)
  await pause(120)

  // 5d: Slow grid() across week switch must NOT leave busy lock stuck on new week
  await evaluate(`window.__te4.delayGridMs = 260; window.__te4.resetCalls(); document.querySelector('.tg-scroll').scrollTop = 480; true`)
  await pause(30)
  const slowPt = await evaluate(`(() => {
    const r = document.querySelector('.tg-card[data-event="ev-a"]').getBoundingClientRect();
    return {x: r.left + r.width / 2, y: r.top + r.height / 2};
  })()`)
  await send('Input.dispatchMouseEvent', {type: 'mousePressed', x: slowPt.x, y: slowPt.y, button: 'left', clickCount: 1})
  await send('Input.dispatchMouseEvent', {type: 'mouseMoved', x: slowPt.x, y: slowPt.y + 30, button: 'left'})
  await send('Input.dispatchMouseEvent', {type: 'mouseReleased', x: slowPt.x, y: slowPt.y + 30, button: 'left', clickCount: 1})
  await pause(20)
  // Switch to next week while old grid() is still pending (takes 260ms)
  const before5dSpan = await evaluate('document.querySelector(".tg-tools-meta strong")?.textContent || ""')
  await evaluate(`window.__te4.delayGridMs = 0; document.querySelector('[aria-label="下周"]')?.click(); true`)
  assert.equal(await waitFor(`(() => { const t = document.querySelector(".tg-tools-meta strong")?.textContent || ""; return t && t !== ${JSON.stringify(before5dSpan)}; })()`), true)
  // Immediately click ev-a on new week BEFORE old 260ms timer completes — verify new week is NOT locked by stale busy.current
  await evaluate(`(() => {
    document.querySelector('.tg-scroll').scrollTop = 480;
    document.querySelector('.tg-card[data-event="ev-a"]')?.scrollIntoView({block: 'center', inline: 'center'});
  })(); true`)
  await pause(30)
  await evaluate(`(() => {
    const card = document.querySelector('.tg-card[data-event="ev-a"]');
    card.focus();
    card.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
  })(); true`)
  await pause(140)
  const newWeekOpened = await evaluate('!!document.querySelector("dialog[open].te-desktop-dialog")')
  assert.equal(newWeekOpened, true, 'Abandoned slow grid() from previous week must not lock interaction on new week')
  await evaluate(`document.querySelector('dialog[open].te-desktop-dialog .te-footer button')?.click(); true`)
  await pause(100)
  await evaluate(`document.querySelector('[aria-label="上周"]')?.click(); true`)
  assert.equal(await waitFor(`document.querySelector(".tg-tools-meta strong")?.textContent === ${JSON.stringify(before5dSpan)}`), true)
  await pause(120)

  // 6. Repeated open/close editor focus restoration
  for (let i = 0; i < 4; i++) {
    await evaluate(`(() => {
      document.querySelector('.tg-scroll').scrollTop = 480;
      const card = document.querySelector('.tg-card[data-event="ev-a"]');
      card.focus();
      card.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
    })(); true`)
    assert.equal(await waitFor('!!document.querySelector("dialog[open].te-desktop-dialog .te-input-title")'), true)
    await pause(30)
    await evaluate(`document.querySelector('dialog[open].te-desktop-dialog .te-footer button')?.click(); true`)
    await pause(60)
    const restoredEvent = await evaluate('document.activeElement?.getAttribute("data-event") || document.activeElement?.tagName')
    assert.equal(restoredEvent, 'ev-a', `Iteration ${i + 1}: Closing TimeDialog must restore focus to triggering .tg-card[data-event="ev-a"]`)
  }

  // Test Editor (editor.tsx) focus restoration via 习惯清单 button
  for (let i = 0; i < 3; i++) {
    await evaluate(`(() => {
      const btn = document.querySelector('button[aria-label="习惯清单"]');
      btn.focus();
      btn.click();
    })(); true`)
    assert.equal(await waitFor('!!document.querySelector("dialog[open].event-editor")'), true)
    await pause(40)
    await evaluate(`document.querySelector('dialog[open].event-editor .dialog-close')?.click(); true`)
    await pause(60)
    const restoredBtn = await evaluate('document.activeElement?.getAttribute("aria-label") || (document.activeElement?.tagName + ":" + (document.activeElement?.className || "") + ":" + (document.activeElement?.textContent || ""))')
    assert.equal(restoredBtn, '习惯清单', `Iteration ${i + 1}: Closing Editor must restore focus to triggering button`)
  }

  // 7. Rapid memo, sidebar & date header operations
  await evaluate(`(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    const memoHead = () => document.querySelector('.memo-head-toggle');
    memoHead()?.click(); await wait(25);
    document.querySelector('.memo-new-btn')?.click(); await wait(25);
    document.querySelector('.memo-back-btn')?.click(); await wait(25);
    document.querySelector('.memo-item-main')?.click(); await wait(25);
    document.querySelector('.memo-back-btn')?.click(); await wait(25);
    const tabs = document.querySelectorAll('.side-tabs button');
    tabs[1]?.click(); await wait(30);
    tabs[0]?.click(); await wait(30);
    document.querySelectorAll('.tg-day')[1]?.click(); await wait(25);
    document.querySelectorAll('.tg-day')[2]?.click();
  })()`)
  await pause(400)

  // 8. Out-of-order async responses (Week A slow vs Week B fast; Month A slow vs Month B fast)
  await evaluate(`(() => {
    document.querySelector('.tg-toggle button:nth-child(1)')?.click();
    const inp = document.querySelector('.month-picker');
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    setter.call(inp, '2026-12');
    inp.dispatchEvent(new Event('change', {bubbles: true}));
  })(); true`)
  assert.equal(await waitFor('document.querySelector(".time-grid")?.getAttribute("data-mode") === "week" && document.querySelector(".month-trigger-btn h1")?.textContent === "2026年 12月"'), true)
  await evaluate(`(() => {
    const curStart = document.querySelector('.tg-tools-meta strong')?.textContent || '';
    const m = curStart.match(/(\\d{2})\\/(\\d{2})/);
    const yr = document.querySelector('.month-trigger-btn h1')?.textContent?.match(/(\\d{4})/)?.[1] || '2026';
    const baseIso = m ? yr + '-' + m[1] + '-' + m[2] : '2026-11-30';
    const add = (iso, d) => new Date(Date.parse(iso + 'T12:00:00Z') + d * 86400000).toISOString().slice(0, 10);
    const w1 = add(baseIso, 7), w2 = add(baseIso, 14);
    window.__te4.expectedWeek2 = w2.slice(5).replace('-', '/');
    window.__te4.delayTimeRangeByWeek = {[w1]: 200, [w2]: 15};
    document.querySelector('[aria-label="下周"]')?.click();
    setTimeout(() => document.querySelector('[aria-label="下周"]')?.click(), 25);
  })(); true`)
  await pause(320)
  const oooWeek = await evaluate(`({
    span: document.querySelector('.tg-tools-meta strong')?.textContent,
    expected: window.__te4.expectedWeek2,
  })`)
  assert.equal(oooWeek.span.includes(oooWeek.expected), true, 'Out-of-order timeRange must settle on newer Week B: ' + JSON.stringify(oooWeek))

  // Switch to Flow and test out-of-order renderMonth + workspace
  await evaluate(`window.__te4.delayTimeRangeByWeek = {}; document.querySelector('.view-switch button:nth-child(2)')?.click(); true`)
  assert.equal(await waitFor('!!document.querySelector(".flow-block")'), true)
  await evaluate(`(() => {
    const cur = document.querySelector('.month-picker')?.value || '2027-01';
    const [y, m] = cur.split('-').map(Number);
    const fmt = idx => {
      const dt = new Date(Date.UTC(y, m - 1 + idx, 1));
      return dt.toISOString().slice(0, 7);
    };
    const m1 = fmt(1), m2 = fmt(2);
    const [y2, mo2] = m2.split('-').map(Number);
    window.__te4.expectedMonth2 = {iso: m2, heading: y2 + '年 ' + mo2 + '月'};
    window.__te4.delayWorkspaceByMonth = {[m1]: 220, [m2]: 15};
    window.__te4.delayRenderMonthByMonth = {[m1]: 180, [m2]: 10};
    document.querySelector('[aria-label="下月"]')?.click();
    setTimeout(() => document.querySelector('[aria-label="下月"]')?.click(), 25);
  })(); true`)
  await pause(380)
  const oooMonth = await evaluate(`({
    heading: document.querySelector('.month-trigger-btn h1')?.textContent,
    blockText: document.querySelector('.flow-block-title')?.textContent || '',
    expected: window.__te4.expectedMonth2,
  })`)
  assert.equal(oooMonth.heading, oooMonth.expected.heading)
  // Hold the display write while an unrelated invalidation reads stale preferences.
  await evaluate(`{
    const api=window.bridge, read=api.workspaceState;
    api.setDisplay=()=>new Promise(resolve=>window.__te4.finishDisplay=resolve)
    api.workspaceState=async()=>{const s=await read();window.__te4.refreshed=true;return {...s,mode:'flow'}}
    document.querySelector('.view-switch button:nth-child(3)').click()
  }`)
  assert.ok(await waitFor('!!window.__te4.finishDisplay && document.querySelector(".view-switch button:nth-child(3)").ariaPressed==="true"'))
  await evaluate('window.__te4.triggerChanged()')
  assert.ok(await waitFor('window.__te4.refreshed===true'))
  await pause(120)
  assert.equal(await evaluate('document.querySelector(".view-switch button:nth-child(3)").ariaPressed'), 'true')
  await evaluate('window.__te4.finishDisplay(true)')
  assert.equal(oooMonth.blockText.includes(oooMonth.expected.iso), true, 'Out-of-order Flow month responses must settle on newer month: ' + JSON.stringify(oooMonth))
  assert.deepEqual(pageErrors, [], 'Zero uncaught page errors expected during stress test: ' + pageErrors.join('; '))
})

test('TE-UI-4 Part 2: extreme data layouts, ultra-short 1m/5m/15m hit-targets, 20 overlaps, long unbroken strings & viewports', async t => {
  const {html, chunks, extraCss} = await getBundle()
  const {send, evaluate, waitFor, shot, pageErrors} = await openChrome(t, html, chunks, extraCss)
  const defects = []

  // Activate extreme fixture & Slate Light Frosted
  await evaluate(`(() => {
    window.__te4.scenario = 'extreme';
    window.__te4.triggerChanged();
  })(); true`)
  assert.equal(await waitFor('document.querySelectorAll(".tg-card").length >= 30'), true)
  await pause(120)

  // 1. Check 5, 10, 20 overlapping cards geometry & outer overflow vs .tg-scroll horizontal scroll
  const ovStats = await evaluate(`(() => {
    const cards = Array.from(document.querySelectorAll('.tg-track:nth-of-type(3) .tg-card, .tg-sheet .tg-track:first-of-type .tg-card'));
    const d0Track = document.querySelectorAll('.tg-track')[0];
    const d0Cards = Array.from(d0Track.querySelectorAll('.tg-card[data-kind="block"]'));
    const d0Ddls = d0Track.querySelectorAll('.tg-card[data-kind="ddl"]').length;
    const minW = Math.min(...d0Cards.map(c => c.getBoundingClientRect().width));
    const scroll = document.querySelector('.tg-scroll');
    const axisLeft0 = document.querySelector('.tg-axis').getBoundingClientRect().left;
    const cornerLeft0 = document.querySelector('.tg-corner').getBoundingClientRect().left;
    scroll.scrollLeft = 400;
    const axisLeftScrolled = document.querySelector('.tg-axis').getBoundingClientRect().left;
    const cornerLeftScrolled = document.querySelector('.tg-corner').getBoundingClientRect().left;
    const labelRect = document.querySelector('.tg-label').getBoundingClientRect();
    const frameRect = document.querySelector('.tg-frame').getBoundingClientRect();
    const scrollRect = scroll.getBoundingClientRect();
    scroll.scrollLeft = 0;
    return {
      d0Count: d0Cards.length,
      d0Ddls,
      minCardWidth: Math.round(minW),
      rootOverflow: document.documentElement.scrollWidth - window.innerWidth,
      axisStuck: Math.abs(axisLeftScrolled - axisLeft0) <= 1,
      cornerStuck: Math.abs(cornerLeftScrolled - cornerLeft0) <= 1,
      labelVisibleWhenScrolled: labelRect.left >= frameRect.left - 1 && Math.abs(labelRect.left - cornerLeft0) <= 1 && labelRect.right <= scrollRect.left + 1,
    };
  })()`)
  assert.equal(ovStats.d0Count, 20)
  assert.ok(ovStats.minCardWidth >= 50, `Overlapping card width too narrow: ${ovStats.minCardWidth}`)
  assert.ok(ovStats.rootOverflow <= 1, `Root horizontal overflow with 20 overlaps: ${ovStats.rootOverflow}`)
  assert.equal(ovStats.axisStuck, true, 'Time axis must stay pinned during horizontal scroll')
  assert.equal(ovStats.cornerStuck, true, 'Corner header must stay pinned during horizontal scroll')
  assert.equal(ovStats.labelVisibleWhenScrolled, true, 'All-day rail toggle label must stay pinned at left during horizontal scroll: ' + JSON.stringify(ovStats))

  await evaluate(`document.querySelector('.tg-scroll').scrollTop = 510; true`)
  await pause(60)
  await shot('overlap-20')

  // 2. Ultra-short 1m, 5m, 15m cards: center hit target & grip presence
  await evaluate(`document.querySelectorAll('.tg-day')[1]?.click(); document.querySelector('.tg-toggle button:nth-child(2)')?.click(); true`)
  assert.equal(await waitFor('document.querySelector(".time-grid[data-mode=\\"day\\"]")'), true)
  await evaluate(`Promise.allSettled(document.getAnimations().map(a => a.finished))`)
  await evaluate(`document.querySelector('.tg-scroll').scrollTop = 510; true`)
  await pause(40)
  const shortStats = await evaluate(`(() => {
    const axisRight = document.querySelector('.tg-axis')?.getBoundingClientRect().right || 0;
    return ['short-1m', 'short-5m', 'short-15m', 'short-5m-ov1', 'short-5m-ov2'].map(id => {
      const card = document.querySelector('.tg-card[data-event="' + id + '"]');
      const r = card.getBoundingClientRect();
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      const centerHit = document.elementFromPoint(cx, cy);
      const topHit = document.elementFromPoint(cx, r.top + 1);
      const botHit = document.elementFromPoint(cx, r.bottom - 1);
      return {
        id,
        height: Math.round(r.height),
        leftClearOfAxis: r.left >= axisRight - 1,
        centerNotGrip: centerHit !== null && !centerHit.hasAttribute('data-grip') && centerHit.closest('.tg-card') === card,
        topGrip: topHit?.getAttribute('data-grip') || null,
        botGrip: botHit?.getAttribute('data-grip') || null,
      };
    });
  })()`)
  for (const s of shortStats) {
    assert.ok(s.height >= 18, `Ultra-short card ${s.id} too short: ${s.height}px`)
    assert.equal(s.leftClearOfAxis, true, `Ultra-short card ${s.id} clipped behind sticky axis: ${JSON.stringify(s)}`)
    assert.equal(s.centerNotGrip, true, `Ultra-short card ${s.id} center click swallowed by grip or wrong target: ${JSON.stringify(s)}`)
  }
  await shot('ultrashort-1m-5m-15m')

  // 3. Expanded 16+ all-day rail + multiple DDLs + stripes check (d2 busy vs d4 free)
  await evaluate(`document.querySelector('.tg-toggle button:nth-child(1)')?.click(); true`)
  assert.equal(await waitFor('document.querySelector(".time-grid[data-mode=\\"week\\"]")'), true)
  await pause(120)
  const stripesCheck = await evaluate(`(() => {
    const tracks = document.querySelectorAll('.tg-track');
    return {
      d0BusyStripe: !!tracks[0]?.querySelector('.tg-stripes'),
      d4FreeNoStripe: !tracks[4]?.querySelector('.tg-stripes'),
      ddlsD0: document.querySelectorAll('.tg-rail .tg-ddl-mark, .tg-rail .tg-deadline').length,
      moreBtnText: document.querySelector('.tg-more')?.textContent || '',
    };
  })()`)
  assert.equal(stripesCheck.d0BusyStripe, true)
  assert.equal(stripesCheck.d4FreeNoStripe, true)
  assert.match(stripesCheck.moreBtnText, /另 \d+ 项/)

  await evaluate(`document.querySelector('.tg-label button')?.click(); true`)
  await pause(280)
  const expandedRail = await evaluate(`(() => {
    const rail = document.querySelector('.tg-rail');
    const r = rail.getBoundingClientRect();
    return {
      expanded: rail.getAttribute('data-expanded'),
      height: Math.round(r.height),
      maxHeightPx: Math.max(196, Math.round(window.innerHeight * 0.34)),
      scrollHeight: rail.scrollHeight,
    };
  })()`)
  assert.equal(expandedRail.expanded, 'true')
  assert.ok(expandedRail.height <= expandedRail.maxHeightPx, `Expanded rail exceeded cap: ${JSON.stringify(expandedRail)}`)
  await shot('allday-16-expanded')
  await evaluate(`document.querySelector('.tg-label button')?.click(); true`)
  await pause(260)

  // 4. Long unbroken strings & narrow viewport (440x780 @2x) across Workspace & TimeDialog
  await send('Emulation.setDeviceMetricsOverride', {width: 440, height: 780, deviceScaleFactor: 2, mobile: false})
  await pause(120)
  const narrowCheck = await evaluate(`(() => {
    const toggle = document.querySelector('.tg-toggle')?.getBoundingClientRect();
    const todayBtn = document.querySelector('.nav-today-btn')?.getBoundingClientRect();
    return {
      rootOverflow: document.documentElement.scrollWidth - window.innerWidth,
      toggleInside: !!toggle && toggle.right <= window.innerWidth + 1 && toggle.left >= 0,
      todayInside: !!todayBtn && todayBtn.right <= window.innerWidth + 1,
    };
  })()`)
  assert.ok(narrowCheck.rootOverflow <= 1, `Narrow 440px viewport overflowed horizontally: ${JSON.stringify(narrowCheck)}`)
  assert.equal(narrowCheck.toggleInside, true)
  await shot('long-strings-narrow-440')

  // Open TimeDialog with long unspaced title & delete confirmation at 440px
  await evaluate(`window.__te4.drafts.set('ev-night', {
    title: '🚀 ' + 'W'.repeat(120), priority: 'urgent',
    placement: {kind: 'timed', availability: 'busy', start: {local: '2026-12-28T22:00', zone: 'Asia/Shanghai'}, end: {local: '2026-12-29T02:00', zone: 'Asia/Shanghai'}},
    deadline: {mode: 'linked_end', source: 'blockEnd'}, estimateMinutes: 120,
  });
  const nightCard = document.querySelector('.tg-card[data-event="ev-night"]');
  nightCard.focus();
  nightCard.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true})); true`)
  assert.equal(await waitFor('!!document.querySelector("dialog[open].te-desktop-dialog .te-footer")'), true)
  await pause(120)
  const dialogNarrow = await evaluate(`(() => {
    const dlg = document.querySelector('dialog[open].te-desktop-dialog');
    const dr = dlg.getBoundingClientRect();
    const closeBtn = dlg.querySelector('.te-close-btn').getBoundingClientRect();
    const saveBtn = dlg.querySelector('.te-btn-primary').getBoundingClientRect();
    return {
      scrollOverflow: dlg.scrollWidth - dlg.clientWidth,
      fitsViewport: dr.left >= 0 && dr.right <= window.innerWidth + 1 && dr.height <= window.innerHeight + 1,
      closeInside: closeBtn.right <= dr.right + 1 && closeBtn.height >= 24,
      saveInside: saveBtn.bottom <= dr.bottom + 1 && saveBtn.right <= dr.right + 1,
    };
  })()`)
  assert.ok(dialogNarrow.scrollOverflow <= 1, `Narrow TimeDialog overflowed horizontally: ${JSON.stringify(dialogNarrow)}`)
  assert.equal(dialogNarrow.fitsViewport && dialogNarrow.closeInside && dialogNarrow.saveInside, true, JSON.stringify(dialogNarrow))
  await shot('editor-long-440')
  await evaluate(`document.querySelector('dialog[open].te-desktop-dialog .te-close-btn')?.click(); true`)
  await pause(80)

  // 5. Dense Flow + 40 Completed items in modern dark & slate dark frosted
  await send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 820, deviceScaleFactor: 1, mobile: false})
  await evaluate(`window.__te4.setAppearance({theme: 'modern', appearance_mode: 'dark', material: 'solid'}); true`)
  await evaluate(`document.querySelector('.view-switch button:nth-child(2)')?.click(); true`)
  assert.equal(await waitFor('!!document.querySelector(".flow-block") && !!document.querySelector(".done-shelf")'), true)
  await pause(100)
  await evaluate(`document.querySelector('.done-bar button[aria-label="下一页已完成事项"]')?.click(); true`)
  await pause(120)
  const denseFlow = await evaluate(`(() => {
    const qa = document.querySelector('.quick-add-global, .quick-add')?.getBoundingClientRect();
    const sb = document.querySelector('.work-statusbar')?.getBoundingClientRect();
    const done = document.querySelector('.done-shelf')?.getBoundingClientRect();
    const weeks = Array.from(document.querySelectorAll('.flow-week')).map(w => w.getBoundingClientRect());
    const weekNoVerticalOverlap = weeks.every((w, idx) => idx === 0 || w.top >= weeks[idx - 1].bottom - 1);
    return {
      rootOverflow: document.documentElement.scrollWidth - window.innerWidth,
      doneCountText: document.querySelector('.done-bar strong')?.textContent || '',
      donePageText: document.querySelector('.done-bar span')?.textContent || '',
      doneVisible: !!done && done.height > 20,
      quickAddOk: !!qa && qa.bottom <= window.innerHeight + 1,
      statusbarOk: !!sb && sb.bottom <= window.innerHeight + 1,
      weekNoVerticalOverlap,
    };
  })()`)
  assert.ok(denseFlow.rootOverflow <= 1, `Dense Flow + 40 completed overflowed horizontally: ${JSON.stringify(denseFlow)}`)
  assert.match(denseFlow.donePageText, /2\s*\//)
  assert.equal(denseFlow.doneVisible && denseFlow.quickAddOk && denseFlow.statusbarOk && denseFlow.weekNoVerticalOverlap, true, JSON.stringify(denseFlow))
  await shot('dense-flow-completed')

  // 6. Empty calendar across Week, Flow, Timeline in Slate Dark Frosted
  await evaluate(`(() => {
    window.__te4.setAppearance({theme: 'slate', appearance_mode: 'dark', material: 'frosted'});
    window.__te4.scenario = 'empty';
    window.__te4.triggerChanged();
  })(); true`)
  const emptyFlowOk = await waitFor('document.querySelectorAll(".flow-block").length === 0 && !document.querySelector(".work-loading") && !!document.querySelector(".flow-week")')
  if (!emptyFlowOk) {
    const diagFlow = await evaluate('({mode: document.querySelector(".view-switch button[aria-pressed=\\"true\\"]")?.textContent, blocks: document.querySelectorAll(".flow-block").length, weeks: document.querySelectorAll(".flow-week").length, workLoading: document.querySelector(".work-loading")?.textContent, html: document.querySelector(".work-center")?.innerHTML.slice(0, 350)})')
    assert.equal(emptyFlowOk, true, 'Empty Flow failed: ' + JSON.stringify(diagFlow))
  }
  await pause(80)
  await evaluate(`document.querySelector('.view-switch button:nth-child(3)')?.click(); true`)
  const axisEmptyOk = await waitFor('!!document.querySelector(".axis-empty")')
  if (!axisEmptyOk) {
    const diagEmpty = await evaluate('({mode: document.querySelector(".view-switch button[aria-pressed=\\"true\\"]")?.textContent, workLoading: document.querySelector(".work-loading")?.textContent, html: document.querySelector(".work-center")?.innerHTML.slice(0, 350)})')
    assert.equal(axisEmptyOk, true, 'Timeline empty view missing .axis-empty: ' + JSON.stringify(diagEmpty))
  }
  await evaluate(`document.querySelector('.view-switch button:nth-child(1)')?.click(); true`)
  assert.equal(await waitFor('!!document.querySelector(".time-grid") && document.querySelectorAll(".tg-card").length === 0'), true)
  const emptyOverflow = await evaluate('document.documentElement.scrollWidth - window.innerWidth')
  assert.ok(emptyOverflow <= 1)
  assert.deepEqual(pageErrors, [], 'Zero uncaught page errors expected during layout tests: ' + pageErrors.join('; '))
  assert.deepEqual(defects, [], 'Extreme layout defects found: ' + defects.join(' | '))
})

test('TE-UI-4 Part 3: bounded perf analysis (133ms/15 breakdown, Long Tasks, 25-cycle leak check, hidden/reduced-motion)', async t => {
  const {html, chunks, extraCss} = await getBundle()
  const {send, evaluate, waitFor, pageErrors} = await openChrome(t, html, chunks, extraCss)
  const defects = []

  // Ensure normal fixture settled cleanly before profiling
  await evaluate(`(() => {
    window.__te4.scenario = 'normal';
    window.__te4.triggerChanged();
  })(); true`)
  assert.equal(await waitFor('document.querySelectorAll(".tg-card").length >= 2'), true)
  await pause(400)

  // 1. Reproduce & dissect Day@0ms -> Week@380ms -> inspect@800ms vs 1200ms (investigate maxGap 133ms / remainingAnims 15)
  const animAudit = await evaluate(`(async () => {
    const longTasks = [];
    const obs = new PerformanceObserver(list => {
      for (const e of list.getEntries()) longTasks.push({dur: Math.round(e.duration), start: Math.round(e.startTime)});
    });
    obs.observe({type: 'longtask', buffered: false});
    const gaps = [];
    let last = performance.now(), active = true;
    function tick(now) {
      gaps.push(now - last);
      last = now;
      if (active) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);

    document.querySelector('.tg-toggle button:nth-child(2)')?.click(); // to Day
    await new Promise(r => setTimeout(r, 380));
    document.querySelector('.tg-toggle button:nth-child(1)')?.click(); // to Week (launches ~15 WAAPI 660ms anims)
    await new Promise(r => setTimeout(r, 420)); // t=800ms (~420ms into 660ms anims)
    const at800 = document.getAnimations().map(a => {
      const target = a.effect?.target;
      const cls = target instanceof Element ? (target.className || target.tagName) : 'pseudo';
      const timing = a.effect?.getComputedTiming();
      return {cls: String(cls).slice(0, 32), name: a.animationName || '', dur: timing?.duration, t: Math.round(timing?.localTime || 0), state: a.playState};
    });
    await new Promise(r => setTimeout(r, 500)); // t=1300ms (> 660ms + 200ms)
    const at1300 = document.getAnimations().map(a => {
      const target = a.effect?.target;
      const cls = target instanceof Element ? (target.className || target.tagName) : 'pseudo';
      const timing = a.effect?.getComputedTiming();
      return {cls: String(cls).slice(0, 32), name: a.animationName || '', dur: timing?.duration, t: Math.round(timing?.localTime || 0), state: a.playState};
    });
    await new Promise(r => setTimeout(r, 600)); // t=1900ms
    const at1900Count = document.getAnimations().length;
    active = false;
    await new Promise(r => setTimeout(r, 40));
    obs.disconnect();
    const sorted = gaps.slice(1).sort((a, b) => a - b);
    const pct = p => Math.round(sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * p))] || 0);
    return {
      frames: gaps.length,
      p50: pct(0.5),
      p95: pct(0.95),
      p99: pct(0.99),
      maxGap: Math.round(Math.max(0, ...gaps.slice(1))),
      longTaskCount: longTasks.length,
      maxLongTask: Math.max(0, ...longTasks.map(x => x.dur)),
      at800Count: at800.length,
      at800Sample: at800.slice(0, 6),
      at1300,
      afterSettleCount: at1900Count,
    };
  })()`)
  console.log('ANIM AUDIT:', JSON.stringify(animAudit))
  assert.equal(animAudit.at1300.length, 0, `Animations must release cleanly after settle, found ${JSON.stringify(animAudit.at1300)}`)

  // 2. Dense extreme layout switching perf sample (20 overlaps + 16 all-day + Week<->Day<->Flow<->Timeline)
  await evaluate(`window.__te4.scenario = 'extreme'; window.__te4.triggerChanged(); true`)
  assert.equal(await waitFor('document.querySelectorAll(".tg-card").length >= 30'), true)
  await pause(300)
  const densePerf = await evaluate(`(async () => {
    const longTasks = [];
    const obs = new PerformanceObserver(list => {
      for (const e of list.getEntries()) longTasks.push(Math.round(e.duration));
    });
    obs.observe({type: 'longtask', buffered: false});
    const gaps = [];
    let last = performance.now(), active = true;
    function tick(now) { gaps.push(now - last); last = now; if (active) requestAnimationFrame(tick); }
    requestAnimationFrame(tick);

    document.querySelector('.tg-toggle button:nth-child(2)')?.click();
    await new Promise(r => setTimeout(r, 320));
    document.querySelector('.tg-toggle button:nth-child(1)')?.click();
    await new Promise(r => setTimeout(r, 320));
    document.querySelector('[aria-label="下周"]')?.click();
    await new Promise(r => setTimeout(r, 320));
    document.querySelector('.view-switch button:nth-child(2)')?.click();
    await new Promise(r => setTimeout(r, 320));
    document.querySelector('.view-switch button:nth-child(1)')?.click();
    await new Promise(r => setTimeout(r, 900));
    active = false;
    await new Promise(r => setTimeout(r, 40));
    obs.disconnect();
    const sorted = gaps.slice(1).sort((a, b) => a - b);
    const pct = p => Math.round(sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * p))] || 0);
    return {
      frames: gaps.length, p50: pct(0.5), p95: pct(0.95), p99: pct(0.99),
      maxGap: Math.round(Math.max(0, ...gaps.slice(1))),
      longTaskCount: longTasks.length,
      maxLongTask: Math.max(0, ...longTasks),
      afterSettleAnimsList: document.getAnimations().map(a => {
        const target = a.effect?.target;
        const cls = target instanceof Element ? (target.className || target.tagName) : 'pseudo';
        const timing = a.effect?.getComputedTiming();
        return {cls: String(cls).slice(0, 32), name: a.animationName || '', dur: timing?.duration, t: Math.round(timing?.localTime || 0), state: a.playState};
      }),
      afterSettleAnims: document.getAnimations().length,
    };
  })()`)
  assert.equal(densePerf.afterSettleAnims, 0, 'Dense switch sequence must settle with 0 active animations: ' + JSON.stringify(densePerf.afterSettleAnimsList))

  // 3. Repeated 25-cycle switch DOM / Listener / Heap leak check
  // Warm up 3 cycles first so lazy modules and style caches are initialized
  await evaluate(`(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    for (let i = 0; i < 3; i++) {
      document.querySelector('.view-switch button:nth-child(2)')?.click(); await wait(40);
      document.querySelector('.view-switch button:nth-child(3)')?.click(); await wait(40);
      document.querySelector('.view-switch button:nth-child(1)')?.click(); await wait(40);
    }
  })()`)
  await pause(850)
  await send('HeapProfiler.collectGarbage').catch(() => {})
  const beforeMetrics = await send('Performance.getMetrics')
  const beforeDom = await evaluate('document.querySelectorAll("*").length')

  await evaluate(`(async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    for (let i = 0; i < 25; i++) {
      document.querySelector('.tg-toggle button:nth-child(2)')?.click(); await wait(20);
      document.querySelector('.tg-toggle button:nth-child(1)')?.click(); await wait(20);
      document.querySelector('.view-switch button:nth-child(2)')?.click(); await wait(20);
      document.querySelector('.view-switch button:nth-child(1)')?.click(); await wait(20);
    }
  })()`)
  await pause(950)
  await send('HeapProfiler.collectGarbage').catch(() => {})
  const afterMetrics = await send('Performance.getMetrics')
  const afterDom = await evaluate('document.querySelectorAll("*").length')
  const afterCycleAnims = await evaluate(`document.getAnimations().map(a => {
    const target = a.effect?.target;
    const cls = target instanceof Element ? (target.className || target.tagName) : 'pseudo';
    const timing = a.effect?.getComputedTiming();
    return {cls: String(cls).slice(0, 40), name: a.animationName || '', dur: timing?.duration, t: Math.round(timing?.localTime || 0), state: a.playState};
  })`)
  const metric = (res, name) => res.metrics.find(m => m.name === name)?.value ?? 0
  const leakDelta = {
    domDelta: afterDom - beforeDom,
    cdpNodesDelta: metric(afterMetrics, 'Nodes') - metric(beforeMetrics, 'Nodes'),
    listenersDelta: metric(afterMetrics, 'JSEventListeners') - metric(beforeMetrics, 'JSEventListeners'),
    heapDeltaKB: Math.round((metric(afterMetrics, 'JSHeapUsedSize') - metric(beforeMetrics, 'JSHeapUsedSize')) / 1024),
    afterCycleAnims,
  }
  console.log('DIAG PART 3 leakDelta:', JSON.stringify(leakDelta))
  assert.equal(leakDelta.afterCycleAnims.length, 0, 'Zero animations may remain after 25 cycles + settle: ' + JSON.stringify(leakDelta.afterCycleAnims))
  assert.ok(Math.abs(leakDelta.domDelta) <= 20, `DOM node count drifted after 25 cycles: ${JSON.stringify(leakDelta)}`)
  assert.ok(leakDelta.listenersDelta <= 30, `Listener count drifted significantly after 25 cycles: ${JSON.stringify(leakDelta)}`)

  // 4. Hidden state cancels active WAAPI animations & skips Now timer
  const hiddenCheck = await evaluate(`(async () => {
    document.querySelector('.tg-toggle button:nth-child(2)')?.click();
    await new Promise(r => setTimeout(r, 40));
    const started = document.getAnimations().map(a => {
      const target = a.effect?.target;
      const cls = target instanceof Element ? (target.className || target.tagName) : 'pseudo';
      return {cls: String(cls).slice(0, 32), type: a.constructor?.name, name: a.animationName || '', prop: a.transitionProperty || ''};
    });
    Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
    document.dispatchEvent(new Event('visibilitychange'));
    await new Promise(r => setTimeout(r, 20));
    const afterHidden = document.getAnimations().map(a => {
      const target = a.effect?.target;
      const cls = target instanceof Element ? (target.className || target.tagName) : 'pseudo';
      return {cls: String(cls).slice(0, 32), type: a.constructor?.name, name: a.animationName || '', prop: a.transitionProperty || ''};
    });
    delete document.hidden;
    document.dispatchEvent(new Event('visibilitychange'));
    return {startedCount: started.length, afterHiddenCount: afterHidden.length, afterHidden};
  })()`)
  console.log('HIDDEN CHECK:', JSON.stringify(hiddenCheck))
  assert.ok(hiddenCheck.startedCount >= 1)
  const hiddenWaapiRemaining = hiddenCheck.afterHidden.filter(a => a.type === 'Animation')
  assert.equal(hiddenWaapiRemaining.length, 0, 'visibilitychange to hidden must cancel WAAPI animations immediately: ' + JSON.stringify(hiddenCheck.afterHidden))

  // Verify Now component pauses timeout scheduling when document.hidden === true
  const nowHiddenCheck = await evaluate(`(() => {
    const origSetTimeout = window.setTimeout;
    const timeouts = [];
    window.setTimeout = (fn, ms, ...rest) => {
      timeouts.push(ms);
      return origSetTimeout.call(window, fn, ms, ...rest);
    };
    Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
    try {
      document.dispatchEvent(new Event('visibilitychange'));
      return {scheduledOnHidden: timeouts.filter(ms => ms > 1000).length};
    } finally {
      delete document.hidden;
      document.dispatchEvent(new Event('visibilitychange'));
      window.setTimeout = origSetTimeout;
    }
  })()`)
  assert.equal(nowHiddenCheck.scheduledOnHidden, 0)

  // 5. Reduced Motion runs zero animations
  await send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-reduced-motion', value: 'reduce'}]})
  await pause(60)
  await evaluate(`(() => {
    document.querySelector('.tg-toggle button:nth-child(2)')?.click();
    document.querySelector('[aria-label="下日"]')?.click();
    document.querySelector('.view-switch button:nth-child(2)')?.click();
  })(); true`)
  await pause(40)
  assert.equal(await evaluate('document.getAnimations().length'), 0)
  assert.deepEqual(pageErrors, [])

  console.log('TE-UI-4 PERF:', JSON.stringify({animAudit, densePerf, leakDelta, hiddenCheck}))
  assert.deepEqual(defects, [], 'Perf/animation defects found: ' + defects.join(' | '))
})
