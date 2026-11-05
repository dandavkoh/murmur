/**
 * Cross-tab ownership of a recording (Web Locks API). Two tabs working on the same chunks would
 * overwrite each other's IndexedDB keys and race on the server's `next_seq`.
 *
 * Resolves with a release function if this tab now owns `name`, or null if another tab does.
 * The lock disappears with the tab, so a crashed tab never blocks its recording for good.
 * Browsers without Web Locks (very old Safari) get no protection: ownership is assumed.
 */
export function tryHold(name: string): Promise<(() => void) | null> {
  if (!navigator.locks) return Promise.resolve(() => {});
  return new Promise((resolve) => {
    void navigator.locks.request(name, { ifAvailable: true }, (lock) => {
      if (!lock) {
        resolve(null);
        return;
      }
      // Keeps the lock until `release` is called.
      return new Promise<void>((release) => resolve(() => release()));
    });
  });
}
