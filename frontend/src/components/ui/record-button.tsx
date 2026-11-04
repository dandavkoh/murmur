import { Mic, Square } from "lucide-react";
import { type HTMLMotionProps, motion } from "motion/react";
import { cx } from "../../lib/cx";

type RecordButtonProps = Omit<HTMLMotionProps<"button">, "children"> & {
  /** Accessible name, e.g. "Start recording" / "Stop recording". */
  label: string;
  recording?: boolean;
};

/** The brand centrepiece: aurora disc with a pulsing aura while recording. */
export function RecordButton({ label, recording = false, className, ...rest }: RecordButtonProps) {
  return (
    <motion.button
      type="button"
      aria-label={label}
      aria-pressed={recording}
      whileTap={{ scale: 0.94 }}
      whileHover={{ scale: 1.04 }}
      transition={{ duration: 0.15 }}
      className={cx(
        "relative grid size-18 place-items-center rounded-full bg-aurora text-on-primary",
        recording ? "shadow-glow-warm" : "shadow-glow-accent",
        className,
      )}
      {...rest}
    >
      {recording && (
        <>
          <span
            aria-hidden
            className="absolute inset-0 animate-aura rounded-full bg-warm motion-reduce:hidden"
          />
          <span
            aria-hidden
            className="absolute inset-0 animate-aura rounded-full bg-accent [animation-delay:1s] motion-reduce:hidden"
          />
        </>
      )}
      {recording ? (
        <Square className="relative size-6 fill-current" aria-hidden />
      ) : (
        <Mic className="relative size-7" aria-hidden />
      )}
    </motion.button>
  );
}
