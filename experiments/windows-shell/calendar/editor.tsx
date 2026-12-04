import {useEffect,useRef,useState} from 'react'
import {equal,type Cursor} from './model'
import {listOptions,loadDraft,save,type Draft,type Request,type Values,type Value,type Kind} from './editor-client'


type FieldProps={values:Values;change:(key:string,value:Value)=>void}
function Fields({values:v,change,kind,categories=[]}:FieldProps&{kind:Kind;categories?:Draft['categories']}){
  const input=(key:string,label:string,type='text')=><label>{label}<input type={type} value={String(v[key]??'')}
    onChange={e=>change(key,type==='number'?(e.target.value===''?null:Number(e.target.value)):e.target.value||(['time','end_on','reminder_time'].includes(key)?null:''))}/></label>
  const flag=(key:string,label:string)=><label><input type="checkbox" checked={v[key]===true} onChange={e=>change(key,e.target.checked)}/>{label}</label>
  const select=(key:string,label:string,options:string[][])=><label>{label}<select value={String(v[key]??'')} onChange={e=>change(key,e.target.value||null)}>
    {options.map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label>
  if(kind==='category')return <>{input('name','分类名称')}{input('color','颜色','color')}</>
  if(kind==='batch')return <>{select('action','操作',[['complete','更改完成状态'],['category','更改分类'],['shift','平移日期'],['delete','删除']])}
    {v.action==='complete'&&flag('done','标为已完成')}{v.action==='shift'&&input('days','平移天数','number')}
    {v.action==='category'&&select('category_id','分类',[['','未分类'],...categories.map(c=>[c.id,c.name])])}</>
  if(kind==='routine')return <>{input('title','名称')}{select('kind','类型',[['habit','习惯'],['todo','待办']])}
    {input('color','颜色','color')}{flag('enabled','启用')}{v.kind==='habit'&&<>{select('frequency','重复周期',[['daily','每天'],['weekly','每周'],['monthly','每月'],['yearly','每年']])}
    {input('interval','间隔','number')}{v.frequency==='weekly'&&<fieldset><legend>星期</legend>{Array.from('一二三四五六日',(d,i)=>{
      const days=v.weekdays as number[]
      return <label key={d}><input type="checkbox" checked={days.includes(i)} onChange={e=>change('weekdays',e.target.checked?[...days,i]:days.filter(n=>n!==i))}/>{d}</label>
    })}</fieldset>}{v.frequency==='yearly'&&input('year_month','月','number')}{['monthly','yearly'].includes(String(v.frequency))&&input('month_day','日','number')}
    {input('start_on','开始','date')}{input('end_on','结束','date')}{flag('workdays_only','仅工作日')}</>}{flag('reminder_enabled','提醒')}{v.reminder_enabled&&input('reminder_time','提醒时间','time')}</>
  return <>{input('title','标题')}{select('event_type','性质',[['general','一般'],['urgent','紧急'],['ddl','DDL']])}
    {input('date','开始日期','date')}{input('time','时间','time')}{input('duration_days','持续天数','number')}{input('end_date','指定最后有效日（可选）','date')}
    {flag('skip_non_working_days','跳过非工作日')}{flag('end_as_ddl','末日 DDL')}{flag('done','已完成')}
    {select('category_id','分类',[['','未分类'],...categories.map(c=>[c.id,c.name])])}
    {select('color_mode','颜色来源',[['override','自定义'],['inherit','继承分类']])}{input('color','事项颜色','color')}
    <label>备注<textarea value={String(v.notes??'')} onChange={e=>change('notes',e.target.value)}/></label></>
}

function Reminder({rule,change}:{rule:Values|null;change:(v:Values|null)=>void}){
  const mode=rule?.mode==='relative'&&Object.keys(rule).every(k=>['mode','explicit'].includes(k))?'explicit':String(rule?.mode??'legacy')
  return <fieldset><legend>提醒规则</legend><select aria-label="提醒规则" value={mode} onChange={e=>{
    const m=e.target.value
    change(m==='legacy'?null:m==='explicit'?{mode:'relative',explicit:true}:m==='absolute'?{mode:m,at:'',explicit:true}:m==='custom'?{mode:m,days:0,time:'09:00',explicit:true}
      :m==='relative'?{mode:m,minutes:0,explicit:true}:{mode:m})
  }}>{[['legacy','沿用事项提醒'],['default','默认规则'],['off','关闭'],['relative','相对提醒'],['explicit','启用默认提前规则'],['custom','指定日及时刻'],['absolute','指定日期时间']].map(([k,l])=><option value={k} key={k}>{l}</option>)}</select>
    {rule&&(['minutes','days','time','at'] as const).filter(k=>k in rule).map(k=><label key={k}>{{minutes:'提前分钟',days:'提前天数',time:'提醒时刻',at:'提醒日期时间'}[k]}
      <input type={k==='at'?'datetime-local':k==='time'?'time':'number'} value={String(rule[k]??'')} onChange={e=>change({...rule,[k]:['minutes','days'].includes(k)?Number(e.target.value):e.target.value})}/></label>)}</fieldset>
}

function Pages({page,total,go}:{page:number;total:number;go:(page:number)=>void}){
  return <nav aria-label="列表分页"><button type="button" disabled={!page} onClick={()=>go(page-1)}>上一页</button>
    {page+1} / {Math.ceil(total/32)}<button type="button" disabled={(page+1)*32>=total} onClick={()=>go(page+1)}>下一页</button></nav>
}

export default function Editor({request:r,current,close,open}:{request:Request;current?:Cursor;close:()=>void;open:(kind:Kind,id?:string)=>void}){
  const dialog=useRef<HTMLDialogElement>(null),locked=useRef(false)
  const [draft,setDraft]=useState<Draft>(),[values,setValues]=useState<Values>({}),[rule,setRule]=useState<Values|null>(null)
  const [page,setPage]=useState(0),[error,setError]=useState(''),[busy,setBusy]=useState(false),[confirm,setConfirm]=useState(r.deleting?'delete':'')
  const [optionPage,setOptionPage]=useState(0),[options,setOptions]=useState<Draft>()
  const [chosenCategory,rememberCategory]=useState<{id:string;name:string}>()
  const [historyOpen,showHistory]=useState(false)
  useEffect(()=>{
    let live=true;setOptions(undefined)
    if((r.kind==='routine'&&historyOpen)||(r.kind!=='routine'&&optionPage>0)){
      listOptions(r,r.kind==='routine'?'completions':'categories',optionPage).then(d=>{
        if(live){if(equal(d.cursor,r.cursor))setOptions(d);else setError('档案已变化，请重新打开。')}
      },e=>{if(live)setError(String(e))})
    }
    return ()=>{live=false}
  },[r,optionPage,historyOpen])
  const list=r.kind==='categories'||r.kind==='routines'
  useEffect(()=>{const el=dialog.current!;el.showModal();return ()=>el.close()},[])
  useEffect(()=>{
    let live=true;setDraft(undefined);setError('')
    loadDraft(r,page).then(d=>{if(live){setDraft(d);setValues(r.kind==='batch'?{action:'complete',done:true,days:1,category_id:null}:{...d.values,...(r.endDay?{end_date:r.endDay}:{})});setRule(d.rule??(r.kind==='event'&&r.id==='new'?{mode:'default'}:null))}},e=>{if(live)setError(String(e))})
    return ()=>{live=false}
  },[r,page])
  const stale=!current||!draft||!equal(current,r.cursor)||!equal(draft.cursor,r.cursor)
  async function submit(action:string){
    if(stale||locked.current)return
    if(r.kind==='batch'&&values.action==='delete'&&confirm==='save'){setConfirm('final');return}
    if(confirm!=='final'&&(action==='delete'||(r.kind==='batch'&&values.action==='delete'))&&confirm!==action){setConfirm(action);return}
    locked.current=true;setBusy(true);setError('')
    try{
      if(r.kind==='batch'||(r.kind==='event'&&action==='delete')){
        const a=action==='delete'?'delete':String(values.action)
        const option=a==='shift'?{days:values.days}:a==='complete'?{done:values.done}:a==='category'?{category_id:values.category_id}:{}
        await save('bulkEvents',r,{ids:r.ids??[r.id],action:a,...option})
      }else if(action==='delete')await save(r.kind==='routine'?'deleteRoutine':'deleteCategory',r,{})
      else if(action==='complete')await save('completeRoutine',r,{day:r.day,done:!draft?.done})
      else if(r.kind==='event'){
        const fields={...values}
        if(JSON.stringify(rule)!==JSON.stringify(draft?.rule??null))fields.reminder=rule?.minutes??null
        if(!fields.end_date)delete fields.end_date
        await save('saveEvent',action==='copy'?{...r,id:'new'}:r,{values:fields,rule})
      }else await save(r.kind==='routine'?'saveRoutine':'saveCategory',r,values)
      close()
    }catch(e){setError(String(e));if(!String(e).includes('结果未知'))locked.current=false}finally{setBusy(false)}
  }
  useEffect(()=>{
    const element=dialog.current
    const saveKey=(e:Event)=>{if(!r.deleting&&!list&&((e as CustomEvent).detail==='save_editor'||r.kind==='event'))void submit('save')}
    element?.addEventListener('calendar-save',saveKey)
    return ()=>element?.removeEventListener('calendar-save',saveKey)
  })
  const categories=optionPage?(options?.rows??[]).map(x=>({id:x.id,name:x.title})):draft?.categories
  const selectedCategory=chosenCategory?.id===values.category_id?chosenCategory:draft?.categories?.find(x=>x.id===values.category_id)
  const choices=selectedCategory&&!categories?.some(x=>x.id===selectedCategory.id)?[selectedCategory,...(categories??[])]:categories
  const title={event:'事项',routine:'习惯 / 待办',category:'分类',categories:'分类管理',routines:'习惯清单',batch:'批量操作'}[r.kind]
  return <dialog className="event-editor" ref={dialog} aria-label={title} onKeyDown={e=>{if(!window.calendarSettings&&!r.deleting&&!list&&(e.ctrlKey||e.metaKey)&&(e.key==='Enter'||(r.kind==='event'&&e.key.toLowerCase()==='s'))){e.preventDefault();void submit('save')}}} onCancel={e=>{e.preventDefault();if(!busy)close()}}>
    <header><h2>{title}</h2><button disabled={busy} onClick={close}>关闭</button></header>
    {list&&draft?<><button onClick={()=>open(r.kind==='categories'?'category':'routine')}>新建</button>
      {draft.rows?.map(x=><button key={x.id} onClick={()=>open(r.kind==='categories'?'category':'routine',x.id)}>{x.title}</button>)}
      <footer><button disabled={!page} onClick={()=>setPage(page-1)}>上一页</button>{page+1}<button disabled={(page+1)*32>=(draft.total??0)} onClick={()=>setPage(page+1)}>下一页</button></footer></>:
    draft&&<form onSubmit={e=>{e.preventDefault();void submit(r.deleting?'delete':'save')}}><fieldset disabled={busy||stale||locked.current}>
      {r.kind==='batch'&&<p>已选择 {r.ids?.length} 项</p>}
      {r.deleting?<p>确定删除「{String(values.title??values.name)}」？</p>:<Fields kind={r.kind} values={values} categories={choices} change={(k,v)=>{setConfirm('');if(k==='category_id')rememberCategory(choices?.find(x=>x.id===v));setValues(old=>({...old,[k]:v}))}}/>}
      {(draft.categoryTotal??0)>32&&<Pages page={optionPage} total={draft.categoryTotal!} go={setOptionPage}/>}
      {r.kind==='routine'&&!!draft.completions&&<section>
        <button type="button" aria-expanded={historyOpen} onClick={()=>showHistory(!historyOpen)}>历史打卡（{draft.completions}）</button>
        {historyOpen&&<><p>{options?.days?.join(' · ')}</p>{draft.completions>32&&<Pages page={optionPage} total={draft.completions} go={setOptionPage}/>}</>}
      </section>}
      {r.kind==='event'&&!r.deleting&&<><small>当前有效结束日 {draft.end}</small><Reminder rule={rule} change={setRule}/></>}
      <footer><button>{r.deleting?'确认删除':confirm==='final'?'最终确认删除':confirm==='save'?'确认删除整批事项':'保存'}</button>
      {r.id!=='new'&&!r.deleting&&<>{r.kind==='event'&&<button type="button" onClick={()=>void submit('copy')}>另存副本</button>}
        {r.kind==='routine'&&<button type="button" disabled={!draft.done&&!draft.planned} onClick={()=>void submit('complete')}>{r.day} {draft.done?'取消打卡':'打卡'}</button>}
        <button type="button" onClick={()=>void submit('delete')}>{confirm==='delete'?'确认删除':'删除'}</button></>}</footer></fieldset></form>}
    {draft&&stale&&<p role="alert">档案已变化，请关闭并重新打开。</p>}
    {error&&<p role="alert">{error}</p>}</dialog>
}
