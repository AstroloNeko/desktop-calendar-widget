export type WeatherCondition = 'clear'|'mostly_clear'|'partly_cloudy'|'overcast'|'fog'|'drizzle'|
  'freezing_rain'|'rain'|'snow'|'showers'|'thunderstorm'
export type WeatherState = {
  version:string
  enabled:boolean
  city:string
  retryAfter:number // seconds until eligible, not a polling interval
} & ({visible:false;status:'disabled'|'offline'|'due'|'loading'} |
     {visible:true;status:'ready';temperature:number;condition:WeatherCondition;isDay:boolean;observedAt:number})
export type WeatherCity = {choice:string;name:string;region:string;country:string}
export interface WeatherAPI {
  weatherState():Promise<WeatherState>
  weatherRefresh(p:{version:string}):Promise<WeatherState>
  onChanged(callback:()=>void):()=>void
  // Only available inside the standalone settings window.
  weatherSearch?(p:{version:string;query:string}):Promise<WeatherCity[]>
  saveWeather?(p:{version:string;choice:string}):Promise<WeatherState>
}
declare global {interface Window {calendarWeather?:WeatherAPI}}
