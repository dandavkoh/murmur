import { motion } from "motion/react";
import type { ReactNode } from "react";
import { cx } from "../../lib/cx";
import { WaveMark } from "./wave-mark";

export function EmptyState({
  title,
  description,
  action,
  icon,
  className,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
  /** Defaults to the animated Murmur mark. */
  icon?: ReactNode;
  className?: string;
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25, ease: "easeOut" }}
      className={cx("flex flex-col items-center gap-4 px-6 py-12 text-center", className)}
    >
      <div className="relative grid size-28 place-items-center">
        <span className="absolute inset-0 rounded-full bg-aurora opacity-20 blur-2xl" aria-hidden />
        <span
          className="absolute inset-2 rounded-full border border-border bg-surface/80 shadow-glow"
          aria-hidden
        />
        <div className="relative grid size-14 place-items-center">
          {icon ?? <WaveMark animated className="h-10 w-14" />}
        </div>
      </div>
      <div className="max-w-xs space-y-1.5">
        <h2 className="font-display text-title font-bold">{title}</h2>
        {description && <p className="text-muted">{description}</p>}
      </div>
      {action}
    </motion.div>
  );
}
