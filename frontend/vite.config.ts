import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // BACKEND_URL lets a second instance point at another backend, e.g. for testing.
    proxy: { '/api': process.env.BACKEND_URL ?? 'http://127.0.0.1:8765' },
  },
})
