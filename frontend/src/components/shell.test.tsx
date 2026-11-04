import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { vi } from "vitest";
import "../lib/i18n";
import { Shell } from "./shell";
import { StubPage } from "./stub-page";

it("renders the shell and shows backend reachability", async () => {
  vi.spyOn(globalThis, "fetch").mockImplementation(
    async () => new Response(JSON.stringify({ status: "ok" }), { status: 200 }),
  );
  const router = createMemoryRouter([
    { element: <Shell />, children: [{ path: "/", element: <StubPage titleKey="pages.home" /> }] },
  ]);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  expect(await screen.findByRole("heading", { name: "Your meetings" })).toBeInTheDocument();
  expect(await screen.findByRole("status")).toHaveTextContent("Backend: reachable");
});
