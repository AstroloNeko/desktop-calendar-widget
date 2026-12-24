import {useEffect,useRef,useState,type CSSProperties} from 'react'
import {equal,type Cursor} from './model'
import {listOptions,loadDraft,save,type Draft,type Request,type Values,type Value,type Kind} from './editor-client'
import {
  AlertTriangleIcon,
  CalendarGridIcon,
  CheckIcon,
  ChevronDownIcon,
  ChevronRightIcon,
  CopyIcon,
  HabitIcon,
  ListChecksIcon,
  PlusIcon,
  TagIcon,
  TrashIcon,
} from './icons'

const PRESET_COLORS=['#6687f2','#52b788','#e6a23c','#eb7c4d','#d9515d','#8b70d6']
const EVENT_TYPES:[string,string][]=[['general','一般'],['urgent','紧急'],['ddl','DDL']]
const WEEKDAYS=Array.from('一二三四五六日')

function ColorPicker({value,onChange,label='事项颜色',disabled}:{value:string;onChange:(hex:string)=>void;label?:string;disabled?:boolean}){
  const current=(value||'#6687f2').toLowerCase()
  return (
    <div className="editor-field">
      <div className="editor-field-head">
        <span className="editor-label">{label}</span>
        <span className="editor-color-code tabular-nums">{current.toUpperCase()}</span>
      </div>
      <div className="editor-swatches" role="group" aria-label={label}>
        {PRESET_COLORS.map(hex=>{
          const active=current===hex
          return (
            <button
              key={hex}
              type="button"
              className="editor-swatch"
              disabled={disabled}
              aria-label={'选择颜色 '+hex}
              aria-pressed={active}
              style={{'--swatch-color':hex} as CSSProperties}
              onClick={()=>onChange(hex)}
            >
              {active&&<CheckIcon size={11}/>}
            </button>
          )
        })}
        <label className="editor-color-custom" title="自定义颜色">
          <input
            type="color"
            aria-label={label}
            disabled={disabled}
            value={/^#[0-9a-f]{6}$/i.test(current)?current:'#6687f2'}
            onChange={e=>onChange(e.target.value)}
          />
          <span>自定义</span>
        </label>
      </div>
    </div>
  )
}

function Reminder({rule,change}:{rule:Values|null;change:(v:Values|null)=>void}){
  const mode=rule?.mode==='relative'&&Object.keys(rule).every(k=>['mode','explicit'].includes(k))?'explicit':String(rule?.mode??'legacy')
  const extras=rule?(['minutes','days','time','at'] as const).filter(k=>k in rule):[]
  const extraLabels={minutes:'提前分钟',days:'提前天数',time:'提醒时刻',at:'提醒日期时间'}
  return (
    <fieldset className="editor-card editor-reminder">
      <legend className="editor-reminder-legend">提醒规则</legend>
      <div className="editor-reminder-body">
        <select
          aria-label="提醒规则"
          className="editor-select"
          value={mode}
          onChange={e=>{
            const m=e.target.value
            change(
              m==='legacy'?null
              :m==='explicit'?{mode:'relative',explicit:true}
              :m==='absolute'?{mode:m,at:'',explicit:true}
              :m==='custom'?{mode:m,days:0,time:'09:00',explicit:true}
              :m==='relative'?{mode:m,minutes:0,explicit:true}
              :{mode:m}
            )
          }}
        >
          {[
            ['legacy','沿用事项提醒'],
            ['default','默认规则'],
            ['off','关闭'],
            ['relative','相对提醒'],
            ['explicit','启用默认提前规则'],
            ['custom','指定日及时刻'],
            ['absolute','指定日期时间'],
          ].map(([k,l])=><option value={k} key={k}>{l}</option>)}
        </select>
        {extras.length>0&&(
          <div className={extras.length>1?'editor-grid-2':'editor-reminder-extra'}>
            {extras.map(k=>(
              <label key={k} className="editor-field">
                <span className="editor-label">{extraLabels[k]}</span>
                <input
                  className="editor-input tabular-nums"
                  type={k==='at'?'datetime-local':k==='time'?'time':'number'}
                  value={String(rule![k]??'')}
                  onChange={e=>change({...rule!,[k]:['minutes','days'].includes(k)?Number(e.target.value):e.target.value})}
                />
              </label>
            ))}
          </div>
        )}
      </div>
    </fieldset>
  )
}

function Pages({page,total,go}:{page:number;total:number;go:(page:number)=>void}){
  const totalPages=Math.max(1,Math.ceil(total/32))
  return (
    <nav className="editor-pages" aria-label="列表分页">
      <button type="button" className="btn-secondary btn-sm" disabled={!page} onClick={()=>go(page-1)}>上一页</button>
      <span className="editor-page-num tabular-nums">{page+1} / {totalPages}</span>
      <button type="button" className="btn-secondary btn-sm" disabled={(page+1)*32>=total} onClick={()=>go(page+1)}>下一页</button>
    </nav>
  )
}

type FieldProps={
  values:Values
  change:(key:string,value:Value)=>void
  kind:Kind
  categories?:Draft['categories']
  categoryTotal?:number
  optionPage:number
  onOptionPage:(page:number)=>void
  endDate?:string
  rule?:Values|null
  onRule?:(v:Values|null)=>void
  batchCount?:number
  confirm?:string
}

function Fields({values:v,change,kind,categories=[],categoryTotal=0,optionPage,onOptionPage,endDate,rule=null,onRule,batchCount=0,confirm=''}:FieldProps){
  const input=(key:string,label:string,type='text',opts?:{placeholder?:string;autoFocus?:boolean;min?:number;className?:string})=>(
    <label className="editor-field">
      <span className="editor-label">{label}</span>
      <input
        className={'editor-input'+(opts?.className?' '+opts.className:'')+(type!=='text'?' tabular-nums':'')}
        type={type}
        min={opts?.min}
        autoFocus={opts?.autoFocus}
        placeholder={opts?.placeholder}
        value={String(v[key]??'')}
        onChange={e=>change(
          key,
          type==='number'
            ?(e.target.value===''?null:Number(e.target.value))
            :e.target.value||(['time','end_on','reminder_time'].includes(key)?null:'')
        )}
      />
    </label>
  )
  const flag=(key:string,label:string)=>(
    <label className="editor-check">
      <input type="checkbox" checked={v[key]===true} onChange={e=>change(key,e.target.checked)}/>
      <span>{label}</span>
    </label>
  )
  const select=(key:string,label:string,options:string[][])=>(
    <label className="editor-field">
      <span className="editor-label">{label}</span>
      <select className="editor-select" value={String(v[key]??'')} onChange={e=>change(key,e.target.value||null)}>
        {options.map(([id,name])=><option key={id} value={id}>{name}</option>)}
      </select>
    </label>
  )

  if(kind==='category'){
    return (
      <div className="editor-stack">
        <section className="editor-card">
          <div className="editor-section-head">
            <span className="editor-section-title">分类属性</span>
          </div>
          {input('name','分类名称','text',{placeholder:'例如：工作、学习、生活',autoFocus:true})}
          <ColorPicker label="分类颜色" value={String(v.color??'#6687f2')} onChange={hex=>change('color',hex)}/>
        </section>
      </div>
    )
  }

  if(kind==='batch'){
    const deleteHint=confirm==='final'
      ?`最后一步：点击「最终确认删除」后将立即移除这 ${batchCount} 项事项。`
      :confirm==='save'
        ?`请再次确认：即将删除所选的 ${batchCount} 项事项。`
        :'将批量删除所选的全部事项，提交时需要二次确认。'
    return (
      <div className="editor-stack">
        <section className="editor-card">
          {select('action','批量操作',[
            ['complete','更改完成状态'],
            ['category','更改分类'],
            ['shift','平移日期'],
            ['delete','删除所选事项'],
          ])}
          {v.action==='complete'&&<div className="editor-tray">{flag('done','标为已完成')}</div>}
          {v.action==='shift'&&input('days','平移天数（正数顺延，负数提前）','number')}
          {v.action==='category'&&(
            <>
              {select('category_id','目标分类',[['','未分类'],...categories.map(c=>[c.id,c.name])])}
              {categoryTotal>32&&<Pages page={optionPage} total={categoryTotal} go={onOptionPage}/>}
            </>
          )}
          {v.action==='delete'&&(
            <div className="editor-danger-callout" role="note">
              <AlertTriangleIcon size={15}/>
              <span>{deleteHint}</span>
            </div>
          )}
        </section>
      </div>
    )
  }

  if(kind==='routine'){
    const days=(v.weekdays as number[]|undefined)??[]
    return (
      <div className="editor-stack">
        <section className="editor-card">
          <div className="editor-section-head">
            <span className="editor-section-title">基本信息与外观</span>
          </div>
          {input('title','名称','text',{placeholder:'例如：晨间阅读、每日复盘',autoFocus:true,className:'editor-input-title'})}
          <div className="editor-grid-2">
            {select('kind','类型',[['habit','习惯'],['todo','待办']])}
            <div className="editor-field">
              <span className="editor-label">状态</span>
              <div className="editor-tray editor-tray-inline">{flag('enabled','启用此项目')}</div>
            </div>
          </div>
          <ColorPicker label="标记颜色" value={String(v.color??'#52b788')} onChange={hex=>change('color',hex)}/>
        </section>

        {v.kind==='habit'&&(
          <section className="editor-card editor-habit-card">
            <div className="editor-section-head">
              <span className="editor-section-title">重复计划</span>
            </div>
            <div className="editor-grid-2">
              {select('frequency','重复周期',[['daily','每天'],['weekly','每周'],['monthly','每月'],['yearly','每年']])}
              {input('interval','间隔','number',{min:1})}
            </div>
            {v.frequency==='weekly'&&(
              <fieldset className="editor-weekdays">
                <legend className="editor-label">重复星期</legend>
                <div className="editor-weekday-row">
                  {WEEKDAYS.map((d,i)=>{
                    const checked=days.includes(i)
                    return (
                      <label key={d} className="editor-weekday-pill" data-checked={checked?'true':undefined}>
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={e=>change('weekdays',e.target.checked?[...days,i]:days.filter(n=>n!==i))}
                        />
                        <span>{d}</span>
                      </label>
                    )
                  })}
                </div>
              </fieldset>
            )}
            {(v.frequency==='monthly'||v.frequency==='yearly')&&(
              <div className={v.frequency==='yearly'?'editor-grid-2':'editor-stack'}>
                {v.frequency==='yearly'&&input('year_month','月份','number',{min:1})}
                {input('month_day','日期','number',{min:1})}
              </div>
            )}
            <div className="editor-grid-2">
              {input('start_on','开始日期','date')}
              {input('end_on','结束日期（可选）','date')}
            </div>
            <div className="editor-tray">{flag('workdays_only','仅工作日执行')}</div>
          </section>
        )}

        <section className="editor-card editor-routine-reminder">
          <div className="editor-section-head">
            <span className="editor-section-title">每日提醒</span>
          </div>
          <div className="editor-routine-reminder-row">
            {flag('reminder_enabled','每日提醒')}
            {v.reminder_enabled&&(
              <input
                className="editor-input editor-time-inline tabular-nums"
                type="time"
                aria-label="提醒时间"
                value={String(v.reminder_time??'')}
                onChange={e=>change('reminder_time',e.target.value||null)}
              />
            )}
          </div>
        </section>
      </div>
    )
  }

  return (
    <div className="editor-stack">
      <section className="editor-card">
        <div className="editor-section-head">
          <span className="editor-section-title">标题与日程</span>
        </div>
        <label className="editor-field">
          <span className="editor-label">标题</span>
          <input
            className="editor-input editor-input-title"
            type="text"
            autoFocus
            placeholder="要做什么？"
            value={String(v.title??'')}
            onChange={e=>change('title',e.target.value)}
          />
        </label>

        <div className="editor-grid-2">
          {input('date','开始日期','date')}
          {input('time','时间（可选）','time')}
        </div>

        <div className="editor-grid-2">
          {input('duration_days','持续天数','number',{min:1})}
          {input('end_date','指定最后有效日（可选）','date')}
        </div>

        {endDate&&(
          <div className="editor-end-row">
            <small className="editor-end-badge tabular-nums">当前有效结束日 {endDate}</small>
          </div>
        )}

        <div className="editor-tray">
          {flag('skip_non_working_days','跳过非工作日')}
          {flag('end_as_ddl','末日 DDL')}
          {flag('done','已完成')}
        </div>
      </section>

      <section className="editor-card">
        <div className="editor-section-head">
          <span className="editor-section-title">性质、分类与颜色</span>
        </div>
        <div className="editor-field">
          <span className="editor-label">事项性质</span>
          <div className="editor-segmented" role="group" aria-label="事项性质">
            {EVENT_TYPES.map(([k,label])=>(
              <button
                key={k}
                type="button"
                className="editor-seg-btn"
                data-type={k}
                aria-pressed={v.event_type===k}
                onClick={()=>change('event_type',k)}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="editor-grid-2">
          {select('category_id','分类',[['','未分类'],...categories.map(c=>[c.id,c.name])])}
          {select('color_mode','颜色来源',[['override','自定义'],['inherit','继承分类']])}
        </div>
        {categoryTotal>32&&<Pages page={optionPage} total={categoryTotal} go={onOptionPage}/>}

        <ColorPicker
          label="事项颜色"
          value={String(v.color??'#6687f2')}
          onChange={hex=>change('color',hex)}
        />
      </section>

      {onRule&&<Reminder rule={rule} change={onRule}/>}

      <section className="editor-card">
        <label className="editor-field">
          <span className="editor-label">备注（可选）</span>
          <textarea
            className="editor-textarea"
            rows={3}
            placeholder="记录要点、议程或相关说明…"
            value={String(v.notes??'')}
            onChange={e=>change('notes',e.target.value)}
          />
        </label>
      </section>
    </div>
  )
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
  useEffect(()=>{
    const el=dialog.current!
    const prior=document.activeElement instanceof HTMLElement?document.activeElement:null
    el.showModal()
    return ()=>{
      el.close()
      if(prior?.isConnected)prior.focus({preventScroll:true})
    }
  },[])
  useEffect(()=>{
    let live=true;setDraft(undefined);setError('')
    loadDraft(r,page).then(d=>{
      if(live){
        setDraft(d)
        setValues(r.kind==='batch'?{action:'complete',done:true,days:1,category_id:null}:{...d.values,...(r.endDay?{end_date:r.endDay}:{})})
        setRule(d.rule??(r.kind==='event'&&r.id==='new'?{mode:'default'}:null))
      }
    },e=>{if(live)setError(String(e))})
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
  const heading=r.deleting
    ?'确认删除'
    :r.kind==='event'?(r.id==='new'?'新建事项':'编辑事项')
    :r.kind==='routine'?(r.id==='new'?'新建习惯 / 待办':'编辑习惯 / 待办')
    :r.kind==='category'?(r.id==='new'?'新建分类':'编辑分类')
    :title
  const isDangerSubmit=r.deleting||confirm==='save'||confirm==='final'
  const totalListPages=Math.max(1,Math.ceil((draft?.total??0)/32))
  const HeaderIcon=r.deleting
    ?AlertTriangleIcon
    :r.kind==='routine'||r.kind==='routines'
      ?HabitIcon
      :r.kind==='category'||r.kind==='categories'
        ?TagIcon
        :r.kind==='batch'
          ?ListChecksIcon
          :CalendarGridIcon

  return (
    <dialog
      className="event-editor"
      data-kind={r.kind}
      data-deleting={r.deleting?'true':undefined}
      data-danger={isDangerSubmit?'true':undefined}
      ref={dialog}
      aria-label={title}
      onKeyDown={e=>{
        if(!window.calendarSettings&&!r.deleting&&!list&&(e.ctrlKey||e.metaKey)&&(e.key==='Enter'||(r.kind==='event'&&e.key.toLowerCase()==='s'))){
          e.preventDefault();void submit('save')
        }
      }}
      onCancel={e=>{e.preventDefault();if(!busy)close()}}
    >
      <header className="editor-header">
        <div className="editor-title-wrap">
          <span className="editor-title-icon" aria-hidden="true"><HeaderIcon size={14}/></span>
          <h2>{heading}</h2>
          {r.kind==='batch'&&<span className="editor-count-pill tabular-nums">已选择 {r.ids?.length??0} 项</span>}
        </div>
        <button type="button" className="dialog-close" disabled={busy} onClick={close}>关闭</button>
      </header>

      {!draft&&!error&&(
        <div className="editor-body editor-loading">正在读取…</div>
      )}

      {list&&draft&&(
        <>
          <div className="editor-list-bar">
            <span className="editor-list-meta tabular-nums">共 {draft.total??draft.rows?.length??0} 项</span>
            <button
              type="button"
              className="btn-primary btn-sm"
              disabled={stale}
              onClick={()=>open(r.kind==='categories'?'category':'routine')}
            >
              <PlusIcon size={13}/><span>新建</span>
            </button>
          </div>
          <div className="editor-scroll editor-list-body">
            {draft.rows?.length?(
              <div className="editor-list-rows">
                {draft.rows.map(x=>(
                  <button
                    key={x.id}
                    type="button"
                    className="editor-list-row"
                    onClick={()=>open(r.kind==='categories'?'category':'routine',x.id)}
                  >
                    <span className="editor-list-row-main">
                      {r.kind==='categories'?<TagIcon size={13}/>:<HabitIcon size={13}/>}
                      <span className="editor-list-row-title">{x.title}</span>
                    </span>
                    <ChevronRightIcon size={13} className="editor-list-chevron"/>
                  </button>
                ))}
              </div>
            ):(
              <div className="editor-empty">
                {r.kind==='categories'?'暂无自定义分类，点击上方「新建」添加。':'暂无习惯或待办，点击上方「新建」添加。'}
              </div>
            )}
          </div>
          {stale&&<p className="editor-alert" role="alert">档案已变化，请关闭并重新打开。</p>}
          <footer className="editor-footer editor-list-footer">
            <button type="button" className="btn-secondary btn-sm" disabled={!page} onClick={()=>setPage(page-1)}>上一页</button>
            <span className="editor-page-num tabular-nums">{page+1} / {totalListPages}</span>
            <button type="button" className="btn-secondary btn-sm" disabled={(page+1)*32>=(draft.total??0)} onClick={()=>setPage(page+1)}>下一页</button>
          </footer>
        </>
      )}

      {!list&&draft&&(
        <form
          className="editor-form"
          onSubmit={e=>{e.preventDefault();void submit(r.deleting?'delete':'save')}}
        >
          <div className="editor-scroll">
            <fieldset className="editor-fieldset" disabled={busy||stale||locked.current}>
              <div className="editor-body">
                {r.deleting?(
                  <div className="editor-delete-box">
                    <span className="editor-delete-icon"><AlertTriangleIcon size={18}/></span>
                    <div className="editor-delete-copy">
                      <p className="editor-delete-title">确定删除「{String(values.title??values.name??'')}」？</p>
                      <p className="editor-delete-sub">确认后将移除此项目，请核对后再继续。</p>
                    </div>
                  </div>
                ):(
                  <Fields
                    kind={r.kind}
                    values={values}
                    categories={choices}
                    categoryTotal={draft.categoryTotal}
                    optionPage={optionPage}
                    onOptionPage={setOptionPage}
                    endDate={r.kind==='event'?draft.end:undefined}
                    rule={r.kind==='event'?rule:null}
                    onRule={r.kind==='event'?setRule:undefined}
                    batchCount={r.ids?.length??0}
                    confirm={confirm}
                    change={(k,v)=>{
                      setConfirm('')
                      if(k==='category_id')rememberCategory(choices?.find(x=>x.id===v))
                      setValues(old=>({...old,[k]:v}))
                    }}
                  />
                )}

                {r.kind==='routine'&&!r.deleting&&!!draft.completions&&(
                  <section className="editor-card editor-history">
                    <button
                      type="button"
                      className="editor-history-toggle"
                      aria-expanded={historyOpen}
                      onClick={()=>showHistory(!historyOpen)}
                    >
                      <ChevronDownIcon size={13} className="editor-history-chevron"/>
                      <span className="tabular-nums">历史打卡（{draft.completions}）</span>
                    </button>
                    {historyOpen&&(
                      <div className="editor-history-panel">
                        {options?.days?.length?(
                          <div className="editor-history-chips">
                            {options.days.map(d=>(
                              <span key={d} className="editor-history-chip tabular-nums">{d}</span>
                            ))}
                          </div>
                        ):(
                          <span className="editor-history-empty">{options?'暂无打卡记录':'正在读取打卡记录…'}</span>
                        )}
                        {draft.completions>32&&<Pages page={optionPage} total={draft.completions} go={setOptionPage}/>}
                      </div>
                    )}
                  </section>
                )}
              </div>
            </fieldset>
          </div>

          {draft&&stale&&<p className="editor-alert" role="alert">档案已变化，请关闭并重新打开。</p>}
          {error&&<p className="editor-alert" role="alert">{error}</p>}

          <footer className="editor-footer">
            <div className="editor-footer-left">
              {r.id!=='new'&&!r.deleting&&(
                <button
                  type="button"
                  className={confirm==='delete'?'btn-danger-solid':'btn-danger-ghost'}
                  disabled={busy||stale||locked.current}
                  onClick={()=>void submit('delete')}
                >
                  <TrashIcon size={13}/>
                  <span>{confirm==='delete'?'确认删除':'删除'}</span>
                </button>
              )}
              {r.id!=='new'&&!r.deleting&&r.kind==='routine'&&(
                <button
                  type="button"
                  className="btn-secondary tabular-nums"
                  disabled={busy||stale||locked.current||(!draft.done&&!draft.planned)}
                  onClick={()=>void submit('complete')}
                >
                  {r.day} {draft.done?'取消打卡':'打卡'}
                </button>
              )}
            </div>
            <div className="editor-footer-right">
              {r.deleting&&(
                <button type="button" className="btn-secondary" disabled={busy} onClick={close}>取消</button>
              )}
              {r.id!=='new'&&!r.deleting&&r.kind==='event'&&(
                <button type="button" className="btn-secondary" disabled={busy||stale||locked.current} onClick={()=>void submit('copy')}>
                  <CopyIcon size={13}/>
                  <span>另存副本</span>
                </button>
              )}
              <button type="submit" className={isDangerSubmit?'btn-danger-solid':'btn-primary'} disabled={busy||stale||locked.current}>
                {r.deleting?'确认删除':confirm==='final'?'最终确认删除':confirm==='save'?'确认删除整批事项':'保存'}
              </button>
            </div>
          </footer>
        </form>
      )}

      {(list||!draft)&&error&&<p className="editor-alert" role="alert">{error}</p>}
    </dialog>
  )
}
