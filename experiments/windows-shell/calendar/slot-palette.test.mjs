import assert from 'node:assert/strict'
import test from 'node:test'
import {computeSlotPalette, contrastRatio, slotStyle, applySlotStyle} from './slot-palette.ts'

function parseRgb(str) {
  const m = str.match(/^rgb\((\d+),\s*(\d+),\s*(\d+)\)$/)
  assert.ok(m, `Expected rgb() string, got ${str}`)
  return [Number(m[1]), Number(m[2]), Number(m[3])]
}

const SAMPLE_COLORS = [
  '#467CD9', // blue
  '#7C5CFA', // violet
  '#269780', // green
  '#D99B1E', // amber (weak light contrast raw)
  '#D94B63', // rose
  '#0E9AA7', // cyan
  '#64748B', // slate gray
  '#FACC15', // very bright yellow
  '#22C55E', // bright green
  '#1E293B', // very dark navy (weak dark contrast raw)
]

test('computeSlotPalette guarantees WCAG contrast on Light (96%/38%) and Dark (96%/34%)', () => {
  const lightRef = [245, 248, 252]
  const darkRef = [25, 34, 51]

  for (const hex of SAMPLE_COLORS) {
    const light = computeSlotPalette(hex, 'light')
    const dark = computeSlotPalette(hex, 'dark')

    const lightTime = parseRgb(light.timeInk)
    const lightTitle = parseRgb(light.titleInk)
    const darkTime = parseRgb(dark.timeInk)
    const darkTitle = parseRgb(dark.titleInk)

    assert.ok(
      contrastRatio(lightTime, lightRef) >= 5.0,
      `Light timeInk for ${hex} (${light.timeInk}) contrast ${contrastRatio(lightTime, lightRef).toFixed(2)} < 5.0`,
    )
    assert.ok(
      contrastRatio(lightTitle, lightRef) >= 8.0,
      `Light titleInk for ${hex} (${light.titleInk}) contrast ${contrastRatio(lightTitle, lightRef).toFixed(2)} < 8.0`,
    )
    assert.ok(
      contrastRatio(darkTime, darkRef) >= 5.6,
      `Dark timeInk for ${hex} (${dark.timeInk}) contrast ${contrastRatio(darkTime, darkRef).toFixed(2)} < 5.6`,
    )
    assert.ok(
      contrastRatio(darkTitle, darkRef) >= 8.0,
      `Dark titleInk for ${hex} (${dark.titleInk}) contrast ${contrastRatio(darkTitle, darkRef).toFixed(2)} < 8.0`,
    )

    assert.match(light.slotRgbStr, /^\d+ \d+ \d+$/)
    assert.match(dark.slotRgbStr, /^\d+ \d+ \d+$/)
  }
})

test('slotStyle emits Light and Dark independent CSS variables and memoizes safely', () => {
  const s1 = slotStyle('#467CD9', '--slot')
  const s2 = slotStyle('#467CD9', '--slot')
  assert.equal(s1, s2, 'Identical color & varName should return cached object')
  assert.equal(s1['--slot'], '#467CD9')
  assert.ok(typeof s1['--slot-rgb-light'] === 'string')
  assert.ok(typeof s1['--slot-rgb-dark'] === 'string')
  assert.ok(typeof s1['--tonal-time-light'] === 'string')
  assert.ok(typeof s1['--tonal-title-light'] === 'string')
  assert.ok(typeof s1['--tonal-time-dark'] === 'string')
  assert.ok(typeof s1['--tonal-title-dark'] === 'string')
  assert.notEqual(s1['--tonal-time-light'], s1['--tonal-time-dark'])
  assert.notEqual(s1['--tonal-title-light'], s1['--tonal-title-dark'])

  const item = slotStyle('#D99B1E', '--item-color')
  assert.equal(item['--item-color'], '#D99B1E')
  assert.equal(item['--slot'], undefined)

  // Invalid / missing hex falls back gracefully without NaN
  const fallback = slotStyle('', '--slot')
  assert.equal(fallback['--slot'], '#4f46e5')
  assert.doesNotMatch(String(fallback['--slot-rgb-light']), /NaN/)
  assert.doesNotMatch(String(fallback['--tonal-time-dark']), /NaN/)
})

test('applySlotStyle populates imperative CSSStyleDeclaration for drag preview', () => {
  const bag = new Map()
  const mockStyle = {
    setProperty(k, v) {
      bag.set(k, v)
    },
  }
  applySlotStyle(mockStyle, '#269780', '--slot')
  assert.equal(bag.get('--slot'), '#269780')
  assert.match(bag.get('--slot-rgb-light'), /^\d+ \d+ \d+$/)
  assert.match(bag.get('--slot-rgb-dark'), /^\d+ \d+ \d+$/)
  assert.match(bag.get('--tonal-time-light'), /^rgb\(/)
  assert.match(bag.get('--tonal-title-dark'), /^rgb\(/)
})
