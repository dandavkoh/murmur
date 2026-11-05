import { LoaderCircle } from "lucide-react";
import type { HTMLMotionProps } from "motion/react";
import * as m from "motion/react-m";
import type { ReactNode } from "react";
import { cx } from "../../lib/cx";

type Variant = "primary" | "ghost" | "danger";

const VARIANT: Record<Variant, string> = {
  primary:
    "bg-linear-to-br from-primary to-accent text-on-primary shadow-glow hover:brightness-110",
  ghost: "border border-border bg-surface-2/60 text-text hover:bg-surface-2",
  danger: "bg-danger text-on-primary hover:brightness-110",
};

export type ButtonProps = Omit<HTMLMotionProps<"button">, "children"> & {
  children?: ReactNode;
  variant?: Variant;
  size?: "md" | "lg";
  loading?: boolean;
};

export function Button({
  variant = "primary",
  size = "md",
  loading = false,
  disabled,
  className,
  children,
  ...rest
}: ButtonProps) {
  return (
    <m.button
      type="button"
      whileTap={{ scale: 0.97 }}
      transition={{ duration: 0.12 }}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cx(
        "inline-flex items-center justify-center gap-2 rounded-control font-semibold transition-[filter,background-color,opacity] duration-200 disabled:pointer-events-none disabled:opacity-50",
        size === "md" ? "min-h-11 px-5 text-sm" : "min-h-14 px-7 text-base",
        VARIANT[variant],
        className,
      )}
      {...rest}
    >
      {loading && <LoaderCircle className="size-4 animate-spin" aria-hidden />}
      {children}
    </m.button>
  );
}
