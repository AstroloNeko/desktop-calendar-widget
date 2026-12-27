import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'
import {createElement} from 'react'
import {renderToStaticMarkup} from 'react-dom/server'
import {createServer} from 'vite'
import {
  DCAL_PATH_PLACEHOLDER,
  OPEN_TOOL_MAX_GRANTS,
  OPEN_TOOL_SCOPES,
  OpenToolsController,
  buildCliExamples,
  pairingScopes,
  buildMcpConfigSnippet,
  createMockOpenToolsAPI,
  resolveDcalCommandPath,
  toggleOpenToolScope,
  validateGrantDraft,
  validateGrantLabel,
} from './open-tools-client.ts'

test('label validation, default empty scopes, and events.read dependency rules', () => {
  assert.equal(validateGrantLabel('   ').ok, false)
  assert.equal(validateGrantLabel('claude-desktop_01.v2 Beta').ok, true)
  assert.equal(validateGrantLabel('中文名称').ok, false)
  assert.equal(validateGrantLabel('bad/slash').ok, false)
  assert.equal(validateGrantLabel('a'.repeat(48)).ok, true)
  assert.equal(validateGrantLabel('a'.repeat(49)).ok, false)

  // Checking events.update / events.complete automatically includes events.read
  const u1 = toggleOpenToolScope([], 'events.update')
  assert.deepEqual(u1.scopes, ['events.read', 'events.update'])
  assert.match(u1.note ?? '', /events\.read/)

  const c1 = toggleOpenToolScope([], 'events.complete')
  assert.deepEqual(c1.scopes, ['events.read', 'events.complete'])

  // Unchecking events.read drops dependent scopes while preserving independent memos.create
  const dropRead = toggleOpenToolScope(['events.read', 'events.update', 'events.complete', 'memos.create'], 'events.read')
  assert.deepEqual(dropRead.scopes, ['memos.create'])
  assert.match(dropRead.note ?? '', /events\.update/)

  // Draft validation rejects empty scopes, missing read dependency, and >= 16 grants
  assert.equal(validateGrantDraft({kind: 'mcp', label: 'agent', scopes: []}, 0).ok, false)
  assert.equal(validateGrantDraft({kind: 'cli', label: 'agent', scopes: ['events.update']}, 0).ok, false)
  assert.equal(validateGrantDraft({kind: 'cli', label: 'agent', scopes: ['memos.create']}, OPEN_TOOL_MAX_GRANTS).ok, false)
  assert.equal(validateGrantDraft({kind: 'cli', label: 'agent', scopes: ['memos.create']}, 0).ok, true)
})

test('command snippets preserve Main-provided path, avoid guessing directories, and never expose secrets', () => {
  assert.equal(resolveDcalCommandPath(null, undefined), DCAL_PATH_PLACEHOLDER)
  const explicitPath = 'C:\\CustomInstall\\DesktopCalendar\\dcal\\dcal.exe'
  assert.equal(resolveDcalCommandPath(explicitPath), explicitPath)

  const grantId = 'a'.repeat(32)
  const mcpWithoutPath = buildMcpConfigSnippet(grantId, null)
  assert.ok(mcpWithoutPath.includes(DCAL_PATH_PLACEHOLDER))
  assert.ok(!mcpWithoutPath.includes('Program Files'))
  assert.ok(!mcpWithoutPath.includes('AppData'))
  assert.ok(!mcpWithoutPath.toLowerCase().includes('secret'))

  const mcpWithPath = buildMcpConfigSnippet(grantId, explicitPath)
  const parsed = JSON.parse(mcpWithPath)
  assert.equal(parsed.mcpServers['desktop-calendar'].command, explicitPath)
  assert.deepEqual(parsed.mcpServers['desktop-calendar'].args, ['--client', grantId, 'mcp'])

  assert.deepEqual(JSON.parse(buildMcpConfigSnippet(grantId, explicitPath, true)).mcpServers['desktop-calendar'].args,
    ['--dev-profile','--client',grantId,'mcp'])
  assert.ok(buildCliExamples(grantId,['events.read'],explicitPath,true).every(e=>e.command.includes('--dev-profile --client')))
  const cliExamples = buildCliExamples(grantId, ['events.read', 'memos.create'], explicitPath)
  assert.ok(cliExamples.some(e => e.command.includes('events list')))
  assert.ok(cliExamples.some(e => e.command.includes('memos create --content -')))
  assert.ok(cliExamples.some(e => e.command.includes('operations get --operation-id')))
  assert.ok(!JSON.stringify(cliExamples).includes('memos list'))
  assert.ok(!JSON.stringify(cliExamples).includes('memos delete'))
})

