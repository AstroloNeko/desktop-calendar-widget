import {defineConfig} from 'vite'
export default defineConfig({base:'./',resolve:{alias:{'react-dom/client':'react-dom/profiling'}},
  build:{modulePreload:{polyfill:false}}})
