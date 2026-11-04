import type { ReactNode } from "react";
import { WaveMark } from "./wave-mark";

export function Wordmark() {
  return (
    <span className="inline-flex items-center gap-2.5">
      <WaveMark className="h-5 w-7" />
      <span className="text-aurora font-display text-xl font-extrabold tracking-tight">Murmur</span>
    </span>
  );
}

/** Sticky glass top bar. Pages own their <h1>; `title` is the persistent brand slot. */
export function AppBar({
  title,
  leading,
  trailing,
}: {
  title?: ReactNode;
  leading?: ReactNode;
  trailing?: ReactNode;
}) {
  return (
    <header className="sticky top-0 z-20 border-b border-border/60 bg-bg/70 pt-[env(safe-area-inset-top)] backdrop-blur-xl">
      <div className="mx-auto flex h-14 max-w-2xl items-center gap-2 px-4">
        {leading}
        <div className="flex-1">{title ?? <Wordmark />}</div>
        {trailing}
      </div>
    </header>
  );
}
