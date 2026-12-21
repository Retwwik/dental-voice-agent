import { existsSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { VitePWA } from 'vite-plugin-pwa'
import { defineConfig } from 'vitest/config'

// The app and the API share an origin, so that the refresh cookie works. The paths are not under a
// prefix such as /api, because the cookie is only sent to /auth.
const API = process.env.API_URL ?? 'http://127.0.0.1:8000'
const proxy = { '/auth': API, '/clinics': API }

/** Certificates made by `make web-cert`, for `make web-https`. */
function certificates() {
  const file = (name: string) => fileURLToPath(new URL(`.cert/${name}.pem`, import.meta.url))
  if (!existsSync(file('cert')) || !existsSync(file('key'))) {
    throw new Error('web/.cert is missing. Run make web-cert first; see the README.')
  }
  return { cert: readFileSync(file('cert')), key: readFileSync(file('key')) }
}

const https = process.env.WEB_HTTPS === '1' ? certificates() : undefined

export default defineConfig({
  server: { host: 'localhost', port: 3000, strictPort: true, proxy, https },
  preview: { host: 'localhost', port: 3000, strictPort: true, proxy, https },
  plugins: [
    react(),
    tailwindcss(),
    VitePWA({
      registerType: 'prompt',
      injectRegister: false,
      manifest: {
        name: 'Clinic Desk',
        short_name: 'Clinic Desk',
        description: 'Bookings and schedules for your dental clinic',
        start_url: '/today',
        id: '/',
        display: 'standalone',
        background_color: '#f4f7f8',
        theme_color: '#0f3d4c',
        icons: [
          { src: '/icon-192.png', sizes: '192x192', type: 'image/png' },
          { src: '/icon-512.png', sizes: '512x512', type: 'image/png' },
          { src: '/icon-maskable.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
        ],
      },
      workbox: {
        // Only the app's own files. There is deliberately no runtime caching: API responses hold
        // patient data and must never be stored.
        globPatterns: ['**/*.{html,js,css,png,svg}'],
        navigateFallback: '/index.html',
        navigateFallbackDenylist: [/^\/auth/, /^\/clinics/],
      },
    }),
  ],
  test: {
    environment: 'jsdom',
    environmentOptions: { jsdom: { url: 'http://localhost:3000' } },
    setupFiles: './src/test/setup.ts',
    include: ['src/**/*.test.{ts,tsx}'],
    restoreMocks: true,
  },
})
