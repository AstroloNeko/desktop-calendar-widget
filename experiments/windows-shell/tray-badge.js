'use strict'
const fs = require('node:fs')
const zlib = require('node:zlib')

const PNG_SIG = Buffer.from([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])
const BADGE_COLORS = Object.freeze({
  green: 0x35B66F,
  yellow: 0xE7B43D,
  red: 0xE05252,
  gray: 0x9CA3AF,
})
const TRAY_SCALES = Object.freeze([
  [16, 1],
  [20, 1.25],
  [24, 1.5],
  [32, 2],
  [48, 3],
])

const CRC_TABLE = (() => {
  const table = new Uint32Array(256)
  for (let n = 0; n < 256; n++) {
    let c = n
    for (let k = 0; k < 8; k++) c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1)
    table[n] = c >>> 0
  }
  return table
})()

function crc32(buffers) {
  let c = 0xFFFFFFFF
  for (const buf of buffers) {
    for (let i = 0; i < buf.length; i++) {
      c = CRC_TABLE[(c ^ buf[i]) & 0xFF] ^ (c >>> 8)
    }
  }
  return (c ^ 0xFFFFFFFF) >>> 0
}

function paeth(a, b, c) {
  const p = a + b - c
  const pa = Math.abs(p - a)
  const pb = Math.abs(p - b)
  const pc = Math.abs(p - c)
  if (pa <= pb && pa <= pc) return a
  return pb <= pc ? b : c
}

function extractIcoPngFrames(icoBuffer) {
  if (icoBuffer.length < 6 || icoBuffer.readUInt16LE(0) !== 0 || icoBuffer.readUInt16LE(2) !== 1) {
    throw new Error('Invalid ICO header')
  }
  const count = icoBuffer.readUInt16LE(4)
  const frames = new Map()
  for (let i = 0; i < count; i++) {
    const entry = 6 + i * 16
    if (entry + 16 > icoBuffer.length) break
    const width = icoBuffer[entry] || 256
    const height = icoBuffer[entry + 1] || 256
    const size = icoBuffer.readUInt32LE(entry + 8)
    const offset = icoBuffer.readUInt32LE(entry + 12)
    if (width === height && offset + size <= icoBuffer.length) {
      const slice = icoBuffer.subarray(offset, offset + size)
      if (slice.length > 8 && slice.subarray(0, 8).equals(PNG_SIG)) {
        frames.set(width, slice)
      }
    }
  }
  return frames
}

function decodeRgbaPng(pngBuffer) {
  if (pngBuffer.length < 8 || !pngBuffer.subarray(0, 8).equals(PNG_SIG)) {
    throw new Error('Invalid PNG signature')
  }
  let pos = 8
  let width = 0
  let height = 0
  const idats = []
  while (pos + 8 <= pngBuffer.length) {
    const len = pngBuffer.readUInt32BE(pos)
    const type = pngBuffer.toString('ascii', pos + 4, pos + 8)
    const start = pos + 8
    const end = start + len
    if (end + 4 > pngBuffer.length) throw new Error('Truncated PNG chunk')
    const data = pngBuffer.subarray(start, end)
    if (type === 'IHDR') {
      width = data.readUInt32BE(0)
      height = data.readUInt32BE(4)
      if (data[8] !== 8 || data[9] !== 6 || data[12] !== 0) {
        throw new Error('Unsupported PNG format; expected 8-bit non-interlaced RGBA')
      }
    } else if (type === 'IDAT') {
      idats.push(data)
    } else if (type === 'IEND') {
      break
    }
    pos = end + 4
  }
  if (!width || !height || !idats.length) throw new Error('Incomplete PNG')
  const inflated = zlib.inflateSync(Buffer.concat(idats))
  const stride = width * 4
  if (inflated.length < height * (1 + stride)) throw new Error('Invalid PNG scanline length')
  const rgba = Buffer.alloc(height * stride)
  for (let y = 0; y < height; y++) {
    const filter = inflated[y * (1 + stride)]
    const srcOff = y * (1 + stride) + 1
    const dstOff = y * stride
    const prevOff = (y - 1) * stride
    for (let x = 0; x < stride; x++) {
      const raw = inflated[srcOff + x]
      const a = x >= 4 ? rgba[dstOff + x - 4] : 0
      const b = y > 0 ? rgba[prevOff + x] : 0
      const c = (x >= 4 && y > 0) ? rgba[prevOff + x - 4] : 0
      let val = raw
      if (filter === 1) val = (raw + a) & 0xFF
      else if (filter === 2) val = (raw + b) & 0xFF
      else if (filter === 3) val = (raw + ((a + b) >> 1)) & 0xFF
      else if (filter === 4) val = (raw + paeth(a, b, c)) & 0xFF
      else if (filter !== 0) throw new Error('Unsupported PNG filter ' + filter)
      rgba[dstOff + x] = val
    }
  }
  return { width, height, rgba }
}

function pngChunk(type, data) {
  const typeBuf = Buffer.from(type, 'ascii')
  const out = Buffer.alloc(12 + data.length)
  out.writeUInt32BE(data.length, 0)
  typeBuf.copy(out, 4)
  data.copy(out, 8)
  out.writeUInt32BE(crc32([typeBuf, data]), 8 + data.length)
  return out
}

