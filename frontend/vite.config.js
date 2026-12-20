import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 开发模式：npm run dev → Vite 起 5173 端口，/api 代理到 FastAPI(8000)
// → 前后端各自热更新，互不干扰（前后端分离开发的标准形态）
// 生产模式：npm run build → dist/ 由 FastAPI 托管（见 server.py）
export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
