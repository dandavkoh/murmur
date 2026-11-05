import type { HTMLMotionProps } from "motion/react";
import * as m from "motion/react-m";
import { cx } from "../../lib/cx";

type CardProps = HTMLMotionProps<"div"> & {
  /** `aurora` draws a gradient hairline border for highlighted content. */
  variant?: "default" | "aurora";
  /** Adds hover lift and press feedback; wrap in a link or button for the actual action. */
  interactive?: boolean;
};

export function Card({ variant = "default", interactive, className, ...rest }: CardProps) {
  return (
    <m.div
      whileHover={interactive ? { y: -2 } : undefined}
      whileTap={interactive ? { scale: 0.98 } : undefined}
      transition={{ duration: 0.15 }}
      className={cx(
        "rounded-card p-4 shadow-card",
        variant === "aurora" ? "aurora-border" : "border border-border bg-surface",
        interactive && "transition-shadow hover:shadow-glow",
        className,
      )}
      {...rest}
    />
  );
}
