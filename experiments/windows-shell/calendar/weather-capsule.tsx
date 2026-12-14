import {memo,useEffect,useState,useSyncExternalStore} from 'react'
import type {WeatherCondition} from './weather-api'
import {
  WeatherDisplayController,
  buildWeatherTooltip,
} from './weather-client'
import './weather.css'

export function WeatherIcon({condition,isDay=true,size=13}:{
  condition:WeatherCondition
  isDay?:boolean
  size?:number
}){
  const tone=
    condition==='thunderstorm'?'storm':
    condition==='rain'||condition==='showers'||condition==='drizzle'||condition==='freezing_rain'?'rain':
    condition==='snow'?'snow':
    !isDay&&(condition==='clear'||condition==='mostly_clear'||condition==='partly_cloudy')?'moon':
    condition==='clear'||condition==='mostly_clear'||condition==='partly_cloudy'?'sun':
    'cloud'

  const base={
    width:size,
    height:size,
    viewBox:'0 0 16 16',
    fill:'none',
    stroke:'currentColor',
    strokeWidth:1.5,
    strokeLinecap:'round' as const,
    strokeLinejoin:'round' as const,
    className:'weather-icon',
    'data-tone':tone,
    'aria-hidden':true as const,
  }

  switch(condition){
    case 'clear':
      return isDay?(
        <svg {...base}>
          <circle cx="8" cy="8" r="3"/>
          <path d="M8 2.1v1.4M8 12.5v1.4M2.1 8h1.4M12.5 8h1.4M3.8 3.8l1 1M11.2 11.2l1 1M12.2 3.8l-1 1M4.8 11.2l-1 1"/>
        </svg>
      ):(
        <svg {...base}>
          <path d="M11.8 10.6A4.7 4.7 0 0 1 5.4 4.2a4.8 4.8 0 1 0 6.4 6.4z"/>
        </svg>
      )
    case 'mostly_clear':
    case 'partly_cloudy':
      return isDay?(
        <svg {...base}>
          <circle cx="5.7" cy="5.5" r="2.2"/>
          <path d="M5.7 2v.9M2.3 5.5h.9M3.4 3.2l.6.6M8 3.2l-.6.6"/>
          <path d="M6.4 12.6h5.5a2.1 2.1 0 0 0 .3-4.2 3 3 0 0 0-5.7-.9 2.3 2.3 0 0 0-.1 5.1z" fill="var(--surface-card)"/>
        </svg>
      ):(
        <svg {...base}>
          <path d="M7 3.2a2.8 2.8 0 0 0 3 3.7"/>
          <path d="M4.8 12.6h6.4a2.2 2.2 0 0 0 .3-4.3 3.1 3.1 0 0 0-5.9-.8 2.4 2.4 0 0 0-.8 5.1z"/>
        </svg>
      )
    case 'overcast':
      return (
        <svg {...base}>
          <path d="M4.6 12h7a2.4 2.4 0 0 0 .3-4.8 3.5 3.5 0 0 0-6.7-.9A2.8 2.8 0 0 0 4.6 12z"/>
        </svg>
      )
    case 'fog':
      return (
        <svg {...base}>
          <path d="M4.4 8.2h7.4a2 2 0 0 0 .2-4 3 3 0 0 0-5.8-.7 2.4 2.4 0 0 0-1.8 4.7z"/>
          <path d="M3 10.8h10M4.2 13.2h7.6"/>
        </svg>
      )
    case 'drizzle':
      return (
        <svg {...base}>
          <path d="M4.5 9.6h7.1a2.1 2.1 0 0 0 .3-4.2 3.1 3.1 0 0 0-6-.8 2.5 2.5 0 0 0-1.4 5z"/>
          <path d="M5.6 12.2v1M8.2 12.6v1M10.8 12v1"/>
        </svg>
      )
    case 'freezing_rain':
      return (
        <svg {...base}>
          <path d="M4.4 9.5h7.2a2.1 2.1 0 0 0 .3-4.2 3.1 3.1 0 0 0-6-.8 2.5 2.5 0 0 0-1.5 5z"/>
          <path d="M5.5 11.7l-.7 1.8M10.2 11.5v2.4M9 12.7h2.4"/>
        </svg>
      )
    case 'rain':
      return (
        <svg {...base}>
          <path d="M4.5 9.4h7.1a2.1 2.1 0 0 0 .3-4.2 3.1 3.1 0 0 0-6-.8 2.5 2.5 0 0 0-1.4 5z"/>
          <path d="M5.6 11.6l-.8 2.1M8.3 11.6l-.8 2.1M11 11.6l-.8 2.1"/>
        </svg>
      )
    case 'showers':
      return (
        <svg {...base}>
          <path d="M4.5 9.2h7.1a2.1 2.1 0 0 0 .3-4.2 3.1 3.1 0 0 0-6-.8 2.5 2.5 0 0 0-1.4 5z"/>
          <path d="M5.2 11.4l-.9 2.3M8 11.8l-.9 2.3M10.8 11.4l-.9 2.3"/>
        </svg>
      )
    case 'snow':
      return (
        <svg {...base}>
          <path d="M4.5 9.4h7.1a2.1 2.1 0 0 0 .3-4.2 3.1 3.1 0 0 0-6-.8 2.5 2.5 0 0 0-1.4 5z"/>
          <circle cx="5.5" cy="12.4" r=".7" fill="currentColor" stroke="none"/>
          <circle cx="8.1" cy="13.2" r=".7" fill="currentColor" stroke="none"/>
          <circle cx="10.7" cy="12.3" r=".7" fill="currentColor" stroke="none"/>
        </svg>
      )
    case 'thunderstorm':
      return (
        <svg {...base}>
          <path d="M4.4 9.2h7.2a2.1 2.1 0 0 0 .3-4.2 3.1 3.1 0 0 0-6-.8 2.5 2.5 0 0 0-1.5 5z"/>
          <path d="M8.6 9.8L6.7 12.2h2.2l-1.3 2.3"/>
        </svg>
      )
  }
}

