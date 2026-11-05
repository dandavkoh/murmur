import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  FileUploadController,
  mimeOf,
  sameFile,
  sliceStore,
  titleFromName,
  validateFile,
} from "./file-upload";
import type { UploadRecord, UploadRecordStore } from "./upload-store";

const SLICE = 4;
const file = (content: string, name = "talk.wav", type = "audio/wav") =>
  new File([content], name, { type, lastModified: 1_700_000_000_000 });

const recordFor = (f: File): UploadRecord => ({
  meetingId: "m1",
  title: "T",
  name: f.name,
  size: f.size,
  lastModified: f.lastModified,
  mime: "audio/wav",
  slice: SLICE,
});

function memoryRecords(): UploadRecordStore & { all: () => UploadRecord[] } {
  const m = new Map<string, UploadRecord>();
  return {
    put: async (r) => void m.set(r.meetingId, r),
    delete: async (id) => void m.delete(id),
    list: async () => [...m.values()],
    all: () => [...m.values()],
  };
}

/** jsdom's Blob is not the one `Response` understands. */
const readText = (b: Blob) =>
  new Promise<string>((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result));
    r.onerror = () => reject(r.error);
    r.readAsText(b);
  });

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** Fake backend: keeps what it received per seq and follows the chunk protocol. */
function fakeServer(initialNextSeq = 0) {
  const received: string[] = [];
  let nextSeq = initialNextSeq;
  const calls: string[] = [];
  const handler = async (url: string, init: RequestInit = {}): Promise<Response> => {
    const method = init.method ?? "GET";
    calls.push(`${method} ${url.replace("/api/meetings", "")}`);
    if (method === "POST" && url === "/api/meetings") return json({ id: "m1", title: "T" }, 201);
    if (method === "GET" && url.endsWith("/parts/0")) {
      return json({ part: 0, mime: "audio/wav", next_seq: nextSeq, bytes: 0, closed: false });
    }
    const chunk = /chunks\/(\d+)$/.exec(url);
    if (method === "PUT" && chunk) {
      const seq = Number(chunk[1]);
      if (seq > nextSeq) {
        return json(
          { detail: { code: "chunk_out_of_order", message: "x", next_seq: nextSeq } },
          409,
        );
      }
      if (seq === nextSeq) {
        nextSeq++; // claimed synchronously, like the server's per-part lock
        received[seq] = await readText(init.body as Blob);
      }
      return json({ next_seq: nextSeq });
    }
    if (method === "POST" && url.endsWith("/finish")) return json({});
    if (method === "DELETE") return new Response(null, { status: 204 });
    return json({ detail: { code: "not_found", message: "x" } }, 404);
  };
  return { handler, received, calls };
}

const until = async (cond: () => boolean) => {
  for (let i = 0; i < 200 && !cond(); i++) await new Promise((r) => setTimeout(r, 0));
  expect(cond()).toBe(true);
};

beforeEach(() => vi.useRealTimers());
afterEach(() => vi.unstubAllGlobals());

describe("file checks", () => {
  it("accepts audio by type or by extension, rejects the rest", () => {
    expect(mimeOf({ name: "a.bin", type: "audio/x-wav" })).toBe("audio/x-wav");
    expect(mimeOf({ name: "Call.M4A", type: "" })).toBe("audio/mp4");
    expect(mimeOf({ name: "notes.pdf", type: "application/pdf" })).toBeNull();
    expect(mimeOf({ name: "noextension", type: "" })).toBeNull();
  });

  it("flags empty, wrong type and too large files", () => {
    expect(validateFile(file(""), 10)).toBe("empty");
    expect(validateFile(file("x", "a.txt", "text/plain"), 10)).toBe("type");
    const big = new File([new Uint8Array(2 * 1024 * 1024)], "a.wav", { type: "audio/wav" });
    expect(validateFile(big, 1)).toBe("size");
    expect(validateFile(big, 2)).toBeNull();
    expect(validateFile(big, undefined)).toBeNull();
  });

  it("derives the title from the file name and compares files by name, size and date", () => {
    expect(titleFromName("Weekly sync.final.wav")).toBe("Weekly sync.final");
    const f = file("abc");
    expect(sameFile(recordFor(f), f)).toBe(true);
    expect(sameFile(recordFor(f), file("abcd"))).toBe(false);
  });
});

