import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {springCurve,softPlus,chosenSpring,motionMs,slideFrames} from './motion.ts'
test('selection uses the gutter on impact without crossing either edge',()=>{
  const rect=(left,width)=>({left,right:left+width,width,top:4,bottom:36,height:32})
  const track=rect(0,300), left=rect(4,52), right=rect(210,86)
  for(const [from,to] of [[left,right],[right,left]]){
    const [,brake]=slideFrames(from,to,track)
    const [x,,scale]=brake.transform.match(/-?[\d.]+/g).map(Number)
    const extra=.1261/(1-brake.offset)
    const l=to.left-x*extra,r=l+to.width*(1+(1-scale)*extra)
    assert.ok(l>=track.left && r<=track.right)
    assert.ok((to===left?l-track.left:track.right-r)<.1)
    assert.ok(r-l<to.width && r-l>to.width*.9)
  }
})
test('selection travel keeps millisecond timing after CSS minification',()=>{
  for(const css of ['660ms',' .66s ','0.66s'])assert.equal(motionMs(css),660)
  for(const invalid of ['','660','-1s','0ms','var(--missing)'])assert.equal(motionMs(invalid),0)
})
test('bounded easing, exact endpoints and critical damping',()=>{
  for(const z of [.55,.74,.95,1]){
    const {duration,easing,overshoot}=springCurve(1100,z)
    const samples=easing.slice(7,-1).split(',').map(Number)
    assert.equal(samples[0],0)
    assert.equal(samples.at(-1),1)
    assert.ok(samples.every(x=>x>=0&&x<1.13))
    assert.ok(duration>0&&duration<500)
    if(z===1)assert.equal(overshoot,0)
  }
})
test('mass slows motion and invalid inputs are rejected',()=>{
  assert.ok(springCurve(800,.8,2).duration>springCurve(800,.8,1).duration)
  for(const args of [[0,.8],[800,0],[NaN,1],[800,1,0]])assert.throws(()=>springCurve(...args),RangeError)
})

test('Approved spring matches the lab and dialog tokens',()=>{
  const {k,z,mass,shift,scale}=softPlus
  const {easing,duration,overshoot}=springCurve(k,z,mass)
  assert.deepEqual([duration,overshoot,shift,scale],[630,12.6,24,95])
  const {k:stiffness,z:ratio,mass:weight}=chosenSpring
  assert.deepEqual([stiffness,ratio,weight,chosenSpring.shift,chosenSpring.scale],[200,.55,2,24,95])
  const slower=springCurve(stiffness,ratio,weight)
  assert.deepEqual([slower.duration,slower.overshoot],[1091,overshoot])
  const css=readFileSync(new URL('./interaction.css',import.meta.url),'utf8')
  for(const declaration of [
    '--motion-soft: '+slower.easing,'--motion-dialog: '+slower.duration+'ms',
    '--motion-lift: '+shift+'px','--motion-pop: '+String(scale/100).slice(1)
  ])assert.ok(css.includes(declaration))
})

test('Batch 1 motion polish covers toolbar press states, details reveal and compositor-only transitions',()=>{
  const interaction=readFileSync(new URL('./interaction.css',import.meta.url),'utf8')
  const noReduce=interaction.slice(interaction.indexOf('@media (prefers-reduced-motion: no-preference)'))
  for(const cls of [
    '.hdr-icon-btn','.win-icon-btn','.cmd-search-btn','.agenda-full-add',
    '.habit-chip','.quick-ddl-toggle','.quick-opts-btn','.memo-new-btn','.dock-link','.hero-ddl-pill',
  ])assert.ok(noReduce.includes(cls),`missing ${cls} in interaction.css`)
  assert.ok(noReduce.includes('.settings-center .bento-details[open] > :not(summary)'))
  assert.ok(noReduce.includes('.quick-add-segmented > button:active:not(:disabled)'))

  const compact=readFileSync(new URL('./compact.css',import.meta.url),'utf8')
  const compactActions=/\.compact \.agenda-actions\s*\{[^}]*\}/.exec(compact)?.[0]??''
  assert.ok(compactActions.includes('transform')&&compactActions.includes('opacity'))
  assert.ok(!compactActions.includes('max-width'))
  const compactTimeHover=/\.compact \.agenda article:hover \.agenda-time[\s\S]*?\}/.exec(compact)?.[0]??''
  assert.ok(compactTimeHover.includes('opacity: 0'))
  assert.ok(!compactTimeHover.includes('display: none'))

  const workspace=readFileSync(new URL('./workspace.css',import.meta.url),'utf8')
  const wsActions=/\.workspace \.agenda-actions\s*\{[^}]*\}/.exec(workspace)?.[0]??''
  assert.ok(wsActions.includes('transform')&&wsActions.includes('opacity'))
  assert.ok(!wsActions.includes('max-width'))
  const splitter=/\.workspace \.splitter::after\s*\{[^}]*\}/.exec(workspace)?.[0]??''
  assert.ok(splitter.includes('scale')&&!splitter.includes('transition: background var(--dur-fast) var(--ease-standard), width'))

  const palette=readFileSync(new URL('./command-panel.css',import.meta.url),'utf8')
  const bar=/\.command-palette \.palette-item-bar\s*\{[^}]*\}/.exec(palette)?.[0]??''
  assert.ok(bar.includes('scale')&&!bar.includes('height var('))
})

test('TE-UI-3 motion continuity covers title-only paging, local reveals and unified completion curves',()=>{
  const interaction=readFileSync(new URL('./interaction.css',import.meta.url),'utf8')
  const noReduce=interaction.slice(interaction.indexOf('@media (prefers-reduced-motion: no-preference)'))
  assert.ok(noReduce.includes('[data-scene=title-prev]'))
  assert.ok(noReduce.includes('[data-scene^="title-"]'))
  for(const sel of ['.agent-btn-danger','.agent-btn-quiet','.agent-send-btn','.memo-back-btn','.memo-save-btn','.memo-empty-btn']){
    assert.ok(noReduce.includes(sel),`missing ${sel} in interaction.css`)
  }
  assert.ok(noReduce.includes('.agent-chat :is(.agent-clear-bar,.agent-candidates,.agent-card,.agent-receipt-row,.agent-alert)'))
  assert.ok(noReduce.includes('.workspace .memo-confirm-bar'))
  assert.ok(noReduce.includes(':is(.compact,.workspace) .weather-capsule'))
  assert.ok(noReduce.includes('.compact .deadlines-regular[open] .deadlines-list'))

  const completed=readFileSync(new URL('./completed.tsx',import.meta.url),'utf8')
  assert.ok(completed.includes('--scene-ease')&&completed.includes('--motion-soft'))
  assert.ok(!completed.includes("'ease-in-out'"))

  const scheduleCss=readFileSync(new URL('./schedule.css',import.meta.url),'utf8')
  assert.ok(scheduleCss.includes('[data-range-pick="true"]')&&scheduleCss.includes('attr(data-range-label)'))

  const memoCss=readFileSync(new URL('./memo-panel.css',import.meta.url),'utf8')
  assert.ok(memoCss.includes('overflow-x: clip'))
})
