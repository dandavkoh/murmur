import { cx } from "../../lib/cx";
import { speakerColor } from "../../lib/speaker-colors";

/** Round avatar showing the speaker label (A, B, …) in its deterministic palette colour. */
export function SpeakerBadge({ label, className }: { label: string; className?: string }) {
  return (
    <span
      aria-hidden
      className={cx(
        "inline-grid size-8 place-items-center rounded-full text-sm font-bold text-on-primary",
        className,
      )}
      style={{ backgroundColor: speakerColor(label) }}
    >
      {label.trim().charAt(0).toUpperCase()}
    </span>
  );
}
