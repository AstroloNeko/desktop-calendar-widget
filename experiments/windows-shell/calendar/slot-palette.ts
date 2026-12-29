import type {CSSProperties} from 'react'

export type ColorMode = 'light' | 'dark'

export interface SlotPalette {
  slotRgb: [number, number, number]
  slotRgbStr: string
  slotHex: string
  timeInk: string
  titleInk: string
}

export interface SlotPaletteRatios {
  timeTintRatio?: number
  titleTintRatio?: number
}

const FALLBACK_HEX = '#4f46e5'
const LIGHT_TIME_RATIO = 96
const LIGHT_TITLE_RATIO = 38
const DARK_TIME_RATIO = 96
const DARK_TITLE_RATIO = 34

function parseHex(raw?: string | null): [number, number, number] {
  const clean = (raw ?? '').trim().replace(/^#/, '')
  const full = clean.length === 3 ? clean.split('').map(c => c + c).join('') : clean
  if (!/^[0-9a-fA-F]{6}$/.test(full)) return [79, 70, 229]
  return [
    parseInt(full.slice(0, 2), 16),
    parseInt(full.slice(2, 4), 16),
    parseInt(full.slice(4, 6), 16),
  ]
}

function rgbToHsl(r: number, g: number, b: number): [number, number, number] {
  r /= 255
  g /= 255
  b /= 255
  const max = Math.max(r, g, b)
  const min = Math.min(r, g, b)
  let h = 0
  let s = 0
  const l = (max + min) / 2
  if (max !== min) {
    const d = max - min
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min)
    switch (max) {
      case r: h = ((g - b) / d + (g < b ? 6 : 0)) / 6; break
      case g: h = ((b - r) / d + 2) / 6; break
      case b: h = ((r - g) / d + 4) / 6; break
    }
  }
  return [h * 360, s * 100, l * 100]
}

function hslToRgb(h: number, s: number, l: number): [number, number, number] {
  h = ((h % 360) + 360) % 360
  s = Math.max(0, Math.min(100, s)) / 100
  l = Math.max(0, Math.min(100, l)) / 100
  const c = (1 - Math.abs(2 * l - 1)) * s
  const x = c * (1 - Math.abs(((h / 60) % 2) - 1))
  const m = l - c / 2
  let r = 0, g = 0, b = 0
  if (h < 60) [r, g, b] = [c, x, 0]
  else if (h < 120) [r, g, b] = [x, c, 0]
  else if (h < 180) [r, g, b] = [0, c, x]
  else if (h < 240) [r, g, b] = [0, x, c]
  else if (h < 300) [r, g, b] = [x, 0, c]
  else [r, g, b] = [c, 0, x]
  return [
    Math.round((r + m) * 255),
    Math.round((g + m) * 255),
    Math.round((b + m) * 255),
  ]
}

function relLum([r, g, b]: [number, number, number]): number {
  const f = (v: number) => {
    const s = v / 255
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4)
  }
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
}

export function contrastRatio(a: [number, number, number], b: [number, number, number]): number {
  const l1 = relLum(a)
  const l2 = relLum(b)
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)
}

function mixRgb(a: [number, number, number], b: [number, number, number], t: number): [number, number, number] {
  return [
    Math.round(a[0] * (1 - t) + b[0] * t),
    Math.round(a[1] * (1 - t) + b[1] * t),
    Math.round(a[2] * (1 - t) + b[2] * t),
  ]
}

function rgbCss([r, g, b]: [number, number, number]): string {
  return `rgb(${r}, ${g}, ${b})`
}

/**
 * Perceptual tonal palette matching EventCardPlayground Scheme C (`computeSlotPalette`).
 * Darkens hue for Light mode (WCAG >= 5.2:1 against #f5f8fc) and lifts hue for Dark mode
 * (WCAG >= 5.8:1 against #192233), then blends into secondary/primary inks.
 */
