// Entry point selected by the product distribution manifest.
const {app} = require('electron')
if (process.argv.includes('--native-notification-activation')) {
  // Match the released client's late activation path (no profile or services).
  app.exit(0)
} else {
  if (require('./package.json').phase5EntrySmoke) {
    const path = require('node:path')
    const fs = require('node:fs')
    const root = process.env.DESKTOP_CALENDAR_QA_ROOT
    if (!root || !path.isAbsolute(root) || !fs.existsSync(path.join(root,'phase5-entry-smoke.marker')))
      throw new Error('请从独立 Windows 测试会话的 5A 验收命令启动。')
  }
  require('./main')
}
