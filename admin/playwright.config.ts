import { defineConfig } from '@playwright/test'

// Tes browser sungguhan terhadap API dan database uji (berakhiran _e2e) yang dibuat ulang tiap dijalankan.
const DB = process.env.E2E_DATABASE_URL ?? 'postgresql+psycopg://bekalin@127.0.0.1:54329/bekalin_e2e'
const API_PORT = 8100
const WEB_PORT = 5180

export default defineConfig({
  testDir: 'e2e',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    timezoneId: 'Asia/Jakarta',
    locale: 'id-ID',
    channel: process.env.E2E_BROWSER_CHANNEL ?? 'chrome',
    trace: 'retain-on-failure',
  },
  webServer: [
    {
      command: `cd ../backend && DATABASE_URL='${DB}' .venv/bin/python -m bekalin_api.e2e_seed && DATABASE_URL='${DB}' SESSION_SECRET=e2e-rahasia-sesi-panjang SCHEDULER_ENABLED=false .venv/bin/uvicorn bekalin_api.main:app --port ${API_PORT}`,
      url: `http://localhost:${API_PORT}/health`,
      timeout: 120_000,
      reuseExistingServer: false,
    },
    {
      command: `API_PROXY_TARGET=http://localhost:${API_PORT} npx vite --port ${WEB_PORT} --strictPort`,
      url: `http://localhost:${WEB_PORT}`,
      timeout: 60_000,
      reuseExistingServer: false,
    },
  ],
})