test('controller handles unwired state, independent agent switch, 16-grant limit, revoke cleanup, and zero retry on timeout', async () => {
  // 1. Unwired state
  const unwired = new OpenToolsController(undefined)
  unwired.start()
  assert.equal(unwired.getSnapshot().hasRealApi, false)
  assert.equal(unwired.getSnapshot().status, 'unwired')
  unwired.dispose()

  // 2. Real-shaped mock lifecycle with listener cleanup & independent toggle
  let mutationCalls = 0
  let listeners = 0
  const mock = createMockOpenToolsAPI({
    initialState: {
      agent: true,
      listening: false,
      grants: [],
      dcalPath: 'E:\\App\\dcal\\dcal.exe',
    },
  })
  const wrapped = {
    ...mock,
    async toolsAgent(p) {
      mutationCalls++
      return mock.toolsAgent(p)
    },
    async toolsGrant(p) {
      mutationCalls++
      return mock.toolsGrant(p)
    },
    async toolsRevoke(p) {
      mutationCalls++
      return mock.toolsRevoke(p)
    },
    onChanged(cb) {
      listeners++
      const off = mock.onChanged(cb)
      return () => {
        listeners--
        off()
      }
    },
  }

  const ctrl = new OpenToolsController(wrapped)
  ctrl.start()
  await new Promise(r => setTimeout(r, 10))
  assert.equal(listeners, 1)
  assert.equal(ctrl.getSnapshot().status, 'unpaired')
  assert.equal(ctrl.getSnapshot().dcalPath, 'E:\\App\\dcal\\dcal.exe')

  const g1 = await ctrl.createGrant({kind: 'mcp', label: 'claude-desktop', scopes: ['events.read', 'events.update']})
  assert.ok(g1)
  assert.equal(ctrl.getSnapshot().status, 'authorized')
  assert.equal(ctrl.getSnapshot().state?.listening, true)
  assert.equal(ctrl.getSnapshot().state?.grants.length, 1)

  // Turning off built-in agent keeps grants & shared listening intact
  assert.equal(await ctrl.setAgentEnabled(false), true)
  assert.equal(ctrl.getSnapshot().state?.agent, false)
  assert.equal(ctrl.getSnapshot().state?.grants.length, 1)
  assert.equal(ctrl.getSnapshot().status, 'authorized')

  // CleanupRequired revoke distinguishes permission invalidation vs DPAPI file cleanup
  mock.setFaults({revokeCleanupRequired: true})
  assert.equal(await ctrl.revokeGrant(g1.id), true)
  assert.equal(ctrl.getSnapshot().feedback?.kind, 'warn')
  assert.match(ctrl.getSnapshot().feedback?.message ?? '', /cleanupRequired/)
  assert.equal(ctrl.getSnapshot().status, 'unpaired')
  mock.setFaults({revokeCleanupRequired: false})

  // Timeout during grant executes ONCE (no automatic retry) and enters 'unknown'
  const callsBeforeTimeout = mutationCalls
  mock.setFaults({timeoutOnNextMutation: true})
  const timedOut = await ctrl.createGrant({kind: 'cli', label: 'script-a', scopes: ['categories.read']})
  assert.equal(timedOut, null)
  assert.equal(mutationCalls, callsBeforeTimeout + 1, 'Must never auto-retry timed out mutation')
  assert.equal(ctrl.getSnapshot().status, 'unknown')
  assert.equal(ctrl.getSnapshot().state?.grants.length, 0)

  // Reach 16-grant limit
  for (let i = 0; i < OPEN_TOOL_MAX_GRANTS; i++) {
    const g = await ctrl.createGrant({kind: i % 2 ? 'cli' : 'mcp', label: `client-${i}`, scopes: ['categories.read']})
    assert.ok(g, `Grant #${i + 1} should succeed`)
  }
  const overflow = await ctrl.createGrant({kind: 'cli', label: 'client-17', scopes: ['categories.read']})
  assert.equal(overflow, null)
  assert.match(ctrl.getSnapshot().feedback?.message ?? '', /16/)

  // Offline & configuration_unavailable & listen_error
  mock.setFaults({offline: true})
  await ctrl.refresh(true)
  assert.equal(ctrl.getSnapshot().status, 'offline')
  mock.setFaults({offline: false, configurationUnavailable: true})
  await ctrl.refresh(true)
  assert.equal(ctrl.getSnapshot().status, 'unavailable')
  mock.setFaults({configurationUnavailable: false})
  mock.setState({listening: false, listenError: 'listen_failed'})
  await ctrl.refresh(true)
  assert.equal(ctrl.getSnapshot().status, 'listen_error')

  ctrl.dispose()
  assert.equal(listeners, 0)
})

