import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";
import { ToastProvider } from "../../components/ui/toast";
import i18n, { setLanguage } from "../../lib/i18n";
import { ApiTokens } from "./api-tokens";

const SECRET = "mur_abcd1234_plaintext-secret";
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

beforeAll(() => {
  // jsdom has no <dialog> modal support.
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
    this.open = true;
  };
});

it("shows a new token's plaintext once, copies it and forgets it after Done", async () => {
  const tokens: object[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (_input, init) => {
    if (init?.method === "POST") {
      const row = {
        id: 1,
        name: "Room 2",
        prefix: "mur_abcd",
        created_at: "2026-11-05T10:00:00Z",
        expires_at: "2027-11-05T10:00:00Z",
        last_used_at: null,
      };
      tokens.push(row);
      return json({ ...row, token: SECRET }, 201);
    }
    return json(tokens);
  });
  const writeText = vi.fn(async () => {});
  Object.assign(navigator, { clipboard: { writeText } });

  render(
    <QueryClientProvider client={new QueryClient()}>
      <ToastProvider>
        <ApiTokens />
      </ToastProvider>
    </QueryClientProvider>,
  );
  expect(await screen.findByText("No tokens yet.")).toBeInTheDocument();

  fireEvent.change(screen.getByLabelText("Name of the new token"), {
    target: { value: " Room 2 " },
  });
  fireEvent.click(screen.getByRole("button", { name: "Create token" }));

  expect(await screen.findByDisplayValue(SECRET)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Copy" }));
  await waitFor(() => expect(writeText).toHaveBeenCalledWith(SECRET));

  fireEvent.click(screen.getByRole("button", { name: "Done" }));
  await waitFor(() => expect(screen.queryByDisplayValue(SECRET)).not.toBeInTheDocument());
  // The list shows only the prefix, never the secret.
  expect(await screen.findByText("mur_abcd…")).toBeInTheDocument();
  expect(document.body.textContent).not.toContain(SECRET);
});

it("loads the German catalog on demand and returns to the browser language on auto", async () => {
  await setLanguage("de");
  expect(i18n.t("tokens.create")).toBe("Token erstellen");
  expect(document.documentElement.lang).toBe("de");
  await setLanguage("auto");
  expect(i18n.language).toBe("en");
});
