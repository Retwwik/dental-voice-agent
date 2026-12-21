import { defineConfig, devices } from '@playwright/test'
import { API_PORT, PYTHON, ROOT, WEB_PORT } from './e2e/python'

const WEB = `http://localhost:${WEB_PORT}`

export default defineConfig({
  testDir: 'e2e',
  fullyParallel: true,
  workers: 3,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  timeout: 30_000,
  // The report could hold a session, so CI keeps traces only of failures, of made-up patients.
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: { baseURL: WEB, trace: 'retain-on-failure', ...devices['Pixel 7'] },
  webServer: [
    {
      command: `"${PYTHON}" web/e2e/start_api.py`,
      cwd: ROOT,
      url: `http://127.0.0.1:${API_PORT}/health`,
      env: { E2E_API_PORT: String(API_PORT), CORS_ORIGINS: WEB },
      timeout: 60_000,
    },
    {
      // The production build, because that is what has a service worker.
      command: `npm run build && npm run preview -- --port ${WEB_PORT}`,
      url: WEB,
      env: { API_URL: `http://127.0.0.1:${API_PORT}` },
      timeout: 60_000,
    },
  ],
})
