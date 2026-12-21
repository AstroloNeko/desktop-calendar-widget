// Build only the standalone synthetic editor, leaving calendar/dist untouched.
const path=require('node:path')
const {spawnSync}=require('node:child_process')
const shell=path.resolve(__dirname,'../../experiments/windows-shell')
const cwd=path.join(shell,'calendar')
function run(exe,args,windowsHide){
  const result=spawnSync(exe,args,{cwd,stdio:'inherit',windowsHide})
  if(result.error)console.error(result.error.message)
  if(result.status!==0)process.exit(result.status||1)
}
run(process.execPath,['node_modules/vite/bin/vite.js','build','te6-lab','--base','./',
  '--outDir',path.resolve(__dirname,'../../build/te6/editor')],true)
// SW_HIDE also suppresses Electron's first native window on Windows.
run(require(path.join(shell,'node_modules/electron')),[path.join(__dirname,'main.cjs'),
  ...process.argv.slice(2).filter(x=>['--smoke','--narrow','--verify-window'].includes(x))],
  process.argv.includes('--smoke'))
