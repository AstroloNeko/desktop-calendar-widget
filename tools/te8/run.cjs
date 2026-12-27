const path=require('node:path')
const {spawnSync}=require('node:child_process')
const shell=path.resolve(__dirname,'../../experiments/windows-shell')
const cwd=path.join(shell,'calendar')
const host=process.argv.includes('--host-smoke')
const upgrade=host||process.argv.includes('--upgrade-smoke')
const smoke=upgrade||process.argv.includes('--smoke')
function run(exe,args,windowsHide){
  const result=spawnSync(exe,args,{cwd,stdio:'inherit',windowsHide})
  if(result.error)console.error(result.error.message)
  if(result.status!==0)process.exit(result.status||1)
}
run(process.execPath,['node_modules/vite/bin/vite.js','build','--mode','product',
  '--outDir',path.resolve(__dirname,'../../build/te8/client')],true)
run(require(path.join(shell,'node_modules/electron')),[path.join(__dirname,'main.cjs'),
  ...(host?['--host-smoke']:upgrade?['--upgrade-smoke']:smoke?['--smoke']:[])],smoke)
