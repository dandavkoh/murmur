import { describe, expect, it, vi } from "vitest";
import { byUploadOrder, type ChunkKey, type ChunkStore } from "./chunk-store";
import { backoffMs, StalledError, Uploader } from "./uploader";

const id = (k: ChunkKey) => `${k.meetingId}/${k.part}/${k.seq}`;

function memoryStore(): ChunkStore & { keys: () => string[] } {
  const m = new Map<string, { key: ChunkKey; data: Blob }>();
  return {
    putChunk: async (key, data) => void m.set(id(key), { key, data }),
    getChunk: async (key) => m.get(id(key))?.data,
    deleteChunk: async (key) => void m.delete(id(key)),
    listChunks: async (meetingId) =>
      [...m.values()]
        .map((v) => v.key)
        .filter((k) => k.meetingId === meetingId)
        .sort(byUploadOrder),
    keys: () => [...m.keys()],
  };
}

const ok = () => new Response('{"next_seq":1}', { status: 200 });
const status = (code: number) => () => new Response("", { status: code });
const conflict =
  (next_seq: number, code = "chunk_out_of_order") =>
  () =>
    new Response(JSON.stringify({ detail: { code, message: "x", next_seq } }), { status: 409 });
const networkError = () => {
  throw new TypeError("Failed to fetch");
};

type Answer = () => Response | Promise<Response>;

/** Fake fetch answering from a script (the last answer repeats); records every request path. */
function scripted(...answers: Answer[]) {
  const calls: string[] = [];
  let i = 0;
  const fetchFn = (async (url: string) => {
    calls.push(url.replace("/api/meetings/", ""));
    return (answers[Math.min(i++, answers.length - 1)] as Answer)();
  }) as unknown as typeof fetch;
  return { fetchFn, calls };
}

const blob = (s: string) => new Blob([s]);
const tick = () => new Promise((r) => setTimeout(r, 0));

function setup(
  fetchFn: typeof fetch,
  net: { online?: () => boolean; waitOnline?: () => Promise<void> } = {},
) {
  const store = memoryStore();
  const delays: number[] = [];
  const create = () =>
    Uploader.create("m1", {
      store,
      fetch: fetchFn,
      sleep: async (ms) => void delays.push(ms),
      isOnline: net.online ?? (() => true),
      waitOnline: net.waitOnline ?? (async () => {}),
    });
  return { store, delays, create };
}

describe("backoffMs", () => {
  it("doubles from 1 s and caps at 30 s", () => {
    expect([1, 2, 3, 6, 20].map(backoffMs)).toEqual([1000, 2000, 4000, 30000, 30000]);
  });
});

