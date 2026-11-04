import { type ReactNode, useId } from "react";
import { cx } from "../../lib/cx";

/**
 * Aurora progress ring. `value` is 0..1; omit it for an indeterminate spinner.
 * ponytail: animates stroke-dashoffset (not compositor-only); fine for one small SVG, switch to a conic mask if many rings appear in lists.
 */
export function ProgressRing({
  value,
  label,
  size = 64,
  stroke = 6,
  className,
  children,
}: {
  value?: number;
  /** Accessible name; required because the ring itself has no text. */
  label: string;
  size?: number;
  stroke?: number;
  className?: string;
  children?: ReactNode;
}) {
  const gradientId = useId().replaceAll(":", "");
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const indeterminate = value === undefined;
  const clamped = Math.min(1, Math.max(0, value ?? 0.28));

  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={indeterminate ? undefined : Math.round(clamped * 100)}
      className={cx("relative inline-grid place-items-center", className)}
      style={{ width: size, height: size }}
    >
      <svg
        width={size}
        height={size}
        aria-hidden
        className={cx("-rotate-90", indeterminate && "animate-spin [animation-duration:1.2s]")}
      >
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="var(--color-primary)" />
            <stop offset="0.55" stopColor="var(--color-accent)" />
            <stop offset="1" stopColor="var(--color-warm)" />
          </linearGradient>
        </defs>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="var(--color-border)"
          strokeWidth={stroke}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={`url(#${gradientId})`}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={circumference * (1 - clamped)}
          style={{ transition: "stroke-dashoffset 0.6s cubic-bezier(0.22, 1, 0.36, 1)" }}
        />
      </svg>
      {children && (
        <span className="absolute inset-0 grid place-items-center text-xs font-semibold tabular-nums">
          {children}
        </span>
      )}
    </div>
  );
}
