import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import path from 'node:path'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      '@': path.resolve(import.meta.dirname, './src'),
    },
  },
  server: {
    port: 5173,
  },
  build: {
    // Entry chunk is the framework baseline (React + router + query +
    // axios, ~513 kB); every page is code-split into its own small
    // chunk, so 600 kB is the honest warning threshold here.
    chunkSizeWarningLimit: 600,
  },
  preview: {
    // Same port as the dev server: the backend's default CORS_ORIGINS
    // allow http://localhost:5173, so preview must use it too.
    port: 5173,
  },
})
