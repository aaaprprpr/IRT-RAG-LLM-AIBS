import { defineConfig } from '@playwright/test'
import { randomUUID } from 'node:crypto'

export default defineConfig({
  testDir: './e2e',
  timeout: 60000,
  workers: 1,
  outputDir: '../.runtime/visual-checks',
  use: { baseURL: 'http://127.0.0.1:8766', channel: 'chrome', locale: 'zh-CN' },
  webServer: {
    cwd: '..',
    command: 'python -m uvicorn app.main:app --host 127.0.0.1 --port 8766',
    env: {
      BANK_DATA: '.runtime/test-ui-' + randomUUID(),
      OMP_NUM_THREADS: '2',
      OPENBLAS_NUM_THREADS: '2',
      PYTHONUTF8: '1',
    },
    url: 'http://127.0.0.1:8766/api/meta',
    timeout: 90000,
    reuseExistingServer: false,
  },
})
