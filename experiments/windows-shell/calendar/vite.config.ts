import {defineConfig} from 'vite'
import tailwindcss from '@tailwindcss/vite'
export default defineConfig(({mode})=>({
  plugins:[tailwindcss()],
  base:'./',
  resolve:mode==='profiling'?{alias:{'react-dom/client':'react-dom/profiling'}}:undefined,
  build:{modulePreload:{polyfill:false}},
}))
