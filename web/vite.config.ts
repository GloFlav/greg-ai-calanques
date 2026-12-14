import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Proxy /api et /item vers FastAPI en dev (lance `python app.py` sur :8765)
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:8765',
      '/item': 'http://localhost:8765',
    },
  },
  build: {
    outDir: '../web_dist',
    emptyOutDir: true,
  },
})
