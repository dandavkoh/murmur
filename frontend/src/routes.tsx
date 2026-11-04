import { createBrowserRouter } from "react-router";
import { Shell } from "./components/shell";
import { StubPage } from "./components/stub-page";
import { setUnauthorizedHandler } from "./lib/api";

// Each route is a stub until its feature phase (frontend03+) replaces it.
export const router = createBrowserRouter([
  { path: "/login", element: <StubPage titleKey="pages.login" /> },
  {
    element: <Shell />,
    children: [
      { path: "/", element: <StubPage titleKey="pages.home" /> },
      { path: "/record", element: <StubPage titleKey="pages.record" /> },
      { path: "/upload", element: <StubPage titleKey="pages.upload" /> },
      { path: "/m/:id", element: <StubPage titleKey="pages.meeting" /> },
      { path: "/settings", element: <StubPage titleKey="pages.settings" /> },
      // Dev-only component gallery; the branch is dead code in production builds.
      ...(import.meta.env.DEV
        ? [
            {
              path: "/_ui",
              lazy: async () => ({
                Component: (await import("./features/ui-demo/ui-demo")).UiDemo,
              }),
            },
          ]
        : []),
      { path: "*", element: <StubPage titleKey="pages.notFound" /> },
    ],
  },
]);

setUnauthorizedHandler(() => {
  if (location.pathname !== "/login") void router.navigate("/login");
});
