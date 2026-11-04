import { cx } from "../../lib/cx";

const BARS = [0.45, 0.8, 1, 0.65, 0.9, 0.5] as const;

/** The Murmur mark: aurora-coloured voice bars. Gentle idle motion when `animated`. */
export function WaveMark({
  className,
  animated = false,
}: {
  className?: string;
  animated?: boolean;
}) {
  return (
    <span aria-hidden className={cx("inline-flex items-center justify-center gap-[7%]", className)}>
      {BARS.map((h, i) => (
        <span
          // biome-ignore lint/suspicious/noArrayIndexKey: static decorative list
          key={i}
          className={cx("w-[9%] origin-center rounded-full bg-aurora", animated && "animate-bar")}
          style={{ height: `${h * 100}%`, animationDelay: `${i * 0.12}s` }}
        />
      ))}
    </span>
  );
}
