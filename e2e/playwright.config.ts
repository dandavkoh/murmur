import path from "node:path";
import { defineConfig, devices } from "@playwright/test";

// Ports apart from the usual dev stack (8000/5173), so a running dev server does not interfere.
const API_PORT = process.env.E2E_API_PORT ?? "8765";
const WEB_PORT = process.env.E2E_WEB_PORT ?? "5180";
export const BASE_URL = `http://127.0.0.1:${WEB_PORT}`;
const FAKE_MIC = path.resolve(__dirname, "../backend/tests/fixtures/sample_speech.wav");

export default defineConfig({
  testDir: "./tests",
  globalTeardown: "./teardown.js",
  // One backend with one job worker: tests run one after another, nothing races for it.
  workers: 1,
  retries: 0,
  timeout: 180_000,
  expect: { timeout: 15_000 },
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    ...devices["Pixel 7"],
    baseURL: BASE_URL,
    locale: "en-US",
    permissions: ["microphone"],
    trace: "retain-on-failure",
    launchOptions: {
      args: [
        "--use-fake-ui-for-media-stream",
        "--use-fake-device-for-media-stream",
        `--use-file-for-fake-audio-capture=${FAKE_MIC}`,
      ],
    },
  },
  projects: [{ name: "mobile-chromium" }],
  webServer: [
    {
      // fake murmur-asr + backend (AUTH_MODE=dev, mocked LLM) on a fresh, empty data directory
      command: "node start-backend.js",
      env: { E2E_API_PORT: API_PORT },
      url: `http://127.0.0.1:${API_PORT}/api/health`,
      reuseExistingServer: false,
      timeout: 600_000, // the first run builds the Docker image
    },
    {
      command: `npm run dev -- --host 127.0.0.1 --port ${WEB_PORT} --strictPort`,
      cwd: "../frontend",
      env: { VITE_API_TARGET: `http://127.0.0.1:${API_PORT}` },
      url: BASE_URL,
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
});
