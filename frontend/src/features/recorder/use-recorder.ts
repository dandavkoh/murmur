import { useEffect, useState, useSyncExternalStore } from "react";
import {
  elapsedMs,
  type RecorderController,
  type RecorderSnapshot,
  recorderController,
} from "./recorder-controller";

export function useRecorder(): { state: RecorderSnapshot; controller: RecorderController } {
  const state = useSyncExternalStore(recorderController.subscribe, recorderController.getSnapshot);
  return { state, controller: recorderController };
}

/** Elapsed recording time in ms, re-rendered a few times per second while the clock runs. */
export function useElapsedMs(state: Pick<RecorderSnapshot, "baseMs" | "runningSince">): number {
  const [, tick] = useState(0);
  const running = state.runningSince !== null;
  useEffect(() => {
    if (!running) return;
    const id = setInterval(() => tick((n) => n + 1), 250);
    return () => clearInterval(id);
  }, [running]);
  return elapsedMs(state);
}
