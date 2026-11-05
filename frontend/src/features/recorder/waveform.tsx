import { useEffect, useRef } from "react";

const BARS = 56;
const SAMPLE_MS = 55; // one new bar per tick: a steady scroll, independent of the frame rate
const REDUCED_FRAME_MS = 250;

interface WaveformProps {
  analyser: AnalyserNode | null;
  /** Bars move only while true (recording, not paused). */
  active: boolean;
  /** Smoothed loudness 0..1 on every frame, for effects outside the canvas (the button aura). */
  onLevel?: (level: number) => void;
  className?: string;
}

const rms = (buf: Uint8Array): number => {
  let sum = 0;
  for (const v of buf) sum += ((v - 128) / 128) ** 2;
  return Math.sqrt(sum / buf.length);
};

/** Voice-memo style level history on a canvas, drawn with the aurora gradient. Decorative: aria-hidden. */
export function Waveform({ analyser, active, onLevel, className }: WaveformProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const onLevelRef = useRef(onLevel);
  onLevelRef.current = onLevel;
  // Survives pause/resume, so the bars stay on screen while paused.
  const historyRef = useRef(new Float32Array(BARS));

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const history = historyRef.current;
    const samples = analyser ? new Uint8Array(analyser.fftSize) : null;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const css = getComputedStyle(canvas);
    const colors = ["--color-primary", "--color-accent", "--color-warm"].map((v) =>
      css.getPropertyValue(v).trim(),
    );
    let raf = 0;
    let lastSample = 0;
    let lastDraw = 0;
    let level = 0;

    const draw = () => {
      const dpr = window.devicePixelRatio || 1;
      const w = canvas.clientWidth * dpr;
      const h = canvas.clientHeight * dpr;
      if (canvas.width !== w || canvas.height !== h) {
        canvas.width = w;
        canvas.height = h;
      }
      ctx.clearRect(0, 0, w, h);
      const gradient = ctx.createLinearGradient(0, 0, w, 0);
      for (const [i, c] of colors.entries()) gradient.addColorStop(i / (colors.length - 1), c);
      ctx.fillStyle = gradient;
      const slot = w / BARS;
      const barW = slot * 0.62;
      for (let i = 0; i < BARS; i++) {
        const bar = Math.max(h * 0.04, (history[i] ?? 0) * h);
        ctx.beginPath();
        ctx.roundRect(i * slot + (slot - barW) / 2, (h - bar) / 2, barW, bar, barW / 2);
        ctx.fill();
      }
    };

    const frame = (now: number) => {
      raf = requestAnimationFrame(frame);
      if (reduced && now - lastDraw < REDUCED_FRAME_MS) return;
      lastDraw = now;
      if (analyser && samples && active) {
        analyser.getByteTimeDomainData(samples);
        // Speech sits around 0.05..0.3 RMS: scale it into the visible range.
        const target = Math.min(1, rms(samples) * 3.2);
        level += (target - level) * 0.35;
        onLevelRef.current?.(level);
        if (now - lastSample >= SAMPLE_MS) {
          lastSample = now;
          history.copyWithin(0, 1);
          history[BARS - 1] = level;
        }
      }
      draw();
    };

    draw();
    if (active && analyser) raf = requestAnimationFrame(frame);
    return () => {
      cancelAnimationFrame(raf);
      onLevelRef.current?.(0);
    };
  }, [analyser, active]);

  return <canvas ref={canvasRef} aria-hidden className={className} />;
}
