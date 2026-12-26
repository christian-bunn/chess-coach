import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The backend runs on :8000 and the dev server forwards /api to it. Both listen on this computer only. (API_PORT and
// --port run a second copy beside the first, to try something out.)
export default defineConfig({
  plugins: [react()],
  server: {
    host: 'localhost',
    port: 5173,
    proxy: { '/api': `http://127.0.0.1:${process.env.API_PORT ?? 8000}` },
  },
})
