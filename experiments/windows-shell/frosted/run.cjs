const {spawn,execFileSync} = require('node:child_process')
const {mkdirSync, mkdtempSync} = require('node:fs')
const path = require('node:path')
const base = path.resolve(__dirname, '../../../build/m16')
mkdirSync(base, {recursive:true})
const out = mkdtempSync(path.join(base,'run-'))
const mode = process.argv[2] || 'manual'
if (!['manual','check','bench'].includes(mode)) throw Error('manual | check | bench')
console.log(out, mode)
execFileSync(process.execPath,['--check',path.join(__dirname,'lab.cjs')],{stdio:'inherit'})
const proc = spawn(require('electron'), [
  '--user-data-dir='+path.join(out,'profile'), '--disable-background-networking',
  path.join(__dirname,'lab.cjs'), mode, out
], {stdio:'inherit', timeout:mode==='manual'?195000:105000})
proc.on('exit', code => {process.exitCode=code??1})