function encodeRgbaPng(width, height, rgba) {
  const ihdr = Buffer.alloc(13)
  ihdr.writeUInt32BE(width, 0)
  ihdr.writeUInt32BE(height, 4)
  ihdr[8] = 8
  ihdr[9] = 6
  const stride = width * 4
  const raw = Buffer.alloc(height * (1 + stride))
  for (let y = 0; y < height; y++) {
    raw[y * (1 + stride)] = 0
    rgba.copy(raw, y * (1 + stride) + 1, y * stride, (y + 1) * stride)
  }
  const compressed = zlib.deflateSync(raw)
  return Buffer.concat([
    PNG_SIG,
    pngChunk('IHDR', ihdr),
    pngChunk('IDAT', compressed),
    pngChunk('IEND', Buffer.alloc(0)),
  ])
}

/**
 * Blend a white-ringed status circle into straight RGBA pixels,
 * matching tray_badge.py overlay_dot geometry and colors.
 */
function overlayDotRgba(rgba, size, rgb) {
  const rFill = (rgb >> 16) & 0xFF
  const gFill = (rgb >> 8) & 0xFF
  const bFill = rgb & 0xFF
  const radius = Math.max(3, size * 0.18)
  const inset = Math.max(1.25, size / 24)
  const center = size - radius - 0.4
  const start = Math.max(0, Math.trunc(center - radius - 0.5))
  for (let y = start; y < size; y++) {
    for (let x = start; x < size; x++) {
      const edge = radius + 0.5 - Math.hypot(x + 0.5 - center, y + 0.5 - center)
      const outer = Math.min(1, Math.max(0, edge))
      if (!outer) continue
      const inner = Math.min(1, Math.max(0, edge - inset))
      const idx = (y * size + x) * 4
      const baseA = rgba[idx + 3] / 255
      const outA = outer + baseA * (1 - outer)
      if (outA <= 0) continue
      const ring = 255 * (outer - inner)
      const keep = baseA * (1 - outer)
      rgba[idx] = Math.min(255, Math.max(0, Math.round((rFill * inner + ring + rgba[idx] * keep) / outA)))
      rgba[idx + 1] = Math.min(255, Math.max(0, Math.round((gFill * inner + ring + rgba[idx + 1] * keep) / outA)))
      rgba[idx + 2] = Math.min(255, Math.max(0, Math.round((bFill * inner + ring + rgba[idx + 2] * keep) / outA)))
      rgba[idx + 3] = Math.min(255, Math.max(0, Math.round(outA * 255)))
    }
  }
}

function createTrayBadgeController({ nativeImage, iconPath, fallbackImage }) {
  let decodedFrames = null
  const badgedImages = new Map()
  let currentBadge = null
  let currentStatus = ''
  let appliedTray = null
  let appliedBadge = undefined
  let appliedTip = undefined

  function ensureFrames() {
    if (decodedFrames) return decodedFrames
    decodedFrames = new Map()
    if (iconPath && fs.existsSync(iconPath)) {
      const rawFrames = extractIcoPngFrames(fs.readFileSync(iconPath))
      for (const [size] of TRAY_SCALES) {
        const png = rawFrames.get(size)
        if (png) decodedFrames.set(size, decodeRgbaPng(png))
      }
    }
    return decodedFrames
  }

  function baseIcon() {
    return (iconPath && fs.existsSync(iconPath)) ? iconPath : fallbackImage()
  }

  function iconFor(badge) {
    if (!badge || !Object.hasOwn(BADGE_COLORS, badge)) return baseIcon()
    if (badgedImages.has(badge)) return badgedImages.get(badge)
    try {
      const frames = ensureFrames()
      if (!frames.size) return baseIcon()
      const img = nativeImage.createEmpty()
      for (const [size, scaleFactor] of TRAY_SCALES) {
        const frame = frames.get(size)
        if (!frame) continue
        const pixels = Buffer.from(frame.rgba)
        overlayDotRgba(pixels, size, BADGE_COLORS[badge])
        const png = encodeRgbaPng(size, size, pixels)
        img.addRepresentation({
          scaleFactor,
          width: size,
          height: size,
          dataURL: 'data:image/png;base64,' + png.toString('base64'),
        })
      }
      if (img.isEmpty?.()) return baseIcon()
      badgedImages.set(badge, img)
      return img
    } catch {
      return baseIcon()
    }
  }

  function normalizeBadge(badge) {
    return (typeof badge === 'string' && Object.hasOwn(BADGE_COLORS, badge)) ? badge : null
  }

  function formatTip(appName, status) {
    return status ? appName + '\n' + status : appName
  }

  return {
    get state() {
      return { badge: currentBadge, status: currentStatus }
    },
    initialIcon() {
      return iconFor(currentBadge)
    },
    attachTray(tray, appName) {
      appliedTray = tray
      appliedBadge = currentBadge
      appliedTip = formatTip(appName, currentStatus)
      tray.setToolTip(appliedTip)
    },
    update(tray, appName, status, badge) {
      currentStatus = typeof status === 'string' ? status : ''
      if (badge !== undefined) currentBadge = normalizeBadge(badge)
      if (!tray) return
      const tip = formatTip(appName, currentStatus)
      if (tray !== appliedTray || tip !== appliedTip) {
        tray.setToolTip(tip)
        appliedTip = tip
      }
      if (tray !== appliedTray || currentBadge !== appliedBadge) {
        try {
          tray.setImage(iconFor(currentBadge))
        } catch {
          // Preserve the existing icon if Explorer rejects both representations.
          try { tray.setImage(baseIcon()) } catch { return }
          appliedBadge = undefined
          return
        }
        appliedBadge = currentBadge
      }
      appliedTray = tray
    },
  }
}

module.exports = {
  BADGE_COLORS,
  TRAY_SCALES,
  extractIcoPngFrames,
  decodeRgbaPng,
  encodeRgbaPng,
  overlayDotRgba,
  createTrayBadgeController,
}
