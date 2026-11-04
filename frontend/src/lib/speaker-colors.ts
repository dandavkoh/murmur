const PALETTE_SIZE = 8;

/** Deterministic palette slot (1-based) for a speaker label: A → 1, B → 2, … wraps after 8. */
export function speakerSlot(label: string): number {
  const first = label.trim().toUpperCase().charCodeAt(0);
  const index = Number.isNaN(first) ? 0 : first - 65;
  return (((index % PALETTE_SIZE) + PALETTE_SIZE) % PALETTE_SIZE) + 1;
}

export const speakerColor = (label: string) => `var(--color-speaker-${speakerSlot(label)})`;
