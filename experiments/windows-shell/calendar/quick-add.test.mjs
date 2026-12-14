import test from 'node:test'
import assert from 'node:assert/strict'
import {createElement} from 'react'
import {renderToStaticMarkup} from 'react-dom/server'
import {createServer} from 'vite'
import {
  DEFAULT_QUICK_COLOR,
  buildQuickAddPayload,
  compactMaxInlineDots,
  createInitialQuickAddState,
  isImeComposingKeyEvent,
  postSubmitQuickState,
  resolveEffectiveColor,
  selectCategoryDot,
  selectCustomColor,
  selectKindOption,
  toggleDdlKind,
  visibleCategoryDots,
} from './quick-add-model.ts'

test('DDL toggle and segmented kind stay synchronized and restore urgent when toggled off', () => {
  let state = createInitialQuickAddState()
  assert.deepEqual(state, {kind: 'general', lastNonDdlKind: 'general', categoryId: null, customColor: null})

  // General -> DDL -> back to General
  state = toggleDdlKind(state)
  assert.equal(state.kind, 'ddl')
  state = toggleDdlKind(state)
  assert.equal(state.kind, 'general')

  // Urgent -> DDL -> toggle off -> back to Urgent
  state = selectKindOption(state, 'urgent')
  assert.equal(state.kind, 'urgent')
  state = toggleDdlKind(state)
  assert.equal(state.kind, 'ddl')
  assert.equal(state.lastNonDdlKind, 'urgent')
  state = toggleDdlKind(state)
  assert.equal(state.kind, 'urgent')

  // Selecting DDL directly via segmented switch behaves symmetrically
  state = selectKindOption(state, 'ddl')
  assert.equal(state.kind, 'ddl')
  state = toggleDdlKind(state)
  assert.equal(state.kind, 'urgent')
})

test('category selection toggles uncategorized cleanly without clobbering explicit custom color', () => {
  const categories = [
    {id: 'work', name: '工作项目', color: '#4d5bce'},
    {id: 'life', name: '生活日常', color: '#52b788'},
  ]
  let state = createInitialQuickAddState()

  // Pick category -> inherit color
  state = selectCategoryDot(state, 'work')
  assert.equal(state.categoryId, 'work')
  assert.equal(resolveEffectiveColor(state, categories).mode, 'inherit')
  assert.equal(resolveEffectiveColor(state, categories).color, '#4d5bce')
  assert.deepEqual(buildQuickAddPayload(state), {kind: 'general', categoryId: 'work', colorMode: 'inherit'})

  // Pick explicit custom color -> override while keeping category
  state = selectCustomColor(state, '#EB7C4D')
  assert.equal(state.customColor, '#eb7c4d')
  assert.equal(resolveEffectiveColor(state, categories).mode, 'custom')
  assert.deepEqual(buildQuickAddPayload(state), {
    kind: 'general',
    categoryId: 'work',
    color: '#eb7c4d',
    colorMode: 'override',
  })

  // Switch category while custom color is set -> customColor MUST NOT be silently overwritten
  state = selectCategoryDot(state, 'life')
  assert.equal(state.categoryId, 'life')
  assert.equal(state.customColor, '#eb7c4d')
  assert.deepEqual(buildQuickAddPayload(state), {
    kind: 'general',
    categoryId: 'life',
    color: '#eb7c4d',
    colorMode: 'override',
  })

  // Reset custom color -> returns to active category inherit color
  state = selectCustomColor(state, null)
  assert.equal(resolveEffectiveColor(state, categories).mode, 'inherit')
  assert.equal(resolveEffectiveColor(state, categories).color, '#52b788')
  assert.deepEqual(buildQuickAddPayload(state), {kind: 'general', categoryId: 'life', colorMode: 'inherit'})

  // Click active dot again -> toggles off back to uncategorized
  state = selectCategoryDot(state, 'life')
  assert.equal(state.categoryId, null)
  assert.equal(resolveEffectiveColor(state, categories).mode, 'default')
  assert.equal(resolveEffectiveColor(state, categories).color, DEFAULT_QUICK_COLOR)
  assert.deepEqual(buildQuickAddPayload(state), {kind: 'general'})
})

test('postSubmitQuickState preserves category & custom color on success, resets DDL, preserves draft on fail', () => {
  let state = createInitialQuickAddState()
  state = selectCategoryDot(state, 'work')
  state = selectCustomColor(state, '#d9515d')
  state = toggleDdlKind(state)

  // Failed submit preserves DDL + category + custom color
  const failed = postSubmitQuickState(state, false)
  assert.deepEqual(failed, state)

  // Successful submit resets DDL back to general, keeps category & custom color
  const succeeded = postSubmitQuickState(state, true)
  assert.equal(succeeded.kind, 'general')
  assert.equal(succeeded.categoryId, 'work')
  assert.equal(succeeded.customColor, '#d9515d')
})

