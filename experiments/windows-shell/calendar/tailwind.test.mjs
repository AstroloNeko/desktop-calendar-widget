import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'
import test from 'node:test'
import {build} from 'vite'

test('product CSS supports scoped surface utilities without global resets', async () => {
  const root = import.meta.dirname
  const input = join(root, 'tailwind.css')
  // Inject candidates in memory only. Never ship a sample view or a safelist.
  const result = await build({
    root, mode: 'product', logLevel: 'error',
    plugins: [{
      name: 'surface-fixture', enforce: 'pre',
      load(id) {
        if (id.endsWith('/tailwind.css')) {
          return readFileSync(input, 'utf8') + '\n@source inline("tw:bg-shell tw:bg-shell/85 hidden");'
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