describe("sliceStore", () => {
  it("lists slices from startSeq and reads exactly their bytes", async () => {
    const store = sliceStore(file("0123456789"), "m1", SLICE, 1);
    const keys = await store.listChunks("m1");
    expect(keys.map((k) => k.seq)).toEqual([1, 2]);
    const texts = await Promise.all(
      keys.map(async (k) => readText((await store.getChunk(k)) as Blob)),
    );
    expect(texts).toEqual(["4567", "89"]);
    expect(await store.getChunk({ meetingId: "m1", part: 0, seq: 3 })).toBeUndefined();
  });
});

describe("FileUploadController", () => {
  it("uploads all slices in order, finishes and forgets the record", async () => {
    const server = fakeServer();
    vi.stubGlobal("fetch", server.handler);
    const records = memoryRecords();
    const c = new FileUploadController(records, SLICE);

    await c.start(file("0123456789"), "Talk");

    expect(server.received).toEqual(["0123", "4567", "89"]);
    expect(server.calls.at(-1)).toBe("POST /m1/finish");
    expect(c.getSnapshot()).toMatchObject({ phase: "done", doneId: "m1", progress: 1 });
    expect(records.all()).toEqual([]);
  });

  it("writes the record before the first slice goes out", async () => {
    const server = fakeServer();
    const records = memoryRecords();
    let recordedAtFirstChunk: UploadRecord[] = [];
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      if (init?.method === "PUT") recordedAtFirstChunk = records.all();
      return server.handler(url, init);
    });
    await new FileUploadController(records, SLICE).start(file("0123456789"), "");
    expect(recordedAtFirstChunk).toHaveLength(1);
    expect(recordedAtFirstChunk[0]).toMatchObject({ meetingId: "m1", slice: SLICE, size: 10 });
  });

  it("continues after a reload at the server's next_seq with the same file", async () => {
    const server = fakeServer(2); // server already has slices 0 and 1
    vi.stubGlobal("fetch", server.handler);
    const f = file("0123456789");
    const records = memoryRecords();
    await records.put(recordFor(f));
    const c = new FileUploadController(records, SLICE);
    await c.init();
    expect(c.getSnapshot().pending).toHaveLength(1);

    await c.resumeWith(f, "m1");

    expect(server.received.slice(2)).toEqual(["89"]); // only the missing tail
    expect(server.received.slice(0, 2).filter(Boolean)).toEqual([]); // slices 0 and 1 not re-sent
    expect(c.getSnapshot().phase).toBe("done");
    expect(records.all()).toEqual([]);
  });

  it("refuses a different file for an unfinished upload", async () => {
    const server = fakeServer(1);
    vi.stubGlobal("fetch", server.handler);
    const f = file("0123456789");
    const records = memoryRecords();
    await records.put(recordFor(f));
    const c = new FileUploadController(records, SLICE);
    await c.init();

    await c.resumeWith(file("something else"), "m1");

    expect(c.getSnapshot()).toMatchObject({ phase: "idle", error: "wrongFile" });
    expect(server.received).toEqual([]);
    expect(records.all()).toHaveLength(1);
  });

  it("pauses, then resumes where the server stopped", async () => {
    const server = fakeServer();
    let release: () => void = () => {};
    const gate = new Promise<void>((r) => (release = r));
    let puts = 0;
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      if (init?.method === "PUT" && ++puts === 2) await gate; // hold the second slice
      return server.handler(url, init);
    });
    const c = new FileUploadController(memoryRecords(), SLICE);
    const started = c.start(file("0123456789"), "");
    await until(() => puts >= 2);

    c.pause();
    release();
    await started;
    expect(c.getSnapshot().phase).toBe("paused");

    await c.resume();

    expect(server.received).toEqual(["0123", "4567", "89"]); // nothing twice, nothing missing
    expect(c.getSnapshot().phase).toBe("done");
  });

  it("drops the local record when the meeting is gone", async () => {
    vi.stubGlobal("fetch", async () =>
      json({ detail: { code: "meeting_not_found", message: "x" } }, 404),
    );
    const f = file("0123456789");
    const records = memoryRecords();
    await records.put(recordFor(f));
    const c = new FileUploadController(records, SLICE);
    await c.init();

    await c.resumeWith(f, "m1");

    expect(c.getSnapshot()).toMatchObject({ phase: "idle", error: "gone" });
    expect(records.all()).toEqual([]);
  });

  it("discard removes the meeting on the server and the local record", async () => {
    const server = fakeServer();
    vi.stubGlobal("fetch", server.handler);
    const records = memoryRecords();
    await records.put(recordFor(file("0123456789")));
    const c = new FileUploadController(records, SLICE);
    await c.init();

    await c.discard("m1");

    expect(server.calls).toContain("DELETE /m1");
    expect(records.all()).toEqual([]);
    expect(c.getSnapshot().pending).toEqual([]);
  });
});
