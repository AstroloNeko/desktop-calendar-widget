const compact = new URLSearchParams(location.search).get('mode') === 'compact'
document.querySelector('#mode').textContent = compact ? 'Compact' : 'Global'
document.querySelector('#switch').textContent = compact ? '打开 Global' : '返回 Compact'
let count = 0
const layer = document.querySelector('#layer')
layer.hidden = !compact
window.lab.onLayer(({ pinned, autoLower }) => {
  const pin = document.querySelector('#pin')
  pin.textContent = pinned ? '取消置顶' : '置顶'
  pin.setAttribute('aria-pressed', String(pinned))
  layer.disabled = pinned
  layer.textContent = autoLower ? '切换为普通窗口' : '启用失焦归位'
})
for (const button of document.querySelectorAll('button')) {
  button.addEventListener('click', () => {
    if (button.dataset.action === 'click') document.querySelector('#count').value = ++count
    window.lab.act(button.dataset.action)
  })
}
window.lab.onState(state => { document.querySelector('#status').textContent = state })
