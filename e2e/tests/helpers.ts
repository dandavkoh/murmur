import { readFileSync } from "node:fs";
import path from "node:path";
import { type APIRequestContext, expect, type Page } from "@playwright/test";

export const AUDIO = path.resolve(__dirname, "../../backend/tests/fixtures/sample_speech.wav");
/** Texts the mocked LLM writes into every protocol (see e2e/stack.py). */
export const MOCK_SUMMARY = "The team greeted each other and agreed on the plan.";

/** Session cookie via the API; the page's context shares it. The UI login has its own test. */
export async function login(page: Page, user: "alice" | "bob"): Promise<void> {
  const res = await page.request.post("/api/auth/login", {
    data: { username: user, password: user },
  });
  expect(res.status()).toBe(200);
}

type Meeting = { id: string; status: string; duration_s: number | null; title: string };

export async function getMeeting(request: APIRequestContext, id: string): Promise<Meeting> {
  const res = await request.get(`/api/meetings/${id}`);
  expect(res.status()).toBe(200);
  return res.json();
}

export async function waitDone(request: APIRequestContext, id: string): Promise<Meeting> {
  await expect
    .poll(async () => (await getMeeting(request, id)).status, { timeout: 90_000, intervals: [500] })
    .toBe("done");
  return getMeeting(request, id);
}

/** A processed meeting through the public API (what scripts/upload.sh does). */
export async function uploadMeeting(request: APIRequestContext, title: string): Promise<string> {
  const created = await request.post("/api/meetings", {
    data: { source: "upload", title, mime: "audio/wav" },
  });
  expect(created.status()).toBe(201);
  const { id } = await created.json();
  const put = await request.put(`/api/meetings/${id}/parts/0/chunks/0`, {
    headers: { "Content-Type": "application/octet-stream" },
    data: readFileSync(AUDIO),
  });
  expect(put.ok()).toBe(true);
  expect((await request.post(`/api/meetings/${id}/finish`)).ok()).toBe(true);
  await waitDone(request, id);
  return id;
}

/** Recorder page: waits until the given number of seconds is really recorded. */
export async function recordFor(page: Page, seconds: number): Promise<void> {
  await expect(page.getByRole("status").filter({ hasText: /^Recording$/ })).toBeVisible();
  await page.waitForTimeout(seconds * 1000);
}

export async function stopRecording(page: Page): Promise<string> {
  await page.getByRole("button", { name: "Stop recording" }).click();
  await page.getByRole("button", { name: "Stop and process" }).click();
  await page.waitForURL(/\/m\/[^/]+$/, { timeout: 60_000 });
  return page.url().split("/m/")[1];
}
