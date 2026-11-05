import { byUploadOrder, type ChunkKey, type ChunkStore } from "./chunk-store";

/**
 * Chunk uploader (architecture.md §4 chunk protocol). Pure TypeScript, no React.
 *
 * Invariants:
 * - a chunk is in the store before it is queued, and deleted only after the server said 200;
 * - chunks go out strictly one at a time in (part, seq) order, as the server requires;
 * - nothing is ever dropped on errors: failures retry (network, 5xx, 408, 429) or stall the
 *   queue with the data still stored (401, other 4xx, an unfillable gap).
 */

export type UploadState = "idle" | "uploading" | "offline" | "retrying" | "stalled";
/** auth = session expired, rejected = server refuses the chunk, gap = server misses earlier chunks. */
export type StallReason = "auth" | "rejected" | "gap";

export interface UploadStatus {
  pending: number;
  state: UploadState;
  stall?: StallReason;
}

export class StalledError extends Error {
  constructor(readonly reason: StallReason) {
    super(`upload stalled: ${reason}`);
  }
}

export interface UploaderDeps {
  store: ChunkStore;
  fetch?: typeof fetch;
  /** Resolves after `ms`, or early when the signal aborts. */
  sleep?: (ms: number, signal: AbortSignal) => Promise<void>;
  isOnline?: () => boolean;
  /** Resolves when the browser reports "online" (or after a probe interval: `navigator.onLine` can lie). */
  waitOnline?: (signal: AbortSignal) => Promise<void>;
}

const BACKOFF_BASE_MS = 1_000;
const BACKOFF_MAX_MS = 30_000;
const OFFLINE_PROBE_MS = 10_000;
/** A hung connection (captive portal, dead socket) must not block the queue forever. */
const REQUEST_TIMEOUT_MS = 60_000;

/** 1 s, 2 s, 4 s … capped at 30 s. ponytail: no jitter, a single user's devices will not stampede. */
export const backoffMs = (attempt: number) =>
  Math.min(BACKOFF_BASE_MS * 2 ** Math.max(0, attempt - 1), BACKOFF_MAX_MS);

const defaultSleep = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    const timer = setTimeout(done, ms);
    signal.addEventListener("abort", done, { once: true });
    function done() {
      clearTimeout(timer);
      signal.removeEventListener("abort", done);
      resolve();
    }
  });

const defaultWaitOnline = (signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    const timer = setTimeout(done, OFFLINE_PROBE_MS);
    window.addEventListener("online", done, { once: true });
    signal.addEventListener("abort", done, { once: true });
    function done() {
      clearTimeout(timer);
      window.removeEventListener("online", done);
      signal.removeEventListener("abort", done);
      resolve();
    }
  });

const RETRYABLE = (status: number) => status === 408 || status === 429 || status >= 500;

export class Uploader {
  private queue: ChunkKey[];
  private running = false;
  private closed = false;
  private stall: StallReason | undefined;
  private state: UploadState = "idle";
  private status: UploadStatus;
  private readonly abort = new AbortController();
  private readonly listeners = new Set<(s: UploadStatus) => void>();
  private readonly waiters: { resolve: () => void; reject: (e: StalledError) => void }[] = [];
  private readonly fetchFn: typeof fetch;
  private readonly sleep: NonNullable<UploaderDeps["sleep"]>;
  private readonly isOnline: () => boolean;
  private readonly waitOnline: NonNullable<UploaderDeps["waitOnline"]>;

  private constructor(
    readonly meetingId: string,
    private readonly deps: UploaderDeps,
    stored: ChunkKey[],
  ) {
    this.queue = stored;
    this.fetchFn = deps.fetch ?? ((...a) => fetch(...a));
    this.sleep = deps.sleep ?? defaultSleep;
    this.isOnline = deps.isOnline ?? (() => navigator.onLine);
    this.waitOnline = deps.waitOnline ?? defaultWaitOnline;
    this.status = this.makeStatus();
  }

  /** Picks up chunks a previous page load left in the store and starts uploading them. */
  static async create(meetingId: string, deps: UploaderDeps): Promise<Uploader> {
    const u = new Uploader(meetingId, deps, await deps.store.listChunks(meetingId));
    u.kick();
    return u;
  }

  getStatus = (): UploadStatus => this.status;

  subscribe = (fn: (s: UploadStatus) => void): (() => void) => {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  };

  /** Persists the chunk first; only then is it queued. Rejects if it could not be stored. */
  async enqueue(part: number, seq: number, data: Blob): Promise<void> {
    const key: ChunkKey = { meetingId: this.meetingId, part, seq };
    await this.deps.store.putChunk(key, data);
    this.queue = [...this.queue, key].sort(byUploadOrder);
    this.emit();
    this.kick();
  }

  /** Resolves once everything is uploaded; rejects with `StalledError` while the queue is stalled. */
  idle(): Promise<void> {
    if (this.stall) return Promise.reject(new StalledError(this.stall));
    if (this.queue.length === 0 && !this.running) return Promise.resolve();
    return new Promise((resolve, reject) => this.waiters.push({ resolve, reject }));
  }

