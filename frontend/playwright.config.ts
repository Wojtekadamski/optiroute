import {defineConfig} from '@playwright/test';
export default defineConfig({testDir:'./e2e',timeout:90_000,workers:1,
  use:{baseURL:process.env.OPTIROUTE_URL||'http://127.0.0.1:8080',browserName:'chromium',
       screenshot:'only-on-failure',trace:'retain-on-failure'},reporter:'list'});
