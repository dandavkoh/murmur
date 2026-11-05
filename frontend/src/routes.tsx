import { createBrowserRouter } from "react-router";
import { Shell } from "./components/shell";
import { StubPage } from "./components/stub-page";
import { ME_KEY } from "./features/auth/auth";
import { LoginPage } from "./features/auth/login-page";
import { RequireAuth } from "./features/auth/require-auth";
import { MeetingDetailPage } from "./features/meeting-detail/detail-page";
import { MeetingsPage } from "./features/meetings/meetings-page";
import { RecordPage } from "./features/recorder/record-page";
import { SettingsPage } from "./features/settings/settings-page";
import { UploadPage } from "./features/upload/upload-page";
import { setUnauthorizedHandler } from "./lib/api";
import { queryClient } from "./lib/query-client";

// Each route is a stub until its feature phase (frontend04+) replaces it.
export const router = createBrowserRouter([
  { path: "/login", element: <LoginPage /> },
  {
    element: <RequireAuth />,
    children: [
      {
        element: <Shell />,
        children: [
          { path: "/", element: <MeetingsPage /> },
          { path: "/record", element: <RecordPage /> },
          { path: "/upload", element: <UploadPage /> },
          { path: "/m/:id", element: <MeetingDetailPage /> },
          { path: "/settings", element: <SettingsPage /> },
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
    ],
  },
]);

// A 401 on any API call: forget everything and go to /login. The "session expired"
// hint only shows if we were signed in before (not on a plain first visit).
setUnauthorizedHandler(() => {
  if (location.pathname === "/login") return;
  const wasSignedIn = queryClient.getQueryData(ME_KEY) !== undefined;
  queryClient.clear();
  void router.navigate("/login", { replace: true, state: wasSignedIn ? { expired: true } : null });
});
