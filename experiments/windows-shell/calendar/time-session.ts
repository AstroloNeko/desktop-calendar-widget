import type {Cursor} from './model'

export type TimeSession = Pick<Cursor,'session'|'epoch'> & {zone:string;readOnly:boolean}

// A range projection can be v2 on a legacy Store. Only hello identifies the
// current owner, and a reconnect invalidates all capabilities of the old one.
export function timeSession(cursor?:Cursor):TimeSession|undefined{
  if(!cursor||typeof window==='undefined')return
  const current=window.timeDesktop?.session?.()
  if(current && current.session===cursor.session && current.epoch===cursor.epoch)return current
  // Standalone renderer fixtures without an Electron preload.
  if(import.meta.env.MODE==='te8' && window.timeDesktop && !window.timeDesktop.session)
    return {session:cursor.session,epoch:cursor.epoch,zone:'Asia/Shanghai',readOnly:false}
}