test('OpenToolsSettingsPanel SSR renders accessible controls, CLI/MCP separation, unchecked defaults, memo warnings, and zero approval surfaces', async t => {
  const apiCodeOnly = readFileSync(join(import.meta.dirname, 'open-tools-api.ts'), 'utf8')
    .replace(/\/\/.*$/gm, '')
    .replace(/\/\*[\s\S]*?\*\//g, '')
  const clientCodeOnly = readFileSync(join(import.meta.dirname, 'open-tools-client.ts'), 'utf8')
    .replace(/\/\/.*$/gm, '')
    .replace(/\/\*[\s\S]*?\*\//g, '')
  const uiCodeOnly = readFileSync(join(import.meta.dirname, 'open-tools-settings.tsx'), 'utf8')
    .replace(/\/\/.*$/gm, '')
    .replace(/\/\*[\s\S]*?\*\//g, '')
  assert.equal(uiCodeOnly.includes('toolsDecision'), false, 'Renderer UI must never reference toolsDecision')
  assert.doesNotMatch(apiCodeOnly, /\btoolsDecision\b|\bticket\b|\bapprove\b/)
  assert.doesNotMatch(clientCodeOnly, /toolsDecision\(/)

  const server = await createServer({
    root: import.meta.dirname,
    server: {middlewareMode: true, hmr: false},
    optimizeDeps: {noDiscovery: true, include: []},
    appType: 'custom',
  })
  t.after(async () => {
    await server.close()
  })

  const {OpenToolsSettingsPanel} = await server.ssrLoadModule('/open-tools-settings.tsx')

  // 1. Authorized CLI & MCP grants view
  const mock = createMockOpenToolsAPI({
    initialState: {
      agent: false,
      listening: true,
      dcalPath: 'E:\\App\\DesktopCalendar\\dcal\\dcal.exe',
      grants: [
        {id: '1'.repeat(32), kind: 'mcp', label: 'claude-desktop', scopes: ['events.read', 'events.update']},
        {id: '2'.repeat(32), kind: 'cli', label: 'quick-memo-cli', scopes: ['memos.create']},
      ],
    },
  })
  const ctrl = new OpenToolsController(mock)
  await ctrl.refresh(true)
  const html = renderToStaticMarkup(createElement(OpenToolsSettingsPanel, {standalone: true, controller: ctrl}))
  assert.match(html, /role="switch"/)
  assert.match(html, /aria-checked="false"/)
  assert.match(html, /claude-desktop/)
  assert.match(html, /quick-memo-cli/)
  assert.match(html, /MCP Server 授权/)
  assert.match(html, /命令行 CLI 授权/)
  assert.match(html, /仅新增 · 无 Undo/)
  assert.match(html, /原生审批/)
  assert.doesNotMatch(html, /允许本次修改|批准本次/)

  // 2. Pairing open defaults: all 6 scopes unchecked by default
  const pairingHtml = renderToStaticMarkup(
    createElement(OpenToolsSettingsPanel, {standalone: true, controller: ctrl, initialShowPairing: true}),
  )
  const checkboxes = pairingHtml.match(/<input type="checkbox"[^>]*>/g) ?? []
  assert.equal(checkboxes.length, OPEN_TOOL_SCOPES.length)
  for (const cb of checkboxes) {
    assert.doesNotMatch(cb, /\bchecked\b/, 'Pairing scopes must all be unchecked by default')
  }

  // Pairing and examples follow the currently admitted owner's contract.
  for (const access of ['read', 'readWrite']) {
    const timed = new OpenToolsController({...mock,
      async toolsState() { return {...await mock.toolsState(), timeAccess: access, grants: []} },
    })
    await timed.refresh(true)
    const markup = renderToStaticMarkup(createElement(OpenToolsSettingsPanel, {
      standalone: true, controller: timed, initialShowPairing: true,
    }))
    timed.dispose()
    const scopes = pairingScopes(access)
    assert.equal((markup.match(/<input type="checkbox"/g) ?? []).length, access === 'read' ? 2 : 5)
    assert.doesNotMatch(markup, /events\.complete|完成 \/ 取消完成事项|批准本次/)
    const examples = buildCliExamples('3'.repeat(32), OPEN_TOOL_SCOPES.map(s=>s.id), 'dcal.exe', true, access)
    const commands = examples.map(e=>e.command).join('\n')
    assert.match(commands, /time range --start .* --stop .* --zone /)
    assert.doesNotMatch(commands, / events | ddl list/)
    assert.ok(examples.every(e => e.command.includes('--dev-profile --client')))
    if (access === 'read') {
      assert.ok(scopes.every(s=>s.id.endsWith('.read')))
      assert.doesNotMatch(commands, /time create|time move|memos create/)
    } else {
      assert.match(markup, /新增精确时段/)
      assert.deepEqual(scopes.filter(s=>s.needsNativeApproval).map(s=>s.id), ['events.create','events.update'])
      assert.match(commands, /time create .* --availability busy --start /)
      assert.match(commands, /time move .* --block-id .* --expected-revision /)
    }
  }

  // 3. Unwired standalone view offers opt-in simulation without crashing
  const unwiredCtrl = new OpenToolsController(undefined)
  const unwiredHtml = renderToStaticMarkup(
    createElement(OpenToolsSettingsPanel, {standalone: true, controller: unwiredCtrl}),
  )
  assert.doesNotMatch(unwiredHtml, /启用离线模拟演示/)
  assert.match(unwiredHtml, /授权管理不可用/)
  ctrl.dispose()
  unwiredCtrl.dispose()
})
