import {useEffect,useRef} from 'react'
import {iso,today} from './dates'
import type {Appearance} from './settings-client'

const keys:Record<string,string>={PageUp:'PgUp',PageDown:'PgDn',ArrowLeft:'Left',ArrowRight:'Right',ArrowUp:'Up',ArrowDown:'Down',Enter:'Enter',Home:'Home'}
export function useCalendarKeys(prefs:Appearance|undefined,selected:string,go:(d:string)=>void,move:(n:number)=>void,
  primary:()=>void,history:(action:'undo'|'redo')=>Promise<void>){
  const state=useRef({prefs,selected,go,move,primary,history})
  state.current={prefs,selected,go,move,primary,history}
  useEffect(()=>{
    function press(event:KeyboardEvent){
      const {prefs,selected,go,move,primary,history}=state.current
      if(!prefs||event.isComposing||event.metaKey)return
      const target=event.target instanceof Element?event.target:null
      // Focused time blocks own Enter and vertical adjustments, including Shift/Alt resize.
      if(!event.ctrlKey&&target?.matches('.tg-card[data-event]')&&['Enter','ArrowUp','ArrowDown'].includes(event.key))return
      if(!event.ctrlKey&&!event.altKey&&!event.shiftKey&&event.key==='Enter'&&target?.closest('button,summary,a,.time-grid [data-inspect]'))return
      const combo=[event.ctrlKey?'Ctrl':'',event.altKey?'Alt':'',event.shiftKey?'Shift':'',keys[event.key]||event.key.toUpperCase()].filter(Boolean).join('+')
      const cmd=Object.keys(prefs.keyboard_hotkeys).find(k=>prefs.keyboard_hotkeys[k].split(', ').includes(combo))
      if(!cmd||target?.closest('.agent-chat'))return
      const dialog=document.querySelector('dialog[open]')
      if(dialog){
        if(!['save_editor','save_event'].includes(cmd))return
        if(dialog.matches('.te-desktop-dialog')){
          // Reuse the form's validation and write lock. Delete and loading states have no submit control.
          if(!event.repeat)dialog.querySelector<HTMLButtonElement>('form.te-editor button[type="submit"]:enabled')?.click()
        }else if(dialog.matches('.event-editor')){
          dialog.dispatchEvent(new CustomEvent('calendar-save',{detail:cmd}))
        }else return
      }else{
        if(target?.closest('input,textarea,select,[contenteditable=true]'))return
        if(cmd==='search')window.dispatchEvent(new Event('calendar-search'))
        else if(cmd==='today')go(today())
        else if(cmd==='toggle_view')window.compactShell?.act('switch')
        else if(cmd==='previous_month'||cmd==='next_month')move(cmd==='previous_month'?-1:1)
        else if(cmd==='undo'||cmd==='redo')void history(cmd)
        else if(cmd==='primary')primary()
        else{
          const step:Record<string,number>={left_day:-1,right_day:1,up_week:-7,down_week:7}
          if(!(cmd in step))return
          const d=new Date(selected+'T12:00:00');d.setDate(d.getDate()+step[cmd]);go(iso(d))
        }
      }
      event.preventDefault();event.stopImmediatePropagation()
    }
    window.addEventListener('keydown',press,true)
    return ()=>window.removeEventListener('keydown',press,true)
  },[])
}
