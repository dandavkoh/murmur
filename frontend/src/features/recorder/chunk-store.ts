import { createStore, del, get, keys, set, type UseStore } from "idb-keyval";

/** One recorded slice. `part` = one uninterrupted MediaRecorder session, `seq` = position within it. */
export interface ChunkKey {
  meetingId: string;
  part: number;
  seq: number;
}

/** Everything needed to pick a recording up again after a reload. */
export interface SessionRecord {
  meetingId: string;
  title: string;
  mime: string;
  /** Part the most recent chunks belong to. */
  part: number;
  /** Chunks recorded into `part` (updated after each stored chunk); 0 means the part is still unused. */
  chunks: number;
  /** Recorded time so far (updated with every chunk), so a continued recording keeps counting. */
  elapsedMs: number;
  /** "recording" until the user taps stop; "stopped" = audio complete, only `finish` is missing. */
  phase: "recording" | "stopped";
  /**
   * Local recordings only: the server meeting this one is being moved to. Written before the
   * move starts, so a crash halfway resumes it instead of creating a second meeting.
   */
  promotedTo?: string;
}

/** The persistence the uploader needs; IndexedDB in the app, a Map in tests. */
export interface ChunkStore {
  putChunk(key: ChunkKey, data: Blob): Promise<void>;
  getChunk(key: ChunkKey): Promise<Blob | undefined>;
  deleteChunk(key: ChunkKey): Promise<void>;
  /** Stored chunks of one meeting in upload order (part, then seq). */
  listChunks(meetingId: string): Promise<ChunkKey[]>;
}

export interface SessionStore extends ChunkStore {
  putSession(rec: SessionRecord): Promise<void>;
  deleteSession(meetingId: string): Promise<void>;
  listSessions(): Promise<SessionRecord[]>;
  /** Meetings that have chunks stored, with or without a session record. */
  listChunkedMeetings(): Promise<string[]>;
}

export const byUploadOrder = (a: ChunkKey, b: ChunkKey) => a.part - b.part || a.seq - b.seq;

type RawKey = [kind: "chunk", meetingId: string, part: number, seq: number];

const isChunkKey = (k: IDBValidKey): k is RawKey =>
  Array.isArray(k) && k[0] === "chunk" && k.length === 4;

/**
 * Chunks are kept as ArrayBuffer, not Blob: Safari has a history of losing Blobs that live in
 * IndexedDB (backed by temp files), plain bytes are the safe representation.
 */
export function createIdbStore(store: UseStore = createStore("murmur", "recorder")): SessionStore {
  const listRaw = async () => (await keys(store)) as IDBValidKey[];
  return {
    async putChunk(k, data) {
      await set(["chunk", k.meetingId, k.part, k.seq], await data.arrayBuffer(), store);
    },
    async getChunk(k) {
      const buf = await get<ArrayBuffer>(["chunk", k.meetingId, k.part, k.seq], store);
      return buf ? new Blob([buf]) : undefined;
    },
    deleteChunk: (k) => del(["chunk", k.meetingId, k.part, k.seq], store),
    async listChunks(meetingId) {
      return (await listRaw())
        .filter(isChunkKey)
        .filter((k) => k[1] === meetingId)
        .map((k) => ({ meetingId, part: k[2], seq: k[3] }))
        .sort(byUploadOrder);
    },
    async listChunkedMeetings() {
      return [...new Set((await listRaw()).filter(isChunkKey).map((k) => k[1]))];
    },
    putSession: (rec) => set(["session", rec.meetingId], rec, store),
    deleteSession: (id) => del(["session", id], store),
    async listSessions() {
      const ids = (await listRaw()).filter((k) => Array.isArray(k) && k[0] === "session");
      const recs = await Promise.all(ids.map((k) => get<SessionRecord>(k, store)));
      return recs.filter((r): r is SessionRecord => r !== undefined);
    },
  };
}

let shared: SessionStore | undefined;
/** Lazy: opening IndexedDB at import time would break every test that merely imports this module. */
export const getRecorderStore = (): SessionStore => {
  shared ??= createIdbStore();
  return shared;
};