export const WeatherCapsule=memo(function WeatherCapsule({variant,controller}:{
  variant:'compact'|'global'
  controller?:WeatherDisplayController
}){
  const [owned]=useState(()=>controller?null:new WeatherDisplayController())
  const active=controller??owned!

  const snap=useSyncExternalStore(
    cb=>active.subscribe(cb),
    ()=>active.getSnapshot(),
    ()=>active.getSnapshot(),
  )

  useEffect(()=>{
    if(!owned)return
    const isVisible=()=>typeof document==='undefined'||document.visibilityState!=='hidden'
    owned.start(isVisible())
    const onVisibility=()=>owned.setVisible(isVisible())
    const onFocus=()=>owned.handleWakeFocus()
    const onOnline=()=>owned.handleOnline()
    document.addEventListener('visibilitychange',onVisibility)
    window.addEventListener('focus',onFocus)
    window.addEventListener('online',onOnline)
    return ()=>{
      document.removeEventListener('visibilitychange',onVisibility)
      window.removeEventListener('focus',onFocus)
      window.removeEventListener('online',onOnline)
      owned.dispose()
    }
  },[owned])

  const s=snap.state
  if(!s||!s.visible||s.status!=='ready')return null

  const tooltip=buildWeatherTooltip(s)

  return (
    <span
      className="weather-capsule"
      data-variant={variant}
      data-condition={s.condition}
      data-day={s.isDay?'true':'false'}
      role="status"
      title={tooltip}
      aria-label={tooltip}
    >
      <WeatherIcon condition={s.condition} isDay={s.isDay} size={variant==='compact'?13:14}/>
      {variant==='global'&&s.city&&(
        <span className="weather-city">{s.city}</span>
      )}
      <span className="weather-temp tabular-nums">{s.temperature}°C</span>
    </span>
  )
})
