/** Thin wrappers around the browser media APIs; kept apart so the controller stays readable. */

/** Preferred first: Opus in WebM (Chrome, Firefox, Android); MP4/AAC is what Safari offers. */
const MIME_CANDIDATES = ["audio/webm;codecs=opus", "audio/mp4", "audio/webm"];

export const pickMime = (): string | undefined =>
  typeof MediaRecorder === "undefined"
    ? undefined
    : MIME_CANDIDATES.find((m) => MediaRecorder.isTypeSupported(m));

/** Echo cancellation and noise suppression off: they smear voices and hurt speaker diarisation. */
export const openMic = (): Promise<MediaStream> =>
  navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: false, noiseSuppression: false },
  });

export const stopStream = (stream: MediaStream): void => {
  for (const track of stream.getTracks()) track.stop();
};

export interface LevelMeter {
  analyser: AnalyserNode;
  close: () => void;
}

/** Visualisation only; if Web Audio is unavailable the recording itself is unaffected. */
export function createLevelMeter(stream: MediaStream): LevelMeter | null {
  try {
    const ctx = new AudioContext();
    void ctx.resume();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    analyser.smoothingTimeConstant = 0.5;
    ctx.createMediaStreamSource(stream).connect(analyser); // not routed to the speakers: no feedback
    return { analyser, close: () => void ctx.close().catch(() => {}) };
  } catch {
    return null;
  }
}

/** Keeps the screen on; the browser drops the lock whenever the page is hidden, so ask again then. */
export function keepAwake(): () => void {
  let lock: WakeLockSentinel | null = null;
  let released = false;
  const acquire = async () => {
    try {
      lock = (await navigator.wakeLock?.request("screen")) ?? null;
    } catch {
      lock = null; // denied (e.g. battery saver): the recording goes on, only the screen may sleep
    }
  };
  const onVisible = () => {
    if (document.visibilityState === "visible" && !released) void acquire();
  };
  document.addEventListener("visibilitychange", onVisible);
  void acquire();
  return () => {
    released = true;
    document.removeEventListener("visibilitychange", onVisible);
    void lock?.release().catch(() => {});
  };
}

/** iPadOS reports itself as a Mac; touch points give it away. */
export const isIos = (): boolean =>
  /iP(hone|ad|od)/.test(navigator.userAgent) ||
  (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
