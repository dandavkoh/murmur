import { useEffect } from "react";
import { ResumeDialog } from "./resume-dialog";
import { useRecorder } from "./use-recorder";

/**
 * Mounted once in the app shell: finds unfinished recordings after a reload (and shows the
 * resume dialog), and warns before the tab is closed while a recording or an upload is running.
 */
export function RecorderGuard() {
  const { state, controller } = useRecorder();

  useEffect(() => {
    void controller.init();
  }, [controller]);

  const unsent = Object.values(state.uploads).some((u) => u.pending > 0);
  const guarded = state.phase !== "idle" || unsent;
  useEffect(() => {
    if (!guarded) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault(); // the browser shows its own text
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [guarded]);

  return <ResumeDialog />;
}