test('visibleCategoryDots and stale category handling work across 0, few, and 10+ categories', () => {
  assert.equal(compactMaxInlineDots('compact'), 3)
  assert.equal(compactMaxInlineDots('standard'), 4)
  assert.equal(compactMaxInlineDots('spacious'), 5)

  assert.deepEqual(visibleCategoryDots([], null, 4), {inline: [], overflow: [], overflowActive: null})

  const many = Array.from({length: 10}, (_, i) => ({
    id: `cat-${i}`,
    name: `超长中文分类名称测试第${i}组-${'很长'.repeat(4)}`,
    color: i % 2 === 0 ? '#4d5bce' : '#52b788',
  }))
  const split = visibleCategoryDots(many, 'cat-7', 3)
  assert.equal(split.inline.length, 3)
  assert.equal(split.overflow.length, 7)
  assert.equal(split.overflowActive?.id, 'cat-7')

  // Deleted selected category triggers staleCategory without mapping to another category
  const state = selectCategoryDot(createInitialQuickAddState(), 'deleted-cat')
  const eff = resolveEffectiveColor(state, many)
  assert.equal(eff.staleCategory, true)
  assert.equal(eff.activeCategory, null)
})

test('IME composition detection prevents accidental submit during composition Enter', () => {
  assert.equal(isImeComposingKeyEvent(true, {isComposing: false}, 'Enter'), true)
  assert.equal(isImeComposingKeyEvent(false, {isComposing: true}, 'Enter'), true)
  assert.equal(isImeComposingKeyEvent(false, {keyCode: 229}, 'Enter'), true)
  assert.equal(isImeComposingKeyEvent(false, {isComposing: false, keyCode: 13}, 'Enter'), false)
  assert.equal(isImeComposingKeyEvent(false, {isComposing: true}, 'a'), false)
})

test('QuickAddBar SSR renders Compact densities, Global sidebar, 0 categories, and 10+ duplicate-color categories', async t => {
  const server = await createServer({
    root: import.meta.dirname,
    server: {middlewareMode: true, hmr: false},
    optimizeDeps: {noDiscovery: true, include: []},
    appType: 'custom',
  })
  t.after(() => server.close())
  const {QuickAddBar} = await server.ssrLoadModule('/quick-add.tsx')
  const noop = async () => true

  // Compact with 0 categories: zero dots rendered, keeps DDL + opts + submit
  const emptyCompact = renderToStaticMarkup(createElement(QuickAddBar, {
    variant: 'compact',
    density: 'compact',
    date: '2026-12-14',
    title: '',
    onTitleChange: () => {},
    categories: [],
    onSubmit: noop,
  }))
  assert.doesNotMatch(emptyCompact, /class="quick-cat-dot"/)
  assert.match(emptyCompact, /name="quickTitle"/)
  assert.match(emptyCompact, /class="quick-ddl-toggle"/)

  // Compact (420 DIP -> max 4 dots + +6 overflow) with 10 categories sharing duplicate colors & long names
  const manyCats = Array.from({length: 10}, (_, i) => ({
    id: `c${i}`,
    name: `同色科研实验组_${i}_超长名称验证`,
    color: '#4d5bce',
  }))
  const fullCompact = renderToStaticMarkup(createElement(QuickAddBar, {
    variant: 'compact',
    density: 'standard',
    date: '2026-12-14',
    title: '实验记录',
    onTitleChange: () => {},
    categories: manyCats,
    onSubmit: noop,
  }))
  assert.equal((fullCompact.match(/class="quick-cat-dot"/g) ?? []).length, 4)
  assert.match(fullCompact, /\+6/)
  assert.match(fullCompact, /title="同色科研实验组_0_超长名称验证"/)
  assert.match(fullCompact, /aria-label="选择分类：同色科研实验组_1_超长名称验证"/)

  // Global variant renders side-quick-add + quick-add-controls
  const globalBar = renderToStaticMarkup(createElement(QuickAddBar, {
    variant: 'global',
    date: '2026-12-14',
    title: '周报汇总',
    onTitleChange: () => {},
    categories: manyCats,
    onSubmit: noop,
  }))
  assert.match(globalBar, /name="globalQuickTitle"/)
  assert.match(globalBar, /quick-add-global/)
  assert.match(globalBar, /\+5/)
})
