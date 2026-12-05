import {defineConfig} from 'vite'
export default defineConfig(({mode})=>({
  base:'./',
  resolve:mode==='profiling'?{alias:{'react-dom/client':'react-dom/profiling'}}:undefined,
  build:{modulePreload:{polyfill:false}},
}))
