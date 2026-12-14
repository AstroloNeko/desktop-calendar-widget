import type {QuickAddOptions} from './editor-client'

export type QuickEventKind = 'general' | 'urgent' | 'ddl'
export type NonDdlKind = 'general' | 'urgent'
export type CompactDensity = 'compact' | 'standard' | 'spacious'

export interface QuickCategory {
  id: string
  name: string
  color: string
}

export interface QuickAddState {
  kind: QuickEventKind
  lastNonDdlKind: NonDdlKind
  categoryId: string | null
  customColor: string | null
}

export const DEFAULT_QUICK_COLOR = '#6687f2'
export const PRESET_QUICK_COLORS = [
  '#6687f2',
  '#52b788',
  '#e6a23c',
  '#eb7c4d',
  '#d9515d',
  '#8b70d6',
] as const

export const QUICK_KIND_LABELS: {id: QuickEventKind; label: string}[] = [
  {id: 'general', label: '普通'},
  {id: 'urgent', label: '紧急'},
  {id: 'ddl', label: 'DDL'},
]

export function createInitialQuickAddState(): QuickAddState {
  return {
    kind: 'general',
    lastNonDdlKind: 'general',
    categoryId: null,
    customColor: null,
  }
}

export function toggleDdlKind(state: QuickAddState): QuickAddState {
  if (state.kind === 'ddl') {
    return {...state, kind: state.lastNonDdlKind}
  }
  return {
    ...state,
    lastNonDdlKind: state.kind,
    kind: 'ddl',
  }
}

export function selectKindOption(state: QuickAddState, next: QuickEventKind): QuickAddState {
  if (next === 'ddl') {
    if (state.kind === 'ddl') return state
    return {...state, lastNonDdlKind: state.kind, kind: 'ddl'}
  }
  return {
    ...state,
    kind: next,
    lastNonDdlKind: next,
  }
}

export function selectCategoryDot(state: QuickAddState, categoryId: string | null): QuickAddState {
  const nextId = categoryId === null || state.categoryId === categoryId ? null : categoryId
  return {...state, categoryId: nextId}
}

export function selectCustomColor(state: QuickAddState, hex: string | null): QuickAddState {
  return {
    ...state,
    customColor: hex ? hex.toLowerCase() : null,
  }
}

export function postSubmitQuickState(state: QuickAddState, ok: boolean): QuickAddState {
  if (!ok) return state
  return {
    ...state,
    kind: state.kind === 'ddl' ? state.lastNonDdlKind : state.kind,
  }
}

export function resolveEffectiveColor(
  state: QuickAddState,
  categories: readonly QuickCategory[],
): {
  color: string
  mode: 'custom' | 'inherit' | 'default'
  activeCategory: QuickCategory | null
  staleCategory: boolean
} {
  const activeCategory = state.categoryId
    ? categories.find(c => c.id === state.categoryId) ?? null
    : null
  const staleCategory = Boolean(state.categoryId && !activeCategory)
  if (state.customColor) {
    return {color: state.customColor, mode: 'custom', activeCategory, staleCategory}
  }
  if (activeCategory) {
    return {color: activeCategory.color, mode: 'inherit', activeCategory, staleCategory}
  }
  return {color: DEFAULT_QUICK_COLOR, mode: 'default', activeCategory: null, staleCategory}
}

export function compactMaxInlineDots(density: CompactDensity): number {
  if (density === 'compact') return 3
  if (density === 'standard') return 4
  return 5
}

export function visibleCategoryDots(
  categories: readonly QuickCategory[],
  selectedId: string | null,
  maxInline: number,
): {
  inline: QuickCategory[]
  overflow: QuickCategory[]
  overflowActive: QuickCategory | null
} {
  const limit = Math.max(0, maxInline)
  const inline = categories.slice(0, limit)
  const overflow = categories.slice(limit)
  const overflowActive = selectedId ? overflow.find(c => c.id === selectedId) ?? null : null
  return {inline, overflow, overflowActive}
}

export function buildQuickAddPayload(state: QuickAddState): QuickAddOptions {
  const payload: QuickAddOptions = {kind: state.kind}
  if (state.categoryId) {
    payload.categoryId = state.categoryId
    if (state.customColor) {
      payload.color = state.customColor
      payload.colorMode = 'override'
    } else {
      payload.colorMode = 'inherit'
    }
    return payload
  }
  if (state.customColor) {
    payload.color = state.customColor
    payload.colorMode = 'override'
  }
  return payload
}

export function isImeComposingKeyEvent(
  composing: boolean,
  nativeEvent?: {isComposing?: boolean; keyCode?: number} | null,
  key?: string,
): boolean {
  if (key && key !== 'Enter') return false
  return Boolean(
    composing ||
    nativeEvent?.isComposing ||
    nativeEvent?.keyCode === 229,
  )
}
