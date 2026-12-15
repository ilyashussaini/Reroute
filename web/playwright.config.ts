import { defineConfig } from '@playwright/test';

const baseURL = process.env.REROUTE_TEST_URL ?? 'http://127.0.0.1:8000';
export default defineConfig({
  testDir: './tests',
  use: { baseURL, viewport: { width: 1440, height: 1050 } },
  webServer: process.env.REROUTE_TEST_URL ? undefined : {
    command: 'uv run --locked uvicorn reroute.api:app --host 127.0.0.1 --port 8000',
    cwd: '..',
    url: baseURL,
    reuseExistingServer: !process.env.CI,
  },
});
