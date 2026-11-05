import { createBrowserRouter } from "react-router";
import { Shell } from "./components/shell";
import { StubPage } from "./components/stub-page";
import { ME_KEY, meQuery } from "./features/auth/auth";
import { RequireAuth } from "./features/auth/require-auth";
import { meetingQuery } from "./features/meetings/meetings";
import { setUnauthorizedHandler } from "./lib/api";
import { queryClient } from "./lib/query-client";

// One chunk per page; the service worker precaches all of them, so lazy routes also open offline.
export const router = createBrowserRouter([
  {
    path: "/login",
    lazy: async () => ({ Component: (await import("./features/auth/login-page")).LoginPage }),
  },
  {
    element: <RequireAuth />,
    children: [
      {
        element: <Shell />,
        children: [
          {
            path: "/",
            lazy: async () => ({
              Component: (await import("./features/meetings/meetings-page")).MeetingsPage,
            }),
          },
          {
            path: "/record",
            lazy: async () => ({
              Component: (await import("./features/recorder/record-page")).RecordPage,
            }),
          },
          {
            path: "/upload",
            lazy: async () => ({
              Component: (await import("./features/upload/upload-page")).UploadPage,
            }),
          },
          {
            path: "/m/:id",
            // Start the meeting request together with the page chunk instead of after it.
            loader: ({ params }) => {
              if (params.id) void queryClient.prefetchQuery(meetingQuery(params.id));
              return null;
            },
            lazy: async () => ({
              Component: (await import("./features/meeting-detail/detail-page")).MeetingDetailPage,
            }),
          },
          {
            path: "/settings",
            lazy: async () => ({
              Component: (await import("./features/settings/settings-page")).SettingsPage,
            }),
          },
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

// Ask for the session right away, in parallel with the route chunk and the language catalog.
void queryClient.prefetchQuery(meQuery);
