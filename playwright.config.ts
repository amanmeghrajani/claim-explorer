import { defineConfig } from '@playwright/test'
const baseURL = 'http://127.0.0.1:4413'
const viewport = { width: 1440, height: 1050 }
export default defineConfig({
  testDir: 'tests',
  testMatch: '**/*.spec.ts',
  workers: 1,
  timeout: 90000,
  use: {
    baseURL,
    viewport,
    channel: process.env.CHANNEL,
    video: process.env.RECORD ? { mode: 'on', size: viewport } : 'off',
  },
  webServer: {
    url: baseURL,
    command: ' PORT=4413 npm start',
    timeout: 90000,
    gracefulShutdown: { signal: 'SIGTERM', timeout: 5000 },
  },
})
