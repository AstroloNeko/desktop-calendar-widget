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

function parseCssColor(value) {
  const match = value.match(/rgba?\(\s*(\d+),\s*(\d+),\s*(\d+)(?:,\s*([0-9.]+))?\s*\)/i)
  if (match) {
    return {
      r: Number(match[1]),
      g: Number(match[2]),
      b: Number(match[3]),
      a: match[4] === undefined ? 1 : Number(match[4]),
    }
  }
  const srgb = value.match(/color\(srgb\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)(?:\s*\/\s*([0-9.]+))?\s*\)/i)
  if (!srgb) return null
  return {
    r: Math.round(Number(srgb[1]) * 255),
    g: Math.round(Number(srgb[2]) * 255),
    b: Math.round(Number(srgb[3]) * 255),
    a: srgb[4] === undefined ? 1 : Number(srgb[4]),
  }
}

function luminance(rgb) {
  const channels = [rgb.r, rgb.g, rgb.b].map(v => {
    const s = v / 255
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]
}

function contrastRatio(fgStr, bgStr) {
  const fg = parseCssColor(fgStr)
  const bg = parseCssColor(bgStr)
  assert.ok(fg && bg, `Expected valid RGB colors, got fg=${fgStr} bg=${bgStr}`)
  const l1 = luminance(fg)
  const l2 = luminance(bg)
  return Number(((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)).toFixed(2))
}

async function buildBundleCss(extraCandidates = '') {
  const virtualEntry = join(root, '__m2_a1_virtual_entry__.js')
  const tailwindCssPath = join(root, 'tailwind.css').replace(/\\/g, '/')
  const tokensCssPath = join(root, 'tokens.css').replace(/\\/g, '/')
  const compactCssPath = join(root, 'compact.css').replace(/\\/g, '/')
  const result = await build({
    root,
    mode: 'product',
    logLevel: 'error',
    plugins: [{
      name: 'm2-a1-css-fixture',
      enforce: 'pre',
      resolveId(id) {
        if (id === virtualEntry) return id
      },
      load(id) {
        if (id === virtualEntry) {
          return `import ${JSON.stringify(tailwindCssPath)};\nimport ${JSON.stringify(tokensCssPath)};\nimport ${JSON.stringify(compactCssPath)};`
        }
        if (extraCandidates && id.endsWith('/tailwind.css')) {
          return readFile(id, 'utf8').then(src => `${src}\n@source inline(${JSON.stringify(extraCandidates)});`)
        }
      },
    }],
    build: {write: false, rolldownOptions: {input: virtualEntry}},
  })
  const cssAsset = result.output.find(asset => asset.fileName.endsWith('.css'))
  assert.ok(cssAsset, 'Expected compiled CSS asset from Vite product build')
  return cssAsset.source
}

async function renderWindowMenuMarkup(props = {}) {
  const server = await createServer({
    root,
    server: {middlewareMode: true, hmr: false},
    optimizeDeps: {noDiscovery: true, include: []},
    appType: 'custom',
  })
  const hadWindow = Object.prototype.hasOwnProperty.call(globalThis, 'window')
  const prevWindow = globalThis.window
  try {
    globalThis.window = {bridge: {}}
    const {WindowMenu} = await server.ssrLoadModule('/compact.tsx')
    return renderToStaticMarkup(createElement(WindowMenu, {
      theme: 'modern',
      layer: {pinned: true, autoLower: true},
      canEdit: false,
      mode: 'compact',
      changeTheme: () => {},
      pin: () => {},
      opacity: () => {},
      onOpenSettings: () => {},
      onCategories: () => {},
      onUndo: () => {},
      onRedo: () => {},
      ...props,
    }))
  } finally {
    if (hadWindow) globalThis.window = prevWindow
    else delete globalThis.window
    await server.close()
  }
}

test('product CSS supports scoped surface utilities without global resets', async () => {
  const input = join(root, 'tailwind.css')
  // Inject candidates in memory only. Never ship a sample view or a safelist.
  const result = await build({
    root, mode: 'product', logLevel: 'error',
    plugins: [{
      name: 'surface-fixture', enforce: 'pre',
      load(id) {
        if (id.endsWith('/tailwind.css')) {
          return readFile(id, 'utf8').then(src => src + '\n@source inline("tw:bg-shell tw:bg-shell/85 hidden");')
        }
      },
    }],
    build: {write: false, rolldownOptions: {input}},
  })
  const css = result.output.find(asset => asset.fileName.endsWith('.css')).source
  assert.ok(css.includes(String.raw`.tw\:bg-shell`))
  assert.ok(css.includes(String.raw`.tw\:bg-shell\/85`))
  assert.match(css, /color-mix\(in oklab,\s*var\(--bg-window\) 85%,\s*transparent\)/)
  assert.doesNotMatch(css, /\.hidden\b|@layer base\s*\{/)
})

test('semantic Tailwind aliases and WindowMenu SSR contract avoid global resets and hardcoded colors', async () => {
  const css = await buildBundleCss(
    'tw:bg-popover tw:bg-card/85 tw:text-ink tw:text-accent-text tw:border-border-popover tw:bg-state-selected tw:text-danger tw:rounded-ui-md tw:bg-accent tw:hover:bg-accent-hover tw:text-on-accent'
  )
  for (const selector of [
    String.raw`.tw\:bg-popover`,
    String.raw`.tw\:bg-card\/85`,
    String.raw`.tw\:text-ink`,
    String.raw`.tw\:text-accent-text`,
    String.raw`.tw\:border-border-popover`,
    String.raw`.tw\:bg-state-selected`,
    String.raw`.tw\:text-danger`,
    String.raw`.tw\:rounded-ui-md`,
  ]) {
    assert.ok(css.includes(selector), `Missing semantic utility ${selector}`)
  }
  assert.match(css, /var\(--surface-popover\)/)
  assert.match(css, /color-mix\(in oklab,\s*var\(--surface-card\) 85%,\s*transparent\)/)
  assert.match(css, /var\(--accent-text\)/)
  assert.match(css, /var\(--radius-md\)/)
  assert.doesNotMatch(css, /@layer base\s*\{/)

  const html = await renderWindowMenuMarkup()
  const firstItemMatch = html.match(/<button[^>]*role="menuitem"[^>]*>.*?<\/button>/)
  assert.ok(firstItemMatch && firstItemMatch[0].includes('主题 · Modern'), 'First menuitem must remain theme toggle')
  assert.match(html, /aria-pressed="true"/)
  assert.match(html, /data-selected="true"/)
  assert.match(html, /disabled=""/)
  assert.doesNotMatch(html, /#[0-9a-f]{3,8}/i)
})

test('headless Chrome verifies 4-quadrant Solid tokens, WCAG contrast, and WindowMenu states', async t => {
  const css = await buildBundleCss('tw:bg-accent tw:hover:bg-accent-hover tw:text-on-accent tw:rounded-ui-md')
  const menuHtml = (await renderWindowMenuMarkup()).replace('<details class="window-menu">', '<details class="window-menu" open>')
  const html = `<!doctype html>
<html lang="zh-CN" data-theme="modern" data-color-mode="light" data-material="solid">
<head>
<meta charset="utf-8">
<style>${css}</style>
<style>
  body { padding: 20px; background: var(--bg-window); color: var(--text-primary); }
  main.compact { height: auto; min-height: 460px; padding: 16px; position: relative; }
  .fixture-bar { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
  .accent-btn { border: 0; padding: 6px 12px; font-size: 12px; cursor: pointer; }
  .frosted-probe { background: var(--surface-shell-effective); }
</style>
</head>
<body>
  <main class="compact" data-theme="modern" data-color-mode="light" data-material="solid">
    <div class="fixture-bar">
      <button type="button" id="accent-btn" class="accent-btn tw:bg-accent tw:hover:bg-accent-hover tw:text-on-accent tw:rounded-ui-md">新建事项</button>
      ${menuHtml}
    </div>
    <div id="frosted-probe" class="frosted-probe">probe</div>
  </main>
</body>
</html>`

  const tempDir = await mkdtemp(join(os.tmpdir(), 'm2-a1-chrome-'))
  const server = http.createServer((req, res) => {
    if (req.url === '/') {
      res.writeHead(200, {'Content-Type': 'text/html; charset=utf-8'})
      res.end(html)
      return
    }
    res.writeHead(404)
    res.end()
  })
  let child, ws, closed
  t.after(async () => {
    try {
      if (ws?.readyState === 1) ws.send(JSON.stringify({id: 99999, method: 'Browser.close'}))
    } catch {}
    if (child && child.exitCode === null) {
      const killTimer = setTimeout(() => child.kill(), 4000)
      await closed.catch(() => {})
      clearTimeout(killTimer)
    }
    ws?.close()
    await new Promise(resolve => server.close(resolve))
    await rm(tempDir, {recursive: true, force: true, maxRetries: 5, retryDelay: 200})
  })

  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  const port = server.address().port

  child = spawn(chromePath, [
    '--headless',
    '--no-first-run',
    '--disable-extensions',
    '--disable-background-networking',
    '--remote-debugging-port=0',
    '--user-data-dir=' + tempDir,
    'about:blank',
  ], {windowsHide: true, stdio: 'ignore'})
  closed = once(child, 'close')

  let devPort
  for (let n = 0; n < 150 && !devPort; n++) {
    try {
      devPort = Number((await readFile(join(tempDir, 'DevToolsActivePort'), 'utf8')).split('\n')[0])
    } catch {
      await pause(100)
    }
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
  ws.addEventListener('message', event => {
    const msg = JSON.parse(event.data)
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
  await send('Emulation.setDeviceMetricsOverride', {width: 520, height: 640, deviceScaleFactor: 1, mobile: false})
  await send('Page.navigate', {url: `http://127.0.0.1:${port}/`})
  let pageReady = false
  for (let i = 0; i < 60; i++) {
    if (await evaluate("document.readyState==='complete' && !!document.querySelector('.window-menu-panel')")) {
      pageReady = true
      break
    }
    await pause(50)
  }
  assert.ok(pageReady, 'Fixture page did not finish loading')

  const expected = [
    {theme: 'modern', mode: 'light', accent: '#4d5bce', accentText: '#4451bf', scheme: 'light'},
    {theme: 'modern', mode: 'dark', accent: '#5663d4', accentText: '#949ff5', scheme: 'dark'},
    {theme: 'slate', mode: 'light', accent: '#4f46e5', accentText: '#4338ca', scheme: 'light'},
    {theme: 'slate', mode: 'dark', accent: '#4f46e5', accentText: '#93a4ff', scheme: 'dark'},
  ]

  const waitTransitions = async () => {
    await evaluate(`new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(async () => {
      const anims = document.getAnimations();
      if (anims.length) await Promise.allSettled(anims.map(a => a.finished));
      requestAnimationFrame(() => resolve(true));
    })))`)
  }

  const hoverElement = async selector => {
    const pos = await evaluate(`(() => {
      const el = document.querySelector(${JSON.stringify(selector)});
      el.scrollIntoView({block: 'nearest'});
      const r = el.getBoundingClientRect();
      return {x: r.left + r.width / 2, y: r.top + r.height / 2};
    })()`)
    await send('Input.dispatchMouseEvent', {type: 'mouseMoved', x: pos.x, y: pos.y})
    await pause(50)
    await waitTransitions()
    const styles = await evaluate(`(() => {
      const s = getComputedStyle(document.querySelector(${JSON.stringify(selector)}));
      return {bg: s.backgroundColor, color: s.color};
    })()`)
    await send('Input.dispatchMouseEvent', {type: 'mouseMoved', x: 1, y: 1})
    await pause(50)
    await waitTransitions()
    return styles
  }

  const focusVisibleFirstMenuItem = async () => {
    await evaluate("document.querySelector('.window-menu summary').focus(); true")
    await send('Input.dispatchKeyEvent', {type: 'keyDown', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9})
    await send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9})
    await pause(40)
    const styles = await evaluate(`(() => {
      const item = document.querySelector('.window-menu-item:nth-of-type(1)');
      const s = getComputedStyle(item);
      return {
        focused: document.activeElement === item,
        outlineStyle: s.outlineStyle,
        outlineWidth: s.outlineWidth,
        outlineColor: s.outlineColor,
      };
    })()`)
    await evaluate("document.activeElement?.blur(); true")
    return styles
  }

  const measuredQuadrants = []
  for (const q of expected) {
    await evaluate(`(() => {
      document.documentElement.dataset.theme = ${JSON.stringify(q.theme)};
      document.documentElement.dataset.colorMode = ${JSON.stringify(q.mode)};
      document.documentElement.dataset.material = 'solid';
      const m = document.querySelector('main');
      m.dataset.theme = ${JSON.stringify(q.theme)};
      m.dataset.colorMode = ${JSON.stringify(q.mode)};
      m.dataset.material = 'solid';
      return true;
    })()`)
    await pause(50)
    await waitTransitions()

    const base = await evaluate(`(() => {
      const m = document.querySelector('main');
      const ms = getComputedStyle(m);
      const panel = getComputedStyle(document.querySelector('.window-menu-panel'));
      const item = getComputedStyle(document.querySelector('.window-menu-item:nth-of-type(1)'));
      const kbd = getComputedStyle(document.querySelector('.window-menu-item:nth-of-type(1) .window-menu-kbd'));
      const selected = getComputedStyle(document.querySelector('.window-menu-item[aria-pressed="true"]'));
      const disabled = getComputedStyle(document.querySelector('.window-menu-item:disabled'));
      const danger = getComputedStyle(document.querySelector('.window-menu-item.menu-danger'));
      const btn = getComputedStyle(document.querySelector('#accent-btn'));
      return {
        accent: ms.getPropertyValue('--accent').trim(),
        accentHover: ms.getPropertyValue('--accent-hover').trim(),
        accentText: ms.getPropertyValue('--accent-text').trim(),
        bgWindow: ms.getPropertyValue('--bg-window').trim(),
        surfacePanel: ms.getPropertyValue('--surface-panel').trim(),
        surfaceCard: ms.getPropertyValue('--surface-card').trim(),
        borderSubtle: ms.getPropertyValue('--border-subtle').trim(),
        textPrimary: ms.getPropertyValue('--text-primary').trim(),
        colorScheme: ms.colorScheme,
        panelBg: panel.backgroundColor,
        panelBorder: panel.borderTopColor,
        itemColor: item.color,
        itemBg: item.backgroundColor,
        kbdBg: kbd.backgroundColor,
        kbdColor: kbd.color,
        selectedBg: selected.backgroundColor,
        selectedColor: selected.color,
        disabledColor: disabled.color,
        disabledOpacity: disabled.opacity,
        dangerColor: danger.color,
        btnBg: btn.backgroundColor,
        btnColor: btn.color,
      };
    })()`)

    assert.equal(base.accent, q.accent, `${q.theme}/${q.mode} --accent`)
    assert.equal(base.accentText, q.accentText, `${q.theme}/${q.mode} --accent-text`)
    assert.equal(base.colorScheme, q.scheme, `${q.theme}/${q.mode} color-scheme`)

    // Hover state on menu item (real pointer move)
    const itemHover = await hoverElement('.window-menu-item:nth-of-type(1)')

    // Focus-visible state on menu item (real Tab navigation)
    const itemFocus = await focusVisibleFirstMenuItem()
    assert.equal(itemFocus.focused, true, `${q.theme}/${q.mode} Tab focuses first menu item`)

    // Hover state on danger item
    const dangerHover = await hoverElement('.window-menu-item.menu-danger')

    // Hover state on accent button
    const btnHover = await hoverElement('#accent-btn')

    // Contrast & state assertions
    const defaultCR = contrastRatio(base.itemColor, base.panelBg)
    const hoverCR = contrastRatio(itemHover.color, itemHover.bg)
    const selectedCR = contrastRatio(base.selectedColor, base.selectedBg)
    const dangerCR = contrastRatio(base.dangerColor, base.panelBg)
    const dangerHoverCR = contrastRatio(dangerHover.color, dangerHover.bg)
    const kbdCR = contrastRatio(base.kbdColor, base.kbdBg)
    const btnCR = contrastRatio(base.btnColor, base.btnBg)
    const btnHoverCR = contrastRatio(btnHover.color, btnHover.bg)

    assert.ok(defaultCR >= 4.5, `${q.theme}/${q.mode} default contrast ${defaultCR} (fg=${base.itemColor}, bg=${base.panelBg})`)
    assert.notEqual(itemHover.bg, base.itemBg, `${q.theme}/${q.mode} hover bg must change`)
    assert.ok(hoverCR >= 4.5, `${q.theme}/${q.mode} hover contrast ${hoverCR}`)
    assert.equal(itemFocus.outlineStyle, 'solid', `${q.theme}/${q.mode} focus-visible solid outline`)
    assert.equal(itemFocus.outlineWidth, '2px', `${q.theme}/${q.mode} focus-visible 2px`)
    assert.notEqual(parseCssColor(itemFocus.outlineColor)?.a, 0, `${q.theme}/${q.mode} focus-visible opaque`)
    assert.notEqual(base.selectedBg, base.itemBg, `${q.theme}/${q.mode} selected bg distinct`)
    assert.ok(selectedCR >= 4.5, `${q.theme}/${q.mode} selected contrast ${selectedCR}`)
    assert.notEqual(base.disabledColor, base.itemColor, `${q.theme}/${q.mode} disabled color distinct`)
    assert.equal(base.disabledOpacity, '1', `${q.theme}/${q.mode} disabled uses semantic ink`)
    assert.ok(dangerCR >= 4.5, `${q.theme}/${q.mode} danger contrast ${dangerCR}`)
    assert.notEqual(dangerHover.bg, base.panelBg, `${q.theme}/${q.mode} danger hover bg distinct`)
    assert.ok(dangerHoverCR >= 4.5, `${q.theme}/${q.mode} danger hover contrast ${dangerHoverCR}`)
    assert.notEqual(base.kbdBg, base.panelBg, `${q.theme}/${q.mode} kbd surface distinct`)
    assert.ok(kbdCR >= 4.5, `${q.theme}/${q.mode} kbd contrast ${kbdCR}`)
    assert.ok(btnCR >= 4.5, `${q.theme}/${q.mode} accent button contrast ${btnCR}`)
    assert.notEqual(btnHover.bg, base.btnBg, `${q.theme}/${q.mode} accent hover bg distinct`)
    assert.ok(btnHoverCR >= 4.5, `${q.theme}/${q.mode} accent hover contrast ${btnHoverCR}`)

    measuredQuadrants.push({
      quadrant: `${q.theme}/${q.mode}/solid`,
      bgWindow: base.bgWindow,
      surfacePanel: base.surfacePanel,
      surfaceCard: base.surfaceCard,
      borderSubtle: base.borderSubtle,
      textPrimary: base.textPrimary,
      accent: base.accent,
      accentText: base.accentText,
      contrasts: {defaultCR, hoverCR, selectedCR, dangerCR, dangerHoverCR, kbdCR, btnCR, btnHoverCR},
    })
  }

  // Ensure all 4 quadrants differ in surface / panel / border / text hierarchy (not accent-only)
  assert.equal(new Set(measuredQuadrants.map(x => x.bgWindow)).size, 4, 'All 4 quadrants must have distinct --bg-window')
  assert.equal(new Set(measuredQuadrants.map(x => x.surfacePanel)).size, 4, 'All 4 quadrants must have distinct --surface-panel')
  assert.equal(new Set(measuredQuadrants.map(x => x.borderSubtle)).size, 4, 'All 4 quadrants must have distinct --border-subtle')
  assert.equal(new Set(measuredQuadrants.map(x => x.textPrimary)).size, 4, 'All 4 quadrants must have distinct --text-primary')

  // Verify all 4 Frosted quadrants (translucent shell + opaque menu panel + zero backdrop-filter + clean Solid restore)
  const frostedCheck = await evaluate(`(() => {
    const htmlEl = document.documentElement;
    const m = document.querySelector('main');
    const results = [];
    for (const [theme, mode] of [['modern', 'light'], ['modern', 'dark'], ['slate', 'light'], ['slate', 'dark']]) {
      htmlEl.dataset.theme = theme;
      htmlEl.dataset.colorMode = mode;
      htmlEl.dataset.material = 'frosted';
      m.dataset.theme = theme;
      m.dataset.colorMode = mode;
      m.dataset.material = 'frosted';
      const probe = getComputedStyle(document.querySelector('#frosted-probe'));
      const shell = getComputedStyle(m);
      const panel = getComputedStyle(document.querySelector('.window-menu-panel'));
      results.push({
        quadrant: theme + '/' + mode + '/frosted',
        shellEffectiveBg: probe.backgroundColor,
        mainBg: shell.backgroundColor,
        menuPanelBg: panel.backgroundColor,
        panelBackdrop: panel.backdropFilter,
      });
    }
    htmlEl.dataset.theme = 'modern';
    htmlEl.dataset.colorMode = 'light';
    htmlEl.dataset.material = 'solid';
    m.dataset.theme = 'modern';
    m.dataset.colorMode = 'light';
    m.dataset.material = 'solid';
    const restoredBg = getComputedStyle(document.querySelector('#frosted-probe')).backgroundColor;
    return {results, restoredBg};
  })()`)
  for (const row of frostedCheck.results) {
    const frostedAlpha = parseCssColor(row.shellEffectiveBg)?.a
    const mainAlpha = parseCssColor(row.mainBg)?.a
    const menuAlpha = parseCssColor(row.menuPanelBg)?.a
    assert.ok(frostedAlpha !== undefined && frostedAlpha > 0 && frostedAlpha < 1, `${row.quadrant}: expected translucent shell alpha, got ${row.shellEffectiveBg}`)
    assert.ok(mainAlpha !== undefined && mainAlpha > 0 && mainAlpha < 1, `${row.quadrant}: expected translucent main alpha, got ${row.mainBg}`)
    assert.equal(menuAlpha, 1, `${row.quadrant}: floating menu panel must remain 100% opaque, got ${row.menuPanelBg}`)
    assert.equal(row.panelBackdrop, 'none', `${row.quadrant}: Frosted tokens must not inject CSS backdrop-filter on menus`)
  }
  assert.equal(parseCssColor(frostedCheck.restoredBg)?.a, 1, `Solid restore must return alpha=1, got ${frostedCheck.restoredBg}`)

  console.log(JSON.stringify({quadrants: measuredQuadrants, frostedHook: frostedCheck}))
})
