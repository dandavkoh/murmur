import { X } from "lucide-react";
import { AnimatePresence, useDragControls } from "motion/react";
import * as m from "motion/react-m";
import { type ReactNode, useCallback, useId } from "react";
import { useTranslation } from "react-i18next";
import { cx } from "../../lib/cx";

const EASE_OUT = [0.22, 1, 0.36, 1] as const;

/** Last focused element outside any dialog: where focus goes back to when the modal chain closes. */
let lastTrigger: HTMLElement | null = null;

interface ModalProps {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
}

type Placement = "bottom" | "center";

/**
 * Native <dialog> (focus trap, Esc, inert background) kept mounted by AnimatePresence
 * until its exit animation is done. The dialog fills the viewport; panel and backdrop are ours.
 */
function ModalBody({
  onClose,
  title,
  children,
  placement,
  description,
}: Omit<ModalProps, "open"> & { placement: Placement; description?: string }) {
  const { t } = useTranslation();
  const titleId = useId();
  const dragControls = useDragControls();
  const isSheet = placement === "bottom";

  // Stable ref callback: open as modal on mount, hand focus back to the opener on unmount.
  const attach = useCallback((el: HTMLDialogElement | null) => {
    if (!el) return;
    // A modal opened from inside another one (menu -> rename) must return focus to the original
    // trigger, not to the button of the dialog that is about to unmount.
    const active = document.activeElement as HTMLElement | null;
    if (active && !active.closest("dialog")) lastTrigger = active;
    const opener = lastTrigger;
    if (!el.open) el.showModal();
    // showModal() focuses the first control (the close button); React's autoFocus runs before the
    // dialog is open and does nothing, so inputs opt in with data-autofocus.
    el.querySelector<HTMLElement>("[data-autofocus]")?.focus();
    return () => {
      if (opener?.isConnected) opener.focus();
    };
  }, []);

  return (
    <m.dialog
      ref={attach}
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.2 }}
      className={cx(
        "fixed inset-0 m-0 h-dvh max-h-none w-dvw max-w-none overflow-hidden bg-transparent p-0 text-text",
        "flex justify-center",
        isSheet ? "items-end" : "items-center p-4",
      )}
    >
      <div
        aria-hidden
        className="absolute inset-0 bg-black/55 backdrop-blur-sm"
        onClick={onClose}
      />
      <m.div
        initial={isSheet ? { y: "100%" } : { opacity: 0, scale: 0.96, y: 8 }}
        animate={isSheet ? { y: 0 } : { opacity: 1, scale: 1, y: 0 }}
        exit={isSheet ? { y: "100%" } : { opacity: 0, scale: 0.98 }}
        transition={{ duration: 0.3, ease: EASE_OUT }}
        drag={isSheet ? "y" : false}
        dragControls={dragControls}
        dragListener={false}
        dragConstraints={{ top: 0, bottom: 0 }}
        dragElastic={{ top: 0, bottom: 0.5 }}
        onDragEnd={(_, info) => {
          if (info.offset.y > 100 || info.velocity.y > 500) onClose();
        }}
        className={cx(
          "relative flex max-h-[85dvh] w-full flex-col border border-border bg-surface",
          isSheet
            ? "max-w-lg rounded-t-sheet border-b-0 pb-[max(1rem,env(safe-area-inset-bottom))] shadow-sheet"
            : "max-w-sm rounded-card shadow-glow",
        )}
      >
        {isSheet && (
          <div
            onPointerDown={(e) => dragControls.start(e)}
            className="flex min-h-7 shrink-0 cursor-grab touch-none items-center justify-center"
          >
            <span className="h-1 w-10 rounded-full bg-border" />
          </div>
        )}
        <div className="flex items-start justify-between gap-3 px-5 pt-3">
          <div>
            <h2 id={titleId} className="font-display text-heading font-semibold">
              {title}
            </h2>
            {description && <p className="mt-1 text-sm text-muted">{description}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t("ui.close")}
            className="-mr-2 -mt-1 grid size-11 shrink-0 place-items-center rounded-full text-muted transition-colors hover:bg-surface-2 hover:text-text"
          >
            <X className="size-5" aria-hidden />
          </button>
        </div>
        <div className="overflow-y-auto px-5 pt-3 pb-1">{children}</div>
      </m.div>
    </m.dialog>
  );
}

/** Bottom sheet: swipe the handle down or press Esc to dismiss. */
export function Sheet({ open, ...rest }: ModalProps) {
  return <AnimatePresence>{open && <ModalBody placement="bottom" {...rest} />}</AnimatePresence>;
}

/** Centered confirmation dialog; `children` holds the actions. */
export function Dialog({ open, description, ...rest }: ModalProps & { description?: string }) {
  return (
    <AnimatePresence>
      {open && <ModalBody placement="center" description={description} {...rest} />}
    </AnimatePresence>
  );
}
