import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// NOTE: 前端 dev server 代理 /api 至後端，避免跨域問題
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://localhost:8000',
    },
  },
})
