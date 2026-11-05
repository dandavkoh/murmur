import { expect, test } from "@playwright/test";
import { login, MOCK_SUMMARY, recordFor, stopRecording, waitDone } from "./helpers";

test("reload during recording -> resume dialog -> complete audio", async ({ page }) => {
  await login(page, "alice");
  await page.goto("/record");
  await page.getByLabel("Title (optional)").fill("E2E resumed");
  await page.getByRole("button", { name: "Start recording" }).click();
  await recordFor(page, 12);

  await page.reload();
  const dialog = page.getByRole("dialog", { name: "Unfinished recording" });
  await expect(dialog).toContainText("E2E resumed");
  await dialog.getByRole("button", { name: "Continue recording (new section)" }).click();
  await expect(page).toHaveURL(/\/record$/);
  await recordFor(page, 12);
  const id = await stopRecording(page);
  await expect(page.getByText(MOCK_SUMMARY)).toBeVisible({ timeout: 90_000 });

  // Both sections reached the server; at most one 3 s timeslice is lost by design at the reload.
  for (const part of [0, 1]) {
    const res = await page.request.get(`/api/meetings/${id}/parts/${part}`);
    expect(res.status(), `part ${part}`).toBe(200);
    const info = await res.json();
    expect(info.bytes, `part ${part}`).toBeGreaterThan(0);
    expect(info.closed, `part ${part}`).toBe(true);
  }
  const meeting = await waitDone(page.request, id);
  expect(meeting.duration_s).toBeGreaterThan(12 + 12 - 3 - 2);
});
