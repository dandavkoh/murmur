import { expect, test } from "@playwright/test";
import {
  AUDIO,
  getMeeting,
  login,
  MOCK_SUMMARY,
  recordFor,
  stopRecording,
  uploadMeeting,
  waitDone,
} from "./helpers";

test("login with a dev user", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/login/);
  await page.getByLabel("Username").fill("alice");
  await page.getByLabel("Password").fill("alice");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Your meetings" })).toBeVisible();
});

test("record 60 s, stop, wait for done, minutes visible", async ({ page }) => {
  await login(page, "alice");
  await page.goto("/record");
  await page.getByLabel("Title (optional)").fill("E2E recording");
  await page.getByRole("button", { name: "Start recording" }).click();
  await recordFor(page, 60);
  const id = await stopRecording(page);

  await expect(page.getByText(MOCK_SUMMARY)).toBeVisible({ timeout: 90_000 });
  const meeting = await waitDone(page.request, id);
  expect(meeting.title).toBe("E2E recording");
  expect(meeting.duration_s).toBeGreaterThan(55);
});

test("upload a file", async ({ page }) => {
  await login(page, "alice");
  await page.goto("/upload");
  await page.locator('input[type="file"]').setInputFiles(AUDIO);
  await page.getByLabel("Title").fill("E2E upload");
  await page.getByRole("button", { name: "Upload and process" }).click();
  await page.waitForURL(/\/m\/[^/]+$/, { timeout: 60_000 });
  await expect(page.getByText(MOCK_SUMMARY)).toBeVisible({ timeout: 90_000 });
});

test("rename a speaker, the name shows in the minutes", async ({ page }) => {
  await login(page, "alice");
  const id = await uploadMeeting(page.request, "E2E speakers");
  await page.goto(`/m/${id}?tab=speakers`);
  const name = page.getByLabel("Name", { exact: true }).first();
  await name.fill("Alice Example");
  await name.press("Enter");
  await expect(page.getByText("Name saved.")).toBeVisible();

  await page.getByRole("tab", { name: "Minutes" }).click();
  // the mocked task is owned by speaker A
  await expect(page.getByText("Alice Example").first()).toBeVisible();
});

test("download the PDF", async ({ page }) => {
  await login(page, "alice");
  const id = await uploadMeeting(page.request, "E2E pdf");
  await page.goto(`/m/${id}`);
  const link = page.getByRole("link", { name: "Open PDF" });
  await expect(link).toBeVisible();
  const res = await page.request.get((await link.getAttribute("href")) ?? "");
  expect(res.status()).toBe(200);
  expect(res.headers()["content-type"]).toContain("application/pdf");
  expect((await res.body()).subarray(0, 5).toString()).toBe("%PDF-");
});

test("delete a meeting", async ({ page }) => {
  await login(page, "alice");
  const id = await uploadMeeting(page.request, "E2E delete me");
  await page.goto("/");
  await page.getByRole("button", { name: "Actions for E2E delete me" }).click();
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await page.getByRole("dialog", { name: "Delete meeting?" }).getByRole("button", { name: "Delete", exact: true }).click();
  await expect(page.getByText("Meeting deleted.")).toBeVisible();
  await expect(page.getByText("E2E delete me")).toHaveCount(0);
  expect((await page.request.get(`/api/meetings/${id}`)).status()).toBe(404);
});