  /** Try again after a stall (e.g. the user signed in again). */
  retry(): void {
    this.stall = undefined;
    this.kick();
  }

  /** Stops the loop; stored chunks stay for the next page load. */
  close(): void {
    this.closed = true;
    this.abort.abort();
    for (const w of this.waiters.splice(0)) w.reject(new StalledError("rejected"));
  }

  // -- internals --

  private makeStatus(): UploadStatus {
    return { pending: this.queue.length, state: this.state, stall: this.stall };
  }

  private emit(): void {
    this.status = this.makeStatus();
    for (const fn of this.listeners) fn(this.status);
  }

  private setState(state: UploadState): void {
    if (state === this.state) return;
    this.state = state;
    this.emit();
  }

  private kick(): void {
    if (this.running || this.closed || this.stall) return;
    this.running = true;
    void this.drain().finally(() => {
      this.running = false;
      this.settle();
      // An enqueue that landed after the loop's last check must not wait for the next chunk.
      if (this.queue.length > 0) this.kick();
    });
  }

  private settle(): void {
    const waiters = this.waiters.splice(0);
    if (this.stall) {
      for (const w of waiters) w.reject(new StalledError(this.stall));
    } else if (this.queue.length === 0) {
      for (const w of waiters) w.resolve();
    } else {
      this.waiters.push(...waiters);
    }
  }

  private async drain(): Promise<void> {
    let attempt = 0;
    const signal = this.abort.signal;
    while (!this.closed && !this.stall && this.queue.length > 0) {
      try {
        if (!this.isOnline()) {
          this.setState("offline");
          await this.waitOnline(signal);
          continue; // try even if still "offline": navigator.onLine can be wrong
        }
        const key = this.queue[0];
        if (!key) break;
        const data = await this.deps.store.getChunk(key);
        if (!data) {
          // Evicted or unreadable: we cannot tell whether the server has it, so never skip silently.
          this.stallWith("gap");
          break;
        }
        this.setState(attempt > 0 ? "retrying" : "uploading");
        const timeout = new AbortController();
        const timer = setTimeout(() => timeout.abort(), REQUEST_TIMEOUT_MS);
        const stop = () => timeout.abort();
        signal.addEventListener("abort", stop, { once: true });
        let res: Response;
        try {
          res = await this.fetchFn(
            `/api/meetings/${key.meetingId}/parts/${key.part}/chunks/${key.seq}`,
            {
              method: "PUT",
              body: data,
              credentials: "same-origin",
              headers: { "Content-Type": "application/octet-stream" },
              signal: timeout.signal,
            },
          );
        } finally {
          clearTimeout(timer);
          signal.removeEventListener("abort", stop);
        }
        if (res.ok) {
          await this.deps.store.deleteChunk(key); // only now, after the server's 200
          this.shift(key);
          attempt = 0;
        } else if (res.status === 409) {
          if (!(await this.handleConflict(key, res))) this.stallWith("rejected");
        } else if (res.status === 401) {
          this.stallWith("auth");
        } else if (RETRYABLE(res.status)) {
          await this.sleep(backoffMs(++attempt), signal);
        } else {
          this.stallWith("rejected");
        }
      } catch {
        // Network error or a failing store: the chunk stays where it is, try again.
        if (this.closed) break;
        await this.sleep(backoffMs(++attempt), signal);
      }
    }
    if (!this.stall) this.setState(this.queue.length > 0 ? this.state : "idle");
  }

  /**
   * 409 `chunk_out_of_order` carries the server's `next_seq`. Chunks of that part below it are
   * already stored there and can go. If the head of the queue is still not `next_seq`, the server
   * misses chunks we no longer have: stall (data stays) instead of looping. Returns false for any
   * other 409 (meeting closed, part closed), which is a rejection.
   */
  private async handleConflict(key: ChunkKey, res: Response): Promise<boolean> {
    const detail = (await res.json().catch(() => null))?.detail;
    if (detail?.code !== "chunk_out_of_order" || typeof detail.next_seq !== "number") return false;
    const acked = this.queue.filter((k) => k.part === key.part && k.seq < detail.next_seq);
    for (const k of acked) {
      await this.deps.store.deleteChunk(k);
      this.shift(k);
    }
    const head = this.queue[0];
    // head === key: the server answered 409 for exactly the chunk it says it expects; do not spin.
    if (head?.part === key.part && (head === key || head.seq !== detail.next_seq)) {
      this.stallWith("gap");
    }
    return true;
  }

  private shift(key: ChunkKey): void {
    this.queue = this.queue.filter((k) => byUploadOrder(k, key) !== 0);
    this.emit();
  }

  private stallWith(reason: StallReason): void {
    this.stall = reason;
    this.state = "stalled";
    this.emit();
  }
}
