import { Mic, Square } from "lucide-react";
import type { HTMLMotionProps } from "motion/react";
import * as m from "motion/react-m";
import { cx } from "../../lib/cx";

type RecordButtonProps = Omit<HTMLMotionProps<"button">, "children"> & {
  /** Accessible name, e.g. "Start recording" / "Stop recording". */
  label: string;
  recording?: boolean;
  /** "xl" is the hero size of the recorder page. */
  size?: "md" | "xl";
};

/** The brand centrepiece: aurora disc with a pulsing aura while recording. */
export function RecordButton({
  label,
  recording = false,
  size = "md",
  className,
  ...rest
}: RecordButtonProps) {
  return (
    <m.button
      type="button"
      aria-label={label}
      whileTap={{ scale: 0.94 }}
      whileHover={{ scale: 1.04 }}
      transition={{ duration: 0.15 }}
      className={cx(
        "relative grid place-items-center rounded-full bg-aurora text-on-primary",
        size === "xl" ? "size-36" : "size-18",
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
        <Square
          className={cx("relative fill-current", size === "xl" ? "size-10" : "size-6")}
          aria-hidden
        />
      ) : (
        <Mic className={cx("relative", size === "xl" ? "size-14" : "size-7")} aria-hidden />
      )}
    </m.button>
  );
}
