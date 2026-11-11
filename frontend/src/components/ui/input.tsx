import { type ComponentProps, useId } from "react";
import { cx } from "../../lib/cx";

// ComponentProps includes `ref` (React 19: ref is a plain prop and reaches the <input> via ...rest).
type InputProps = Omit<ComponentProps<"input">, "children"> & {
  /** Always visible: every input needs a real label. */
  label: string;
  hint?: string;
  error?: string;
};

export function Input({ label, hint, error, id, className, ...rest }: InputProps) {
  const uid = useId();
  const inputId = id ?? uid;
  const noteId = `${inputId}-note`;
  const note = error ?? hint;
  return (
    // min-w-0: in a flex row the native <input>'s intrinsic width (~20ch) would push siblings out.
    <div className={cx("flex min-w-0 flex-col gap-1.5", className)}>
      <label htmlFor={inputId} className="text-sm font-medium">
        {label}
      </label>
      <input
        id={inputId}
        aria-invalid={error ? true : undefined}
        aria-describedby={note ? noteId : undefined}
        className={cx(
          "min-h-11 rounded-control border bg-surface-2 px-4 text-base text-text placeholder:text-muted transition-colors duration-200 hover:border-muted/60 focus-visible:border-primary focus-visible:outline-2 disabled:opacity-50",
          error ? "border-danger" : "border-border",
        )}
        {...rest}
      />
      {note && (
        <p id={noteId} className={cx("text-sm", error ? "text-danger" : "text-muted")}>
          {note}
        </p>
      )}
    </div>
  );
}
