import { execFile } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { promisify } from "node:util";
import { expect, test } from "@playwright/test";
import { AUDIO, login, MOCK_SUMMARY, uploadMeeting } from "./helpers";

const run = promisify(execFile);
const UPLOAD_SH = path.resolve(__dirname, "../../scripts/upload.sh");
// Git Bash on Windows; plain `bash` could resolve to WSL there. Override with E2E_BASH.
const GIT_BASH = "C:\Program Files\Git\bin\bash.exe";
const BASH =
  process.env.E2E_BASH ?? (process.platform === "win32" && existsSync(GIT_BASH) ? GIT_BASH : "bash");

test("user B opening a meeting URL of user A gets 'not found'", async ({ browser, baseURL }) => {
  const alice = await browser.newPage({ baseURL });
  await login(alice, "alice");
  const id = await uploadMeeting(alice.request, "E2E secret of alice");

  const bob = await (await browser.newContext({ baseURL, locale: "en-US" })).newPage();
  await login(bob, "bob");
  await bob.goto(`/m/${id}`);
  await expect(bob.getByText("Meeting not found").first()).toBeVisible();
  await expect(bob.getByText("E2E secret of alice")).toHaveCount(0);
  await expect(bob.getByText(MOCK_SUMMARY)).toHaveCount(0);
  for (const sub of ["", "/summary", "/summary.pdf", "/transcript", "/speakers"]) {
    expect((await bob.request.get(`/api/meetings/${id}${sub}`)).status(), sub).toBe(404);
  }
  await bob.goto("/");
  await expect(bob.getByText("No meetings yet")).toBeVisible();
});

test("headless client: token from the UI, upload.sh, revoke -> 401", async ({ page, baseURL }) => {
  await login(page, "alice");
  await page.goto("/settings");
  await page.getByLabel("Name of the new token").fill("E2E room mic");
  await page.getByRole("button", { name: "Create token" }).click();
  const token = await page.getByLabel("Token", { exact: true }).inputValue();
  expect(token).toMatch(/^mur_/);
  await page.getByRole("button", { name: "Done" }).click();

  const upload = () =>
    run(BASH, [UPLOAD_SH, AUDIO, "E2E headless"], {
      env: { ...process.env, MURMUR_URL: baseURL, MURMUR_TOKEN: token, POLL_SECONDS: "1" },
      timeout: 120_000,
    });
  const { stdout } = await upload();
  expect(JSON.parse(stdout).content.summary).toBe(MOCK_SUMMARY);

  await page.goto("/");
  await expect(page.getByText("E2E headless")).toBeVisible();

  await page.goto("/settings");
  await page.getByRole("button", { name: "Revoke E2E room mic" }).click();
  await page.getByRole("dialog", { name: "Revoke token?" }).getByRole("button", { name: "Revoke" }).click();
  await expect(page.getByText("Token revoked.")).toBeVisible();

  const failed = await upload().then(
    () => null,
    (e: { stderr: string }) => e,
  );
  expect(failed?.stderr).toContain("401");
});