export function computeSlotPalette(
  baseHex: string | null | undefined,
  colorMode: ColorMode,
  ratios?: SlotPaletteRatios,
): SlotPalette {
  const rawRgb = parseHex(baseHex || FALLBACK_HEX)
  const [h, s0, l0] = rgbToHsl(...rawRgb)
  const s = Math.max(8, Math.min(92, s0))
  const slotRgb = hslToRgb(
    h,
    s,
    colorMode === 'dark' ? Math.max(54, Math.min(68, l0 + 6)) : Math.max(42, Math.min(54, l0)),
  )

  const timeRatio = (ratios?.timeTintRatio ?? (colorMode === 'dark' ? DARK_TIME_RATIO : LIGHT_TIME_RATIO)) / 100
  const titleRatio = (ratios?.titleTintRatio ?? (colorMode === 'dark' ? DARK_TITLE_RATIO : LIGHT_TITLE_RATIO)) / 100

  let timePure: [number, number, number]
  let basePrimary: [number, number, number]
  let baseSecondary: [number, number, number]

  if (colorMode === 'light') {
    const refBg: [number, number, number] = [245, 248, 252]
    basePrimary = [15, 23, 42]
    baseSecondary = [71, 85, 105]
    let targetL = Math.min(38, l0)
    let candidate = hslToRgb(h, Math.min(82, s * 1.05), targetL)
    while (contrastRatio(candidate, refBg) < 5.2 && targetL > 14) {
      targetL -= 2
      candidate = hslToRgb(h, Math.min(84, s * 1.05), targetL)
    }
    timePure = candidate
  } else {
    const refBg: [number, number, number] = [25, 34, 51]
    basePrimary = [241, 245, 249]
    baseSecondary = [203, 213, 225]
    let targetL = Math.max(70, l0 + 16)
    const darkSat = Math.min(72, Math.max(24, s * 0.88))
    let candidate = hslToRgb(h, darkSat, targetL)
    while (contrastRatio(candidate, refBg) < 5.8 && targetL < 88) {
      targetL += 2
      candidate = hslToRgb(h, darkSat, targetL)
    }
    timePure = candidate
  }

  const timeInk = mixRgb(baseSecondary, timePure, timeRatio)
  const titleInk = mixRgb(basePrimary, timePure, titleRatio)

  return {
    slotRgb,
    slotRgbStr: `${slotRgb[0]} ${slotRgb[1]} ${slotRgb[2]}`,
    slotHex: rgbCss(slotRgb),
    timeInk: rgbCss(timeInk),
    titleInk: rgbCss(titleInk),
  }
}

const styleCache = new Map<string, CSSProperties>()

export function slotStyle(
  color: string | null | undefined,
  varName: '--slot' | '--item-color' = '--slot',
): CSSProperties {
  const safe = (color ?? '').trim() || FALLBACK_HEX
  const cacheKey = `${varName}|${safe}`
  const cached = styleCache.get(cacheKey)
  if (cached) return cached

  const light = computeSlotPalette(safe, 'light')
  const dark = computeSlotPalette(safe, 'dark')
  const out = {
    [varName]: safe,
    '--slot-rgb-light': light.slotRgbStr,
    '--slot-rgb-dark': dark.slotRgbStr,
    '--tonal-time-light': light.timeInk,
    '--tonal-title-light': light.titleInk,
    '--tonal-time-dark': dark.timeInk,
    '--tonal-title-dark': dark.titleInk,
  } as CSSProperties

  if (styleCache.size > 512) styleCache.clear()
  styleCache.set(cacheKey, out)
  return out
}

export function applySlotStyle(
  target: CSSStyleDeclaration,
  color: string | null | undefined,
  varName: '--slot' | '--item-color' = '--slot',
): void {
  const safe = (color ?? '').trim()
  if (safe) target.setProperty(varName, safe)
  else target.setProperty(varName, 'var(--accent)')
  const light = computeSlotPalette(safe || FALLBACK_HEX, 'light')
  const dark = computeSlotPalette(safe || FALLBACK_HEX, 'dark')
  target.setProperty('--slot-rgb-light', light.slotRgbStr)
  target.setProperty('--slot-rgb-dark', dark.slotRgbStr)
  target.setProperty('--tonal-time-light', light.timeInk)
  target.setProperty('--tonal-title-light', light.titleInk)
  target.setProperty('--tonal-time-dark', dark.timeInk)
  target.setProperty('--tonal-title-dark', dark.titleInk)
}
