import { QueryClientProvider } from "@tanstack/react-query";
import { LazyMotion, MotionConfig } from "motion/react";
import { RouterProvider } from "react-router";
import { ToastProvider } from "./components/ui/toast";
import { queryClient } from "./lib/query-client";
import { router } from "./routes";

// Animation features arrive in their own chunk after first paint; `m.*` components render statically until then.
const loadMotionFeatures = () => import("./lib/motion-features").then((mod) => mod.default);

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      {/* "user": slides and scales are skipped under prefers-reduced-motion, opacity fades stay. */}
      <LazyMotion features={loadMotionFeatures} strict>
        <MotionConfig reducedMotion="user">
          <ToastProvider>
            <RouterProvider router={router} />
          </ToastProvider>
        </MotionConfig>
      </LazyMotion>
    </QueryClientProvider>
  );
}
