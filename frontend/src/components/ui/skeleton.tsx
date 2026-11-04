import { cx } from "../../lib/cx";

/** Placeholder block with a shimmer sweep; size it with className so layout does not jump on load. */
export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cx("shimmer rounded-control bg-surface-2", className)} />;
}
