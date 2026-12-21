import { defineConfig } from "@playwright/test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
const data = mkdtempSync(join(tmpdir(), "liseo-"));
export default defineConfig({
  testDir: "./tests",
  testMatch: "**/*.spec.ts",
  workers: 1,
  timeout: 90000,
  expect: { timeout: 12000 },
  use: { baseURL: "http://127.0.0.1:5182", trace: "retain-on-failure" },
  webServer: [
    {
      command:
        "cd .. && .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8789",
      env: {
        MODE: "local",
        PERSONAL_EDGE: "0",
        DATA_DIR: data,
        DATABASE_URL: "",
      },
      url: "http://127.0.0.1:8789/health",
    },
    {
      command: "npm run dev -- --port 5182 --strictPort",
      env: { LOCAL_API: "http://127.0.0.1:8789", VITE_LOCAL: "true" },
      url: "http://127.0.0.1:5182",
    },
    {
      command: "npm run dev -- --port 5183 --strictPort",
      env: {
        VITE_LOCAL: "false",
        VITE_SUPABASE_URL: "https://demo.supabase.co",
        VITE_SUPABASE_ANON_KEY: "test",
        VITE_TURNSTILE_SITE_KEY: "test",
      },
      url: "http://127.0.0.1:5183",
    },
    {
      command: "npm run dev -- --port 5184 --strictPort",
      env: {
        VITE_LOCAL: "false",
        VITE_LOCAL_AUTH: "true",
        VITE_R2_PILOT: "true",
        VITE_SUPABASE_URL: "https://demo.supabase.co",
        VITE_SUPABASE_ANON_KEY: "test",
      },
      url: "http://127.0.0.1:5184",
    },
    {
      command: "npm run dev -- --port 5185 --strictPort",
      env: {
        VITE_LOCAL: "false",
        VITE_INVITE_ONLY: "true",
        VITE_SUPABASE_URL: "https://demo.supabase.co",
        VITE_SUPABASE_ANON_KEY: "test",
      },
      url: "http://127.0.0.1:5185",
    },
  ],
  projects: [
    { name: "chromium", use: { browserName: "chromium" } },
    { name: "webkit", use: { browserName: "webkit" } },
  ],
});
