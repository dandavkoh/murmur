import type { LucideIcon } from "lucide-react";
import { motion } from "motion/react";
import { NavLink } from "react-router";
import { cx } from "../../lib/cx";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /** Raised aurora disc for the main action (record). */
  primary?: boolean;
}

/** Floating glass dock at the bottom: main actions stay within thumb reach. */
export function BottomNav({ items, ariaLabel }: { items: readonly NavItem[]; ariaLabel: string }) {
  return (
    <nav
      aria-label={ariaLabel}
      className="fixed inset-x-3 bottom-[max(0.75rem,env(safe-area-inset-bottom))] z-30 mx-auto max-w-md rounded-sheet border border-border bg-surface/75 px-2 shadow-sheet backdrop-blur-xl"
    >
      {/* Equal columns: the middle item sits exactly in the centre whatever the label widths. */}
      <ul
        className="grid items-end"
        style={{ gridTemplateColumns: `repeat(${items.length}, minmax(0, 1fr))` }}
      >
        {items.map(({ to, label, icon: Icon, primary }) => (
          <li key={to} className="flex justify-center">
            <NavLink
              to={to}
              end={to === "/"}
              className={cx(
                "group relative flex min-h-14 min-w-16 flex-col items-center gap-0.5 rounded-control text-xs font-medium text-muted transition-colors aria-[current=page]:text-text",
                primary ? "justify-end pb-[9px]" : "justify-center",
              )}
            >
              {({ isActive }) => (
                <>
                  {isActive && !primary && (
                    <motion.span
                      layoutId="nav-active"
                      aria-hidden
                      className="absolute inset-x-1 inset-y-1 rounded-control bg-surface-2"
                      transition={{ type: "spring", stiffness: 500, damping: 36 }}
                    />
                  )}
                  {primary ? (
                    <span
                      className={cx(
                        "relative -mt-8 mb-0.5 grid size-14 place-items-center rounded-full bg-aurora text-on-primary shadow-glow-accent transition-transform duration-150 group-active:scale-95",
                        isActive && "ring-2 ring-text/60 ring-offset-2 ring-offset-surface",
                      )}
                    >
                      <Icon className="size-6" aria-hidden />
                    </span>
                  ) : (
                    <Icon className="relative size-5" aria-hidden />
                  )}
                  <span className="relative">{label}</span>
                </>
              )}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  );
}