describe("Uploader", () => {
  it("sends a backlog strictly in (part, seq) order, whatever order it was stored in", async () => {
    const { fetchFn, calls } = scripted(ok);
    const h = setup(fetchFn);
    const stored: [number, number][] = [
      [1, 0],
      [0, 2],
      [0, 0],
      [0, 1],
    ];
    for (const [part, seq] of stored)
      await h.store.putChunk({ meetingId: "m1", part, seq }, blob("x"));
    const u = await h.create();
    await u.idle();
    expect(calls).toEqual([
      "m1/parts/0/chunks/0",
      "m1/parts/0/chunks/1",
      "m1/parts/0/chunks/2",
      "m1/parts/1/chunks/0",
    ]);
  });

  it("keeps a chunk in the store until the server answered 200", async () => {
    let during: string[] = [];
    const h = setup((async () => {
      during = h.store.keys();
      return ok();
    }) as unknown as typeof fetch);
    const u = await h.create();
    await u.enqueue(0, 0, blob("a"));
    await u.idle();
    expect(during).toEqual(["m1/0/0"]);
    expect(h.store.keys()).toEqual([]);
    expect(u.getStatus()).toMatchObject({ pending: 0, state: "idle" });
  });

  it("retries network errors, 5xx and 429 with backoff and loses nothing", async () => {
    const { fetchFn, calls } = scripted(networkError, status(503), status(429), ok);
    const h = setup(fetchFn);
    const u = await h.create();
    await u.enqueue(0, 0, blob("a"));
    await u.idle();
    expect(calls).toHaveLength(4);
    expect(new Set(calls).size).toBe(1); // the same chunk every time
    expect(h.delays).toEqual([1000, 2000, 4000]);
    expect(h.store.keys()).toEqual([]);
  });

  it("restarts the backoff after a success", async () => {
    const { fetchFn } = scripted(networkError, ok, networkError, ok);
    const h = setup(fetchFn);
    const u = await h.create();
    await u.enqueue(0, 0, blob("a"));
    await u.enqueue(0, 1, blob("b"));
    await u.idle();
    expect(h.delays).toEqual([1000, 1000]);
  });

  it("does not touch the network while offline, then drains once back online", async () => {
    let online = false;
    let release = () => {};
    const { fetchFn, calls } = scripted(ok);
    const h = setup(fetchFn, {
      online: () => online,
      waitOnline: () => new Promise<void>((r) => (release = r)),
    });
    const u = await h.create();
    await u.enqueue(0, 0, blob("a"));
    await u.enqueue(0, 1, blob("b"));
    await tick();
    expect(calls).toEqual([]);
    expect(u.getStatus()).toMatchObject({ pending: 2, state: "offline" });
    expect(h.store.keys()).toHaveLength(2);

    online = true;
    release();
    await u.idle();
    expect(calls).toHaveLength(2);
    expect(h.store.keys()).toEqual([]);
  });

  it("picks up chunks a previous page load left behind (and only those of its meeting)", async () => {
    const { fetchFn, calls } = scripted(ok);
    const h = setup(fetchFn);
    await h.store.putChunk({ meetingId: "m1", part: 0, seq: 3 }, blob("x"));
    await h.store.putChunk({ meetingId: "m1", part: 0, seq: 4 }, blob("y"));
    await h.store.putChunk({ meetingId: "other", part: 0, seq: 0 }, blob("z"));
    const u = await h.create();
    await u.idle();
    expect(calls).toEqual(["m1/parts/0/chunks/3", "m1/parts/0/chunks/4"]);
    expect(h.store.keys()).toEqual(["other/0/0"]);
  });

  describe("409 chunk_out_of_order", () => {
    it("drops chunks the server already has and continues from next_seq", async () => {
      const { fetchFn, calls } = scripted(conflict(2), ok);
      const h = setup(fetchFn);
      for (const seq of [0, 1, 2])
        await h.store.putChunk({ meetingId: "m1", part: 0, seq }, blob("x"));
      const u = await h.create();
      await u.idle();
      expect(calls).toEqual(["m1/parts/0/chunks/0", "m1/parts/0/chunks/2"]);
      expect(h.store.keys()).toEqual([]);
    });

    it("stalls on a gap without a retry storm and keeps every chunk", async () => {
      // Server is at 1 but our oldest chunk is 3: 1 and 2 are lost, 3 and 4 must never be dropped.
      const { fetchFn, calls } = scripted(conflict(1));
      const h = setup(fetchFn);
      for (const seq of [3, 4])
        await h.store.putChunk({ meetingId: "m1", part: 0, seq }, blob("x"));
      const u = await h.create();
      await expect(u.idle()).rejects.toMatchObject({ reason: "gap" });
      expect(calls).toHaveLength(1);
      expect(h.store.keys()).toHaveLength(2);
      expect(u.getStatus()).toMatchObject({ state: "stalled", stall: "gap", pending: 2 });
    });

    it("treats other 409 codes (meeting closed) as a rejection and keeps the data", async () => {
      const { fetchFn } = scripted(conflict(0, "meeting_not_open"));
      const h = setup(fetchFn);
      const u = await h.create();
      await u.enqueue(0, 0, blob("a"));
      await expect(u.idle()).rejects.toBeInstanceOf(StalledError);
      expect(h.store.keys()).toEqual(["m1/0/0"]);
      expect(u.getStatus().stall).toBe("rejected");
    });
  });

  it("stalls on 401 with the data kept, and resumes after retry()", async () => {
    let signedIn = false;
    const { fetchFn } = scripted(() => (signedIn ? ok() : status(401)()));
    const h = setup(fetchFn);
    const u = await h.create();
    await u.enqueue(0, 0, blob("a"));
    await expect(u.idle()).rejects.toMatchObject({ reason: "auth" });
    expect(h.store.keys()).toEqual(["m1/0/0"]);

    signedIn = true;
    u.retry();
    await u.idle();
    expect(h.store.keys()).toEqual([]);
  });

  it("sends chunks enqueued while the loop is busy or after it ran empty", async () => {
    const { fetchFn, calls } = scripted(ok);
    const u = await setup(fetchFn).create();
    await u.enqueue(0, 0, blob("a"));
    await u.enqueue(0, 1, blob("b"));
    await u.idle();
    await u.enqueue(0, 2, blob("c"));
    await u.idle();
    expect(calls).toEqual(["m1/parts/0/chunks/0", "m1/parts/0/chunks/1", "m1/parts/0/chunks/2"]);
  });

  it("does not queue a chunk that could not be stored", async () => {
    const { fetchFn, calls } = scripted(ok);
    const h = setup(fetchFn);
    h.store.putChunk = async () => {
      throw new Error("QuotaExceededError");
    };
    const u = await h.create();
    await expect(u.enqueue(0, 0, blob("a"))).rejects.toThrow("QuotaExceededError");
    expect(calls).toEqual([]);
    expect(u.getStatus().pending).toBe(0);
  });

  it("aborts a hung request after the timeout and sends the same chunk again", async () => {
    vi.useFakeTimers();
    try {
      let calls = 0;
      const fetchFn = ((_url: string, init: RequestInit) =>
        ++calls === 1
          ? new Promise((_, reject) =>
              init.signal?.addEventListener("abort", () => reject(new Error("aborted"))),
            )
          : Promise.resolve(ok())) as unknown as typeof fetch;
      const h = setup(fetchFn);
      const u = await h.create();
      await u.enqueue(0, 0, blob("a"));
      await vi.advanceTimersByTimeAsync(60_000);
      await u.idle();
      expect(calls).toBe(2);
      expect(h.store.keys()).toEqual([]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("stalls instead of skipping a chunk that cannot be read from the store", async () => {
    const { fetchFn, calls } = scripted(ok);
    const h = setup(fetchFn);
    await h.store.putChunk({ meetingId: "m1", part: 0, seq: 0 }, blob("a"));
    h.store.getChunk = async () => undefined;
    const u = await h.create();
    await expect(u.idle()).rejects.toMatchObject({ reason: "gap" });
    expect(calls).toEqual([]);
  });

  it("stops sending after close() but keeps stored chunks", async () => {
    const { fetchFn, calls } = scripted(networkError);
    const h = setup(fetchFn);
    const u = await h.create();
    await u.enqueue(0, 0, blob("a"));
    u.close();
    await tick();
    const sent = calls.length;
    await tick();
    expect(calls).toHaveLength(sent);
    expect(h.store.keys()).toEqual(["m1/0/0"]);
  });
});
