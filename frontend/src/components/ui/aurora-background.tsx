/** Slow drifting colour fields behind the app. Radial gradients (no blur filter) moved by transform only. */
export function AuroraBackground() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
      <div className="absolute -top-[30%] -left-[25%] size-[85vmax] animate-aurora-a rounded-full bg-[radial-gradient(closest-side,var(--color-primary),transparent)] opacity-25 will-change-transform dark:opacity-40" />
      <div className="absolute top-[10%] -right-[35%] size-[75vmax] animate-aurora-b rounded-full bg-[radial-gradient(closest-side,var(--color-accent),transparent)] opacity-15 will-change-transform dark:opacity-25" />
      <div className="absolute -bottom-[40%] left-[5%] size-[80vmax] animate-aurora-a rounded-full bg-[radial-gradient(closest-side,var(--color-warm),transparent)] opacity-15 will-change-transform [animation-direction:alternate-reverse] dark:opacity-20" />
    </div>
  );
}
