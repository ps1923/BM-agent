import { defineConfig } from '@playwright/test'
export default defineConfig({
  testDir:'./tests', testMatch:'**/*.e2e.spec.ts', timeout:180000,
  use:{baseURL:process.env.ONLINE_E2E_URL || 'http://127.0.0.1:8080',headless:true},
})

