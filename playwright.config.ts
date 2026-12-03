import { defineConfig, devices } from '@playwright/test';

// Start the local frontend/API as documented in README before running.
export default defineConfig({
  testDir:'./tests/e2e',
  timeout:45000,
  expect:{timeout:15000},
  fullyParallel:false,
  workers:1,
  reporter:[['list'],['json',{outputFile:process.env.E2E_REPORT_PATH||'reports/browser-tests.json'}]],
  use:{baseURL:process.env.E2E_FRONTEND_URL||'http://localhost:3000',trace:'retain-on-failure',screenshot:'only-on-failure'},
  projects:[{name:'chrome',use:{...devices['Desktop Chrome'],channel:'chrome'}}],
});
