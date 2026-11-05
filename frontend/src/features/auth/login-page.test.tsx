import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { vi } from "vitest";
import "../../lib/i18n";
import { LoginPage } from "./login-page";

const json = (body: unknown, status: number) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** /auth/me is always 401 (signed out); /auth/login answers with `login`. */
function mockBackend(login: () => Response | Promise<Response>) {
  return vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async (input) =>
      String(input).endsWith("/auth/login")
        ? login()
        : json({ detail: { code: "session_invalid", message: "x" } }, 401),
    );
}

function renderLogin() {
  const router = createMemoryRouter(
    [
      { path: "/login", element: <LoginPage /> },
      { path: "/", element: <p>home</p> },
    ],
    { initialEntries: ["/login"] },
  );
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

async function submit(name: string, pw: string) {
  fireEvent.change(await screen.findByLabelText("Username"), { target: { value: name } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: pw } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

describe("LoginPage", () => {
  afterEach(() => vi.restoreAllMocks());

  it("strips the domain from MANNER\\user and signs in", async () => {
    const fetchMock = mockBackend(() =>
      json({ username: "alice", display_name: "Alice", email: null }, 200),
    );
    renderLogin();
    await submit("MANNER\\alice", "secret");

    expect(await screen.findByText("home")).toBeInTheDocument();
    const call = fetchMock.mock.calls.find(([url]) => String(url).endsWith("/auth/login"));
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ username: "alice", password: "secret" });
  });

  it.each([
    ["invalid_credentials", 401, /Username or password is wrong/],
    ["too_many_attempts", 429, /Too many failed attempts/],
    ["directory_unavailable", 503, /sign-in service is not available/],
  ])("explains %s", async (code, status, text) => {
    mockBackend(() => json({ detail: { code, message: "de" } }, status));
    renderLogin();
    await submit("alice", "wrong");

    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    expect(screen.getByLabelText("Password")).toHaveValue("");
  });

  it("explains an unreachable server", async () => {
    mockBackend(() => Promise.reject(new TypeError("fetch failed")));
    renderLogin();
    await submit("alice", "pw");

    expect(await screen.findByRole("alert")).toHaveTextContent(/server cannot be reached/);
  });
});
