import {useEffect,useRef,useState,useSyncExternalStore} from 'react'
import {isImeComposingKeyEvent} from './quick-add-model'
import {WeatherIcon} from './weather-capsule'
import {
  WEATHER_MAX_QUERY_CODEPOINTS,
  WeatherSettingsController,
  countWeatherCodePoints,
  formatWeatherCandidateLabel,
  formatWeatherCondition,
  formatWeatherObservedAt,
} from './weather-client'
import './weather.css'

export interface WeatherSettingsCardProps {
  standalone:boolean
  controller?:WeatherSettingsController
}

export function WeatherSettingsCard({standalone,controller}:WeatherSettingsCardProps){
  const [owned]=useState(()=>controller?null:new WeatherSettingsController())
  const active=controller??owned!

  const snap=useSyncExternalStore(
    cb=>active.subscribe(cb),
    ()=>active.getSnapshot(),
    ()=>active.getSnapshot(),
  )

  const composingRef=useRef(false)
  const blockEnterRef=useRef(false)
  const setupRef=useRef<HTMLDivElement>(null)

  useEffect(()=>{
    if(!owned)return
    owned.start()
    return ()=>{
      owned.dispose()
    }
  },[owned])

  useEffect(()=>{
    if(!snap.configuring)return
    requestAnimationFrame(()=>{
      setupRef.current?.scrollIntoView?.({block:'nearest'})
    })
  },[snap.configuring,snap.candidates.length,snap.hasSearched])

  if(!snap.available)return null

  const st=snap.state
  const enabled=Boolean(st?.enabled)
  const readyState=st&&st.visible&&st.status==='ready'?st:null
  const queryCodePoints=countWeatherCodePoints(snap.query.trim())

  const statusPill=(()=>{
    if(!snap.loaded&&snap.loading)return {tone:'neutral',text:'读取中…'}
    if(!st||!st.enabled)return {tone:'neutral',text:'未开启'}
    if(readyState){
      const cond=formatWeatherCondition(readyState.condition,readyState.isDay)
      return {tone:'ok',text:`${readyState.city} · ${cond} ${readyState.temperature}°C`}
    }
    if(st.status==='loading')return {tone:'accent',text:`${st.city} · 同步中…`}
    if(st.status==='offline')return {tone:'warn',text:`${st.city} · 暂未联网`}
    return {tone:'accent',text:`已选择 · ${st.city}`}
  })()

  const handleSearchClick=()=>{
    void active.search()
  }

  return (
    <section className="bento-card weather-settings-card" aria-label="顶栏天气胶囊设置">
      <div className="bento-card-head">
        <div className="bento-head-left">
          <h3>顶栏天气胶囊</h3>
          <span className="status-pill tabular-nums" data-tone={statusPill.tone}>
            {statusPill.text}
          </span>
        </div>
        {standalone&&snap.canConfigure&&(
          <div className="weather-card-actions">
            {enabled?(
              <>
                {!snap.configuring&&(
                  <button
                    type="button"
                    className="btn-secondary btn-xs"
                    disabled={snap.saving||snap.uncertain}
                    onClick={()=>active.beginConfigure()}
                  >
                    更换城市
                  </button>
                )}
                <button
                  type="button"
                  className="btn-secondary btn-xs"
                  disabled={snap.saving||snap.uncertain}
                  onClick={()=>void active.disable()}
                >
                  关闭天气
                </button>
              </>
            ):(
              !snap.configuring&&(
                <button
                  type="button"
                  className="btn-primary btn-xs"
                  disabled={snap.loading||snap.saving||snap.uncertain}
                  onClick={()=>active.beginConfigure()}
                >
                  启用天气
                </button>
              )
            )}
          </div>
        )}
      </div>

      <p className="bento-desc">
        默认关闭，不读取设备位置。仅在您主动搜索并确认城市后，于 Compact 与 Global 顶栏显示轻量实况胶囊；离线或未就绪时自动隐藏并回收空间。
      </p>

      {readyState&&(
        <div className="weather-live-summary">
          <WeatherIcon condition={readyState.condition} isDay={readyState.isDay} size={15}/>
          <span className="weather-live-text tabular-nums">
            {readyState.city} · {formatWeatherCondition(readyState.condition,readyState.isDay)} {readyState.temperature}°C
            {readyState.observedAt?`（观测时间 ${formatWeatherObservedAt(readyState.observedAt)}）`:''}
          </span>
        </div>
      )}

      {(!standalone||!snap.canConfigure)&&(
        <p className="weather-readonly-note">
          请在独立设置中心窗口中启用、搜索并切换天气城市。
        </p>
      )}

      {standalone&&snap.canConfigure&&snap.configuring&&(
        <div ref={setupRef} className="weather-setup-panel">
          <div className="weather-privacy-box" role="note" aria-label="联网与隐私说明">
            <strong>联网与隐私说明</strong>
            <ul>
              <li>点击「搜索」或按 Enter 后，才会将您输入的关键词发送至 Open-Meteo 地理编码接口。</li>
              <li>确认保存后，仅使用所选城市的约两位小数近似坐标定期查询天气；服务商可看到本机网络出口 IP，所选城市偏好随档案备份。</li>
              <li>不会获取设备定位，不会自动猜测城市，也不会将日程标题、分类或快捷备忘录发送给外部服务。</li>
            </ul>
          </div>

          <div className="weather-search-row">
            <input
              type="text"
              name="weatherQuery"
              className="setting-input weather-search-input"
              aria-label="搜索城市名称"
              placeholder="输入城市名（如 上海、Beijing），回车或点搜索…"
              maxLength={WEATHER_MAX_QUERY_CODEPOINTS}
              value={snap.query}
              disabled={snap.searching||snap.saving||snap.uncertain}
              onChange={e=>active.setQuery(e.target.value)}
              onCompositionStart={()=>{composingRef.current=true}}
              onCompositionEnd={()=>{
                composingRef.current=false
                blockEnterRef.current=true
                queueMicrotask(()=>{blockEnterRef.current=false})
              }}
              onKeyDown={e=>{
                if(e.key==='Enter'){
                  e.preventDefault()
                  e.stopPropagation()
                  if(blockEnterRef.current||isImeComposingKeyEvent(composingRef.current,e.nativeEvent,e.key))return
                  handleSearchClick()
                }
              }}
            />
            <button
              type="button"
              className="btn-primary btn-xs weather-search-btn tabular-nums"
              disabled={snap.searching||snap.saving||snap.uncertain||snap.cooldownRemainingSec>0||!snap.query.trim()}
              onClick={handleSearchClick}
            >
              {snap.searching
                ?'搜索中…'
                :snap.cooldownRemainingSec>0
                  ?`稍候 ${snap.cooldownRemainingSec}s`
                  :'搜索'}
            </button>
          </div>

          <div className="weather-query-meta tabular-nums">
            <span>最多支持 {WEATHER_MAX_QUERY_CODEPOINTS} 个字符</span>
            <span>{queryCodePoints}/{WEATHER_MAX_QUERY_CODEPOINTS}</span>
          </div>

          {snap.candidates.length>0&&(
            <div className="weather-candidates" role="listbox" aria-label="匹配城市候选（最多 5 项）">
              {snap.candidates.map(city=>{
                const chosen=snap.selectedChoice===city.choice
                return (
                  <button
                    key={city.choice}
                    type="button"
                    role="option"
                    aria-selected={chosen}
                    className="weather-candidate-item"
                    disabled={snap.saving||snap.uncertain}
                    onClick={()=>active.selectCandidate(city.choice)}
                  >
                    <span className="weather-candidate-name">{city.name}</span>
                    <span className="weather-candidate-sub">
                      {formatWeatherCandidateLabel({name:'',region:city.region,country:city.country,choice:city.choice})}
                    </span>
                  </button>
                )
              })}
            </div>
          )}

          {snap.hasSearched&&snap.candidates.length===0&&!snap.searching&&(
            <p className="weather-empty-candidates">未找到匹配城市，请尝试更完整的城市名、拼音或英文名称。</p>
          )}

          <div className="weather-confirm-bar">
            <button
              type="button"
              className="btn-secondary btn-xs"
              disabled={snap.saving}
              onClick={()=>active.cancelConfigure()}
            >
              取消
            </button>
            <button
              type="button"
              className="btn-primary btn-xs"
              disabled={snap.saving||snap.searching||snap.uncertain||!snap.selectedChoice}
              onClick={()=>void active.confirmSave()}
            >
              {snap.saving?'保存中…':enabled?'确认更换':'确认开启'}
            </button>
          </div>
        </div>
      )}

      {snap.feedback&&(
        <div
          className={`weather-feedback weather-feedback-${snap.feedback.kind}`}
          role={snap.feedback.kind==='error'||snap.feedback.kind==='uncertain'?'alert':'status'}
        >
          <span>{snap.feedback.message}</span>
          {snap.uncertain&&(
            <button
              type="button"
              className="btn-secondary btn-xs"
              disabled={snap.loading}
              onClick={()=>void active.reload()}
            >
              刷新状态
            </button>
          )}
        </div>
      )}

      <p className="weather-attribution">
        天气数据来自 Open-Meteo (open-meteo.com)，采用 CC BY 4.0 (creativecommons.org/licenses/by/4.0/) 许可；城市地理名称数据源自 GeoNames (geonames.org)。界面温度按实况摄氏度四舍五入取整，天气状态依据 WMO 天气代码映射。
      </p>
    </section>
  )
}
