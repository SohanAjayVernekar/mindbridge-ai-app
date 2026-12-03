
import { defineConfig, loadEnv } from 'vite'
import { fileURLToPath } from 'node:url'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'

const frontendDir = fileURLToPath(new URL('.', import.meta.url))

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, frontendDir, 'DEVASSIST_')
  const backendTarget = process.env.DEVASSIST_BACKEND_URL || env.DEVASSIST_BACKEND_URL || 'http://127.0.0.1:8085'
  const websocketTarget = backendTarget.replace(/^http/, 'ws')
  return {
    plugins: [
      vue(),
      tailwindcss()
    ],

    server: {

      host: '127.0.0.1',

      port: 7498,

      strictPort: true,

      allowedHosts: process.env.CLOUDFLARE_HOST ? [process.env.CLOUDFLARE_HOST] : [],

      proxy: {
        '/auth': {
          target: backendTarget,
          changeOrigin: true,
        },

        '/upload': {

          target: backendTarget,

          changeOrigin: true

        },

        '^/(documents|models|health|projects|artifacts|profile|profiles|settings|space)(/|\\?|$)': {
          target: backendTarget,
          changeOrigin: true
        },

        '/ws': {

          target: websocketTarget,

          ws: true

        }

      }

    }
  }
})
